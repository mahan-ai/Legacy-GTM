# The people bank (C2), identity corrections (C10) and the contact step (C4)

What it covers: banking the finder's persona CSV into Attio, the `stamp` station, identity corrections and the identity-only run, the contact step's outcomes, and the fixtures and tests for all of it.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

## The people bank (C2, 2026-10-05)

People are found once per account and kept in Attio without emails; the
planner picks from that bank and the contact step pays for an email only
for a pick. This package is the banking half. Spec: contract C2 in
`context/process/15-process-upgrade-build.md`; the station walk-through is
`context/process/03-ingest-people.md`.

**Input.** The finder's C1 files: `<date>-<label>-people.csv` with exactly
`first_name,last_name,full_name,job_title,linkedin,company_domain,company_name,persona,target_level,role_type,found_via,source_list`
(no email columns, `linkedin` may be blank), and `<date>-<label>-accounts.csv`
with `record_id,company_domain,people_found`, one row per account searched,
zero-people accounts included. Since C9 (2026-10-05) the accounts file also
carries `attio_name,site_name,name_action,attio_linkedin,linkedin,linkedin_action`
after those three; all six are optional, and an old file without them reads
and stamps exactly as before. `--source finder` picks the mapping;
`--accounts-file` turns on the `stamp` station, and cannot be combined with
`--limit` (exit 2): the stamp would mark accounts whose people were cut as
searched. The accounts file is read
before any Attio work, and a missing `record_id` or `company_domain` header
stops the run before anything happens. So does the finder's `-identity.csv`
passed by mistake (it carries `name_source`, `linkedin_source` or `detail`,
`bank.IDENTITY_ONLY_COLUMNS`): the free identity command searched nobody,
and stamping its accounts would tell the planner they were searched.

**Identity.** A persona row with neither email nor LinkedIn is no longer
denied: it is a person identified by name + company domain. A row with no
name, or with a name but no company domain, still drops in `clean`. Only the
`finder` mapping has this (`Mapping.name_identity`); AMPLE/GENERIC rows keep
the old rule.

**Matching, in order.** LinkedIn URL, then email, then name + company. The
name + company tier is a match only when exactly one person with the same
normalised name is linked to that company and their stored LinkedIn does not
conflict with the row's (the row has none, the record has none, or the URLs
are spellings of the same profile). It applies ONLY to finder rows without an
email. Two same-name people at the company, or one same-name person at a
different company, goes to review and is never created: guessing merges two
real people, which is worse than doing nothing.

**In-batch dedupe** on name + domain, after the email/LinkedIn dedupe. Two
rows with the same name at the same domain are one person unless both carry
different LinkedIn URLs. The duplicate drops `clean:in_batch_duplicate`; the
kept row inherits its LinkedIn (when it had none) and its `found_via`. Why:
the whole batch is resolved before anything is written, so a duplicate that
reached the resolver would be created twice.

**What gets written to the person.**
- `persona` (only a known Attio option; an unknown label is never written raw)
  and `found_via`, merged as a comma list (`linkedin, website`) that never
  loses an existing source, unknown tokens included.
- `bench = true` on every bank row, forced even over a stored false.
- The company reference, `linkedin`, `target_level`, `role_type`, `job_title`.
- **The persona set rule:** the first time a bank-only person is banked (the
  record has no `persona` and no email yet), `persona`, `target_level`,
  `role_type` and `job_title` are written together, overwriting, so the labels
  never disagree. A record that holds an email may already be queued or in a
  sequence, and dispatch and the planner read its labels, so it stays
  fill-blank only (persona included). After first banking, fill-blank only,
  so a human correction survives the next find run.
- Existing people keep their emails, verification and history: a bank row
  carries no email, so `email_addresses` and `email_verification` are never
  sent. Name components still go through PATCH with `full_name`.
- **One exception, the team-page address (2026-10-08, `site_emails.py`).**
  C1 has no email columns, so `find` writes a person's own address, when
  the firm's page prints one, to `<date>-<label>-site-email-facts.json`
  beside the people CSV (R1 shape). `run --source finder` reads that file
  from beside the CSV it is given (no flag) and sets `row.site_email` by
  LinkedIn, else full name + company domain; it is never an identity key,
  so matching is unchanged. `write.py` banks it as `email_addresses =
  [it]` and `email_verification = Unknown` (never Verified) only on a
  record with no email and no grade but Unknown, and only when no other
  Attio person owns the address; the row stays benched and is never
  queued. The contact step verifies it with vulnv before any paid finder.
  Report block `site_emails` (`file`, `facts`, `expired`, `matched`,
  `written`, `skipped` by reason: `record_has_email`, `record_graded`,
  `owned_by_other`). Test: `test_bank.test_site_email_banked_unverified`.

**Each company is saved once per run (2026-10-16, `write.py`).** Twenty
people at one company used to mean twenty PUTs of the same company values,
because every row compared against the record as it was read before the
run: cursor-oct15a's bank made 872 company updates for 94 companies (the
round's bank step took 26.2 min). Now:
- `Writer.plan_company_writes(batch)` runs between Pass 1 (resolve) and
  Pass 2 (write) in `run.py`. It merges each company's values over all its
  rows, in row order. Fill-blank keeps the first row's value for a field
  (the next row would have found it filled); `--overwrite` keeps the last.
- The company's first row writes them all, once. Later rows skip the write
  (`companies_repeated`), or write only a field no earlier row carried.
- A company the run creates is created once; its other rows link to it.
- A failed write is not marked done, so the company's next row tries again.
- `learn_domains`: all the domains learned for one company go in one merge.
  Before, a second learned domain replaced the first (`domains` is a
  multiselect and `merge` replaces it whole).
- Off switch: `DEDUPE_COMPANY_WRITES=0` (also false/off/no), or
  `Writer(dedupe_company_writes=False)`: one write per row, as before.
- The CLI line reads `companies N created, N updated, N unchanged, N rows at
  a company already saved this run`. The run report's `company_writes` block
  carries `created`, `updated`, `unchanged` (once per company), `repeated`
  and `once_per_run`, and `throttled: {attio: n}` (429s retried).
- Measured 2026-10-16, loop-oct16-b32 (24 accounts banked): 24 company
  updates, 207 repeat saves skipped, 0 Attio 429s, bank step 10.2 min (report window).
- Tests: `python3 -m tools.ingest.test_bank_attio`.

**Queueing.** A bank row joins the Campaign queue only when the matched
record already holds a Verified or Catch-all email (`write.record_sendable`).
Everyone else stops `queue:bench_no_verified_email` and waits in the bank for
the planner. A bank row that went to review was never written: it stops
`write:conflicting_identity` and then `queue:no_person_record`, not
`queue:bench_no_verified_email`.

**Banked people are account supply (I1, 2026-10-05).** `account_state`
rule 5 reads Exhausted only when verified + catch-all + incoming +
`bankable_people` == 0. A bankable person (`account_state._bankable`) has a
`persona`, no Verified/Catch-all email, is not active, do-not-contact or
unreachable, never replied, was not contacted inside 90 days, and has
`contact_checked_at` empty or at least 30 days old: the planner's own
candidate rule (C6), so an account read Available is one the planner can
pick from. `screen.py` also counts an incoming persona row as incoming
supply, so a first banking at a fresh account stops its rows
`queue:bench_no_verified_email`, never `screen:account_exhausted`
(`test_bank.test_fresh_bank_account_not_exhausted`).

**The `stamp` station** (`bank.py`) writes `companies.people_found_at = today`
and `companies.people_found` (the file's count, 0 included; Luka 2026-10-05:
an account with nobody found is marked so the loop never goes over it again)
and, for a row whose identity could not be confirmed (`name_action`
unverified), `icp_status = Unreachable` (flag `stamp:binned`; Luka
2026-10-05: "just bin them"),
for every account in the accounts file. One read of the companies by id
(allowed in a dry run), then one PUT by id per account (a no-op in a dry run).
Zero-people accounts are stamped like any other: "searched, nobody found" is
an answer, and the planner must not send them back to the finder. An account
where any person write failed is NOT stamped, so it is searched again. The
five stop codes, first match wins:

| Code | Why it stops |
|---|---|
| `stamp:no_record_id` | the accounts row has no record id |
| `stamp:duplicate` | the same record id appeared on an earlier row |
| `stamp:no_company` | the record id is not a company in Attio |
| `stamp:people_write_failed` | a person at this account failed to write; leave it unstamped so it is searched again |
| `stamp:failed` | the Attio read or the stamp write raised |

**Identity corrections ride the stamp (C10, 2026-10-05).** The finder never
writes Attio; its identity station's corrections reach the CRM here, in the
same PUT as `people_found_at` (`bank.identity_values`):

- `name = site_name` only when `name_action == 'write'` (the Attio name is a
  building or a parent brand and the firm's own site name verifies against
  the domain). Flag `stamp:name_fixed`, detail `<record id> old -> new`.
- `linkedin = linkedin` only when `linkedin_action == 'write'` (the repair or
  the homepage found the right company page), written in the canonical
  `https://www.linkedin.com/company/<slug>` form the CRM already stores. Flag
  `stamp:linkedin_fixed`.
- Any other action (`keep`, `retry`, `none`, blank; `unverified` only bins)
  writes nothing, and
  so does a value Attio already holds (LinkedIn compared case-insensitively,
  without scheme, `www.` or a trailing slash). Flags, never stops: the
  account is stamped either way, and a stopped account writes nothing at all.
- **A correction is written only while Attio still holds what the finder
  read** (the row's `attio_name` / `attio_linkedin`). A name or page
  someone changed (or cleared) after the file was made is never
  overwritten: the stamp still writes, the correction does not, flagged
  `stamp:name_stale` / `stamp:linkedin_stale`. The name is read the
  finder's way (trimmed; blank or only the domain reads as no name), the
  page as a URL.
- Spec: contract C10 in `context/process/16-account-identity-build.md`.
  Live-verified write shapes (2026-10-05): `{"name": "<text>"}` and
  `{"linkedin": "<url>"}` on companies.

The run report carries a `stamp` block (`accounts`, `stamped` or
`would_stamp`, `date`, `names_fixed`, `linkedins_fixed`, `binned`,
`icp_set` (always 0 today: only the identity CSV carries an ICP verdict),
`stale` (corrections held back), `by_reason`); it is
`null` on a run without `--accounts-file`. In a dry run the two counts and
the flags are what WOULD be written.

**The identity-only run (C10).** Backfills the corrections for accounts
searched before the identity station existed, from the finder's identity
CSV (`python3 -m tools.finder identity`, columns
`record_id,company_domain,attio_name,site_name,name_source,name_action,attio_linkedin,linkedin,linkedin_source,linkedin_action,detail`,
plus `confirmed_by,attio_icp_status,icp_verdict,icp_evidence` since
2026-10-08). It is also the apply path of the batch pre-check's ICP
verdict (`tools/finder/docs/find-path.md`, "The pre-check before a batch picks"):
`icp_verdict` becomes `icp_status` (`bank.ICP_OPTIONS`: in_icp -> In ICP,
out_commercial -> Out - Commercial, out_hoa -> Out - HOA, out_str -> Out -
STR, out_not_pm -> Out - Not PM; `unclear` writes nothing) only on a
confirmed row (`keep` / `write`) whose company's icp_status is blank when
the run reads it. A status already set is never overwritten; one set
after the finder read it blank (`attio_icp_status` empty) is held back
(the row stops `identity:stale` when that was its only write, else it is
flagged `identity:icp_stale`). Written verdicts flag `identity:icp_set`
(detail `<record id> icp_status - -> <option> (<verdict>)`), in the same
PUT as a name fix:

```bash
python3 -m tools.ingest.run identity IDENTITY.csv [--label L]           # dry run
python3 -m tools.ingest.run identity IDENTITY.csv --apply [--label L]   # writes
```

Same rules as the stamp's corrections, no `people_found_at`, no
`people_found`. One read of the companies by id (runs in a dry run too),
then one PUT per row with something to write. A file without
`site_name,name_action,linkedin,linkedin_action` (an old accounts.csv) stops
before any Attio call. Its own ledger stage `identity`, with its own closed
vocabulary in `reasons.IDENTITY_REASONS` / `IDENTITY_FLAGS` (kept out of
`REASONS` like the events vocabulary). A pass is a row written (or would be);
first match wins:

| Code | Why it stops |
|---|---|
| `identity:no_record_id` | the row has no record id |
| `identity:duplicate` | the same record id appeared on an earlier row; first row wins, the stamp's rule, so one file writes the same name either way |
| `identity:no_company` | the record id is not a company in Attio |
| `identity:stale` | every correction the row asks for would overwrite a value changed in Attio after the finder read it |
| `identity:nothing_to_write` | keep / retry / none / an unclear verdict, or Attio already holds the value (an unverified row is binned, not stopped) |
| `identity:failed` | the Attio read or the write raised |

Flags `identity:name_fixed` / `identity:linkedin_fixed` (detail
`<record id> old -> new`), and `identity:name_stale` /
`identity:linkedin_stale` on a written row whose other correction was held
back. Report: `tools/ingest/runs/<date>-<label>.json` with an `identity`
block (`accounts`, `written` or `would_write`, `names_fixed`,
`linkedins_fixed`, `binned`, `icp_set`, `stale`, `by_reason`). Test:
`test_bank.test_identity_icp` (blank written, set never overwritten,
raced held back, unclear / retry / unverified write no verdict).

### Contact step (C4, lives in `tools/finder/contact.py`)

The step after the planner. It reads the planner's `contact.json` picks and,
for each pick that needs contact data, tries the company's email convention
(learned with `convention.py` when absent), then the finder waterfall in
`config.json` order (`finder_order`: Findymail, Prospeo, Anymailfinder
since 2026-10-16; Findymail and Anymailfinder 8 lookups in flight, Prospeo
one bulk call of up to 50), then the vulnv verifier with the garbage-address
catch-all control. A vendor's 429 is an error that moves the person to the
next vendor, never a credits refusal; the report's `throttled` counts the
429s retried and got past. Full rules: `tools/finder/docs/find-path.md`,
"Parallel work and throttling". Every pick ends in exactly one outcome:

| Outcome | What `--apply` writes to the person |
|---|---|
| `found_verified` | the found address first in `email_addresses` (dispatch sends to the first), `email_verification = Verified`, `contact_checked_at = today`; then added to the Campaign queue through `Queue.enqueue`. A pick whose Verified email on file was verified within 30 days (`contact:on_file`) gets no write, only the queue. One verified longer ago, or on no known date, is re-verified (flag `contact:stale_on_file`): it writes the new `email_verification` and `contact_checked_at = today`, never the address |
| `found_catch_all` | the same with `Catch-all` |
| `not_found` | `contact_checked_at = today` when a lookup ran and missed (also when the address belongs to another person, or the pick has no name or domain); nothing when the pick was skipped before any lookup (not a person, checked within 30 days) |
| `invalid` | `contact_checked_at = today`, `email_verification = Invalid` |
| `catch_all_cap` | nothing: the lookup did not fail, the slot was taken, so the person stays eligible next cycle |
| `api_error` | nothing (vendor or Attio failure, budget cap hit, or the write failed); the lookup never finished, so the next run retries it |

At most one catch-all address per account per cycle. The slot is held by a
Catch-all person whose enrollment is active by pre-flight's own rule
(`account_state.account_view`), or one checked today; `contact_status` is
never read, because nothing moves it off 'In sequence' when a sequence ends
with no reply. The slot is claimed at pick time, in file order, so a second
pick at a known catch-all account stops `contact:catch_all_taken` before it
pays for a lookup. Every pick that did not
end `found_*` is listed under `replace` in the report so the planner can pick
the next-best person at the same account and level. **A dry run still pays
the vendors:** dry means no Attio writes and no queue POSTs, not free
lookups. Use `--fixtures DIR` for an offline run, or `--cap-usd 0` to stop
every paid call at the budget gate. Report:
`tools/finder/runs/<date>-<label>-contact.json`, ledgered with its own closed
vocabulary in `contact.py` (stages `pick -> convention -> finders -> verify
-> outcome -> write -> queue`).

### Fixtures and tests for the bank and the contact step

- `fixtures/finder_persona.csv` (rows r0..r12) and
  `fixtures/finder_persona_accounts.csv` (accounts a0..a5, the old
  three-column format, so it also proves an old file still reads) put one
  row in each bank bucket; `test_bank.py`'s `EXPECTED_ROWS` names each row's
  one terminal bucket. The identity cases (C10: name write, keep,
  unverified, LinkedIn write, a LinkedIn Attio already holds, one company on
  two rows, no record id, not in Attio) are built in a tempdir by
  `test_bank._identity_rows`, shaped after the proof run's accounts;
  `test_identity_stale` edits the fake CRM after the file was made, to prove
  a stale row never overwrites Attio. The accounts file carries UUID-shaped record ids so the
  same pair also runs against live Attio read-only (every account then
  reads `stamp:no_company`, every person is new and benched).
- `fixtures/contact/` (`attio.json`, `vendors.json`, `picks.json`) holds the
  contact step's nineteen picks P1..P19, every outcome reachable. It lives
  here because `tools/finder/fixtures/` belongs to the finder package;
  `tools/finder/test_contact.py` reads it, and the offline acceptance run is
  `python3 -m tools.finder.contact --picks tools/ingest/fixtures/contact/picks.json --fixtures tools/ingest/fixtures/contact --label L --today 2026-10-05`.
  Pass `--today`: several picks are dated relative to 2026-10-05 (P8's slot
  holder was checked that day, P14 five days before, and the on-file
  verification dates decide fresh versus stale), so on another date
  they land in different buckets.
- A fixture run's `cost.total_usd` is the unit-cost estimate of the fake
  vendor calls, not money spent; nothing leaves the process.

## Things that will bite you again: bank and ingest entries

Moved verbatim from the "Things that will bite you again" section of `tools/ingest/CLAUDE.md`; the fixed-bug entries went to `context/history/ingest-build-history.md`.

- **`bench = true` plus an old Verified email makes pre-flight hold a
  person.** Every bank row forces `bench = true`. A banked person whose
  Verified email is older than 30 days is held `gate:stale_verification` at
  pre-flight. The contact step re-verifies such a pick's stored address
  (vulnv only, no finder) and writes the new grade and
  `contact_checked_at`; only a pick verified within 30 days is reused as
  `contact:on_file`.

- **The name + company match is deliberately limited to finder rows without
  an email.** AMPLE/GENERIC rows, and any row with an email, still go to
  review on a name-only hit. Widening it to other sources would merge people
  on a weaker key than they were imported with.

- **`enrich:slice_no_outreach_track` flags every persona row.** The finder's
  persona CSV carries no `outreach_track`, so the slice stays unset. Expected
  noise: the slice is no longer how campaigns are chosen (the planner splits
  by persona and `Share %`).

- **The FINDER mapping's header coverage on the old `finder_sample.csv` is 14
  of 18 keys** since `persona` and `found_via` joined. `test_ingest`'s
  coverage check expects at least 0.75. A new finder column lowers it again;
  move the threshold with a comment rather than adding friendly aliases,
  which would let FINDER out-score GENERIC on foreign files.

## Things that will bite you again: Attio and pipeline entries

Moved verbatim from the "Things that will bite you again" section of `tools/ingest/CLAUDE.md`, which keeps a one-line version of each.

- **`Queue.enqueue(record_id)` is the one way another tool adds a person to
  the Campaign queue** (the contact step uses it). It returns `queued`,
  `already_present` or `failed` (with `queue.last_error`); a dry run reads
  membership and never POSTs. Do not post list entries by hand from another
  tool.

- **Account state is computed from recency, never from `outcome`.** 10,118
  enrollment rows sit at `Active` because campaigns were paused; an account
  is In sequence only while its last send is inside the 7-day reply window.

- **`bench = False` is never written.** Ingest only ever sets the flag;
  taking a person off the bench belongs to the planner. A merge-mode write
  that cleared it would silently un-bench people the run never looked at.

- **Attio's `domains` attribute rejects the IANA reserved TLDs** — `.example`,
  `.test`, `.invalid` all 400 with `"Invalid domain value"` on any query or
  write, even though they're the standard placeholder domains (RFC 2606).
  `example.com`/`.net`/`.org` (real TLD, reserved second-level name) pass
  fine. A fixture meaning to guarantee "never matches a live record" wants
  `something.example.com`, never a bare `.example` domain — the bare form
  doesn't fail closed with an empty result, it aborts the whole run.

- **Personal-name components need PATCH, and `full_name` is required.**
  `name: [{"first_name", "last_name", "full_name"}]` applies via PATCH; the
  same body via PUT (our `merge()`) is accepted and silently ignored; omitting
  `full_name` is a 400. A bare full-name string on create lands in
  `first_name` too, which is how "Mitch Walters," opened real emails
  (2026-09-07). `write.py` sends the components on create, and on update
  routes them through `append_multiselect()` (the PATCH) rather than
  `merge()`, so `--overwrite` actually corrects a bad first name.
- **Never use `PUT /records?matching_attribute=` to write.** It clears every
  field you omit. Cost us data twice. `attio.py` exposes three named methods so
  the difference can't be forgotten: `merge()` (PUT by id — safe default),
  `append_multiselect()` (PATCH — appends, and cannot un-append), `create()`.
- **A record create is never re-sent after a 5xx or no answer
  (2026-10-16).** `Attio._request` sends `POST /objects/{obj}/records`
  again only after a 429 (Attio refused it, nothing was made). After a 5xx,
  a timeout or a dropped connection Attio may have made the record, so it
  raises `AttioCreateUnconfirmed` (a subclass of `AttioError`) instead: a
  second POST can make a second record. The caller re-reads before trying
  again (dispatch: `docs/dispatch.md`, "Fewer calls per batch"). Every
  other request keeps the 429/5xx retries.
- **Retry-After is read in both HTTP forms** (delay-seconds or an
  HTTP-date; Attio's docs don't say which it sends and a test can't provoke
  one). A date in the past is 0. The wait adds a random 0 to (1 s + a
  quarter of the Retry-After) so parallel batches don't come back on the
  same tick, capped at 60 s. The client counts the 429s it retried (`Attio.throttled`),
  which the bank and identity run reports carry as `throttled: {attio: n}`.
- **The prod Lambdas (`gtm-ingest`, `gtm-reply-agent`) run the `attio.py`
  of their last deploy**, so the two rules above reach them only at the
  next deploy, which gtm-hub-78 owns.
- **Don't trust `csv.Sniffer`.** It returned `doublequote=False` on a real
  Ample Leads export, shredding quoted description fields: 2,000 rows parsed as
  2,374, columns slid sideways, 108 emails arrived as English words. We sniff
  the delimiter only.
- **LinkedIn URLs must keep `www.`** — all 277 sampled Attio records store
  `https://www.linkedin.com/...`. Canonicalising to a bare host makes every
  LinkedIn lookup miss, silently degrading the cascade to email-only.
- **A LinkedIn member id keeps its case** (`/in/ACwAA...`, `/in/ACoAA...`).
  It is case-sensitive: lowercased, LinkedIn, Apify and Unipile all reject
  it. `clean_linkedin` lowercased whole URLs until 2026-10-09, and 94 of 114
  no-email L4/L3 people then failed the presence read. Public slugs still
  lowercase. Attio holds both spellings now, so every LinkedIn match or
  index goes through `linkedin_match_key` (lowercase), never the raw
  string; Attio's own `linkedin` filter already ignores case (checked live).
- **Cache misses, not just hits.** `dict.get(k) is None` re-queries every
  unmatched key forever.
- **Screening must not block on enrollment row status.** 10,118 rows sit at
  `Active` because campaigns were paused, not completed. Block on a *running
  campaign*; with no campaign-state feed, fall back to recency (`--stale-days`).
- **Attio schema writes are create-only by design — there is no un-create.**
  An option title created with the wrong case or spelling can only be
  archived by a human in the Attio UI, and archiving is not deleting: the
  slug stays taken. Get the titles right the first time; `apply` reads before
  it writes and `schema:archived_conflict` stops rather than creating a
  near-duplicate.
