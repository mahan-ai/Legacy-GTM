# E2E test philosophy — outcome-driven, one law, one batch

Set with Luka on 2026-09-14 (his `e2e-observability` session, 16:46 to 17:37).
This is how the outbound loop proves itself while it is being built, and how
a coding agent working on it is held to the standard without anyone
watching. It is deliberately small. It is not a dashboard.

## 1 · Why

The fear is a leaky system: rows that leave the funnel and nobody notices.
Every defect we met in September was exactly that, and none of them threw an
error. Reminders to "be careful" fade; a test that fails does not. So the
three questions Luka asks of every stage become a rule the code enforces:

**How many arrived. How many moved on. Why the rest stopped.**

## 2 · The law

```
arrived = moved_on + stopped
every stopped row carries a reason from a closed, per-stage list
no row may vanish, no row may pass twice, and "no reason" is not a reason
```

A stage is any boundary that decides something about a person or an
account: each ingest station, each finder rung, each planner node, the gate,
the send. Successes need no announcement: a success is the record existing
one stage further down (a queue entry, an enrollment row, a filled hook,
`emails_sent > 0`). Only stops have to be written, and they are written into
the report the tool already emits.

## 3 · What counts as a test here

Three tiers, cheapest first. All three read the same run report.

| Tier | What it is | When it runs | Passes when |
|---|---|---|---|
| Fixture | one synthetic row per known stop reason, run through the stage | every commit, no network | each row lands in exactly one bucket with the expected reason; `balance()` holds |
| Dry batch | the tool run end to end on a fixed 25-account fixture set, no writes | before a WP is called done | ledger balanced at every stage; counts within the measured range; report file written |
| Live batch | one real 25-account batch through the whole loop, writes on | after the WPs it touches are green, on Luka's go | balanced, dispatched, numbers within range, nothing held without a code |

Outcome tests beat unit tests. We do not test that a function returns a
value; we test that 25 accounts in produce ~70 dispatched, ~20 benched and
zero unexplained rows.

## 4 · The contract every coding agent signs

1. **Use the ledger.** `tools/ingest/ledger.py`: `arrive(rows)`, `pass_on(row)`, `stop(row, reason)`, `balance()`. A stage that does not balance cannot write a report; a tool that cannot write a report exits 1.
2. **Reasons are code, not prose.** A closed vocabulary per stage, for example `denied:bad_email`, `screened:running_campaign`, `gate:size`, `finder:not_found`, `verify:catch_all`, `route:no_live_row`, `gate:already_in_instantly`. Adding a new way to drop a row means adding the reason first; an unknown reason fails the fixture.
3. **Keep the row, not the tally.** Any tool that stops a person writes the person and the reason in its own report. Aggregates are derived, never stored alone.
4. **Persist the report.** Every run writes `tools/<tool>/runs/<date>-<label>.json`. Printing is not persisting; that is how the vendor test data was lost.
5. **Never touch a built station without a fixture row for the change.** The 20 ingest tests are the model.
6. **Dry run is the default, `--apply` is the only thing that writes**, and live sends happen only when Luka says go in the thread.

## 5 · What a run report contains

```json
{ "tool": "finder", "run_id": "2026-09-15-batch-001", "started": "...", "ended": "...",
  "stages": [
    { "name": "roster",     "arrived": 25,  "passed": 22,  "stopped": [ {"id": "acct:…", "reason": "roster:no_company_linkedin"} ] },
    { "name": "rank",       "arrived": 748, "passed": 250, "stopped": [ {"id": "person:…", "reason": "rank:not_target_role"}, … ] },
    { "name": "convention", "arrived": 250, "passed": 58,  "stopped": [ … "convention:no_pattern" … ] },
    { "name": "finders",    "arrived": 192, "passed": 42,  "stopped": [ … "finder:not_found" … ] },
    { "name": "verify",     "arrived": 100, "passed": 97,  "stopped": [ … "verify:invalid", "verify:catch_all" … ] }
  ],
  "cost": { "apify_usd": 1.9, "prospeo_credits": 40, "findymail_credits": 55 },
  "balanced": true }
```

The funnel Luka wants later is a read over these files plus Attio fields.
Nothing in the tools changes to make that screen possible.

## 6 · The leaks we already met, and the frame that catches each

| Leak | Frame |
|---|---|
| csv.Sniffer turned 2,000 rows into 2,374 | arrived ≠ processed |
| 63 SuperSearch leads arrived with no email despite the skip flag | stopped without a reason |
| Findymail's 826 refused calls counted as misses | wrong reason: credits exhausted is not "not found" |
| Hunter's run lost before it wrote | report never persisted |
| 444 roster titles unmapped, never decided | neither stopped nor passed |
| People without an email dropped before the queue | stopped without a reason |
| Three people enrolled in two lanes | passed twice |
| Steps 1 and 2 sent twenty minutes apart | no seed test before real rows |

## 7 · The outcome tests, per section

| Section | Outcome test | Pass looks like |
|---|---|---|
| Find people | 25 accounts in: every roster name ranked, benched or stopped with a reason; every ranked name ends Verified, catch-all or `finder:not_found` | ~90 verified of ~250 ranked, zero rows unaccounted |
| Ingest | every CSV row ends written and queued, written and benched, held for review, or denied with a reason | 0 duplicates created; the 20 tests green |
| Decision layer | no account over 4; no repeated slice; no pick at an Engaged, Cooling or DNC account; every pick routed or benched with `route:no_live_row` | ~70 picks, ~20 benched, refusals listed by reason |
| Personalize | every podcast or mentorship pick ends `hook_status` approved, rejected or tiered down with a reason; no company name in an approved hook | batch 4's ten hooks reproduced |
| Instantly | every routed person pushed or held with a pre-flight code; enrollment row before every push; nobody in two campaigns | 0 held for `already_in_instantly`; bounce rate under 3% |
| Events back | every enrollment row leaves Active for a terminal outcome within 10 days of first send | no rows stuck Active |
| **Whole loop** | one 25-account batch, end to end, every stage balanced, numbers within range | the acceptance test for the whole build |

## 8 · What we deliberately do not build now

No stage field on the person, no Convex store, no funnel screen, no event
bus. Those are a weekend once three stages produce balanced reports from
real batches. The ledger and the report files are the part that must exist
from the first line of every new tool.

### Routing table ↔ Instantly (added 2026-09-15)

The Campaigns tab is the routing table, so "routing is correct" is a
measurable outcome: every non-blank tab row is exactly one Instantly campaign
carrying the exact tab name, configured to send (crm@ BCC, text only, the
shared pool), with every `required var` present in its copy and no
placeholder left. The test is the tool's own dry run:

    set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile

Stages `table → match → check` (+ `orphans`), each balanced; the command
exits 1 while any `check:` stop remains, so it fails the way a test fails.
Closed vocabulary: `table:bad_name`, `table:duplicate_name`,
`match:id_not_found`, `match:no_source`, `apply:api_error`,
`apply:verify_failed`, `apply:sheet_write_failed`, `check:missing_id`,
`check:shared_id`, `check:name_mismatch`, `check:copy_pending`,
`check:vars_missing`, `check:not_configured`, `orphans:not_in_tab`.
Fixtures: `tools/ingest/fixtures/campaigns_tab.csv` + `--selftest`.

State on 2026-09-15 after the first apply: 35 rows = 35 campaigns, 0 orphans,
32 pass, 3 stopped `check:copy_pending` (the content lane, until its copy is
approved). Two things the first live apply taught: Instantly omits a false
boolean from the read-back and decorates sequences, so verification compares
truthiness and a canonical (delay, subject, body) projection; and **any PATCH
to a campaign, even a name-only rename, pauses it** — re-activate after
editing a live campaign (podcast was paused twice this way: WP6a's pool
PATCH and the 09-15 rename).

### Model tail, proven agent-runnable (2026-09-15)

The research chain ran end to end on three real podcast picks with subagents
doing the model work: intake 3 → discover 3 (Exa) → identify 3 → tier 3 →
write 3 → judge 3 (one rewrite for opener diversity) → stamp 3 (dry). Run:
`tools/research/runs/2026-09-15-b1-rehearsal-2`. Two defects found and fixed
on the way: the tier rule never ran after `ingest identify`, and `prepare`
exited 0 silently when it wrote no prompts. The rehearsal of 2026-09-15 is the
reference for what a green hook stage looks like.
