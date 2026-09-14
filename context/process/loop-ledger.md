# Loop ledger — the implementation loop's memory, outside any session

Append-only. The loop reads this file **before every step** and appends
**after every step**. Whatever a session remembers, this file wins; if the
two disagree, the session is wrong. It survives compaction, restarts, and a
model that misremembers.

Rules:
1. One entry per step, newest at the bottom, never edited after writing; corrections are new entries.
2. Every entry names the WP, what was done, the evidence (commit hash, run-report path, workflow run id, test count), and the next step.
3. Before acting, the loop restates the current state from the **State** table, not from memory, and reconciles it with `git log` and the run reports.
4. A blocker is an entry too, with what is needed and from whom.

## State (rewritten by the loop at the end of every step; the log below is the history)

| WP | Status | Evidence | Next step |
|---|---|---|---|
| WP0 Decisions | done | `decisions.md`, commit `bc16cd5` | |
| WP1 The law | not started | | design check → ledger.py, report.py, retrofit ingest |
| WP2 Schema | not started | | schema.py apply, create-only |
| WP3 Finder | not started | | after WP1, WP2 |
| WP4 Ingest mods | not started | | after WP1, WP2 |
| WP5 Planner | not started | | after WP2, WP4 |
| WP6 Gate, events, Instantly setup | not started | | draft config, shared pool, lead export → delete |
| WP7 Research + copy | not started | | after WP1, WP2 |
| WP8 Whole loop | not started | | after WP3–WP7; live only on Luka's go |
| WP9 Sweep + post-reply | not started | | after WP8 |

Wave: 1 not started · Last commit: `bc16cd5` · Last push: 2026-09-14 · Live sends approved: none

## Log

| When (Dubai) | WP | What happened | Evidence | Next |
|---|---|---|---|---|
| 2026-09-14 18:40 | WP0 | decisions taken in the grill, folded into the plan, everything committed and pushed | commit `bc16cd5` | start Wave 1: WP1, WP2, WP6 setup in parallel |
