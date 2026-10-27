# tools/linkedin known fixes

Covers: the 2026-10-19 bug-hunt fixes, the (b) follow-ups and (c) reopen verb, the 2026-10-09 providerId-resolution and
m-step-delay-direction bugfix write-ups, and the WPU11 review-fix passes (2026-09-19).
Moved verbatim from tools/linkedin/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

## Closed failures parked at `needs_human`, 2026-10-23

- **Symptom:** two invites LinkedIn refused (`errors/cannot_invite_attendee`, `invalid_target`) posted
  `row_needs_human` to #alerts every 30-minute poll pass for a day (64 posts, deleted).
- **Root cause:** `send.record`'s outbox-state ternary ended every non-retry failure at `needs_human`, even a
  certainly-not-delivered `terminate`. The schema's `failed` state was never written. The enrollment was
  already `unreachable`; only the outbox row was left "open". Side effect: the poll's invite classifier
  read the row as an in-flight attempt.
- **Fix:** `CLOSED_NOT_SENT_DISPOSITIONS` (`errors.ts`: terminate, terminate_step, transition) with
  `delivered: "no"` ends `failed`. halt_seat/halt_campaign/defer/indeterminate still go to `needs_human`.
  `row_needs_human` joined `ONCE_A_DAY_KINDS` (one post per row per 24h). Repair verb
  `control:closeNotSentOutbox {by, apply?}` moved the two rows. Tests: `livefix.test.ts` (d), `alerts.test.ts`.
- **Why Better Stack saw nothing:** nothing threw, and the Convex engine is not wired to Better Stack (app
  `linkedin-engine` exists, unwired).

## LinkedIn bug hunt fixes, 2026-10-19 (plan: context/research/linkedin-bug-hunt-2026-10-19.md)

- **S1 invite poll died on a null id.** Unipile returns some sent invitations with
  `invited_user_id: null`; one such row failed `applyInvitations`' validator, so luka-main's
  invite poll failed every run since 10-08 and pendingInvites stayed 0 (S4). `poll.ts`
  `runInvitesPoll` now skips rows with no id. Test: poll.test "S1".
- **S2 invites were never withdrawn.** Nothing moved a row out of `invite_sent`, so the
  21-business-day withdraw was unreachable. `tick.ts` `closeAcceptWindows` flips rows whose
  invite is 7 calendar days old (PRD 12 §5.2 `window_days: 7`) to `accept_window_closed`
  each tick; the recovery scan backfills `withdrawDueAt`, and the withdraw runs as an
  ordinary governed slot (it shares invite slots, `governor.ts`). The two synthetic
  definitions now carry the PRD's accept block (`7 / 21 / late_accept_resumes: true`), and
  `detect.ts` promotes a late accept from `accept_window_closed` to `connected` (dropping the
  withdraw schedule) unless that row's withdraw is in flight. Tests: tick.test "S2",
  detect.test "S2" x2.
- **S3 accept-rate brake was inert.** The governor got `invitations: []` and the seat's
  `acceptRate30d` was written once. `seats.ts` `loadAcceptCohort` reads 30 days of
  observedInvitations (with accept times) into the invite reserve, and `refreshAcceptRate`
  updates the seat on every invite poll. Enforcement is behind `governor.ts`
  `ACCEPT_RATE_ENFORCED` (false: flag `govern:cap_held_low_accept` plus the Slack
  `accept_rate_collapse` alert, worded "flag only"). Tests: governor.test "S3", poll.test
  "S3", tick.test "S3", alerts.test "S3".
- **A1 poll failures never alerted.** The standing sweep now raises `poll_failing` when a
  poll's last 3 actionEvents on a seat all failed. Test: alerts.test "A1".
- **A2 seat alerts never reached Slack.** accept-rate floor, unattended halt, dormancy,
  checkpoint/send-halt, pending 250 and locked now map into the sweep. The sweep re-posts every
  30 minutes (261 seat_disconnected posts so far), so these new kinds post at most once per
  row per 24h (read from delivered alert runs). Tests: alerts.test "A2", "A1/A2".
- **A3 mirror repair was off.** The poll cron passed `{}`; it now passes
  `scheduleMirrors: true`. With a cap of 1, the repair window's oldest row was almost always a
  poll's own actionEvent, so `repairMirrors` now keeps only invite/message/withdraw rows.
  Tests: crons.test "A3", reconcile.test "A3".
- **A4 detection mirror failures were silent.** Accept/reply/withdrawn mirrors have no
  actionEvents id; a failure now schedules `alerts:raise` keyed by the enrollment. Test:
  attio.test "A4".
- **D1 messages poll never completed.** The first poll had no `after` and ended on the
  10 x 20 chat cap, so `lastCompletedAt` never set and every pass re-read 200 chats. The first
  poll starts at now - 14 days; the cap alone still advances the mark (a real read failure
  still holds it). Test: poll.test "D1".
- **D2 old history could stop a sequence.** `resolveReply` and a `human` outbound verdict now
  ignore messages dated before the order. Tests: detect.test "D2" x2 (two fixtures moved
  their order date before m1).
- **D3/D4/D5 joins.** `detect.ts` `findEnrollmentByProviderOnSeat` joins a member's provider id
  on one seat through existing indexes (observedInvitations, then the seat's invite
  actionEvents, which carry `targetProviderId` and the actionKey). The accept join uses it
  before the old cross-seat scan of 200 rows (D4); the messages poll passes the chat's
  `attendee_provider_id`, so a prospect who writes before m1 is attributed (D3) and the join
  no longer depends on the 500-row chatId scan, now only a fallback (D5). No new index: the
  enrollments index cap is PRD §3.3's. Tests: detect.test "D4", poll.test "D3/D5".
- **P7 cancelled showed as unreachable.** `orders.cancel` with `sequence:order_cancelled`
  records `terminalOutcome: "cancelled"`, and ends a still-planned row `never_sent`. The 3
  existing rows are unchanged. Test: orders.test "P7".
- **C1/C2 deferred slots were thrown away.** A slot deferred by the rolling day cap or the 90s
  gap now stays open and re-runs when the oldest send ages out or the gap clears, if before
  today's window close. Tests: tick.test "C1" x2, "C2".
- **C3 messages used invite slots.** A reserved m1/m2/m3 adds one replacement slot 3 minutes
  later, inside today's window. Test: tick.test "C3".
- **C4 cap draw was floored.** 80-100% of dayMax now rounds to nearest (6 draws 5 or 6); 0 stays
  0 and a positive number floors at 1. Test: pacing.test "C4".
- **C5 recovered rows starved.** Invites and withdrawals are walked by age (`nextDueAt`, else
  `orderAcceptedAt`), so the 19 luka orders from 10-09 with no `nextDueAt` go first and are
  backfilled as walked. They are the oldest planned rows, inside the recovery scan's 25, so no
  migration is needed. Test: tick.test "C5".

## LinkedIn engine changes, 2026-10-19 (b): Luka's calls 2 and 3, and P5's verb

- **Send window to 02:00 Dubai (call 3).** Luka: "keep dubai but expand the window, later in
  dubai time". `timezones.ts` `SEAT_SANITY` is now 07:00-26:00 seat-local (420-1560), so a
  Dubai seat reaches 22:00 UTC instead of 19:00. Seats stay on Asia/Dubai. Usable hours per
  US weekday (DST / standard): Eastern 8/8, Central 8/7, Mountain 7/6, Pacific 6/5 (were
  6/5, 5/4, 4/3, 3/2). The 00:00-02:00 tail belongs to the seat day BEFORE it:
  `seatDayKey(now, zone)` is the one mapping from an instant to its seat day, and every
  "today" lookup uses it (plan draw `plan.ts`, governor clock + `nextSeatDayStart` for
  next-day defers, `pacing.nextOpenAfter`, `sequence.dueAt`/`sendableNow`/business-day walk,
  `orders` capacity, `control:status` + `setSeatDailyInvites`, `report`, alerts' day-plan read
  and `day_cap_early` hour). So one plan per seat day, the seat weekday/holiday check is the
  seat day's (Saturday 01:00 Dubai is Friday, active), and each recipient date is still
  checked against its own weekday: nothing on a US Saturday or Sunday. `instantFromLocal`
  takes minutes past 24:00. `assertSanityRange` refuses a range that would overlap the next
  seat day. Caps are rolling 24h/7d, so no day-boundary change there. Poll cooldown seeds and
  the retired ramp date keep the calendar date (no window meaning). Tests: window.test (15),
  timezones.test (the PRD §7.5 table stays asserted on the old 07:00-23:00 range, plus the new
  table).
- **Accept-rate alert held for 300 invites (call 2).** Luka: "no need for now. need to let
  300 requests since then". `ACCEPT_RATE_ENFORCED` stays false. `governor.ts`
  `ACCEPT_RATE_REVIEW_FROM = 2026-10-19 00:00 UTC`, `ACCEPT_RATE_REVIEW_AFTER_INVITES = 300`:
  `alerts.loadStandingFacts` counts each seat's invite actionEvents since then that are
  `machine` + `sent` (1000-row bounded read, capped at 300), and `standingAlerts` drops that
  seat's `accept_rate_collapse` below 300. The rate is still computed, flagged on decisions and
  shown in `control:status` (`alert:accept_rate_floor` stays in its alerts list). Tests:
  alerts.test "2026-10-19 (b)" x2.
- **`control:amendStepText` (for P5 and other approved copy edits).** One unsent step, any text
  change. Needs a named human `by` and a non-empty `approval` (Luka's quoted words). Refuses
  after any outbox row for the step, an ended or terminal enrollment, an empty text, or an invite
  note over the preflight. Recomputes bodyHash, never touches `orderImmutableHash`, logs one
  `runs` row (kind `amend`, approval in the flag detail) plus a console line.
  `amendStepCasing` is unchanged. Tests: amend.test "amendStepText" x7.

## LinkedIn engine changes, 2026-10-19 (c): `control:reopenCancelledInvite`

- **Why.** The bug-hunt cancel (`sequence:order_cancelled`) ended JJ Bistricer and Craig D
  Hanson while their invites were already pending from luka-main. A fresh order cannot replace
  them: it starts `planned`, the invite outbox row is already `sent`, so the slot expires
  `outbox:already_claimed` every tick (and a real resend would 422). Luka (question tool):
  "Build a reopen command".
- **What it does.** One enrollment, by `orderKey`, back to `invite_sent` with its ORIGINAL
  `inviteSentAt`/`invitationId`, so the 7-day accept window (`tick.ts closeAcceptWindows`) and
  the 21-business-day withdraw count from the real invite. Clears `endedAt`, `stopReason`,
  `terminalOutcome`, `terminalReason`, `nextStepId`, `nextDueAt` (an invite_sent row carries
  none). Replaces m1's text and bodyHash; other steps and `orderImmutableHash` are untouched.
  Same row, same `_id`, so the detect.ts provider-id join (observedInvitations actionKey) and the
  S2 window close treat it like any invite_sent row. Logs one `runs` row (kind `reopen`).
- **Refusals.** Non-human `by`, blank approval or text, never invited (no `inviteSentAt`), still
  live, ended for any reason but an operator cancel (state must be `unreachable` with
  `sequence:order_cancelled`; replied/unsubscribed/do-not-contact/withdrawn refused), accept/reply/
  withdraw/m1 timestamps present, another live enrollment for the person (duplicate-profile rule),
  any outbox row for m1/m2/m3/withdraw, an observed invitation that is resolved or accept-confirmed,
  a suppressed or locally held person. Tests: reopen.test (17), including accept-after-reopen ->
  m1 reserved and a 9-day-old reopened invite closing its window from the original date.

## Two live bugs fixed 2026-10-09 (read before touching send.ts / tick.ts)

- **The invite resolves its own provider id.** Nothing upstream stores
  `enrollments.providerId`; the order's `publicIdentifier` is the finder's
  Sales Navigator `ACw…` id (or a vanity slug). Neither works on a classic
  invite, and an `ACw…` id would never match the accept join (relations
  `member_id` is classic). So:
  - `sequence.ts` rule 10 lets an `invite` through without a providerId when
    there is a publicIdentifier; every other step still needs one.
  - `tick.ts` asks the governor about the profile view too (`profile_view`
    caps, 30/day) before reserving such an invite.
  - `send.ts` `run`, after `beginSend` authorises: one
    `GET /users/{publicIdentifier}?notify=false`, then
    `send:storeResolvedProvider` charges a `profile_view` actionEvents row and
    stores the classic `provider_id`, then the invite goes with it.
  - A fetch that yields no classic id (an `ACw…`/`AE…` echo, a 404, a network
    error) never invites: the invite is recorded `failed`, nothing sent, the
    row parked `needs_human` with `sequence:no_provider_id`. Seat-level
    errors keep `halt_seat`.
- **m-step delays read the other way.** `campaigns.steps[].delayAfterDays` is
  the wait AFTER a step (copy_doc: `[invite 0, m1 3, m2 0]`); `nextStepFor`
  wants the wait BEFORE. `sequence.ts` `messageStepsFromCampaignSteps` gives
  each m-step the previous step's number: m1 on the accept, m2 three business
  days after m1. Both `definitionFromCampaign` copies (tick.ts, send.ts) call it.
- Tests: `convex/livefix.test.ts` (both bugs, through the real tick/send path).
- **Same day, review fixes** (`livefix.test.ts` group (c), each fails on the old code):
  - `orders.ts` inserts every order with `nextDueAt: now` (it was undefined "for the
    tick to set", which nothing did: the first live day sent zero invites). The tick's
    recovery scan, now also reading `planned`, stays as a safety net for the 22 rows
    created before; it reads 25 rows across BOTH seats, so it is not a queue.
  - Messages first: a slot walks due m1/m2/m3 rows (read by state, so past the 50-row
    due scan) before any invite or withdrawal. Slots come from the invite number, so a
    fresh accept used to wait behind every older due invite.
  - The last message ends the schedule: `nextStepFor` returns no step when the
    campaign has no next m-step. On the live `[invite, m1, m2]` shape, recording a
    sent m2 used to throw "has no step m3" and roll back (row stuck in m2_sending,
    the seat's lane never cleared).
  - A lane taken over during the invite's profile fetch: `run` records the attempt
    `failed` / `delivered: no` / `retry_once` / `send:begin_refused` instead of
    leaving the event reserved and the outbox sending for the reconciler.


**Third review-fixes pass (2026-09-19), deploy env wiring + slot-mode race
release + bash 3.2:** five confirmed findings fixed. `smoke.py`: (1, high)
`--smoke`'s `EngineClient` was built with no `base_url`, so it fell back to
the unset `ENGINE_URL` env var — not one of PRD §3.7's six declared
variables, never exported by `deploy.sh` — and `_do_request` then built a
relative `urllib.request.Request("/orders", ...)`, raising `ValueError:
unknown url type` before a single HTTP call, so call 2 could never reach
the facade even once the three missing secrets land. Fixed by deriving
`https://<deployment>.convex.site` from the already-resolved `deployment`
(http.ts's `FACADE_ROUTES` mount at that host's root — `/orders`,
`/report/daily`, never `/unipile`, the separate webhook ingress route) and
passing it as `base_url` explicitly — never a new env var. (3, medium)
`run_two_person_dry_slot` caught only `EngineRejected`/`EngineUnknown` per
person, contradicting its own docstring's "one fixture person's outcome
never stops the other's ... never raised past this function" — any other
exception (this same `ValueError`, a `json` error, a bad response shape)
escaped the loop, skipped person 2, and left `run_smoke`'s report with no
`order_outcomes` for the exact failure class A5 exists to catch. Now a
catch-all records a `pipe_ok: false, outcome: "error"` row and the loop
continues. `deploy.sh`: (4, medium) `${arg,,}`/`${prefix,,}` are bash 4+
case-conversion expansions; the shebang resolves to Homebrew bash 5.3 here
but to `/bin/bash` 3.2.57 (the macOS system bash, verified live on this
machine) elsewhere, where they are a syntax error — the production-refusal
scan silently never ran, `--PROD` exiting 1 with "bad substitution" instead
of exit 2 with the G13 refusal message. Replaced with a portable `to_lower()`
(`tr '[:upper:]' '[:lower:]'`) at both sites; `/bin/bash tools/linkedin/
deploy/deploy.sh --PROD` now exits 2 with the refusal text, verified live
under the real system bash. `ops.ts`: (2, high) `raceProbe` mode `slot`
used to force-release a winning round's lane via `clearActiveAttemptIf`
immediately, while `tick:runSlot`'s own scheduled `send:run` was still
asleep in its 400-1500ms jitter — when it woke, `beginSend`'s identity/
fence check ran before the dryRun branch, found the lane already cleared,
and returned `attempt_or_fence_mismatch`; `record` then filed the row
`needs_human`, `noRetry: true`, on a real enrollment for every win raced.
Fixed by waiting (bounded, 8s budget, well past the jitter ceiling) for
`send:run` to release the lane naturally through its own dryRun branch,
falling back to a force release — recorded as a `roundErrors` entry — only
if it never lands. (5, medium) `raceProbe`'s `refuse()` closure hardcoded
`laneCleanOnExit: true` on every refusal, including `probe:seat_lane_
occupied` — raised precisely because the lane is NOT clean — so a refused
run's own evidence JSON claimed the opposite of its own reason. Now read
from the real `activeAttemptId` on the already-fetched seat state. `npx tsc
--noEmit -p tools/linkedin/convex/tsconfig.json` clean; `npx vitest run
--config tools/linkedin/vitest.config.ts crons ops alerts` — 3 files, 61
tests passed (2 new: `laneCleanOnExit` asserted both false on `probe:seat_
lane_occupied` and true on `probe:bad_bounds`); `python3 tools/linkedin/
deploy/test_smoke.py` 19/19; `bash tools/linkedin/deploy/test_deploy.sh`
19/19. `send.test.ts` (9 failing) and `tick.test.ts` (8 failing) are
unchanged, pre-existing regressions from the parallel package's work on
`send.ts`/`tick.ts` in this same tree — confirmed via `git stash` that both
fail identically without this pass's changes applied; neither file is in
this package's `files_allowed`. The mode "slot" winning-round race itself
still cannot be proven by `convex-test` (RACE_NOTES' own caveat: no OCC/
scheduler simulation) — this fix is evidence-backed by reading `beginSend`/
`record`'s real source, not run live, because the three missing PRD §3.7
secrets (`UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL`)
are still absent from `.env` as of this pass. **Open issue for Luka:**
supplying those three secrets is the only way to actually re-run `--smoke`
and `ops:raceProbe {mode:"slot"}` live against `fine-ladybug-452` and prove
both fixes against the real scheduler/jitter, not just against source.

**Same run, review-fixes pass** (`2026-09-19-wpu11-review-fixes-patch.md`):
a review found `crons.ts` had briefly grown a fifth (10-minute) cron that
double-fired the standing-alert sweep against `poll.ts`'s pre-existing
inline call to it — fixed by removing the fifth cron and its wrapper, back
to the original four (`crons.test.ts` pins the count); and `ops.ts`'s
`raceProbe` had three bugs — mode `slot` ignored `repeats` and raced n=1,
mode `slot` hardcoded `laneCleanOnExit: true` without actually releasing the
lane it took, and mode `draw` misread an ineligible seat's legitimate
zero-plan no-op as an atomicity violation — all three fixed (`slotPairs`
array + `probe:slot_pairs_mismatch`, real `probeRelease` after each round,
`probe:seat_not_eligible` pre-check). `npx tsc --noEmit -p
tools/linkedin/convex/tsconfig.json` clean; `npx vitest run --config
tools/linkedin/vitest.config.ts crons ops alerts send` — 5 files, 104 tests
passed (one pre-existing, unrelated `convexTest` scheduled-function warning
in `sendpath.test.ts`, not caused by this pass) — both re-verified again in
this later pass. The PRD-patch note's §3.6 text is corrected to match: PRD
stays "four crons," no edit needed there. Open issue for whoever owns
`decisions.md`: its 2026-09-19 04:22 entry authorized the fifth cron on the
now-disproven premise that the sweep "has no caller."
(Convex addendum pending note 08), setup: `context/process/13-linkedin-engine-setup.md`.

**Second review-fixes pass (2026-09-19), smoke.py + ops.ts race probes:**
six confirmed findings fixed. `smoke.py`: (1, high) `run_two_person_dry_slot`
used to fold every `submit_order` outcome into a free-text ledger `detail`
and always stop `control:dry_run` regardless — nothing read the outcome, so
A1-A3 were true by construction and `--run` could never fail even on a real
`engine:unauthorized` (wrong `ENGINE_FACADE_KEY`). Now each order's outcome
is recorded structurally (`order_outcomes`, `pipe_ok`) and a new A5 gates
`passed` on it — pipe-ok means a real success or the one expected rejection
(`order:malformed`, this smoke's own fixture campaign/seat never being
created on the target deployment); anything else (auth error, conflict,
unresolved/unknown) fails the run. (4, medium) `deploy.sh` stripped the
real `dev:`/`local:` prefix before calling `smoke.py --deployment`, so
`resolve_deployment_pin` always guessed `dev:` — a declared `local:`
deployment was silently re-pinned to a different one in every real `npx`
subprocess. Fixed with a new `--deployment-pin` flag `run_smoke()` now
passes `$RAW_VALUE` through explicitly. (6, medium) `_write_failure_report`
built an early-failure report from an empty `Ledger`, so `balanced: true`
looked identical to a pass; now folds the failure in via `ledger_errors` so
`balanced: false` on every early-exit path. `ops.ts`: (2, high) `raceProbe`
mode `draw` shared one try/catch across the draw and its teardown, so an
OCC conflict (or any throw) skipped `probeResetDay` and left a real plan
behind — every following round then read that leftover as `plans: 0` and
recorded up to `repeats - 1` spurious atomicity violations. The draw and
its teardown are now separate try/catches, teardown runs unconditionally,
and a teardown that itself fails stops the loop rather than racing a
contaminated seat-day further. (3, medium) mode `slot` had no structured
violation channel — a double reserve (`reservedCount === 2`, the exact
failure this probe exists to catch) only ever showed up as a free-text
`roundErrors` string while `slotConclusive` could still read `true`; added
a structured `slotViolations` array and `slotConclusive` now requires it
empty. (5, medium) mode `slot` never checked a supplied slot's own `seatId`
against the probe's resolved seat before racing it — `tick:runSlot`
resolves its seat from the slot itself, so a mismatched pair would reserve
on a DIFFERENT seat while this probe's release/teardown targets only its
own. New `probeSlotSeats` query + `probe:slot_seat_mismatch` refusal, added
to `PROBE_REFUSALS`, checked before anything races. `npx tsc --noEmit -p
tools/linkedin/convex/tsconfig.json` clean; `npx vitest run --config
tools/linkedin/vitest.config.ts crons ops alerts send` — 5 files, 107 tests
passed (three new: `probe:slot_seat_mismatch`, `probe:seat_not_eligible` on
mode `draw`, a clean multi-round `draw` teardown proof; same one
pre-existing `sendpath.test.ts` warning, unrelated); `python3
tools/linkedin/deploy/test_smoke.py` 19/19 and `bash
tools/linkedin/deploy/test_deploy.sh` 19/19, both up from their prior
counts with new cases for A5, `--deployment-pin`, and the failure-report
shape. The four already-committed `2026-09-19-wpu11-smoke*.json` reports
were left as-is — they are the honest record of what the OLD code actually
produced at the time, not rewritten to match the fix.
