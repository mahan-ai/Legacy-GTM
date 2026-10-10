# Loop driver — the NOT-PORTED daily loop (`loop.py`)

Covers the pre-persona daily driver that `python3 -m tools.planner loop`
refuses to run (exit 2): its five-step batch mechanics, `--cohort`,
`--max-push`, and the loop-level gotchas. Moved verbatim from
`tools/planner/CLAUDE.md` on 2026-10-10; the rules an agent needs every
turn stay in that file.

## `loop` — the daily driver (NOT PORTED: the CLI refuses)

**2026-10-05: `python3 -m tools.planner loop` exits 2 without doing
anything** (`__main__.LOOP_NOT_PORTED`). Everything below describes the
pre-persona driver: it has no contact step and stops on lane E >= P
instead of the daily total. Since the I4 fix (2026-10-05) it makes **no
vendor call**: the old paid `tools.finder run --account ... --cap-usd 2`
refill and its ingest are gone (step 2). The day runs through
`context/process/workflows/daily-loop.js`. `loop.run_loop` and
`test_loop.py` stay as the starting point of a port.

    python3 -m tools.planner loop [--apply] [--max-batches 20] [--label L]
                                  [--date YYYY-MM-DD] [--fixtures DIR] [--no-report]

A day is a LOOP of 25-account batches, never one big run (Luka,
2026-09-15). One batch is five steps:

1. `plan` dry, **in process** (`run.plan`, one Attio and one sheet client
   for the whole day — the loop never shells out to itself).
2. **Find needed** (I4, 2026-10-05): the picked accounts the plan's
   `refill_accounts` names (never searched, `people_found_at` empty) are
   LISTED, never searched: the batch row's `find_needed`
   (`{record_id, name, domain}`), the report's top-level `find_needed`
   (once per account across the day) and `find_command`, and one console
   line for the operator. No child, no vendor, no re-plan; finding people
   is `python3 -m tools.finder find --accounts-file ...` plus the C2 ingest
   with `--accounts-file`, which the daily loop runs.
3. `plan` with the loop's own apply flag — this batch's `routing.json`.
4. `tools.ingest.dispatch execute <routing.json> --planner-run <plan run id>`
   (its pre-flight runs inside it).
5. KPI: P and E re-read from the sheet, and the day stops when every live
   lane has `E >= P`.

It also stops when two consecutive batches route nobody new (supply
exhausted), at `--max-batches` (default 20), or hard on any child that
exits non-zero or any child report that does not balance. Exit 1 on a hard
stop or an unbalanced ledger, 0 otherwise.

Artifacts: `tools/planner/runs/<date>-loop[-<label>].json` (the loop's own
ledgered report, one row per batch) plus
`tools/planner/runs/<date>-loop[-<label>]/batch-<n>/<step>/` holding each
in-process plan's own artifacts and run report.

**`--cohort PATH`** (Luka, 2026-09-15 evening): the accounts stage does not
pick — it takes exactly the cohort file's company record ids, in file
order (`accounts.read_cohort`, `accounts.pick_cohort`), and every other
Available account is never even arrived; a missing or unworkable id stops
`accounts:cohort_unavailable` / `accounts:not_available` so the ledger
still balances against the cohort's own size. Fill, route, research,
refill, dispatch and write-back are unchanged — with a cohort, the refill
list is simply the cohort's own under-4 accounts. `plan --cohort` records
`cohort_path` and `cohort_ids` in both `<date>-plan.json` and the run
report. `loop --cohort` runs exactly ONE batch on the cohort and stops
(a cohort is one batch by definition, never a seed for more batches); a
lane still short after that batch gets `loop:cohort_done`, not
`loop:kpi_short`/`loop:max_batches`. Refused at the CLI, like
`--accounts > 25`, when the cohort file names more than `BATCH_CAP` ids.

**`--max-push` is a `dispatch execute` flag, not a `loop.py` flag** (Luka,
2026-09-16 "Pilot plan"). `tools.planner.loop` has no `--max-push` argument
of its own; the pilot cap is passed in by the `daily-loop.js` workflow,
which appends `--max-push N` to the dispatch step only when its own
`max_push` argument is set, leaving `plan`/refill/research untouched. The
first N routable people (batch-allowlist order) reach push; the rest stop
`dispatch:pilot_cap` and are picked up by the next run. See
`tools/ingest/CLAUDE.md`'s dispatch section for the mechanics.

Gotchas that are not obvious:

- **Dry costs nothing.** The loop calls no vendor (I4); nothing in a dry
  loop writes anything. `loop:refill_failed` / `loop:ingest_failed` /
  `loop:refill_incomplete` stay in `reasons.py` but can no longer fire.
- **Dry E is `sheet + carry`; apply E is `max(sheet, baseline + carry)`.**
  A successful write-back already put the number in the sheet; adding the
  carry on top would double it.
- **A person is counted once per day, not once per batch.** A dry loop
  writes no `sweep_state`, so `pick_accounts` returns the same 25 accounts
  every batch; the loop dedupes by person record id, which is also what
  makes "routed nobody new" a true end-of-supply signal.
