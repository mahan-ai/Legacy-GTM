# 3 · Ingest people

**Job:** take a CSV of people, deduplicate against the CRM, classify, screen,
write company then person, and queue only the people who can be emailed. For
the finder's persona CSV, this is the people bank: everyone found is written
to Attio without an email and waits there for the planner.

**State: built.** `tools/ingest/`, the stations below plus the ICP gate. The chain
is find once → bank → plan → contact for picks: the finder finds the people
at an account once (`02-find-people.md`), ingest banks them and stamps the
account as searched, the planner picks from the bank (`04-decision-layer.md`),
and the contact step finds emails for the picks only. Spec:
`../../tools/ingest/docs/ingest-flow.md` and contract C2 in
`15-process-upgrade-build.md`. Gotchas: `../../tools/ingest/CLAUDE.md`.

```bash
python3 -m tools.ingest.run inspect leads.csv          # headers + mapping, no API calls
python3 -m tools.ingest.run run leads.csv              # all stations, dry run
python3 -m tools.ingest.run run leads.csv --apply      # the only thing that writes
python3 -m tools.ingest.qualify sweep --apply          # re-check the queue against icp.json

# The people bank: the finder's two C1 files
python3 -m tools.ingest.run run PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv           # dry run
python3 -m tools.ingest.run run PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv --apply   # writes

# Identity-only: fix company names / LinkedIn pages for accounts searched earlier
python3 -m tools.ingest.run identity IDENTITY.csv           # dry run
python3 -m tools.ingest.run identity IDENTITY.csv --apply   # writes

# After the planner: emails for picks only
python3 -m tools.finder.contact --picks PATH --label L   # dry: no Attio writes, vendors still paid
```

## The stations

| Step | Module | What happens |
|---|---|---|
| 1. Map | `sources.py` | A known source gets a deterministic column map; a new source is mapped once by reading its headers, confirmed, and saved. The `finder` map reads the persona columns: `persona`, `found_via`, `target_level`, `role_type`, `job_title`, `linkedin`, company domain and name. No email columns |
| 2. Clean | `normalize.py` | Deny: no name, bad email, role accounts (info@), non-profile LinkedIn URLs, and a row with nothing to identify it. A finder row with neither email nor LinkedIn is kept when it has a name and a company domain: that pair is its identity. Same-name rows at one domain are one person (unless their LinkedIn URLs differ); the duplicate drops and its LinkedIn and `found_via` move onto the kept row. Modify: lowercase, strip URL params, split names, strip Dr./MBA, extract domain, clean the persona label and the `found_via` list |
| 3. Match | `resolve.py` | Person: LinkedIn URL, then email, then name + company. For finder rows without an email, exactly one same-name person at that company with no conflicting LinkedIn is a match; two same-name people there, or one at another company, goes to review and is never created. Every other row keeps the old rule: a name-only hit always goes to review. Company: domain, then the matched person's employer. Under 200 rows resolves live, above it preloads the CRM |
| 4. Enrich | `enrich.py`, model tail optional | Title to seniority, role_type and target_level by lookup table; a model only for what the table cannot answer. A source's own role_type and target_level win over the table |
| 5. Screen | `screen.py` | Suppress, never drop: do_not_contact, unsubscribed, bounced, in a running campaign, next_eligible in the future, active deal, plus the account view (blocked, engaged, cooling, exhausted) |
| 5b. Gate | `qualify.py` + `icp.json` | Niche, size band and target_level; a blank size passes flagged. Records are always written, only the queue is gated |
| 6. Write | `write.py` | Company first, then person; fills blanks only unless `--overwrite`; name as components via PATCH. Bank rows: the first time a person with no persona and no email is banked, persona, target_level, role_type and job_title are written together; after that, and on any record that holds an email, fill-blank only. `found_via` is merged and never loses a source. `bench = true`. People already in Attio keep their emails, verification and history |
| 7. Queue | `queue.py` | Onto the Campaign queue only with a Verified or Catch-all email already on file. Everyone else waits in the bank (`queue:bench_no_verified_email`) for the planner and the contact step |
| 8. Stamp | `bank.py` | With `--accounts-file` (never with `--limit`, which would stamp accounts whose people were cut): `companies.people_found_at = today` for every searched account, zero-people accounts included, so the planner never sends them back to the finder. An account where a person write failed is not stamped, so it is searched again. The same write carries the finder's identity corrections: the company name when the Attio name is a building or a parent brand and the firm's own site name checks out, and the company LinkedIn page when the finder found the right one. Anything else writes nothing, and so does a correction whose name or page someone changed in Attio after the finder read it (flagged stale). The finder's identity CSV passed as the accounts file is refused: that command searched nobody |

Every station balances (`arrived = passed + stopped`) and every stop carries
a code from `tools/ingest/reasons.py`. The run report is
`tools/ingest/runs/<date>-<label>.json`.

**Identity-only run.** Accounts searched before the finder learned to read
the firm's own name (2026-10-05) still carry a building or parent-brand
name in Attio, which made the label model throw out real staff. `run
identity` takes the finder's identity CSV and writes only those name and
LinkedIn corrections: no stamp, dry by default, its own ledgered stage.
It never overwrites a name or page changed in Attio after the finder read
it, and a company listed twice is written once (first row wins).
Spec: contract C10 in `16-account-identity-build.md`.

## What happens next

The planner picks from the bank: one person per level per account, best
first, split across campaigns by `Share %`. Its `contact.json` lists the
picks with no Verified or Catch-all email on file. `tools/finder/contact.py`
finds emails for those picks only: the company's email convention, then the
finder waterfall, then the verifier, with at most one catch-all address per
account per cycle. A pick whose sendable email on file is over 30 days old
is re-verified, not reused, because pre-flight holds a benched address that
old. The catch-all slot is held only by an active enrollment or a check
today, and is claimed before any lookup is paid. A found email is written
and the person is queued. A
failed lookup stamps `contact_checked_at` on the person (and `Invalid` when
the verifier says so), and the planner replaces them with the next-best
person at the same account and level. A later cycle pays only for the email
lookup, never for finding people again.
