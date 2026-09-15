# tools/planner — today's demand to picked, filled, routed people

Turns the Outreach Planner sheet's daily demand into specific people going
into specific Instantly campaigns, without breaking any account rule, and
writes back what actually went. Designed in
`context/process/04-decision-layer.md` and `06-instantly-dispatch.md`;
decisions in `context/process/decisions.md`.

## The nodes

| # | Node | Module | Ledger unit |
|---|---|---|---|
| 1 | Demand | `sheet.read_demand` | `demand` |
| 2 | Pick accounts | `accounts.py` (U2) | `accounts` |
| 3 | Fill per account | `accounts.py` / `fill.py` (U2) | `fill` |
| 4 | Route | `route.py` (U3), over `sheet.read_campaigns` | `route` |
| 5 | Research trigger | `route.py` / `research.py` (U3) | `research` |
| 6 | Write-back | `writeback.py` (U1), driven off `dispatch execute`'s report | `writeback` |
| — | Sweep (`sweep_state`) | `writeback.py` (U1) | `sweep` |

This unit (U1) owns the spine every other node imports: `models.py`
(dataclasses + lookup tables), `reasons.py` (the closed vocabulary),
`sheet.py` (the only module that talks to Google Sheets), and
`writeback.py` (pure computation over a dispatch report + a plan doc).

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.planner plan --accounts 25                 # dry run (U2/U3 CLI)
python3 -m tools.planner plan --accounts 25 --apply          # writes to Attio + the sheet
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json         # dry run
python3 -m tools.planner writeback tools/ingest/runs/<date>-dispatch.json --apply
python3 -m tools.planner.test_sheet_writeback                # this unit's tests, no network
```

`plan` writes `tools/planner/runs/<date>-plan.json` and
`tools/planner/runs/<date>-routing.json`; `writeback` reads a persisted
dispatch report (`tools.ingest.report.build_report`'s shape) plus the plan
doc it was run against.

## The reason vocabulary

| Stage | Reasons |
|---|---|
| `demand` | `demand:no_demand` · `demand:lane_dropped` · `demand:unknown_lane` · `demand:no_day_column` |
| `accounts` | `accounts:not_available` · `accounts:no_domain` · `accounts:over_batch` |
| `fill` | `fill:person_suppressed` · `fill:no_email` · `fill:not_verified` · `fill:no_slice` · `fill:lane_mismatch` · `fill:slice_taken` · `fill:account_cap` · `fill:catch_all_cap` · `fill:bench_stale` · `fill:no_lane_demand` |
| `route` | `route:no_live_row` · `route:sub_niche_excluded` · `route:no_campaign_id` · `route:exhausted_use_cases` |
| `research` | `research:hook_pending` · `research:hook_rejected` |
| `writeback` | `writeback:no_day_column` · `writeback:no_lane_row` · `writeback:nothing_executed` · `writeback:already_written` · `writeback:ambiguous_lane` · `writeback:sheet_error` |
| `sweep` | `sweep:not_dispatched` · `sweep:no_company` · `sweep:already_in_sequence` · `sweep:failed` |

Flags (never affect `balance()`): `demand:capped_by_supply` ·
`accounts:refill_needed` · `accounts:not_in_queue` · `fill:catch_all_used` ·
`route:multi_use_case` · `route:segment_merged` · `research:already_approved` ·
`writeback:overwrote`.

`FILL_PRECEDENCE` and `ROUTE_PRECEDENCE` in `reasons.py` fix the order a row
can hit those two stages' reasons — first match wins, so a row lands in
exactly one bucket.

## Gotchas

- **The Campaigns tab's four podcast and four mentorship L4 rows carry no
  function token** (`podcast/L4/Owner/11-250/podcast` is five tokens, not
  six) — `function` is `None` on those rows, and `None` means WILDCARD to
  the router, never "unknown." Routing matches on the person's FIELDS
  (level, persona, size, approach), not on a string prefix, precisely so a
  function-less row can still match every function.
- **Use-case is the LAST TOKEN of column A (the campaign name), never
  column H.** Column H reads `11-250/owner-reporting` for sales rows and
  `-` for the personalised lanes — neither is what
  `tools.ingest.dispatch.use_case_token()` produces from an enrollment's
  `campaign_name`, which is the only thing the re-entry check can compare
  against.
- **Persona comes from column F, which disagrees with the name on the
  Maintenance L2 rows.** The name says `Coordinator`; column F says
  `Supervisor`. The column always wins — `read_campaigns` never parses
  persona out of the name.
- **The sheet read is ragged — never index blind.** The Google Sheets API
  truncates trailing empty cells, so a Campaigns row can arrive with as few
  as 8 cells (no required vars, no live) and a demand row can be shorter
  than the header. Every column read in `sheet.py` is bounds-checked.
- **The bench-age clock is the `active_from` on the person's
  `email_verification` value entry** (`models.active_from`), because Attio
  has no dedicated verification-date attribute — every value entry on every
  attribute carries `active_from`, verified live 2026-09-15, and this is
  the only field that means "when was this decided."
- **`write_report(label='plan')` would collide with `<date>-plan.json`.**
  The ledger report for the `plan` command uses the default label
  `planner` (`<date>-planner.json`), keeping the run report and the plan
  doc as two separate files with two separate names.
- **Every `live` cell on the Campaigns tab is FALSE as of 2026-09-15** (only
  the routing test fixtures in this unit ever flip one to TRUE). A dry run
  against the live sheet legitimately routes nobody and benches every pick
  `route:no_live_row` — that is a correct run reporting a real gap in the
  tab, not a broken planner. Don't "fix" it by loosening the `live = TRUE`
  filter; fix the tab (`04-decision-layer.md`, "Fixes the tab needs").
- **The planner writes `routing.json` but does NOT put anyone in the
  Campaign queue.** `tools.ingest.dispatch.execute` pushes whoever is
  already in the queue, using the routed segment `routing.json` hands it —
  the planner and the queue are two separate inputs to `execute`, not one
  pipeline. Open issue for whoever wires the CLI: decide how a planner pick
  reaches the queue before `execute` is expected to push it.
