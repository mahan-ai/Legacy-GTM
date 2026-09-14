# 3 · Ingest people

**Job:** take a CSV of people, deduplicate against the CRM, classify, screen,
write company then person, and queue the eligible ones by segment.

**State: built.** `tools/ingest/`, six stations plus the ICP gate, 20 tests,
imported the 1,033 TAM accounts on 2026-09-02 and ran batch 4 end to end on
2026-09-08. Spec: `../../tools/ingest/docs/ingest-flow.md`. Gotchas:
`../../tools/ingest/CLAUDE.md`.

```bash
python3 -m tools.ingest.run inspect leads.csv          # headers + mapping, no API calls
python3 -m tools.ingest.run run leads.csv              # all stations, dry run
python3 -m tools.ingest.run run leads.csv --apply      # the only thing that writes
python3 -m tools.ingest.qualify sweep --apply          # re-check the queue against icp.json
```

## The stations as built

| Step | Module | What happens | Measured |
|---|---|---|---|
| 1. Map | `sources.py` | known source, deterministic column map; new source, a model reads the headers once, you confirm, saved forever | 100% fill on name, email, LinkedIn, domain from the Ample Leads file |
| 2. Clean | `normalize.py`, 13 checks | Deny: missing name + email/LinkedIn, bad email, role accounts (info@), non-profile LinkedIn URLs. Modify: lowercase, strip params, split names, strip Dr./MBA, extract domain, drop Inc/LLC for matching only | 2,000 rows in, 1,995 kept. csv.Sniffer once shredded 2,000 rows into 2,374; we sniff the delimiter only |
| 3. Match and dedupe | `resolve.py` | person: LinkedIn URL, then email, then fuzzy name + domain which never auto-merges. Company: domain, then the matched person's employer. Alternate domains learned onto the company; brand domains shared by several companies refused | 119 of 120 matched, 0 duplicates created; 245 alternate domains learned, 18 refused. Under 200 rows resolves live, above it preloads the CRM |
| 4. Enrich | `enrich.py`, model tail optional | title to seniority, role_type and target_level by lookup table; a model only for what the table cannot answer | 1,992 of 1,995 titles by table, zero model calls |
| 5. Screen | `screen.py` | suppress, never drop: do_not_contact, unsubscribed, bounced, in a running campaign, next_eligible in the future, active deal | indexes the ~10k enrollments that can block in 63 s |
| 5b. ICP gate | `qualify.py` + `icp.json` | niche Property Management, size 11-50 or 51-250, target_level present; blank size passes flagged; records always written, only the queue is gated | swept 73, then 524 out-of-band entries |
| 6. Write | `write.py` | company first, then person; fills blanks only unless `--overwrite`; name as components via PATCH | TAM import: 1,033 companies, 1,019 people, 14 held for review, zero dupes |
| 7. Queue | `queue.py` | eligible people onto the Campaign queue list, grouped by segment key niche / sub-niche / size / seniority / role / lane | 1,023 queued from the TAM import; 10 rows end to end in 113 s |

## Current state vs designed state

| Station | Built today | Designed change for the sweep process | Size |
|---|---|---|---|
| 1. Map | 3 source maps | one `Mapping` entry for the finder's CSV with slice and bench columns | 20 lines |
| 2. Clean | yes | none; roster rows carry a LinkedIn URL so names without an email already pass | none |
| 3. Match | yes | none | none |
| 4. Enrich | yes | emit the slice: function × seniority × approach as one value | small |
| 5. Screen | per person | add the account view: 4 active per account, distinct slices, account not engaged or cooling. Same logic as the sweep state machine, build once, use in both | the real work, ~half a day |
| 5b. Gate | yes | none | none |
| 6. Write | yes | three-valued email state with catch-all; learned convention onto the company; slice and bench on the person. Needs the five missing schema fields | small once fields exist |
| 7. Queue | emailable people only are useful downstream | queue people without an email too, marked bench, so the sweep has a pool | small |

Ingest is about 85% of its designed state. The one new piece is the account-level screen.
