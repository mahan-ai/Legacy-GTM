# Review-fix patch, written 2026-09-19

Fixes for four confirmed WPU11 review findings (two high on `crons.ts`, two
high + one medium on `ops.ts`). Scope for this pass: `tools/linkedin/deploy/`,
`convex/ops.ts`, `tools/linkedin/runs/`, `tools/linkedin/CLAUDE.md`,
`tools/README.md`, `convex/crons.ts`, `convex/crons.test.ts` — same list as
the rest of WPU11. `convex/ops.test.ts`, `convex/poll.ts` and `convex/alerts.ts`
are **not** in that list and were not touched; two of the five findings below
land partly as open issues for exactly that reason.

No probe was actually run against `fine-ladybug-452` in this pass — per
`tools/linkedin/CLAUDE.md`'s own status line, the deployment is still
pre-flight-blocked on three missing `.env` variables
(`UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL`), so
`2026-09-19-wpu11-q19-race.json` stays INCONCLUSIVE exactly as it already
reads. This patch fixes the *code* the next real run will exercise.

## Finding 1 + 2 (both high) — `crons.ts` double-wired the standing-alert sweep

**Confirmed as described.** `poll.ts`'s "poll unipile" pass has called
`alerts.runStandingAlertsSweep` inline every 30 minutes since WPU10 —
`alerts.ts`'s own header explains that call was added *specifically because*
no fifth cron existed. WPU11 then added a fifth `crons.interval(..., {
minutes: 10 })` on decisions.md 2026-09-19 04:22's premise that the sweep
"has no caller," which was already false. Net effect before this fix: every
standing condition (disconnected seat, day-cap hit, stuck-sending row,
needs_human row) fired through BOTH paths, with `runStandingAlertsSweep`
itself applying no dedupe or per-rowId cooldown — a violation of the accepted
MVP bound in decisions.md 2026-09-18 19:53 ("at most two Slack lines per
event").

**Fix applied:** the fifth cron and its clock-reading wrapper action are
removed from `crons.ts` (back to the original four: draw day plans, poll
unipile, sweep expired, daily report). Standing alerts keep firing exactly as
WPU10 shipped them — inline, once per "poll unipile" pass, no separate
scheduled-job cost. `crons.test.ts` is updated to assert four registrations
and the absence of the sweep wiring. `poll.ts`/`alerts.ts` were not touched
(outside this unit's file list) — nothing there needed to change once the
duplicate caller was removed.

**Open issue (Luka, or whoever owns these files):**
- `context/process/decisions.md` 2026-09-19 04:22 authorized the fifth cron
  on a false premise and should be corrected or annotated as superseded.
- `context/process/12-linkedin-engine-prd.md` §3.6 was patched (via
  `2026-09-19-wpu11-prd-11.2-patch.md`, written by an earlier WPU11 unit
  because that PRD file is outside every WPU11 unit's allowed-file list) to
  say "five crons." That patch note is now **wrong** given this fix and
  should not be applied — §3.6 should stay "four crons," matching what is
  actually in `crons.ts`.

## Finding 3 (high) — `raceProbe` mode "slot" ignored `repeats`

**Confirmed as described.** The branch ran exactly one `tick:runSlot` race
regardless of `args.repeats`, and echoed the requested count back verbatim —
a committed "repeats: 50" result would have proven the atomicity claim on
n=1.

**Fix applied:** `raceProbe`'s args changed `slotIdA`/`slotIdB` (a single
optional pair) to `slotPairs` (an array of `{slotIdA, slotIdB}`). A slot is
single-use — `tick:runSlot` consumes it on a win — so honoring `repeats` for
real requires one distinct open pair per round; the caller now supplies
exactly `repeats` pairs (drawn from a real day plan on the dev deployment) or
the probe refuses with a new closed code, `probe:slot_pairs_mismatch`, rather
than silently racing fewer rounds than requested. The returned `repeats`
field now reports the number of pairs actually raced, `slotStops` aggregates
across every round, and `slotConclusive` is true only when every round was
individually conclusive (at least one call actually reserved) — a mix of
conclusive/inconclusive rounds is reported honestly via a note with the exact
count, never rounded up to "proven."

**Operational consequence, not this unit's call:** WPU11's live run must now
draw enough real slots to hand the probe `repeats` pairs (50, per PRD §11.2
Q19's method) instead of two. `ops.test.ts` (outside this unit's file list)
has no test exercising a real slot race today — its one "mode: slot" test
passes no ids at all and is unaffected by this change (still hits the
same-code "no pairs given" refusal). `npx tsc --noEmit` and the full
`convex/*.test.ts` suite were re-run clean after this change (104 passed).

## Finding 4 (high) — mode "slot" hardcoded `laneCleanOnExit: true` and left the lane held

**Confirmed as described.** A winning `tick:runSlot` genuinely occupies the
seat's lane (`activeAttemptId` etc.), charges a real cost, claims a real
outbox row, and schedules `send:run` — none of that is undone by the time the
probe returned, yet both return paths reported `laneCleanOnExit: true`
unconditionally.

**Fix applied (combined with the loop above, since both live in the same
branch):** after each round, the winner's real `attemptId` is force-released
through `clearActiveAttemptIf` (via the existing `probeRelease` mutation —
the one function in the codebase that frees a lane, never hand-rolled),
rather than waiting on `send:run`'s own async, dryRun-gated cleanup. This
also makes the next round in the same `repeats` loop possible at all — an
unreleased lane would otherwise refuse every subsequent round's
`tick:runSlot` calls with `outbox:seat_attempt_in_flight`. `laneCleanOnExit`
in the result is now read back from the seat's actual final state, matching
the pattern the "lane" mode branch already used. A `try/finally` drains any
attempt this loop claimed and never confirmed released, same shape as the
lane-mode loop's own cleanup. The result's `notes` now say explicitly how
many rounds produced a genuine reservation (real actionEvents charge, claimed
outbox row, a scheduled dryRun-gated `send:run` — dryRun means that scheduled
run authorizes nothing and calls no Unipile endpoint) so a human reading the
result knows real state was touched, not just that the lane ended up clean.

## Finding 5 (medium) — mode "draw" miscounted ineligible-seat no-ops as violations

**Confirmed as described.** `plan.ts`'s `drawDayForSeat` returns null for
BOTH racers — no insert — when the seat's `governState` is
provisioning/halted/retired, or it is paused, or it is Unipile-locked;
`raceProbe`'s guards never checked seat eligibility, so every round on an
ineligible seat (e.g. a freshly-deployed seat still `provisioning`) recorded
`{round, plans: 0}` in `draw.violations` — a total-failure read on an
invariant that was never actually exercised.

**Fix applied:** `probeSeatState` now also returns `seatGovernState`,
`seatPaused`, `seatIsLocked`. Mode "draw" checks these up front (mirroring
`drawDayForSeat`'s own three-part gate exactly) and refuses with a new closed
code, `probe:seat_not_eligible`, before running any rounds, rather than
running the rounds and misreading their `plansCreated: 0` results. `plans: 0`
(nothing drawn, seat ineligible — now caught before the loop) and `plans: 2`
(the real double-insert this probe exists to catch) can no longer collide in
the `draw.violations` list.

## Tests re-run

`npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` — clean.
`npx vitest run --config tools/linkedin/vitest.config.ts crons ops alerts send`
— 5 files, 104 tests, all passed (one pre-existing, unrelated
`convexTest` scheduled-function warning in `sendpath.test.ts`, reproduced
identically on `main` before this patch — not caused by anything touched
here).
