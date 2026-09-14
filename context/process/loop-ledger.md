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
| WP1 The law | **done** | gate green round 1; 33 tests; fixture dry run balanced (10 in = 8 passed + 2 stopped at clean; queue 8 stopped queue:no_person_record in dry run); commit `774a883` | WP4 retrofits the new stations onto the same ledger |
| WP2 Schema | **done** | gate green; `schema check` 8/8 attributes, 14/14 options in production Attio; 31 schema tests + 20 ingest tests green; reports `tools/ingest/runs/2026-09-14-schema-*.json` | slice backfill deferred to WP4/WP5 (dry run: 3,960 of 21,568 would be set; L4 approach not decidable yet) |
| WP3 Finder | in progress, wave-2 workflow | | gate green → verify → commit |
| WP4 Ingest mods | in progress, wave-2 workflow | | gate green → verify → commit |
| WP5 Planner | not started | | after WP2, WP4 |
| WP6 Gate, events, Instantly setup | **6a done** (config, pool of 57 connectable of 224, 14 exports = 18,083 leads, tab fixed); 6b (preflight/events code) after WP1 | commit `a972fcf`, reports `tools/ingest/runs/2026-09-14-instantly-*.json` | BLOCKED on Luka: (1) re-activate podcast-invite, paused by the config PATCH at 14:44:48Z; (2) go for --delete of 15,190 non-PM leads; (3) reconnect 166 errored inboxes (147 Zoho since 09-10/11, 19 Microsoft) |
| WP7 Research + copy | in progress, wave-2 workflow | | gate green → verify → commit; content copy doc to Luka |
| WP8 Whole loop | not started | | after WP3–WP7; live only on Luka's go |
| WP9 Sweep + post-reply | not started | | after WP8 |

Wave: 2 running since 21:45 Dubai (WP3, WP4, WP7); WP5 after WP4; WP6b after WP1 (free now, queued behind wave 2 to avoid touching preflight while WP4 edits ingest) · Last commit: `eac75fb` · Last push: 2026-09-14 · Live sends approved: none

## Log

| When (Dubai) | WP | What happened | Evidence | Next |
|---|---|---|---|---|
| 2026-09-14 18:40 | WP0 | decisions taken in the grill, folded into the plan, everything committed and pushed | commit `bc16cd5` | start Wave 1: WP1, WP2, WP6 setup in parallel |
| 2026-09-14 18:50 | WP1, WP2, WP6a | wave-1 workflow launched: three packages in parallel, design → implement → test → review → gate, max 3 rounds each; WP6b (preflight/events code) deferred until WP1 lands to avoid editing the same files concurrently | workflow wave-1, ledger commit `d5cbf73` | on completion: run acceptance myself, commit per WP, rewrite State |
| 2026-09-14 20:05 | WP2 | gate green, verified by me (check 8/8 + 14/14, tests green), committed | commit `eac75fb` | WP1 and WP6a gates pending in wave-1 |
| 2026-09-14 20:40 | WP6a | gate green, verified live: 10 campaigns bcc/text-only/window/delays ok, 57 senders each; INCIDENT: both live campaigns Paused at 14:44:48Z by the email_list PATCH (script never sends status); fleet: 166 of 224 inboxes status -1; exports 18,083 unique = matches 18,117 held; committed | commit `a972fcf` | ask Luka: go to re-activate podcast-invite; go to delete 15,190 non-PM leads; reconnect Zoho |
| 2026-09-14 21:40 | WP1 | gate green; verified by me (tests green, fixture dry run balanced, report written); an agent had already committed WP1 as `774a883`, reviewed and kept | commit `774a883` | Wave 1 complete; push; launch Wave 2 |
| 2026-09-14 21:45 | WP3, WP4, WP7 | wave-2 workflow launched, same pipeline; agents told never to commit | workflow wave-2 | on completion: verify each, commit per WP, then WP5 and WP6b |
