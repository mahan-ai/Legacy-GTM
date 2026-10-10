# writeback.went_ids — why E is always min(pushed, plan picks)

Covers why `writeback.went_ids` is the only place that decides E, the
dispatch-report shape that has no `stages" key on the live `--apply
--planner-run` hot path, the 2026-09-16 incident this fixed, and the
still-open `test_route_run.py` fixture mismatch. Moved verbatim from
`tools/planner/CLAUDE.md` on 2026-10-10; the rules an agent needs every
turn stay in that file.

- **E is the SMALLER of two numbers, never the optimistic one — and
  `writeback.went_ids` is now the ONLY place that decides it** (fixed
  2026-09-16; `loop.py` used to re-derive its own cap, `_clamp_to_dispatch`,
  and that's gone). `went_ids` builds a candidate the only way either
  shape of a dispatch report allows (plan picks minus every id a stage
  explicitly stopped, minus `picks_not_in_queue`) and then GATES it hard
  against dispatch's own positive counts — `pushed`, and the `push` stage's
  own `passed` when a persisted report's `stages` are actually present —
  forcing `went` empty outright when either reads zero, and capping to the
  smaller number otherwise. `loop.py` just calls `went_ids` and trusts it;
  `by_campaign` folded to lanes is still on every batch row
  (`executed_by_lane_cross_check`) but purely as a read-only diagnostic.
- **The live `--apply --planner-run` hot path hands `went_ids` a report
  with NO `stages` key at all — this is not a bug in `went_ids`, it's the
  actual shape `dispatch.py` produces.** `Dispatcher.execute`'s `_finish`
  calls `planner_writeback(planner_run, rep, ...)` BEFORE it ever sets
  `rep['ledger']` (that assignment, and `write_report`'s own `stages` list,
  both happen AFTER). So on this shape there is never any per-stage id
  detail to subtract against — only the top-level counters. The 2026-09-16
  incident (`tools/ingest/runs/2026-09-15-cohort-go.json`: 55 leads reached
  `push`, all `push:failed`, `pushed: 0`) went over exactly this shape, so
  the OLD bare subtraction had nothing to subtract and returned every one
  of that day's 8 plan picks as "went" — E got written and 7 companies
  flipped to "In sequence" for a push that sent nothing, both reverted by
  hand. `went_ids`'s `pushed <= 0` gate (checked off the top-level counter,
  which IS present in both shapes) closes this regardless of whether
  `stages` exists. **If `dispatch.py` is ever touched to fix the ordering
  itself** (call `planner_writeback` after `rep['ledger']` is set, or hand
  it the persisted `built` dict instead of the in-progress `rep`),
  `went_ids` gets strictly MORE precise for free — it already prefers the
  `push` stage's own `passed` count the moment `stages` is present.
- **A known, pre-existing fallout of the above** (2026-09-16):
  `test_route_run.py`'s `test_writeback()` feeds a canned
  `fixtures/dispatch_report.json` (ids `person-p1`..`person-p5`) against a
  DIFFERENTLY-GENERATED plan doc from `test_plan_full_fixture_dry_batch()`
  (real ids like `a1-p08`) — the two share no ids at all. Before this fix
  that meant the bare subtraction always fell back to "credit every plan
  pick" (4 sales sends), which happened to mismatch the fixture's preset
  `E=2` and exercise `writeback:already_written`. After this fix, `went`
  is correctly capped at `dispatch_report.json`'s own `pushed: 2`, so only
  2 sales sends are credited — which now MATCHES the preset `E=2` (no
  conflict, `already_written` never fires). This is the more correct
  outcome, not a regression in `went_ids`; the test's own fixture pairing
  needs a matching update (either a dispatch report built off that plan's
  real ids, or a different preset `E`) — not made here because it lives in
  `tools/planner/test_route_run.py`, whoever next touches that file should
  close it.
- **`--planner-run` is passed, but `dispatch.planner_writeback` currently
  cannot find a callable**: `tools/planner/__init__.py` is empty, so
  `getattr(tools.planner, 'writeback')` misses and the dispatch report
  records `{"called": false, …}`. Until that is wired, an `--apply` day
  still needs `python3 -m tools.planner writeback <dispatch report> --apply`
  to put E in the sheet — the loop's carry-forward keeps the KPI honest in
  the meantime.
