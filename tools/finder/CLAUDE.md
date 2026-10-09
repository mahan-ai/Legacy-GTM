# tools/finder — people finder

Finds the people at an ICP account (a Property Management company in
Attio). Two paths live here:

- **`find`** (2026-10-05, the current path): find the target personas once
  per account and hand them to `tools/ingest` to bank in Attio, without
  emails. Process doc: `context/process/02-find-people.md`; build specs:
  `context/process/15-process-upgrade-build.md` (contracts C1, C4, C7),
  `context/process/16-account-identity-build.md` (C8, C9: the identity
  station, repair on empty, the free `identity` command). Since
  2026-10-08 `identity` is also the batch pre-check: identity plus a
  cheap-model ICP verdict per account, run before a batch picks (see
  "The pre-check before a batch picks" below).
- **`run`** (2026-09, kept for history and replays): the email-first finder,
  roster -> rank -> convention -> finders -> verify. Documented below the
  find path.

`contact` (C4, `contact.py`, built by WP-B) is the third subcommand: emails
for the planner's picks only.

## `presence` — is this person worth a LinkedIn invite? (2026-10-08)

**Why.** Email and LinkedIn run in parallel on different people (Luka,
2026-10-08), and LinkedIn is only for someone who is there to read it:
still at the account AND (500+ connections OR posted/commented in the last
90 days). `presence.py` turns that into a verdict per person, which the
planner reads as a person fact (`--facts`, name `linkedin_presence`):
`strong` may go to LinkedIn, `weak` goes to email, `left` stops on both
channels (`fill:left_company`).

```bash
python3 -m tools.finder presence --needed tools/planner/runs/<D>-<label>-presence-needed.json --label L [--cap-usd 0.25]
python3 -m tools.finder presence --needed tools/finder/fixtures/presence/needed.json --label fx \
    --fixtures tools/finder/fixtures/presence --today 2026-10-08                  # zero-network
python3 -m tools.finder.test_presence
```

- **Input** is the planner's presence-needed file: the LinkedIn candidates
  it is about to pick with no verdict, capped at 3x the day's LinkedIn
  remaining. **Output** `runs/<date>-<label>-presence-facts.json` (R1
  shape, scope `person`, `expires_at` = read date + 30 days) and the run
  report `runs/<date>-<label>-presence.json`. One label, one run.
- **Reads go through Apify, never our Unipile seats** (a seat read is a
  profile view the prospect sees and spends the seat's view budget).
  `harvestapi~linkedin-profile-scraper` once per person ($0.004:
  `connectionsCount`, `currentPosition`; URN URLs go as `profileIds`).
  Only people still there with under 500 connections also get
  `harvestapi~linkedin-profile-posts` (newest post since 90 days ago,
  reposts included) and then, if no post,
  `harvestapi~linkedin-profile-comments` (newest comment); both pay per
  item returned ($0.002). Field names confirmed by a 3-profile live read
  on 2026-10-08 ($0.008, `config.py` notes them).
- **Still at the account** = any current position whose company page
  (slug or universal name), name (`rank._company_key`), or name prefix
  (6+ characters) matches the account: one piece of evidence is enough,
  because a false `left` also stops the person's email. "Current" is
  `currentPosition`, else the `experience` entries with no end date (the
  scraper leaves `currentPosition: []` when the role has no dates: 8 of 20
  live profiles, 2026-10-09). No current position, or no profile returned
  = `weak` (flags `presence:no_current_position` /
  `presence:profile_missing`). The scraper answers an id it cannot read
  with an error item (`status` 400, `error`, `free: true`, no profile
  fields): that is the profile missing, never "no current position", and
  is not charged. When the stored member id is all lowercase
  (`/in/acwaa...`) the flag is `presence:bad_linkedin_id`: the id is
  case-sensitive and needs its original case back in Attio. URLs go to
  the actor exactly as stored.
- **Only the verdict is stored** (PRD 12 §9.6): counts and dates decide,
  then are dropped; the reason is words ("connections 500+").
- **The 30-day cache** is the facts files themselves: every unexpired
  verdict in `runs/*-presence-facts.json` is copied into the new file
  (`presence:cached`, no spend). Stops (no verdict, listed again next
  plan): `presence:bad_input`, `presence:duplicate`, `presence:no_url`,
  `presence:budget_exceeded`, `presence:actor_failed`.
- **Open: the Attio field.** Luka asked for the verdict cached on the
  person. No existing field fits: `linkedin_connections` (number, unused)
  holds a count, not a verdict (and PRD §9.6 says not to store counts),
  and cannot say `left` or "active". Proposed, NOT created: a people
  select `linkedin_presence` (strong / weak / left), to be written by a
  `presence --apply` (not built), its value's `active_from` the check date (the
  `email_verification` convention), re-read after 30 days. Note
  decisions.md 2026-10-05 says "exactly two new people fields, ever"
  (about Smartlead variables); Luka decides. Until then the facts files
  are the cache.

## Find people once per account (the find path)

**Why.** Finding people and finding their contact data are separate steps
with separate costs (decisions 2026-10-05). Email lookup is the per-person
cost that scales with everyone found, and most people found are not
sequenced in a given cycle. So `find` pays only for the names of the five
personas we contact, banks them once, and never looks up an email.

**What it does.** The firm's own name and LinkedIn link off its homepage ->
four persona LinkedIn pulls (one repair when they all come back empty) plus
the firm's own team pages -> persona label -> merge -> a people CSV and an
accounts CSV for `tools/ingest` (C2). No email lookup of any kind, no Attio writes. Emails
come later, only for planner picks, through `python3 -m tools.finder
contact` (C4).

### Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.finder find --accounts-file accounts.txt --label wk41      # up to 25 accounts
python3 -m tools.finder find --account acme.com --label acme                # one account by domain
python3 -m tools.finder find --accounts-file accounts.txt --label wk41 --cap-usd 10   # override usd_per_run (soft)
python3 -m tools.finder find --accounts-file tools/finder/fixtures/find/accounts.txt --label fx \
    --fixtures tools/finder/fixtures/find                                   # zero-network replay
python3 -m tools.finder find --account acme.com --label acme --no-model    # LinkedIn + rules only (see gotchas)
python3 -m tools.finder identity --accounts-file accounts.csv --label L   # pre-check: identity (free) + ICP verdict (~$0.0002/account)
python3 -m tools.finder identity --accounts-file accounts.csv --label L --no-icp   # identity only: free, no model
python3 -m tools.finder identity --accounts-file accounts.csv --label L --icp-recheck --icp-cap-usd 0.2   # also ask accounts Attio already classified (measuring only)
python3 -m tools.finder contact --picks tools/planner/runs/<date>-<label>-contact.json --label L   # C4, WP-B
python3 -m tools.finder contact --picks failed.json --label L --apply --retry-failed   # re-look-up failures inside the 30-day window (after a broken/unfunded vendor)
python3 -m tools.finder.persona --replay tools/finder/runs/2026-10-05-deep-linkedin.json \
    tools/finder/runs/2026-10-05-deep-website.json \
    --truth tools/finder/runs/2026-10-05-deep-merged.json                   # offline persona check, --cap-usd 1 by default
python3 -m tools.finder.test_sources                                        # pulls, team pages, model seam
python3 -m tools.finder.test_persona                                        # personas.json rules, model tail, replay
python3 -m tools.finder.test_teampage                                       # website + extract stations over fixtures/find
python3 -m tools.finder.test_find                                           # CLI, merge, C1 files, ledger
python3 -m tools.finder.test_identity                                       # C8 name/LinkedIn rules, repair, the 36 binned accounts, ICP pre-check
python3 -m tools.finder.test_identity                                       # C8 name/LinkedIn rules, repair, identity command
python3 -m tools.finder.test_presence                                       # the LinkedIn presence verdicts (2026-10-08)
```

- **Accounts file.** `.txt` / `.tsv`: one account a line, a domain and/or an
  Attio record id. `.csv`: a `company_domain` or `domain` column, optional
  `record_id`. `.json`: the planner's `refill_accounts` (or `accounts`)
  list. A line with no usable domain stops `account:no_domain`; it is never
  dropped silently.
- **Batches are 25 accounts, no more** (decisions 2026-09-15). A bigger
  file is refused before any spend; split it.
- **One label, one run.** If `runs/<date>-<label>-people.csv` already
  exists, `find` refuses (exit 2) so the CSVs and their report stay a pair.
- **Exit codes.** 0 clean; 1 a stage did not balance or the report could
  not be written (the report is still written when it can be); 2 a usage
  error caught before any spend.
- `find` never writes anywhere but `tools/finder/runs/`. Attio is read
  only (`resolve_by` per account, one batched `referencing` read of the
  people already banked at the batch's accounts). Banking is
  `tools/ingest`'s job over the two CSVs (C2).

### The eight stations

| # | Station | Module | Ledger unit | What happens |
|---|---|---|---|---|
| 1 | `account` | `accounts.py` | `acct:<domain>` | read the accounts file (`.txt` one account a line, `.csv` with a `company_domain` or `domain` column, or the planner's `.json` with `refill_accounts` / `accounts`) or `--account`; dedupe it; resolve each Attio company by domain and read the people Attio already holds there (`load_bank`, read only). A company with no LinkedIn page is still searched: its website can name people. If the banked-people read fails, every account stops `account:bank_read_failed` before any spend |
| 2 | `identity` | `identity.py`, `find._identity_station` | `acct:<domain>` | fetch the homepage once (`teampage.fetch_home`, the website station reuses it); read the firm's own name (`og:site_name`, JSON-LD organisation `name`, `<title>` segments) and its company LinkedIn links; decide `name_action` (`write` / `keep` / `unverified` / `retry`, rules in the gotchas) and the page the pulls use (Attio's; the homepage's only when Attio has none). `unverified` stops `identity:unverified` (binned); `retry` (homepage not read, nothing else confirms it) stops `identity:homepage_unread` (not binned, not marked searched) on its first two days, and `identity:homepage_unread_cap` (binned) on the third (`identity.UNREAD_TRIES`, days counted from earlier run reports); the rest pass, flags say what would be corrected |
| 3 | `linkedin` | `pulls.py`, `find._repair_step` | `pull:<domain>:<E\|L\|O\|X>`, four per account; a repair's second set `...:<key>:r` | one Apify run per company per pull, filters from `config.json` `persona_pulls`, all launched at once (`max_concurrent` 50); each pull passes or stops once; its people become records, read from each profile's current position at the account (no current position -> `label:not_current` later); a profile two pulls return is one record. When all four answer `linkedin:empty` (or all stop `linkedin:no_company_linkedin`), one repair: the homepage's one company link, else one Exa company search; a different page -> the four pulls once more on it, and their status is the account's for `result`. Never a second repair |
| 4 | `website` | `teampage.py` | `site:<domain>` | the identity station's homepage plus the usual team paths on the final host; keep pages with people words; one Exa site search when none qualify (for the site's own name when the identity station is fixing the Attio name); one cheap-model extraction call per account |
| 5 | `extract` | `teampage.py` | `xr:<domain>:<i>`, one per extracted row | keep a row only when its name and title are written verbatim in the page text, and the title sits within 150 characters of the name with no other extracted name in between (a grid shifted by one is stopped `extract:title_not_near_name`) |
| 6 | `label` | `persona.py` | `SourceRecord.ledger_id` | `personas.json` rules decide persona or exclusion (the model reads the account as `identity.label_account_text`: the Attio name, plus "which calls itself <site name> on its website" unless the name is kept); three kinds of row go to the cheap model: titles no rule reads, C-suite titles that need a company check (a bare "partner", "business owner", "operating / regional partner", extra words beyond the C-suite vocabulary), and LinkedIn rows whose current position is at another company. Rows the model leaves unanswered are asked once more; still unanswered, a check row stops `label:unchecked` and an unknown row `label:unclassified` (fail closed) |
| 7 | `merge` | `merge.py` | `SourceRecord.ledger_id` | one person per LinkedIn profile; a team-page record joins the profile with the same `models.name_key`, else the one open profile `models.match_name_key` finds under another spelling (no-space key, or same last name + first initial and the same persona), flagged `merge:name_variant`; records without a profile group by name key. The identity record (the LinkedIn one when there is one) passes, the rest stop `merge:duplicate`. Two profiles with one name at one account are one person with a duplicate profile: the best-ranked profile is the identity, the other stops `merge:duplicate`, flagged `merge:same_name_two_profiles` (2026-10-05 proof run: 5 of 253). Last, a URN (or blank) LinkedIn URL is swapped for the public slug URL Attio already holds for that person (exact or no-space name, one banked and one found person only), flagged `merge:linkedin_from_bank` |
| 8 | `result` | `find.py` | `acct:<domain>` | an account where every source that applies answered passes and is written to the accounts CSV (flagged `result:labels_unanswered` when the persona model left rows unanswered); an account where any source could not run stops `result:source_failed` (detail names each one): its people stay in the people CSV and get banked, but it is not marked searched (2026-10-08) |

`models.py` (`SourceRecord`, `FoundPerson`, `name_key`,
`split_full_name`, `linkedin_profile_url`), `model.py` (the cheap-model
seam: `chat(system, user) -> (text, usd)`, with `FixtureModel` for tests)
and `http.py`'s `urllib_get` (page fetch that never raises) are the shared
spine of this path.

### The closed vocabulary (`reasons.FIND_REASONS`, `reasons.FIND_FLAGS`)

| Stage | Stop reasons | Flags (never affect balance) |
|---|---|---|
| `account` | `account:no_domain` · `account:not_in_attio` · `account:bank_read_failed` | `account:duplicate_in_file` · `account:record_id_mismatch` |
| `identity` | `identity:unverified` (binned: no pulls, no spend; Luka 2026-10-05 "just bin them") · `identity:homepage_unread` (2026-10-08: no pulls, not binned, left out of the accounts CSV so it is searched again; detail ends `(try N of 3)`) · `identity:homepage_unread_cap` (the third day the homepage was not read: binned like `unverified`, detail names the days) | `identity:name_fix` (old -> new) · `identity:linkedin_from_homepage` |
| `icp` (the `identity` command only; `reasons.ICP_REASONS` / `ICP_FLAGS`, kept out of `FIND_STAGES`) | `icp:out_commercial` · `icp:out_hoa` · `icp:out_str` · `icp:out_not_pm` (detail = the page phrase quoted) | `icp:in_icp` · `icp:unclear` · `icp:status_set` · `icp:no_text` · `icp:not_checked` |
| `linkedin` | `linkedin:no_company_linkedin` · `linkedin:budget_exceeded` · `linkedin:actor_failed` · `linkedin:empty` | `linkedin:capped` · `linkedin:duplicate_profile` · `linkedin:repaired` (old -> new) · `linkedin:repair_none`, both on the account's `pull:<domain>:E` row |
| `website` | `website:model_unavailable` · `website:exa_failed` · `website:budget_exceeded` · `website:no_team_page` · `website:unreadable` (not one page fetch answered and Exa had nothing: a failure, bug 14) · `website:model_error` · `website:no_people` | `website:redirected` · `website:fetch_errors` · `website:exa_used` · `website:truncated` |
| `extract` | `extract:no_title` · `extract:name_not_on_page` · `extract:title_not_on_page` · `extract:title_not_near_name` · `extract:incomplete_name` · `extract:duplicate` | `extract:site_email` (the person's own address, printed next to them; detail = the address) |
| `label` | `label:no_name` · `label:no_title` · `label:not_current` · `label:title_noise` · `label:franchise_owner` · `label:board_or_advisor` · `label:different_company` · `label:side_business` · `label:not_target` · `label:unclassified` · `label:unchecked` | `label:model` · `label:model_disagreed` · `label:company_mismatch` |
| `merge` | `merge:duplicate` | `merge:persona_conflict` · `merge:same_name_two_profiles` · `merge:name_variant` · `merge:linkedin_from_bank` |
| `result` | `result:source_failed` | `result:labels_unanswered` · `result:some_sources_failed` (retired 2026-10-08, kept so old reports read) |

A `linkedin:empty`, `website:no_team_page` or `website:no_people` is an
answer, not a failure: the source looked and the firm has nobody there, and
the account is marked searched (zero people included).
`linkedin:no_company_linkedin` is neither (the pull cannot apply). A source
that could not run (`linkedin:actor_failed`, `linkedin:budget_exceeded`,
`website:model_unavailable`, `website:model_error`, `website:exa_failed`,
`website:budget_exceeded`, `website:unreadable`; `find._FAILED_PULL`, `find._FAILED_SITE`) means
the account was NOT searched (2026-10-08): it stops `result:source_failed`
with every failed source in the detail, stays out of the accounts CSV, so
ingest never stamps `people_found_at`, and the planner lists it for find
again (`accounts:refill_needed`, people_found_at empty). The people the
other sources found are still in the people CSV and get banked (the
report's `incomplete_accounts` counts them in `people_found`), so the
planner can pick them while the account waits for its re-search. The
re-search runs all four pulls and the website again (about $0.14, the
answered pulls included); ingest dedupes the people it finds twice.

Why (silent-failure audit, 2026-10-08): until then (I6, 2026-10-05) an
account where one source answered was written to the accounts CSV, flagged
`result:some_sources_failed` and stamped searched for good, to save its
pulls. The 2026-10-07/08 loop batches ran `find --cap-usd 0.10` per
account: E and L ($0.088 priced) fit, O and X never did, and 181 accounts
were stamped searched without their heads of operations or owner-title
pulls (20 of them with nobody found at all). Re-running by hand was the
documented recovery; nobody did. A budget stop now also prints one line,
`[find] WARNING: the $0.10 budget cap skipped N LinkedIn pull(s) (O n, X n)
...; N account(s) are NOT marked searched ...`, and the report carries
`budget_skipped` (`cap_usd`, `pulls`, `by_pull`, `website`, `label_rows`,
`accounts`). The gate prices the four pulls at $0.144 an account, so a
per-account cap under $0.144 never runs X and can never mark an account
with a LinkedIn page searched: every run of it comes back (and pays E and
L again). Use the loop's default (`FIND_CAP`, $2) or at least $0.20 with
room for the team-page call and the persona model. Rows the persona model had to read but did not answer still
stop `label:unchecked` / `label:unclassified` (never banked on the rule's
guess); a complete account with such rows is flagged
`result:labels_unanswered` and stays marked searched (open: a label row
skipped for budget alone is lost the same way; it only happens when the
cap is hit after every source ran).

### Outputs (contract C1, exactly)

- `tools/finder/runs/<date>-<label>-people.csv`, columns exactly
  `first_name,last_name,full_name,job_title,linkedin,company_domain,company_name,persona,target_level,role_type,found_via,source_list`.
  One row per person after dedupe. `linkedin` may be blank (team-page-only
  people). No email columns.
  - `persona`: one of the five persona names in `personas.json`.
  - `target_level`: the persona's level (C-suite L4, heads L3, leasing
    manager L2, leasing agent L1).
  - `role_type`: Attio's existing options. C-suite is `Executive / Owner`
    unless the title names a department (`department_role_types`: a CFO is
    `Finance`, a COO `Operations`, a CMO `Sales & BD`); heads and leasing
    staff are `Operations` or `Leasing`.
  - `found_via`: `linkedin`, `website` or `linkedin, website`.
  - `source_list`: `finder-persona-<date>`.
- `tools/finder/runs/<date>-<label>-site-email-facts.json` (2026-10-08),
  only when a team page printed someone's own address: C1 has no email
  columns, so the address rides beside the CSV as an R1-shaped facts file
  (`tools/ingest/site_emails.py` writes and reads it; scope `person`, name
  `site_email`, the person named by LinkedIn else full name + domain,
  `source_url` the page, `expires_at` +30 days). `run --source finder`
  reads it from beside the people CSV and banks the address as
  `email_verification = Unknown`; see "Email waterfall: the free checks".
- `tools/finder/runs/<date>-<label>-accounts.csv`, columns
  `record_id,company_domain,people_found,attio_name,site_name,name_action,attio_linkedin,linkedin,linkedin_action`
  (C9; the first three unchanged and first): every account searched,
  including accounts with zero people. An account where any source could
  not run is left out (its people are still in the people CSV), so
  `people_found_at` is not stamped and it is searched again. The ingest
  stamp writes `name = site_name` when `name_action` is `write` and
  `linkedin` when `linkedin_action` is `write` (C10); the finder never
  writes Attio.
- `python3 -m tools.finder identity` writes only
  `tools/finder/runs/<date>-<label>-identity.csv`
  (`record_id,company_domain,attio_name,site_name,name_source,name_action,attio_linkedin,linkedin,linkedin_source,linkedin_action,detail,confirmed_by,attio_icp_status,icp_verdict,icp_evidence`;
  the last four added 2026-10-08, readers that name their columns are
  unaffected) and its report (with an `icp` block: model, asked, verdict
  counts, why not asked, every out account with its quote, spend). Attio
  reads and one homepage fetch per account (free); no pulls, no Exa, so no
  repair (`linkedin` is Attio's page, or the homepage's when Attio has
  none). The ICP pre-check is one cheap-model call per confirmed account
  with a blank icp_status, capped by `icp.cap_usd` ($0.50 a run;
  `--icp-cap-usd`); `--no-icp` makes the command free again. No 25-account
  cap.
- `tools/finder/runs/<date>-<label>.json`: the ledgered run report, written
  even when a stage does not balance (the CLI then exits 1). Beyond the
  ledger it carries spend by vendor and per account, persona and
  `found_via` counts, model use, `partial_accounts` (marked searched, with
  persona-model rows unanswered), `incomplete_accounts` (the accounts left
  out of the accounts CSV: the failed sources and the `people_found` still
  banked) and `budget_skipped` (what the cap stopped).
- People are ordered by account (input order), then persona table order,
  then the persona's title priority, so the CSV reads best-first.

### The pre-check before a batch picks (2026-10-08)

**Why.** Luka (2026-10-08): a 25-account batch should be 25 real, in-ICP
property-management accounts. Accounts with a blank `icp_status` are
eligible (fc2677d; 1,580 of the 1,934 in the planner's universe were blank
and never searched on 10-08) and are where the bad ones come from: about
14% of the accounts the 10-06..08 batches picked turned out Out of ICP,
Unreachable or Borderline only after find and listing research were paid
for, and the identity station binned real firms (silent-failure audit
finding #3, fixed above).

**What.** `python3 -m tools.finder identity` on the candidate accounts:
the account and identity stations (free), then the `icp` stage
(`icp.py`): one call to the cheap model (`model.py`, `OPENROUTER_MODEL`,
qwen3.7-flash) on the homepage text the identity station already fetched
(meta description + visible text, first 4,000 characters), for each
confirmed account whose Attio `icp_status` is blank. It answers one of a
closed set:

| Verdict | Means | Ledger | Attio option on apply |
|---|---|---|---|
| `in_icp` | manages long-term residential rentals (single-family or multifamily), for owners or as owner-operator; a firm that also does sales, HOA or commercial work is in | pass, flag `icp:in_icp` | In ICP |
| `out_commercial` | commercial property only | stop `icp:out_commercial` | Out - Commercial |
| `out_hoa` | homeowner / condo / community associations only | stop `icp:out_hoa` | Out - HOA |
| `out_str` | vacation or short-term rentals only | stop `icp:out_str` | Out - STR |
| `out_not_pm` | does not manage rental property at all | stop `icp:out_not_pm` | Out - Not PM |
| `unclear` | the page does not say enough | pass, flag `icp:unclear` | nothing |

Fail closed, never out on a guess: an out (or in) verdict needs a quote
the model copied from the page (checked, case and punctuation aside);
without one, or with a verdict outside the set, or a reply that is not
JSON, it is `unclear`. A failed call, no key, the run's cap spent
(`icp.cap_usd`, $0.50) or a page with no text leave the verdict blank and
the account passes (`icp:not_checked` / `icp:no_text`). An account Attio
already classified is not asked (`icp:status_set`; `--icp-recheck` asks
it anyway, for measuring only).

**Apply.** `python3 -m tools.ingest.run identity <identity.csv> --apply`
(dry run without `--apply`) writes the verdict's option to `icp_status`
on a blank account only, never over a status already set (one set after
the finder read it blank is held back, `identity:icp_stale`), never for
`unclear`; the same run bins `unverified` rows (Unreachable) and writes
the name / LinkedIn corrections, as before. `retry` rows write nothing.
See `tools/ingest/CLAUDE.md`, "The identity-only run".

**Cost and accuracy, measured 2026-10-08** (`runs/2026-10-08-icp-dry*`,
`--icp-recheck --icp-cap-usd 0.2`, 30 accounts: 20 blank never-searched
accounts sampled from the universe, 10 that were blank when a 10-06..08
batch picked them and that research has classified since): 28 asked (two
homepages answered 403: no text), $0.0056, so $0.0002 an account. Blank
sample: 5 of 20 out (2 commercial, 2 short-term, 1 developer). Research
sample: 4 of 6 known outs caught (commercial, not-PM, STR, HOA), 0 of 3 In
ICP accounts called out, the Borderline one in. The two misses follow the
rules as given: Pacific Continental Realty also manages apartments (mixed
is in), and Brookline Housing Authority is a public housing authority
(research files those Out - Not PM; the rules say nothing about them).

**Where the batch calls it** (`context/process/workflows/daily-loop.js`,
batch loop step 1, between `plan(n, 'p1')` and the cohort pin; not wired
yet, the orchestrator's call):

1. `plan(n, 'p1')` (dry) picks 25; its `find_domains` (the refill file's
   `refill_accounts`, the never-searched picks) are the candidates, the
   ones with no bank yet and where the blank accounts are.
2. `python3 -m tools.finder identity --accounts-file
   tools/planner/runs/<D>-refill.json --label <b>-precheck` (the planner's
   refill JSON is a valid accounts file).
3. Approved apply run: `python3 -m tools.ingest.run identity
   tools/finder/runs/<D>-<b>-precheck-identity.csv --apply`. The planner's
   `_gate` then stops the out ones (`accounts:out_of_icp`) and the
   unverified ones (`accounts:unreachable`).
4. `plan(n, 'p1')` again: the gate drops what step 3 wrote and replacements
   come in. Pre-check only the new never-searched picks; repeat (at most
   three rounds) until a round drops nothing.
5. Pin the cohort from the last p1 minus any `retry` row (homepage not
   read: nothing was written for it, so the planner keeps picking it until
   its homepage answers, or until its third day unread bins it). On a dry run nothing persists, so the pin is the
   p1 picks minus every out, unverified and retry row, and the batch may be
   under 25.

Then step 2 (find) searches only accounts the pre-check passed. Free
identity plus about $0.0002 an account; a 25-account batch with three
rounds is well under a cent. The loop's dry-run guard ("spend nothing")
predates this: a dry loop either accepts that cent or passes `--no-icp`
(identity only, and the ICP drop is skipped).

### `personas.json`: the strategy, as data

- **Five personas** (C-suite L4, Head of leasing L3, Head of operations L3,
  Leasing manager L2, Leasing agent L1), each with `include` title rules,
  `role_type`, and a `priority` list (best first inside the persona).
- **Seven exclusions**: `franchise_owner`, `different_company`,
  `side_business`, `board_or_advisor`, `title_noise`, `not_current`,
  `not_target`. `different_company` and `side_business` need the profile's
  company, so only the model decides them.
- **Who counts as a persona is an edit, not code.** Add or change a title
  rule, an exclusion pattern or a priority fragment, and `find`, the
  planner and the backfill all follow.
- **The persona set itself is code.** The five persona names, the seven
  exclusion reasons and `model_labels` are a cross-package contract
  (C1-C7): `load_personas` refuses a file whose names differ from the
  constants in `persona.py`. Adding, renaming or dropping a persona also
  needs `reasons.py`, `tools/ingest` (`normalize.PERSONAS`),
  `tools/planner` (`models.PERSONAS`) and the Attio `persona` options.
- **Priority lists are plain lowercase fragments, never regexes.** The
  planner ranks through `persona.title_priority` (C6), which tests
  `fragment in title.casefold()`; plain fragments mean any other reader of
  the file with a substring test ranks a title the same way (on 10-05 a
  planner draft did exactly that against regex entries and matched
  nothing; `test_priority_is_the_planners_test`). Every fragment is its own rank: "owner" ranks before "founder" before
  "ceo". A fragment can sit inside a longer word, so short acronyms that
  live inside common words ("cto" in "director") are left out.
- **The pure functions the planner reads** (no network, no model):
  - `persona.persona_for_title(job_title) -> (persona | None, reason)` (C7).
    Reasons: `rule`, `needs_company_check` (persona set, but `find` asks
    the model), `no_title`, `not_current`, `title_noise`, `franchise_owner`,
    `board_or_advisor`, `not_target`, `unknown`. The planner labels people
    banked before this build with it.
  - `persona.title_priority(persona, job_title) -> int`: the index of the
    first `priority` fragment the lowercased title contains (lower is
    better), the best-first order inside a persona (C6).
  - `persona.level_for(persona)` and `persona.role_type_for(persona,
    job_title)`.
- **Rule order is the logic** (see `persona_for_title`'s docstring):
  not-current, title noise and franchise owners ("franchis", "independent
  business owner") first; then C-suite, first matching include wins (which
  beats board words: "Chairman & Co-Founder" is C-suite); then board and
  advisors; then Head of leasing; then other department heads are cut
  before Head of operations; then leasing staff; then not-target titles.
  A title with a C-suite token (`model_tail_tokens`: chief, the C-level
  acronyms, broker) is never stopped by the two not-target lists: it is
  `unknown` and the model reads it.
- **Rules first, model for the tail, fail closed.** The model sees only
  the rows in station 5's three kinds and may only answer one of
  `model_labels`. Rows it does not answer are re-sent once. With no answer
  (`--no-model`, no key, over budget, an error, a row left out), an unknown
  title stops `label:unclassified` and a company-check row stops
  `label:unchecked`: a rule guess on a "Business Owner" or an "Owner,
  Other Co" is exactly what the check exists to overrule.
- **The priority order is a first draft.** `notes.priority` in the file
  says so; Luka confirms it (open issue in `02-find-people.md`).

### Cost model

| Spend | Unit | Measured / estimated |
|---|---|---|
| LinkedIn persona pulls | Short mode ~$0.004 a profile + ~$0.01 a run, four runs an account | **~$0.14 an account**, measured 2026-10-05 |
| Exa site search | ~$0.01, only when no usual page names people | estimate |
| Repair on empty | one Exa company search ($0.007, `exa_company`) when all four pulls are empty and the homepage has no other page; then ~$0.04-0.14 of pulls if a page is found | estimate |
| Team-page extraction | one cheap-model call an account | about a cent an account |
| Persona model tail | per title the rules cannot decide | fractions of a cent per title |

The budget gate prices each pull from `persona_pulls.expected_profiles`
(the 10-05 per-account means, rounded up) before launching it, then
charges the real `usageTotalUsd` (or the item-count floor, whichever is
larger). A pull that returns more people than expected still completes, so
`--cap-usd` is a soft cap.

### Gotchas (find path)

- **Identity: a name verifies through a word of the domain, so a place in
  the domain verifies SEO text.** On raleighproperty.management the title
  "Property Management Raleigh NC" verified through "raleigh" and would
  have replaced the right Attio name "KRS Property Management" (free check,
  2026-10-05). Two guards (review 2026-10-05): a title segment that is
  industry words then a place ("Property Management Raleigh NC") is
  dropped, as is any segment that is only a place ("Beaufort SC") or a
  state with industry words ("Texas Property Management Company"); and the
  site writing the Attio name keeps it, whatever the domain holds (KRS is
  the og:site_name there). "Raleigh Property Management" reads exactly
  like "Archway Communities", so it stays a candidate: without a list of
  places, a building name in Attio on a city domain whose homepage never
  names the firm can still be replaced by the city's SEO title (open in
  `02-find-people.md`). A firm's own word beside industry words is a name,
  never a place ("Bay Management Group Texas"); so is an all-caps word
  ("BMG Texas"). `STOP_WORDS` in `identity.py` is the industry list; a
  word added there stops verifying anything.
- **A word of the name must be a word of the domain.** It starts or ends
  the domain label or sits next to an industry word or another word of the
  name (`1stchoiceinc` holds `choice`, `meetatrium` holds `atrium`); a
  word buried inside a longer one does not count ("Apply Now" never
  verifies through snowdenproperties.com).
- **Or the domain is spelled from the name** (`identity._spelled`,
  2026-10-08). Initials and short brands have no 3-letter word to share:
  wrcompanies.com is "Wind River Management", onqpm.com "On Q Property
  Management", nmresidential.com "NM Residential", somliving.com "South
  Oxford Management", fandfinc.com "F&F Properties", 3lliving.com "3L
  Living", and the 10-07/08 batches binned all of them. The label verifies
  when it is spelled entirely, left to right, from the name's words (whole,
  or a run of initials; camelCase split, so "WindRiver" gives w r), with
  industry words and their short forms (`_FILLERS`: pm, prop, co, ...)
  anywhere and a state code at the end, and the name's own pieces cover at
  least two letters. Industry words alone never verify: "Smith Property
  Management" does not spell pmhomes.com (the run of initials p m is
  industry words only). A word's prefix is not a piece, so inv-rel.com is
  not "Investment Realty".
- **The company LinkedIn page is a second source** (2026-10-08). Attio's
  page (or the homepage's only link when Attio has none) confirms the
  account when its slug spells the domain by the same two rules
  (heritage-properties-inc on heritageproperties.com, glen-una-management
  on glenuna.com, real-estate-equities on reeapartments.com): `keep`,
  `confirmed_by` `linkedin`, nothing written, and the label model reads
  the page beside the Attio name ("Calumet Business Center (glenuna.com,
  LinkedIn page glen-una-management)"). A homepage name that spells the
  slug ("Metro Detroit Property Management" and
  metro-detroit-property-management on detpro.com; "RPM Colorado" and
  real-property-management-colorado) is a firm's name confirmed by two
  sources and is written (`confirmed_by` `site_name+linkedin`), even when
  the domain shares no word with it (birchstonecapital.com now redirects
  to Ashcroft Capital, whose page Attio holds). The slug is spelled from
  the name, or the name from the slug with no word of the name left out,
  so a title carrying the firm among other words ("Top Rated Property
  Management Company I Intempus Realty") is never written. A numeric page
  (`linkedin.com/company/10237494`) names nobody. Attio's name and Attio's
  page agreeing proves nothing: both came from the same import.
- **Identity never writes on a guess.** `write` needs the Attio name to
  fail against the domain AND be absent from the homepage's names, and a
  homepage name to pass that reads as a firm's: one with an industry or
  legal word ("Kelley Realty"), or whose every word is in the domain, or
  one that spells the company page. A person ("Emily Kelley" in a
  RealEstateAgent JSON-LD on kelleyrealty.com, "John Smith, Broker") or a
  call to action ("New Listings") is never written; the run says so in the
  detail. Anything else is `keep`, `retry` or `unverified`, and an
  unverified account is BINNED (Luka, 2026-10-05: "if couldn't be
  confirmed automatically just bin them"): it stops `identity:unverified`
  before any pull, is listed in the report's `identity.binned`, and goes
  to the accounts CSV with `people_found` blank so the ingest stamp sets
  `companies.icp_status = Unreachable`; the planner never picks it again
  (`accounts:unreachable`). jkrsi.com and myapartmenthome.com are kept
  because their homepages write the Attio name; Southampton Management on
  s-h-m.com because the site writes "SOUTHHAMPTON" (a long word one letter
  apart counts as the same word).
- **A homepage that was not read never bins an account** (2026-10-08). Not
  read means no answer, an error status (403 on robbinspropertyllc.com and
  jewishhomelife.org, 502 on reeapartments.com), an empty body, or a bot
  check served with 200 (`identity.homepage_unread`: Cloudflare "Just a
  moment" / "Checking your browser" / "Attention Required", `cf_chl_opt`,
  Sucuri, Incapsula; on cottonwoodpropertiesnc.com "Checking your browser
  - reCAPTCHA" was read as the firm's name and binned it). The Cloudflare
  bot script `/cdn-cgi/challenge-platform/` sits on normal pages too and
  is not a marker. Such an account is still confirmed by its Attio name or
  its company page; with neither it is `retry`: it stops
  `identity:homepage_unread` with no pulls, is listed in the report's
  `identity.retry`, and is left out of the accounts CSV, so ingest neither
  bins it nor stamps it searched and the planner sends it to find again in
  a later batch (the same mechanism as `result:source_failed`).
- **At most 3 tries, then binned** (Luka's default, 2026-10-08;
  `identity.UNREAD_TRIES`). A try is a DAY with a failed read, not a run:
  the pre-check rounds and a find on one day count once, so one bad
  afternoon never bins a real firm. The days come from the run history,
  `find.unread_history(<runs dir>)`: the `identity.retry` lists of every
  earlier finder report (find and identity both write one), a replay
  (`report.fixtures` set, `--fixtures`) never counting. No Attio field
  holds the count, and none was created. On the third day the account
  stops `identity:homepage_unread_cap` and goes to the CSV as an
  `unverified` row (people_found blank), so the existing ingest path bins
  it: `icp_status = Unreachable`, never over an Out verdict (e72f735), and
  the planner stops it `accounts:unreachable`. Before that the detail ends
  `(try 1 of 3)` / `(try 2 of 3)`.
- **Title segments** (2026-10-08): " / ", a hyphen with a space on one side
  ("Homepage -NM Residential") and a capital I used as a bar ("... Company
  I Intempus Realty, Inc.") also split a title. A service phrase keeps
  the text before its service word when that still reads as a firm (a
  firm word and a word of its own: "Heritage Properties in MS, TX",
  "Palms Island Property Management Serving Tampa, FL"); "Apartments for
  Rent" and "Property Management in Beaufort SC" stay dropped. A trailing
  "Home" after a firm word is cut ("At Home Real Estate Services Home"). A
  two-letter state code before industry words is a brand ("NM
  Residential", "The CT Group"); after them it is a place.
- **The homepage is fetched once.** `teampage.fetch_home` runs in the
  identity station; `gather_pages(home=...)` reuses it. A test counts the
  fetches.
- **LinkedIn pages compare by slug**, case-insensitive, without scheme,
  `www.` and trailing slash (`identity.same_page`): Attio's
  `.../cci-management/` and Exa's `linkedin.com/company/cci-management`
  are one page, so CCL's repair finds nothing new. Pages are written
  `https://www.linkedin.com/company/<slug>` (company URLs keep www.).
- **The repair reads only the Exa result on the account's own domain.** A
  company search for artisanproperties.com also returns Atesian's LinkedIn
  page as a result; its URL is on linkedin.com, so it is never read.

- **`companyBatchMode` is snake_case `one_by_one`** (2026-10-05), not
  camelCase. Copy the value from `config.json`, never retype it.
- **The actor needs top-level `maxItems` besides `maxItemsPerCompany`.**
  It honours only one of them per batch mode, so both are set (50).
- **X excludes seniority 310/320** so it never pays twice for E's people.
  X still matches "Vice President" titles on purpose: excluding them saved
  126 profiles but lost 5 of 63 executives on 10-05.
- **Short mode returns URN profile URLs (`/in/ACwAA...`), not public
  slugs** (360 of 571 on 10-05). A URN never equals the slug URL a person
  banked by the old run path carries, so ingest's LinkedIn match would
  miss and the name match refuses two different URLs. `find` therefore
  reads the people Attio holds at each account and swaps a URN for the
  banked slug on an exact or no-space name (`merge:linkedin_from_bank`).
  Measured on the 10-05 URN records against Attio (read only): 101 had a
  banked namesake with a slug, 93 were swapped; the other 8 were two
  profiles with one name at one account, left as they are. A person not
  yet banked keeps the URN URL, which is the dedupe key and what the next
  find matches on. Paying to resolve every URN is not part of `find`.
- **One person, two spellings.** "Tom Whyte" on the team page and "Thomas
  Whyte" on LinkedIn were two people on 10-05 (10 such pairs on the 25
  accounts). Merge joins them by `models.match_name_key`; the first-initial
  tier also needs the same persona, so "Jane Smith, Leasing Agent" never
  joins "John Smith, Owner".
- **A franchise word is not proof.** "Business Owner", "Operating Partner"
  and "Regional Partner" are company checks, not hard stops: at a small
  independent firm "Business Owner" is the owner's own title. Only
  "franchis..." and "Independent Business Owner" stop on the title alone.
- **Firms redirect to another domain** (renewinginc.com ->
  whereumatter.com). The team paths are fetched on the final host after
  the homepage redirect, never on the input domain.
- **The model may only copy names and titles found verbatim in the page
  text.** Anything else stops at `extract` (`name_not_on_page`,
  `title_not_on_page`). A model that "helpfully" completes a title is the
  failure this guards against. The title must also sit next to its name
  (`title_not_near_name`); not caught: a page that prints each title
  before its name, shifted the other way.
- **Heads of property management are not a persona** (Luka, 2026-10-05).
  "Director of Property Management" is `label:not_target`, like every other
  department head except leasing and general operations.
- **Managing Director is `not_target`.** It looks like an executive title,
  but on 10-05 it was a senior title outside the persona list.
- **Executives are kept whatever their department.** CFO, CMO,
  Broker/Owner and Designated Broker used to be dropped by the old
  function map in `rank.py`; in `find`, any C-suite title is C-suite, and
  the department only sets `role_type`.
- **`--no-model` never marks an account searched.** The website stage
  stops `website:model_unavailable` for every account, a source that could
  not run, so every account stops `result:source_failed` and the accounts
  CSV is empty; the LinkedIn people are still in the people CSV. Use it to
  look. (Until 2026-10-08 it stamped every account whose pulls answered,
  team page never read.) The same holds when OpenRouter runs dry
  (`website:model_error`): the accounts come back, they are not lost.
- **The model seam is `model.py`, not `llm.classify_titles`.** The finder
  needs a plain `chat(system, user)` that reports OpenRouter's
  `usage.cost`; `model.py` reuses `tools/ingest/llm.py`'s endpoint,
  `model_name()` and `available()`, so `OPENROUTER_MODEL` swaps the model
  for both tools.
- **Workers only call vendors.** Pulls, page fetches and extraction run in
  thread pools; every ledger write and budget charge happens in the main
  thread in input order, so a report is the same whatever order the runs
  finished in.

### Fixtures (find path)

`--fixtures DIR` replaces every outside service with a file in DIR
(`find_fixtures.py`): `accounts.json` (Attio-shaped companies, read by
`resolve_by`), `people.json` (Attio-shaped banked people, read by
`referencing`; optional), `linkedin.json` (`{company_url: {pull_key: run}}`),
`pages.json` (`{url: {status, url, html}}`, keyed by final URL so a
redirect is one entry), `exa.json` (`{domain: {status, body}}`) and
`model.json` (`{extract: {domain: [rows]}, labels: {title: label}}`) and
`exa_company.json` (`{domain: {status, body}}`, the repair's company search,
keyed by its query).
Anything missing answers as the real service does when there is nothing
there: an empty pull, a 404, no Exa results. `fixtures/persona_replay/`
holds small synthetic files in the shape of the 10-05 deep files
(`runs/2026-10-05-deep-{linkedin,website,merged}.json`), for
`test_persona`'s replay test. `fixtures/identity/` is the identity batch
(`test_identity.py`): homepages built from the 10-05 proof accounts
(Highland Ridge / irtliving.com, The Parq / robbinspropertyllc.com,
Coldwell Banker / chicagoapartmentfinders.com, Mosaic / archwaycommunities.org,
Middleton Street / beaufort.rent, kept because its title writes the Attio
name, "Home - Emily Kelley"), Artisan and CCL
with their wrong LinkedIn pages and Exa answers, and one synthetic account
for the one-repair rule; its `model.json` `icp` block answers the ICP
pre-check by domain (in, out_not_pm, a quote not on the page, a reply
that is not JSON) and CCL carries `icp_status` In ICP (not asked).
`fixtures/identity/binned_2026-10-08.json` holds the 36 accounts the
identity station binned 2026-10-05..08, each with its Attio name and page
and the homepage head fetched 2026-10-08 (title, og:site_name, JSON-LD
names, company links, the challenge or lander marker; status and final
URL); `test_binned_batch_cases` pins the verdict on every one (32
confirmed, 4 still binned). `fixtures/persona_replay/spec/` is the shape the build fixed:
four truth executives (LinkedIn only, website only, both, and an "Owner,
X Co" the model decides), one C-only executive left out of truth, and
three non-truth rows; `test_replay_spec_fixture` asserts its recall and
precision as exact fractions.

## Email waterfall: the free checks (2026-10-08)

**Why.** The pay-per-find report (`context/research/reports/Pay per find
email finders.md`, "Three free checks") asked for three near-free checks
before buying another finder. Evidence for all three:
`runs/2026-10-08-email-free-checks.json`.

**1. Team-page emails (built).** `teampage.site_email` keeps a person's
own address when the page prints it: copied from the page text (mailto
links and Cloudflare-obfuscated spans are written into the text by
`html_to_text`), at the account's domain or its redirect host, never a
shared inbox (`ROLE_LOCALS` / `ROLE_PREFIXES`: info@, leasing@, office@...),
within 150 characters of the name with no other extracted name between,
reading as the person's (`fits_name`: firstlast, flast, firstl, lastfirst,
lastf with any separators, or starts/ends with the first name; the bare
last name never counts), and only when exactly one address qualifies.
Deterministic, no model, no spend; the find path still imports no email
station. `merge` carries it onto `FoundPerson.email`, `find` writes the
facts file above, ingest banks it `Unknown`, and `contact` checks it first
(below). Measured on 30 already-searched accounts (free re-read, no Apify,
no model): **9 of 96** website-found target-role people (9.4%) had their
own address printed, on 3 of 30 accounts (3 C-suite, 1 head of leasing, 1
head of operations, 4 leasing agents); 14 of 30 accounts print some
own-domain address, mostly `info@`.

**`contact`: an unverified address on file goes first.** A pick whose
record holds an address at the account's domain with no grade or
`Unknown` (`contact.PENDING_GRADES`, flag `contact:pending_on_file`) is
verified on the `recheck` stage (vulnv, $0.002) before any paid rung:
valid is used (writes only the grade and `contact_checked_at`, and the
pattern teaches its colleagues in the same run); invalid falls through and
the dead address is dropped (Invalid written if nothing else is found);
unconfirmed falls through and is never graded Invalid. Report block
`pending_on_file` (`picks`, `used`, `fell_through`).

**2. The catch-all control could never say yes (fixed).** Asked the
domains' own MX at RCPT about one random garbage address (free SMTP probe
from the operator machine, no DATA): of 125 account domains of failed
lookups, **28 accept any address (22%; 28 of 101 with a definite answer,
28%)**, 73 reject, 23 unknown, 1 blocked. On those 28 garbage addresses
vulnv said `invalid` 28/28, Icypeas not found 28/28, Enrow invalid 27/28.
Why: vulnv's README lists only `valid` / `invalid` / `invalid_format` /
`error`; it resolves accept-all servers itself, so a garbage control run
through it can never come back all-valid. Its `valid` on real people at
those domains held up: on 25 vulnv-Verified addresses there, Enrow agreed
24/25 and Icypeas 21/25 (6 "probable"); on 10 vulnv-Invalid ones the
vendors called 4-5 valid (vulnv is conservative). The fix:
`probe_catch_all(..., mx_probe=)` asks the domain's own MX
(`mxprobe.probe`) about the SAME three garbage addresses; all three
accepted is `'Yes'` whatever vulnv says, so verify grades a valid address
there `Catch-all` (sendable, one per account per cycle, the 2026-09-14
rule). `contact` passes it on a real run only when `catch_all_mx_probe`
is true in config (**default off, pending Luka**: on, it caps ~22% of new domains at one send per cycle, and it probes prospects' MX from our IP; never with fixtures or an injected verifier). Port 25
closed (AWS Lambda, many networks), no MX, greylisting or a policy block:
every answer `unknown` and vulnv alone decides, as before. **Not
backfilled:** the 157 domains Attio already holds as `catch_all = No` are
never re-probed (`contact` probes only blank / Unknown), so today's
Verified people stay Verified; re-probing them is Luka's call.

**3. Every-pattern test (not built).** 50 people whose lookup failed
(`convention:no_pattern` / `finder:not_found`, contact runs 10-05..08,
still no sendable email in Attio; at most 2 per domain, domains whose own
MX rejects garbage): the 6 common patterns, 300 addresses, **0 valid**
($0.49 of vulnv), and the MXs themselves rejected all 300 at RCPT as
"no such user". Bar: 8% at under $0.03 a find. These misses have no
name-pattern mailbox at that domain; only stored databases, the firm's
own pages or a role-inbox decision can reach them.

## The run path (2026-09): stays for history and replays

`python3 -m tools.finder run` is the email-first finder this package
started as: it turns an ICP account into a ranked bench of people with
verified work emails, and writes everyone found, emailed or not, to a
hand-off CSV `tools/ingest` can pick up. Measured on 50 held accounts before
it existed: `context/process/02-find-people.md` (history section),
`context/research/people-finder-bakeoff-2026-09-10.md`. It is no longer the
loop's path (contact data only for picks, decisions 2026-10-05); it stays
working so old runs can be replayed and compared. Its finder waterfall and
verifier are reused by `contact` (C4).

### The five stations

| # | Station | Module | Ledger unit | What happens |
|---|---|---|---|---|
| 1 | Roster | `roster.py` | account | one Apify `harvestapi~linkedin-company-employees` run (Short mode) per company LinkedIn URL, cap 50 profiles |
| 2 | Rank | `rank.py` | person | classify via `tools/ingest/enrich.py`, then the same model tail `tools/ingest/llm.py` gives ingest for the titles the tables couldn't answer; build the slice (`function/level[/approach]`), keep a BENCH per account — up to `per_slice_candidates` (3) per function x level and `candidates_per_account` (12) overall, L4 first and regex-classified ahead of model-classified — resolve those picks' URNs to public slugs (`harvestapi~linkedin-profile-scraper`), drop leavers |
| 3 | Convention | `convention.py` | person | learn the domain's email pattern from Attio's existing verified people or this run's own finds, build a candidate for every ranked name, batch-verify (skipped on a known catch-all domain) |
| 4 | Finders | `finders.py` | person | pay-on-found waterfall — Findymail, Prospeo, Anymailfinder, Icypeas, Enrow (`finder_order`) — on whoever convention didn't resolve |
| 5 | Verify | `verify.py` | person | one true verify pass on every address (`vulnv~email-validator`, $0.002), graded against the domain's catch-all state |

The catch-all state itself is decided in `convention.probe_catch_all`, by
the garbage-address control described below — same actor, three random
locals per domain, once per account per cycle.

Spine (this unit, U1) that every station above imports and none redefines:

| File | What it is |
|---|---|
| `models.py` | `Account`, `Person`, `ApifyRun`, `Find` — the only dataclasses in the package — plus `bare_domain()` and `split_name()` |
| `reasons.py` | `FINDER_STAGES`, `REASONS`, `FLAGS` — the closed vocabulary every `Stage.stop()`/`flag()` call is checked against |
| `config.py` / `config.json` | vendor/actor names, per-unit costs, the soft spend cap, `finder_order` |
| `budget.py` | `Budget` — pure spend tracker, gates every paid call before it fires |
| `accounts.py` | the only module that touches Attio: `pick`, `one`, `load_known_emails`, `write_company_facts` |
| `handoff.py` | `write_csv` (the hand-off to `tools/ingest`) and `FindSink` (save-as-you-go for paid finds) |
| `apify.py` / `http.py` | the injectable network seams — async run→poll→dataset for Apify, a `Transport` callable for the HTTP finder vendors — so every station and every test can swap in a fake |
| `run.py` / `__main__.py` | orchestration: wires the five stations to one `Ledger`, writes the CSV and the run report |

### Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.finder run --accounts 25                 # dry run, picks 25 ICP accounts
python3 -m tools.finder run --accounts 25 --apply          # writes learned conventions/catch-all to Attio
python3 -m tools.finder run --account acme.com              # one account by domain
python3 -m tools.finder run --accounts 25 --cap-usd 5       # override config.json's usd_per_run
python3 -m tools.finder run --accounts 25 --demand demand.json   # lane demand: {"sales":N,"podcast":N,"mentorship":N}
python3 -m tools.finder run --accounts 25 --no-llm                # skip the model tail (pre-2026-09-15 rank)
python3 -m tools.finder run --accounts 25 --fixtures tools/finder/fixtures --no-report   # zero-network replay
python3 -m tools.finder.test_finder                          # spine tests (models/reasons/budget/accounts/handoff + one full dry batch)
python3 -m tools.finder.test_roster_rank                     # station 1+2 tests
python3 -m tools.finder.test_convention_verify                # station 3+5 tests
python3 -m tools.finder.test_finders                          # station 4 tests
```

`--apply` is the only thing that writes, and it only ever writes two company
fields (`email_convention`, `catch_all`) — the finder never creates or
updates a person or an account directly; that hand-off is `tools/ingest`'s
job over the CSV this tool produces. Never pass `--apply` in this repo's
tests or acceptance runs (guardrail).

`--fixtures DIR` swaps Attio, Apify, and the three finder HTTP adapters for
a deterministic, network-free fake seeded from `DIR/accounts_25.json` — the
"dry batch" tier of `context/process/e2e-tests.md`. It does not replay the
individual per-station fixture recordings under `fixtures/*.json` (those
belong to each station's own unit test); it only needs `accounts_25.json`.

### The reason vocabulary

The one non-obvious rule, from `reasons.py`'s own docstring: **a stop at
`convention` or `finders` means "no email from this rung," not "done" — the
row continues down the waterfall.** Only a `verify` stop is terminal for the
email, and even `verify:catch_all` still reaches the hand-off CSV (process
rule 4: everyone found is written, with or without an email).

| Stage | Reasons |
|---|---|
| `roster` | `roster:account_not_available` (Engaged/Cooling/Blocked) · `roster:no_domain` · `roster:no_company_linkedin` · `roster:budget_exceeded` · `roster:actor_failed` · `roster:empty` |
| `rank` | `rank:no_name` · `rank:unclassified_title` · `rank:unmapped_function` · `rank:slice_taken` · `rank:over_account_cap` · `rank:budget_exceeded` · `rank:left_company` · `rank:resolve_failed` |
| `convention` | `convention:no_pattern` · `convention:unbuildable` · `convention:not_verified` · `convention:budget_exceeded` |
| `finders` | `finder:not_found` · `finder:credits_exhausted` · `finder:vendor_error` · `finder:budget_exceeded` |
| `verify` | `verify:invalid` · `verify:catch_all` · `verify:unknown` · `verify:budget_exceeded` · `verify:no_api_key` · `verify:error` · `verify:catch_all_probe_failed` |

Flags (never affect `balance()`): `roster:duplicate_profile`, `roster:capped`,
`rank:resolve_failed`, `rank:slug_unresolved`, `convention:pattern_learned`,
`convention:catch_all_domain`, `finder:off_domain`, `finder:credits_exhausted`
(a refusal that's still falling through the waterfall, not terminal),
`finder:vendor_error` (a rung that errored or was skipped, not terminal —
see the gotchas below),
`verify:catch_all_unknown` (the domain's control was inconclusive; the
person keeps vulnv's own verdict — a note, never a downgrade).

### The two rank caps, and why they are not the dispatch rule

`rank` keeps a bench; `dispatch` picks one person per slice. They are
different jobs and they used to be the same code.

Until 2026-09-15 rank allowed exactly ONE person per
`function/level/approach` slice per account. On that day's 150-account run
that cut **1,129 people `rank:slice_taken`** and left the email waterfall
only ~3.6 names an account — about **2 emailable contacts an account**,
against a required 4. Nothing about a second Ops/L2 makes her a worse
*candidate*; she is only a worse *person to email this cycle*, and that
decision belongs to `tools/planner/fill.py`, where the lane is actually
known and `account_state.slices_collide` already enforces one active person
per slice.

So `config.json` now carries two discovery limits:

| Key | Default | What it caps |
|---|---|---|
| `per_slice_candidates` | 3 | people kept per **function x level** bucket per account |
| `candidates_per_account` | 12 | the whole bench at one account |

`rank:slice_taken` and `rank:over_account_cap` still name what is cut, and
now carry the limit that cut it in `detail`. `candidates_per_account` falls
back to the caller's `picks_per_account` when the config doesn't name it,
so an old call site keeps its old cap.

**Measured, same evening, on the pinned 25-account cohort**
(`tools/planner/runs/2026-09-15-cohort.txt`, one live `--apply` run per
account, 6 in parallel —
`runs/2026-09-15-yield-runner.py`, `runs/2026-09-15-yield-summary.json`):

| Per account | Before (150-account run) | After |
|---|---|---|
| ranked into the waterfall | 3.6 | 11.0 |
| **emailable contacts (Verified + Catch-all)** | **2.0** | **8.4** |
| `rank:unclassified_title` | 6.8 | 1.8 |

25 of 25 accounts reached 4 or more; 210 emailable contacts for $4.26, or
**$0.020 per emailable contact** ($0.025 per Verified). Every stage balanced
on every account.

### The model tail on unclassified titles

`rank.classify_tail` sends the titles the `enrich.py` lookup tables could
not classify — and only those — to **`tools/ingest/llm.py`'s
`classify_titles`, imported, never reimplemented**. It fills a blank
`role_type` (and its `function`) and a blank `target_level`, the latter via
`rank.SENIORITY_TO_LEVEL`, because the model answers a seniority and the
L1-L4 band is our own taxonomy, not something a model is asked to guess.

Four rules, all of them load-bearing:

- **The regex is never overwritten.** A table answer is a rule someone
  wrote down. A title the tables classified into a function we don't route
  (Finance, Sales & BD) is never sent — the tables *could* classify it, we
  just don't want the answer, and asking a model to disagree with our own
  rule is how a taxonomy rots.
- **A model answer is not automatically a keeper.** It can still stop
  `rank:unmapped_function`, and `rank:unclassified_title` still fires when
  the model can't answer either.
- **It never crashes a run.** No `OPENROUTER_API_KEY`, no network, a 429, a
  malformed reply — all come back as "no answers", the rows keep the stop
  they already had, and the run report's `report.llm.skipped` says which it
  was (the CLI also prints it to stderr).
- **It never spends silently.** Metered on `Budget` under `llm_classify`,
  gated before the call, charged per DISTINCT title sent. The rate
  ($0.000025) is a measured per-title average, not a receipt — see
  `config.py`.

`--no-llm` disables the whole tail and restores the pre-2026-09-15
behaviour exactly.

### Gotchas

- **The model tail answers a SENIORITY, not a band.** `llm.classify_titles`
  returns `Classification(seniority, role_type)` — there is no
  `target_level` in it, and there must not be: L1-L4 is our own taxonomy
  (`enrich.target_level`), not a list a model has ever seen.
  `rank.SENIORITY_TO_LEVEL` is the bridge, and it only holds because the
  regex already catches the two manager titles that are NOT L2 ("property
  manager" L1, "operations manager" L3) — so a bare `Manager` reaching the
  model really is an unrecognised middle band.
- **Two candidates at one account can now share a full slice** when
  `--demand` is given (the lane counter hands the same lane to both L4s in
  a bucket). That is intended: rank picks candidates, fill picks the one
  who gets emailed. Never "fix" it by putting the approach back in the
  bucket key — that is exactly the 1,129-person cut above.
- **Fixed 2026-09-15 — a run with no `--demand` file stamped a lane
  anyway.** `rank._select_approach` returned `'sales'` for every L1-L3
  person and alternated podcast/mentorship for L4 regardless of whether
  demand was ever given, so a run's `slice` column always carried a full
  `function/level/approach` even when the lane was never decided — 460
  people ingested from the 2026-09-15 no-demand run all landed on
  `.../sales` in Attio, a default that looked like a decision. `rank()` now
  only calls `_select_approach`/`_spend_approach` when `demand` is not
  `None`; with no demand the slice stays two tokens (`function/level`,
  `person.approach` unset) and the planner decides the lane later at fill
  time (`tools/planner/fill.py`). `account_state.slices_collide` already
  treats a short slice as colliding with any longer one sharing its
  prefix, so `rank:slice_taken` still blocks a second same-function/level
  pick at an account with no demand — including two L4s, who used to
  survive as `podcast`/`mentorship` even without a decided lane.
  `test_no_demand_never_asserts_an_approach` and
  `test_no_demand_two_l4s_at_one_account_collide` are the regression lock.
- **Apify actor ids use `~` as the owner separator in the URL path**
  (`harvestapi~linkedin-company-employees`), never `/` — a bare slash 404s.
  `apify.py`'s `run_actor` translates it so no caller has to remember.
- **Run-sync caps at 300s; only the run object carries `usageTotalUsd`.**
  `apify.py` always does async start → poll → dataset, never
  `run-sync-get-dataset-items` — a 50-profile roster run can exceed 300s,
  and the budget meter needs the real spend on every call, success or not.
- **The roster's URN (`ACwAA…`) never equals the resolver's output
  (`ACoAA…`)** — they're different id spaces for the same profile. `rank.py`
  joins the resolve response back to a pick by NAME within each account's
  window, never by id, with a positional fallback only when the name match
  is ambiguous.
- **Since 2026-10-08 the domain's own MX is asked too** (`mxprobe.py`,
  "Email waterfall: the free checks" above): vulnv resolves accept-all
  servers, so the vulnv-only control below never said yes (157 of 157).
  The MX accepting all three garbage addresses is `'Yes'`.
- **Catch-all is decided by a garbage-address control on vulnv** (2026-09-15,
  `decisions.md` 23:15). One vulnv row says
  nothing about a domain — it is `{input_email, email, checked, is_valid,
  status, provider, error}` — so `convention.probe_catch_all` asks the SAME
  actor about `CONTROL_LOCALS` (3) random 12-character locals nobody owns:
  **all three accepted -> `'Yes'`; any one rejected -> `'No'`; anything
  else -> `'Unknown'`.** Both `convention.py` and `verify.py` read that map
  in as `catch_all`.
- **`sumitr_mardy~email-verifier` is gone, and its answer was wrong.** It
  was the decider until 2026-09-15, when it reported "accept-all: Yes" for
  all five pinned-cohort domains while vulnv rejected every one of fifteen
  random garbage addresses on those same domains
  (`runs/2026-09-15-catchall-step0.json`). A server that rejects a mailbox
  nobody owns is not accept-all, so the finder mislabelled those accounts,
  the label propagated to every person at them (renewinginc.com:
  0 Verified / 9 Catch-all / 2 Invalid), and the planner then capped each
  at one send per cycle. The actor is no longer called anywhere — nothing
  else ever read it — and `catch_all_actor` / `catch_all_probe_local` are
  out of `config.json`. Corrected in `runs/2026-09-15-catchall-correction.json`.
- **A person's grade follows vulnv's verdict on their OWN address.**
  `valid` -> Verified, `invalid` -> Invalid (including on an accept-all
  domain — an explicit rejection is the one thing a true catch-all server
  can never produce), and `Catch-all` only when the control proved the
  domain accept-all.
- **The control costs 3 checks a domain, not 1.** Metered on
  `catch_all_probe`, whose unit cost IS vulnv's $0.002. The budget gate
  prices all three: a cap with room for one check refuses the control
  rather than running a partial one.
- **A stop at `convention` or `finders` is not a discard** — see "the reason
  vocabulary" above. Miscounting this the same way Findymail's 826 refused
  calls were once miscounted as misses is exactly the leak
  `context/process/e2e-tests.md` names.
- **A credit/quota refusal is `finder:credits_exhausted`, never
  `finder:not_found` — and it falls through to the NEXT configured vendor,
  it does not terminate the row.** Three consecutive refusals stop that
  adapter for the rest of the run; a missing API key removes the vendor
  from `finders.build_vendors` entirely, and `run_waterfall` SKIPS that one
  rung (flags it, keeps the row pending) rather than aborting the whole
  waterfall. A row only stops terminally — `finder:credits_exhausted` or
  `finder:vendor_error` — once every configured rung has been walked or
  skipped and no vendor ever gave it a real try.
- **Only a vendor's answer can be a miss (2026-10-08).** `finders.classify`
  reads every response before an adapter parses it: a 2xx JSON object with
  no error in it is an answer; a non-2xx, a 2xx body carrying `error: true`,
  an `error` string or an `error_code`, a transport failure or an
  unparseable body is a refusal (credit, quota, limit, plan, subscription
  words, or 402/423/429) or an error, never `not_found`. Prospeo documents
  its errors as HTTP 400 `{"error": true, "error_code": ...}`
  (INSUFFICIENT_CREDITS, INVALID_API_KEY, INVALID_REQUEST, INTERNAL_ERROR;
  429 for its rate limit; prospeo.io/api-docs/bulk-enrich-person, read
  2026-10-08). Until this fix that 400 body reached `Prospeo._parse`, which
  found no `matched`/`not_matched` list and recorded every person in the
  batch `not_found`: the contact step then stamped `contact_checked_at` and
  locked them out for 30 days. Anymailfinder errors are
  `{"error": "bad_request" | "unauthorized" | "upgrade_needed", "message"}`
  at 400/401/402; Findymail's are `{"error": ...}` at 402/423 and Laravel's
  `{"message": ...}` at 401/422/500. A Prospeo record in
  `invalid_datapoints` (not tried) or missing from the response is an
  error too. An error now falls through to the next rung like a refusal
  (flag `finder:vendor_error`, detail `<vendor> http_<status>: <what it
  said>`); a row no vendor ever answered stops `finder:credits_exhausted`
  (refused somewhere) or `finder:vendor_error` (only errors), both
  `contact:api_error`, so no `contact_checked_at` is written and the next
  run retries it. One genuine miss anywhere still makes it `not_found`.
  Fixtures: `fixtures/prospeo_*.json`, `findymail_*.json`,
  `anymailfinder_*.json`, `icypeas_*.json`, `enrow_*.json`, each with its
  `source`.
- **Every vendor answer carries its HTTP status.** `Find.http_status` is in
  each line of the `-contact-finds.jsonl` log; the contact report has
  `vendor_calls` on every row (`vendor`, `http_status`, `verdict`, `detail`,
  in waterfall order) and `vendor_http_status` for the run
  (`{vendor: {'<status> <verdict>': picks}}`, counted per pick: Prospeo
  answers up to 50 picks in one call). A vendor that refused or errored
  also prints one `[contact] WARNING` line. Open: Findymail does not
  document its miss shape; the adapter reads a 2xx without a contact as a
  miss. If a live report ever shows `findymail 404 error` on misses, its
  misses are 404s and need mapping to `not_found`.
- **Anymailfinder v5.1 answers `email_status`, not `validation`**
  (2026-10-08). The adapter read only v5.0's `validation`, so every v5.1
  find was recorded `not_found`: 4 finds in three weeks with 9,976 credits
  untouched. It now reads `email_status` first; a hand test on 3 Findymail
  misses found 1 valid address.
- **Rungs 4 and 5, Icypeas then Enrow, start a search and poll it**
  (2026-10-08, `PollingFinder`). Icypeas: `POST /email-search`, then
  `POST /bulk-single-searchs/read`, key bare in `Authorization`. Enrow:
  `POST /email/find/single`, then `GET ...?id=`, key in `x-api-key` (a
  `None` body to the transport is a GET). Each waits `poll_interval_s`,
  reads, and repeats until done or `poll_timeout_s` (config `icypeas` /
  `enrow` blocks, 3s / 60s). Still pending at the timeout is `error`,
  never `not_found`; the search id is in the detail, because a late
  finish may still debit and the retry pays again. Icypeas' read route
  allows 30 calls a minute: keep its interval at 2s or more.
  - Icypeas: FOUND (live) or DEBITED (docs) is a find, NOT_FOUND /
    DEBITED_NOT_FOUND a miss, INSUFFICIENT_FUNDS a refusal, BAD_INPUT /
    ABORTED an error. A bad request is HTTP 200 `{"success": false,
    "validationErrors"}`, so `classify` now reads `success: false` as an
    error for every vendor. Every certainty, `probable` included, is a find
    graded by vulnv; the certainty is in the detail because whether a
    probable find is charged is not documented. Live (Julia Soniat,
    soniatrealty.com): FOUND, `probable`, MX ppe-hosted.com (Proofpoint);
    Anymailfinder and Enrow both call the same address valid.
  - Enrow: `qualification` `valid` is a find, `invalid` a miss, `ongoing`
    (HTTP 202) pending. The docs call it binary; a `risky` or `catch_all`
    answer would still be a find for vulnv to grade. 402 `{"reason":
    "Insufficient credits", "success": false}` is a refusal; an unknown
    search id is a 500 (error). Live: `valid`, balance 1,000 -> 999 (`GET
    /account/info` is free). The start answer already says
    `credits_used: 1`, so a refunded miss is the docs' word, not measured.
  - `run --fixtures` and `contact --fixtures` carry no Icypeas or Enrow
    key, so those two rungs are skipped there (`finder:vendor_error` /
    `no_api_key`). Records: `runs/2026-10-08-icypeas-live-probe.json`,
    `runs/2026-10-08-enrow-live-probe.json`.
- **Writing a select the option it already holds does not re-date it**
  (probed live 2026-10-08). Pre-flight, the planner and `contact` age a
  grade by its value entry's `active_from`; a PUT or PATCH of the same
  `email_verification` keeps the old entry, so 12 picks re-verified that
  morning were still held `gate:stale_verification` ("set 66 days ago").
  Clearing it (`merge` with `[]`) and then writing it opens a new entry
  dated now. `contact._same_grade` does this for any `found` pick whose
  grade equals the one held (flag `contact:grade_refreshed`), never for a
  pick the verifier did not grade this run. `test_regrade_reads_fresh`
  models Attio's behaviour and is the regression lock.
- **`'Error'` and `'Unknown'` are different failures and grade
  differently.** `probe_catch_all` returns `'Error'` for every domain in a
  control run that failed outright (FAILED/TIMED-OUT/ABORTED/ERROR) —
  never `{}`, which would be indistinguishable from "nothing here is
  catch-all"; `verify.py` stops those rows `verify:catch_all_probe_failed`
  rather than stamping a binary Verified off a run that never finished, and
  `run.py` never writes `'Error'` back to Attio's `catch_all` field.
  `'Unknown'` is the control RUNNING and coming back inconclusive (vulnv
  errored or nothing joined back, and it rejected none of the three) — that
  is a note, not a stop: the person keeps vulnv's own verdict and carries
  the `verify:catch_all_unknown` flag, because a failed control says
  nothing about whether their mailbox exists.
- **Company LinkedIn URLs keep `www.`** (the same ingest gotcha as
  `tools/ingest/CLAUDE.md`) — `Account.linkedin` is never canonicalised to a
  bare host, or the roster actor's company lookup silently misses.

### Fixtures

`fixtures/*.json` are recorded vendor responses, one row per stop reason,
used by each station's own test file (`test_roster_rank.py`,
`test_convention_verify.py`, `test_finders.py`) so none of them ever calls a
live vendor. `fixtures/attio_accounts.json` + `attio_company_people.json`
back `test_finder.py`'s `pick()` ordering test (ties, exclusions, a
`*.ueniweb.com` subdomain, a wrong-size account). `fixtures/accounts_25.json`
is the 25-account set the `--fixtures` end-to-end dry batch runs over —
2 accounts excluded before roster even starts or return nothing, 2 catch-all
domains, 10 with a known convention, 11 with none, so the batch balances at
every stage without ever touching the network. All 25 already carry a
`catch_all` value, so the dry batch never runs the control at all.

There is no catch-all fixture file any more (`apify_catchall_sumitr.json`
was deleted with its actor on 2026-09-15). The control's garbage locals are
random by construction, so no recorded response could ever match them —
`test_convention_verify.FakeApify` answers them from `garbage_verdicts`,
a `{domain: 'valid'|'invalid'|'error'|'missing'}` map, which is how a test
says "this domain rejects garbage" without a row per random local.
