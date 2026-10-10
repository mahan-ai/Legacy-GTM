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

### Routing table ↔ the sending provider (added 2026-09-15, Instantly; superseded 2026-09-16, Smartlead)

The Campaigns tab is the routing table, so "routing is correct" is a
measurable outcome: every non-blank tab row is exactly one sending-provider
campaign carrying the exact tab name, configured to send (crm@ BCC, text only,
the shared pool), with every `required var` present in its copy and no
placeholder left. The test is the tool's own dry run, now run per provider:

    set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile --provider smartlead --routing-only

Stages `table → match → check` (+ `orphans`), each balanced; the command
exits 1 while any `check:` stop remains, so it fails the way a test fails.
Closed vocabulary: `table:bad_name`, `table:duplicate_name`,
`match:id_not_found`, `match:no_source`, `apply:api_error`,
`apply:verify_failed`, `apply:sheet_write_failed`, `check:missing_id`,
`check:shared_id`, `check:name_mismatch`, `check:copy_pending`,
`check:vars_missing`, `check:not_configured`, `orphans:not_in_tab`.
Fixtures: `tools/ingest/fixtures/campaigns_tab.csv` + `--selftest`.

**State today (2026-09-16), Smartlead: 35 of 35.**
`campaign_reconcile --provider smartlead --routing-only` passes clean:
`ROUTING TEST PASSED: 35 of 35 tab rows are one correctly named campaign`,
exit 0, ids read from column K. `configured` is the separate verdict
(senders, BCC, plain text) and stays 0 of 35 until Jay's mailboxes land;
`--routing-only` deliberately never fails on that fact
(`tools/ingest/docs/smartlead.md`, WP12). This is also cutover-checklist item 3
(`tools/ingest/cutover.py`).

History, Instantly, 2026-09-15 after the first apply: 35 rows = 35 campaigns,
0 orphans, 32 pass, 3 stopped `check:copy_pending` (the content lane, until
its copy was approved; since resolved, the copy stage now passes 35 of 35
on Smartlead). Two things the first live apply taught: Instantly omits a
false boolean from the read-back and decorates sequences, so verification
compares truthiness and a canonical (delay, subject, body) projection; and
**any PATCH to a campaign, even a name-only rename, pauses it** — re-activate
after editing a live campaign (podcast was paused twice this way: WP6a's pool
PATCH and the 09-15 rename). Both facts still hold for `campaign_reconcile`
against Smartlead.

### Model tail, proven agent-runnable (2026-09-15)

The research chain ran end to end on three real podcast picks with subagents
doing the model work: intake 3 → discover 3 (Exa) → identify 3 → tier 3 →
write 3 → judge 3 (one rewrite for opener diversity) → stamp 3 (dry). Run:
`tools/research/runs/2026-09-15-b1-rehearsal-2`. Two defects found and fixed
on the way: the tier rule never ran after `ingest identify`, and `prepare`
exited 0 silently when it wrote no prompts. The rehearsal of 2026-09-15 is the
reference for what a green hook stage looks like.

### WP15 cutover dry run (2026-09-16)

Re-run after U1 (`provider._REGISTRY["smartlead"]`) and U2
(`sheet.read_campaigns`'s provider-selected id column) landed. Exact
commands, in order, `.env` sourced before the provider prefix so it isn't
overwritten:

```
set -a && . ./.env && set +a && SENDING_PROVIDER=smartlead python3 -m tools.planner plan --cohort tools/planner/runs/2026-09-15-cohort.txt --label wp15-dry
set -a && . ./.env && set +a && SENDING_PROVIDER=smartlead python3 -m tools.ingest.dispatch execute tools/planner/runs/2026-09-16-routing.json --label wp15-dry
```

The acceptance bar is 08-whole-loop-run.md's own WP8 baseline table on the
identical pinned cohort (`tools/planner/runs/2026-09-15-cohort.txt`). Both
runs balanced at every stage they reached; no `--apply`, nothing pushed.

| Stage | Arrived | Passed | WP8 baseline passed | Top stop reasons |
|---|---|---|---|---|
| planner · demand | 5 | 4 | 4 | `demand:lane_dropped` × 1 (Partnerships — same as baseline) |
| planner · accounts | 25 | **3** | 25 | `accounts:not_available` × 22 — aged Available → "In sequence" since the baseline was measured |
| planner · fill | 38 | **12** | 100 | `fill:account_cap` 11, `fill:not_verified` 7, `fill:slice_taken` 5, `fill:no_email` 3 — proportional to 3 accounts, not a new defect |
| planner · route | 12 | **4** | 82 | `route:sub_niche_excluded` × 8 |
| planner · research | 3 | 3 | 0 (43 held) | nobody stopped; all 3 routed podcast/mentorship picks already carry an approved hook |
| dispatch · dispatch/route | 12 | 12 / 0 | 81/81 | dispatch 12 arrived, 12 passed; route 12 arrived, 0 passed, `route:campaign_failed_preflight` × 12 (the clean re-run `tools/ingest/runs/2026-09-15-wp15-dry-14.json`; an earlier pass read 0 arrived) |
| dispatch · pre-flight | 4 campaigns | 0 | 35/35 | `check:not_configured` on all 4 routed campaigns (senders 0, bcc missing) |
| dispatch · would push (dry) | 0 | 0 | 35 | exit 1, `PRE-FLIGHT FAILED: 8 campaign problem(s), 0 lead failure(s)` |

Sources (U4's own acceptance pass, re-run clean end to end):
`tools/planner/runs/2026-09-15-wp15-dry-9.json` (plan run — the `.env`/UTC
report date lands on 2026-09-15 even though the walk-clock date is
2026-09-16, same as every other report tonight; `tools/planner/runs/2026-09-16-plan.json`
and `-routing.json` are the same run's "latest" copies, fixed filenames the
planner always overwrites regardless of `--label`),
`tools/ingest/runs/2026-09-15-wp15-dry-11.json` (dispatch run),
`tools/ingest/runs/2026-09-15-cutover-checklist.json` (go checklist,
regenerated this pass with fresh live evidence). Live tab read confirms
column K holds all 35 Smartlead ids (0 missing) — the addendum's open
question (a) is settled: K is not empty. All 11 required test suites
(`test_provider`, `test_preflight`, `test_ingest`, `test_ledger`,
`test_schema`, `test_smartlead`, `test_fleet`, `test_planner`,
`test_route_run`, `test_sheet_writeback`, `test_loop`) ran green twice each,
bare and with `SENDING_PROVIDER=smartlead` exported, before this dry run —
22 green runs, 0 red. `schema check`'s earlier gate failure
(`ATTIO_API_KEY is not set`) was confirmed to be the acceptance command
missing the `set -a && . ./.env && set +a` prefix, not a code defect: run
with the prefix, it is 11/11 attributes, 17/17 options, `ok: true,
balanced: true`.

**Two things worth stating precisely, not waved through:**

1. **Dispatch's `dispatch`/`route` ledger stages read 0 arrived, not 12 or
   94.** When every campaign a batch routes to fails campaign-level
   pre-flight, `dispatch.execute` short-circuits before reading the queue at
   all (`note: "no campaign passed pre-flight; queue not read"`) — this is
   the documented "every routed campaign failed pre-flight → exit 1" branch
   of `dispatch.verdict`'s table, not a new bug, but it means no row is
   individually stopped `route:campaign_failed_preflight` this run — the
   whole batch (`batch_people: 12`) is refused at the campaign level before
   any per-lead reason is ever assigned. Anyone reading only the ledger
   stages would see an empty, trivially-balanced 0=0+0 and miss that 12
   people were in fact held; `report.batch_people` is where that count
   actually lives.
2. **Campaign STATUS `draft` never appears among the failure reasons.**
   Every one of the 4 routed campaigns carries `"checks": {"status": true}`
   and `"flags": ["preflight:draft_needs_activation"]` — `judge_campaign`
   flags Draft, it never fails it. The only two `failures` on any campaign
   are `bcc_list lacks crm@naironai.com` and `email_list is empty: no
   sender accounts`. No code bug found here.

**Verdict: STOP, on two independent blockers, neither fixable from this
package's file list:**

1. **The pinned cohort is still aged** (`blocked(Luka)`) — 22 of 25 accounts
   remain "In sequence", unchanged from the prior dry run. decisions.md
   (2026-09-15 19:25) pins this package to the one cohort; a dry run that
   reaches WP8's fill/route volume needs Luka's go to widen or refresh it.
2. **Smartlead still holds 0 mailboxes** (`blocked(Jay)`) — confirmed live
   today (`fleet report`: 0 of 0 pool-ready) and via a fresh 35-campaign
   `campaign_reconcile --provider smartlead` dry run: all 35 fail
   `check:not_configured`, content rows (row37-39) included on the exact
   same reason, not `COPY PENDING` — the copy stage passes 35/35 live.
   Scope item 6's "ZERO `route:campaign_failed_preflight`" target is
   unreachable until mailboxes exist, and per finding (1) above the code
   doesn't even reach a point where that specific per-row reason would be
   assigned — the whole batch is refused one stage earlier.

**The go checklist** (`tools/ingest/runs/2026-09-15-cutover-checklist.json`,
one `checklist` stage over `reasons.CUTOVER_STAGES`/`CUTOVER_REASONS`/
`CUTOVER_FLAGS`, `preflight:in_campaign` is the provider-neutral code that
replaces vendor-named "already in a live campaign" checks): 9 rows arrived,
4 passed (`status: "ok"` in the persisted report — SENDING_PROVIDER flip
documented, schema check green, 35 campaigns carrying tab ids, Instantly
export archived), 4 stopped — 3 `cutover:blocked_fleet` (fleet report,
pre-flight per campaign, webhook subscription's real-traffic proof) and 1
`cutover:blocked_orchestrator` (sweep_completed has no cron and no
documented manual run yet), plus 1 informational `cutover:unverified` flag
(`SLACK_WEBHOOK_URL` still unset, blocked on Luka per decisions.md
2026-09-15 23:51 — not a pass, and not one of the 4). Balanced by
construction; nothing activated, nothing pushed — the live push stays
Luka's go, per batch.

**Superseded the same night: the aged-cohort blocker was fixed, this is the
clean re-run.** Blocker 1 above (22 of 25 accounts aged to "In sequence")
was the same 55 enrollments from the failed 09-15 Instantly push;
`enrollment_repair --apply` (`decisions.md`, 2026-09-16 03:13) closed them
`Never sent` and returned the 22 accounts to Available. Re-run on the
identical pinned cohort with the same two commands above: **25 accounts →
100 filled → 82 routed**, matching the WP8 baseline exactly (18
`route:sub_niche_excluded`), and the dispatch dry run reaches pre-flight on
all 35 Smartlead ids, stopping only on `check:not_configured` (empty sender
lists) (`tools/ingest/runs/2026-09-15-wp15-dry-cohort-final.json`,
`10-smartlead-migration.md` §6, `loop-ledger.md` WP8 row). **Verdict: PASS
at the planner layer.** The cohort and the provider flip are proven;
blocker 2 (Smartlead holds 0 mailboxes) is the only thing still stopping the
chain, exactly as pre-flight is designed to do with no senders.
