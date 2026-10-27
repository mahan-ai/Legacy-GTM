# tools/planner — today's demand to picked, filled, routed people

Turns the Outreach Planner sheet's daily demand into specific people going
into specific campaigns on the active sending provider (Smartlead email,
the Unipile LinkedIn engine), without breaking any account rule, and
writes back what actually went. Designed in
`context/process/04-decision-layer.md`, `15-process-upgrade-build.md`,
`16-research-driven-allocation.md`; decisions in
`context/process/decisions.md`. Build history, worked examples and full
module reference: `tools/planner/docs/`, `context/history/`.

## The nodes

| # | Node | Module | Ledger unit |
|---|---|---|---|
| 1 | Demand + daily totals + Rules | `sheet.read_demand`, `sheet.read_daily_totals`, `sheet.read_rules` / `max_per_level` | `demand` |
| 2 | Pick accounts | `accounts.py` (bank candidates first, never searched next) | `accounts` |
| 3 | Refill trigger | `accounts.py` (`accounts:refill_needed` = never searched) | `accounts` (flag) |
| 4 | Fill + allocate | `fill.py` (screening, one per level, `l3_first_name`) + `allocate.py` (Share % split, the chain walk) + `facts.py` (the R1 reader) + `pairs.py` (sales hook x magnet fit, `magnet_fit` plugged into the chain walk, pure, stdlib, imports `outreach_copy` only) | `fill` |
| 5 | Route | `route.py`, the one assigned row over `sheet.read_campaigns` | `route` |
| 6 | Research trigger | `research.py` | `research` |
| 9 | Write-back | `writeback.py`, driven off `dispatch execute`'s report | `writeback` |
| — | Sweep (`sweep_state`) | `writeback.py` | `sweep` |
| — | Daily driver | `loop.py` — NOT PORTED, CLI refuses; the day runs via `context/process/workflows/daily-loop.js` | `batches` · `lanes` |

The spine every node imports: `models.py` (dataclasses + lookup tables),
`reasons.py` (the closed vocabulary), `sheet.py` (the only module that
talks to Google Sheets, via `~/bin/gsheets` only). `run.py` wires nodes
1-6 and writes the artifacts; `__main__.py` is the CLI.

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.planner plan --accounts 25                 # dry run
python3 -m tools.planner plan --accounts 25 --what-if-live --label whatif   # Planning rows read Live, dry only
python3 -m tools.planner plan --accounts 25 --apply          # writes to Attio + the sheet
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json         # dry run
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json --apply
python3 -m tools.planner loop                                # REFUSES (exit 2) until ported; the day runs via daily-loop.js
python3 -m tools.planner plan --cohort <cohort> --label b1-p2 --facts tools/research/runs/<date>-<label>-facts.json   # walk the chains
python3 -m tools.finder presence --needed tools/planner/runs/<date>-b1-p2-presence-needed.json --label b1-presence   # paid, ~$0.005/person
python3 -m tools.planner hookable tools/planner/runs/<date>-research.json --out <path>   # email OR LinkedIn
python3 -m tools.planner.test_planner                        # every suite, no network
python3 -m tools.planner.batch_index --batch <label> --plan-date <D> --today <T> [--append]   # one summary row per batch
python3 -m tools.planner.daily_review [--date D] [--write] [--slack]   # the daily outbound review; dry = prints only
python3 -m tools.planner.sheet demand --day <T>               # P and E off the planner month tab for one day, read-only
```

Batch runbook (how to run a full round, accounts to dispatched):
`context/process/batch-runbook.md`, driven by
`context/process/workflows/batch/batch-to-review-v5.js`.

How a pick reaches the Campaign queue (the planner only writes
`routing.json`, it never queues anyone): an **email** pick is queued by
`tools.finder contact` when it finds the email (or by ingest); a
**LinkedIn** pick is queued only by
`context/process/workflows/batch/linkedin_approve_queue.py`, run after
each batch.

## Hard invariants

- **The planner never writes the sheet.** `--apply` writes Attio +
  routing files only. Since 2026-10-15 the only sheet writer is
  `batch_log.py` (the Batches tab, plus the E formulas at setup); see
  Gotchas.
- **Demand is per channel via `models.lane_key(channel, lane)`.** Never
  use a bare lane string as a dict key — email `podcast` and LinkedIn
  `podcast` are different sheet cells and different budgets.
- **LinkedIn is L4/L3 only**, capped `LINKEDIN_ACCOUNT_CAP` (2)/account,
  needs an unexpired `strong` presence fact (two-pass via `--facts`); full
  mechanics in `tools/planner/docs/channel-split.md`.
- **Every batch is size-split 12+13** (51-250/11-50 of 25), ranked order
  preserved, never size-first (`accounts.size_targets`, Rules tab share);
  full mechanics in `tools/planner/docs/channel-split.md`.
- **Size is `accounts.size_band`, not vendor headcount alone** (Luka
  2026-10-21, account-mapping Rule 10): icp_status In ICP is in size at any
  `employee_range` below 251-1K (blank/1-10 count as 11-50); blank status
  still needs 11-50 or 51-250. Else `accounts:out_of_size`. The rule lives in
  `tools/ingest/size_rule.py` (the ICP gate at bank/preflight uses it too);
  a pick carries the band, so allocate/route compare 11-50, never '1-10'.
- **A pick may walk its `Fallback` chain** to the first row whose required
  facts (from `--facts`) are present and unexpired; no `--facts` = no
  walk, pick keeps its head. Full design in
  `tools/planner/docs/allocation-design.md`.
- **A Live, Email, magnet-use-case row with no fitting hook x magnet pair
  counts as exhausted for that person** (`pairs.fit`, plugged in as
  `magnet_fit`): the walk takes the row's Fallback the same as a missing
  research fact would. `run.plan` passes the config's live pairs; a missing
  or invalid Outreach Copy config falls back to never skipping (`magnet_fit
  = None`), so the plan never refuses on a bad config. Full contract:
  `loops/sales-hook-magnet/CONTEXT.md` §3.6.
- **One campaign per pick (C3), enforced at dispatch too** via
  `campaign_row`/`campaign_ids`/`person_campaign`.
- **Only Status `Live` rows route**; Campaigns-tab columns are read by
  HEADER, never position; LinkedIn id always comes from `LinkedIn id`,
  never the email provider column.
- **`routing.json`'s `people` key is the batch allowlist** — never
  hand-edit it out to "get more sends."
- **`copy-angle` must equal the row name's last token**, or nobody routes
  (`route:row_name_mismatch`) — dispatch's re-touch memory joins on NAME.
- **`sub_niche` is two taxonomies in one multiselect** (operator model +
  asset class); a row only constrains a taxonomy it mentions, and no known
  value there never excludes. Incident evidence (44→14 picks):
  `context/history/planner-build-history.md`.
- **E is always `min(dispatch's own pushed count, plan picks)` via
  `writeback.went_ids`** — never a bare subtraction. Why that matters:
  `tools/planner/docs/writeback-went-ids.md`.

## Gotchas

- **E cells are formulas** (2026-10-15): every E cell of the month tabs
  (each lane row, found by label) is `=SUMIFS(Batches!<lane col>:<lane col>,Batches!$A:$A,DATE(y,m,d))`
  over the Batches tab, which `context/process/workflows/batch/batch_log.py`
  rebuilds from Attio enrollments at every batch step. Never write an E
  value (it overwrites the formula): `writeback.py` only syncs and
  verifies, and `sheet.write_executed` refuses every lane
  (`writeback:e_is_formula`) once the Batches tab exists, so
  `python3 -m tools.planner writeback --apply` and `dispatch execute
  --planner-run` no longer write E (the sweep_state part still runs).
  P stays Luka's, never touched. Corrections are Adjustment rows
  (`batch_log.py adjust`). Lane rows are found by label; a row added
  later needs `batch_log.py setup --apply` again.
- Sheets rows are ragged (trailing empty cells truncated) — every read in
  `sheet.py` is bounds-checked, never index-blind.
- `fill.tried_use_cases` ignores `outcome == 'Never sent'` enrollments — a
  push that wrote the row then failed must not block a retry.
- Plan's own ledger report uses label `planner`, not `plan` (would
  collide with `<date>-plan.json`).
- `--planner-run` can't find a writeback callable yet
  (`tools/planner/__init__.py` empty) — `--apply` still needs a manual
  `writeback --apply` to land E in the sheet.
- `loop.py` is NOT PORTED (exit 2, no contact step, no vendor call); kept
  as a port starting point. Full mechanics:
  `tools/planner/docs/loop-driver.md`.

Full gotchas list (header-matching, ragged-sheet detail, the `routing.json`
allowlist story, the Status-Live history, and more): `tools/planner/docs/reference.md`.

## Reason vocabulary

Closed per-stage codes live in `reasons.py`; `FILL_PRECEDENCE` /
`ROUTE_PRECEDENCE` fix first-match-wins order. Stages: `demand`,
`accounts`, `fill`, `route`, `research`, `writeback`, `sweep`, `loop`
(batches/lanes). Full table: `tools/planner/docs/reference.md`; current
code list: `reasons.py`.

## Tests

`python3 -m tools.planner.test_planner` runs every suite (no network).
Full module list, fixtures and counts: `tools/planner/docs/reference.md`.

## Docs

| File | Covers |
|---|---|
| `tools/planner/docs/channel-split.md` | Email/LinkedIn-parallel mechanics, the 50/50 note test, the 12+13 batch size split |
| `tools/planner/docs/allocation-design.md` | Fallback-chain design, Share % allocation, the LinkedIn-engine (WPL2) and Campaigns-tab redesigns |
| `tools/planner/docs/loop-driver.md` | The NOT-PORTED daily loop (`loop.py`): steps, `--cohort`, `--max-push`, gotchas |
| `tools/planner/docs/writeback-went-ids.md` | Why `writeback.went_ids` decides E, the dispatch-report-shape story, the 2026-09-16 incident |
| `tools/planner/docs/reference.md` | Module descriptions, full test list + fixtures, full reason vocabulary, full gotchas |

Read the matching doc before changing the modules it covers.
