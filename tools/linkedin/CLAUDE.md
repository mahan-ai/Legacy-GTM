# tools/linkedin — Nairon's LinkedIn engine on Unipile (Convex runtime)

**DEPLOYED FOR THE FIRST TIME, 2026-09-19 (WPU11 execution pass).** The
engine's functions are live on the DEV deployment `fine-ladybug-452` and
nowhere else. 105 functions pushed (94 Convex functions across 15 modules +
11 HTTP routes), all six PRD §3.7 variables set on the deployment, four crons
running. `./tools/linkedin/deploy/deploy.sh --deploy` did the whole thing;
`npx convex codegen` was run separately afterwards (deploy.sh disables codegen
on purpose) and `_generated/api.d.ts` is no longer stale — every module,
`ops.js` included, is listed, so the `makeFunctionReference`-by-name pattern
those files use is now belt-and-braces rather than load-bearing.

**What was proven live, with reports under `runs/`:**
- **Q19, CONCLUSIVE** (`2026-09-19-wpu11-q19-race-live.json`). Lane race: 50
  rounds, 100 concurrent claims, exactly one allow per round, 50 refusals ALL
  `outbox:seat_attempt_in_flight`, zero violations, zero round errors, lane
  clean on exit. F1 suspended-attempt branch: the second reservation refused
  and wrote NOTHING (activeAttemptId, state, fence, attemptsStarted,
  attemptsResolved all unchanged), and resolving the first freed the lane
  exactly once. Draw race: 50 rounds, 50 plans, exactly one per round, zero
  violations. Re-run identically as the acceptance command afterwards.
- **Q20, CONCLUSIVE, and the published metric is broken**
  (`2026-09-19-wpu11-q20-lateness-live.json`). `_scheduled_functions.
  completedTime` on this deployment lags to the PREVIOUS job's timestamp, so
  `ops:latenessMeasure`'s `completedTime - scheduledTime` converges to MINUS
  ONE inter-job interval — reproduced at -36000 ms (36 s spacing) and -9000 ms
  (9 s spacing). The real answer comes from the deployment's own function log
  (`npx convex logs --history N --success --jsonl`, filter `ops:probeTick`
  Completion): **p50 18 ms, p90 45 ms, p99 52 ms, max 52 ms**, every sample in
  the [0, 1 s) bucket. `latenessMeasure` was NOT rewritten to hide the
  artifact; `LATENESS_NOTES` and its header now carry the finding.
  Consequence for review F14: scheduler jitter is three to four orders of
  magnitude inside the 90-second write gap, so nothing here justifies
  cross-seat de-collision.
- **Env-removal, CONCLUSIVE, both directions** (`…-env-removal.json`). A
  declared variable CANNOT be removed from the deployment at all — `npx convex
  env remove ATTIO_API_KEY` returns `400 RequiredEnvironmentVariable`. An
  UNDECLARED variable set/removed on the same deployment proves the refusal is
  specific to the declaration. And a push whose app definition declares a
  variable the deployment lacks fails with `400 MissingEnvironmentVariables`
  and ships nothing.
- **Smoke, PASSED twice** (`…-smoke-10.json`, `…-smoke-11.json`). A1-A5 all
  true; `select` arrived 2 = passed 0 + stopped 2 `control:dry_run`; both
  fixture orders answered `order:malformed` (not `engine:unauthorized`), which
  is what proves `ENGINE_FACADE_KEY` matches on both sides of the facade.
- **Webhook Ms7g registered** (`…-webhook.json`). ONE v1 webhook, source
  `messaging`, `account_ids` scoped to the throwaway seat alone, header
  `x-nairon-webhook-secret`, pointing at
  `https://fine-ladybug-452.convex.site/unipile`. **No real delivery has
  arrived, so nothing is pinned** — `fixtures/unipile/real/webhook_delivery_*`
  stays empty. The ingress itself was proven with five synthetic POSTs (no
  Unipile, no LinkedIn action): 401 without the header, 401 on a wrong
  same-length secret, 202 on the shape `http.ts` expects, 200 on a replay
  (deduped), and **400 on the envelope Unipile v1 actually documents
  (`{event_id, event, account_id}`)**. `wpu3c:unpinned_shape` is now a
  MEASURED risk: if v1 delivers its own spelling, every delivery 400s and
  polling carries the load (invariant I16).
  **Superseded by WPU15 (commit 88f52e6, NOT DEPLOYED):** `http.ts` now
  parses the flat v1 delivery Unipile's v1 pages document (`event`,
  `account_id`, fields at the top level, dedupe key
  `<event>:<account_id>:<natural id>`), and answers 200 for every
  authenticated delivery with the outcome in the body (only a bad secret
  is 401). The envelope is parsed but still **unpinned**: no real delivery
  has arrived yet, so the first one goes under
  `fixtures/unipile/real/webhook_delivery_*` and gets checked against the
  parser before anyone trusts it. v1 `message_received` carries no
  `message_type`, so the webhook stores a prospect's reply `unresolved`;
  since WPU15b the messages poll resolves any stored row detection has not
  settled (`poll.ts` `applyMessages`), whoever stored it first.
- **Backup, PASSED** (`…-backup-live.json`). Snapshot outside git, mode 600 in
  a 700 directory, retained 1 of 8, no export artefact anywhere in the repo.
  **The `messages` table is EMPTY**, so the "no body text in the repo" half is
  proven only in mechanism, not on real content.

**Two defects found live and fixed in this package's own files:**
1. `deploy.sh --backup` died on a same-day re-run — `npx convex export --path`
   refuses an existing path, AFTER taking the server-side snapshot, so the
   operator burned an export and got no file. `run_backup` now stages the
   export in a hidden `$dir/.staging-$$` and moves it into place; the
   `YYYY-MM-DD-<deployment>.zip` name `prune_backups` sorts on is unchanged,
   a half-finished download can no longer land at the real path, and a failed
   export exits 4 leaving any existing snapshot untouched. `test_deploy.sh`
   case 14 is new and pins it (20 passed, 0 failed).
2. `ops.ts` now documents the `completedTime` artifact above.

**One constraint deviation, contained and reported**
(`…-poll-cron-unipile-reads.json`). Deploying starts the crons. With a seeded
seat at `governState: "active"`, the 04:14:41Z "poll unipile" pass made real
Unipile GETs with a synthetic account id. **The global pause did NOT stop it:
governor.ts group 1 returns early for READ actions before the kill-switch
check — "reads keep running under a pause and under a halt" (PRD §2.4, I10).**
No LinkedIn action, no real account named, and the pass stopped at
`sequence:seat_disconnected` before any relations/invites/messages walk. Fixed
by re-importing the seat as `governState: "provisioning"`, which halts at
`govern:seat_not_live` ahead of the read branch; verified on the next pass
(govern arrived 3, passed 0, three × `govern:seat_not_live`). **Carry this into
stage 0: a global pause is not a Unipile mute.**

**State left on `fine-ladybug-452`:** `control.dryRun` true, `control.paused`
true, one SYNTHETIC seat `wpu11-probe-seat` (governState `provisioning`,
unipileAccountId `SYNTHETIC-NOT-A-REAL-UNIPILE-ACCOUNT`), one synthetic
webhookReceipt, `messages` empty. **Delete that seat before a real seat is
created here** — `ops:probeSeatState` auto-resolves only when EXACTLY ONE seat
exists, so a second one makes `npx convex run ops:raceProbe '{"repeats":50}'`
refuse `probe:seat_unknown` until a `seatId` is passed explicitly. There is no
shipped function that inserts a `seats` row anywhere in the codebase; this one
went in with `npx convex import --table seats`. **Superseded by WPU17 (not
deployed yet):** `control:registerSeat` now inserts a seat, and the order is
register the throwaway, re-bind the campaigns, then remove the probe seat
(see "Seat onboarding (WPU17)" below). `ops:raceProbe` now refuses any seat
bound to a real Unipile account (`probe:seat_not_synthetic`), so once the probe
seat is gone it can no longer auto-resolve onto the throwaway.

**Stale acceptance line, for whoever owns `wp-specs.json`:** WPU11's
acceptance command `npx convex run control:status` cannot pass as written —
`control:status` requires `now` (a query must not read the wall clock). It
should read `npx convex run control:status '{"now":<epoch ms>}'`. The function
is correct; `smoke.py` already calls it properly.

**Still failing, NOT ours:** `convex/send.test.ts` (9) and `convex/tick.test.ts`
(8) — 17 failures, 1032 passing. Re-proved pre-existing this pass by reverting
the one TypeScript-visible change (`_generated/api.d.ts`) and getting the
identical 17.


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

**Rerun 2026-09-19 (WPU11, session 3, test-writer-and-runner pass):** same
blocker, now confirmed literal. All FIXTURES REQUIRED for this pass were
already present (test_smoke.py's `FIXTURE_PERSON_IDS`/success/refusal/
unbalanced fixtures, test_deploy.sh cases 10-12, ops.ts's `mode:"draw"`
today+365-day fixture, and the crons.test.ts case 6/7 functional-sweep
coverage — which already lives in `alerts.test.ts`'s own
`sweepStandingAlerts — end-to-end wiring` block); nothing was added or
edited in this pass. The brief's own re-ask to wire a fifth cron for the
standing-alert sweep was declined again — that cron was a confirmed defect
removed earlier today (see this file's next section) and re-adding it would
reintroduce double-firing. `npx tsc` clean; `test_smoke.py` 19/19;
`test_deploy.sh` 19/19; `crons`/`ops`/`alerts` vitest suites green, but
**`send.test.ts` now fails 9 tests + 1 unhandled `convexTest` rejection**
(outside this package's file list — a regression from the parallel package
in the same tree, flagged for whoever owns `send.ts`). Live: `control:status`,
`ops:raceProbe` and `ops:latenessProbe` all return the identical real
server error `Could not find function for '<name>'. ... No functions
found.` against `fine-ladybug-452` — the deployment has zero code pushed,
not merely a gated `--deploy`. Q19/Q20 stay INCONCLUSIVE; no attempt was
made to guess the three missing secrets or bypass `deploy.sh`'s gate.
`python3 -m tools.linkedin.test_daily` passes (10 checks, offline). Full
account: `tools/linkedin/runs/2026-09-19-wpu11-rerun-2.md`.

Status 2026-09-19 09:17: built and green through WPU11 (1049 vitest across 26 files, tsc clean, Python suites green); running on the dev deployment fine-ladybug-452 (105 functions, four crons, smoke and probes green, one webhook registered, envelope still unpinned; WPU15 since parses the v1 envelope, still awaiting a first real delivery to pin); WPU10b dry day parked on setup items, WPU13 restore rehearsal parked on the usage budget; nothing on production; stage 0 not started. Hand-off: context/process/loop-ledger.md 2026-09-19.
found 3 of the 6 PRD §3.7 variables absent from `.env`
(`UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL`), so per
the unit's own instruction the run stopped and executed only the steps that
do not need a deploy: `deploy.sh` plan mode and its `--deploy` refusal (both
confirmed pre-npx-call, `npx convex env list` reads empty on
`fine-ladybug-452`, `_generated/` untouched, and plan mode now shows the
correct `npx convex dev --once` push — U1 landed the target-bug fix mid-run),
the real (failing) `--smoke` run, real (failing) `ops:raceProbe`/
`ops:latenessProbe` calls, a real `npx convex deployment token create`/
`delete` round-trip that settles Q22 independent of the blocker, and — also
independent of the blocker — a real `deploy.sh --backup` (snapshot landed
outside git, mode 600/700, retained 1) and `deploy.sh --release-pause`
(correctly printed the manual resume command rather than running it, no
restore marker set). **Q19 and Q20 are INCONCLUSIVE, not answered — nothing
was deployed to race or measure against.** Reports:
`tools/linkedin/runs/2026-09-19-wpu11-{deploy,smoke,q19-race,q20-lateness}.json`,
`…-q22-deploy-key.md`. WPU1–WPU10 remain built and green offline (incl. 3b
live contract validation, 3c v1 transport, 4i/4f send-path integration, 11a
deploy tooling). Nothing is on production. Resume order: Luka supplies the
three missing variables, then re-run Steps 1, 2, 3, 4, 5 for real (6 and 7
are done).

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

## Layout

- Convex functions live here in `convex/` because the repo root `convex.json` sets
  `"functions": "tools/linkedin/convex/"` (repo rule: one directory per tool). Run every
  `npx convex …` command from the repo root, where `package.json` and `convex.json` are.
- `convex/_generated/` is committed (types the code imports).
- Dev deployment: `fine-ladybug-452` (team Nairon, project gtm-hub, US East), recorded in the
  git-ignored `.env.local` as `CONVEX_DEPLOYMENT`, `CONVEX_URL`, `CONVEX_SITE_URL`.
  Production is a separate deployment reached with `CONVEX_DEPLOY_KEY` in `.env`.
- Python side (facade, tests, run reports) arrives with the work packages WPU1–WPU12.

## Rules

- Dry run is the default; no LinkedIn action without the governor's decision record.
- Secrets only in `.env` / `.env.local` and the Convex deployment's environment variables.
- Reports under `runs/`, committed; every run balances under the ledger law (`tools/CLAUDE.md`).
- **Slack alerts go through the Nairon Slack app (WPU16, decisions.md 2026-09-24), never an incoming webhook.** Two declared variables: `SLACK_BOT_TOKEN` (the app's bot token, a secret: never logged, printed, returned or written to a run document; it rides only in the `Authorization: Bearer` header) and `SLACK_ALERTS_CHANNEL` (the `#alerts` channel id). `alerts.ts` `postSlack` and `daily.py` `notify_slack` both `POST https://slack.com/api/chat.postMessage` with `{channel, text}`. Delivery is the response BODY's `ok` (Slack answers HTTP 200 with `ok:false` on `not_in_channel`, `channel_not_found`, `invalid_auth`), never the HTTP status; a 429 is recorded undelivered with its Retry-After and never retried inside the action. An undelivered alert's runId carries the error: `alert:<kind>:<rowId>:<at>#<error>[;retry_after=<n>s]` (no schema field for it yet), and `report:daily` lists it under `alerts.undelivered`. The bot must be invited to the channel or every post answers `not_in_channel`. Switching a deployment: set the two new variables, deploy, then `npx convex env remove SLACK_WEBHOOK_URL --deployment <name>` (it cannot be removed while live code still declares it), then `npx convex codegen` so `_generated/server.d.ts` lists the new pair.

## Commands

Every `npx` command below runs from the **repo root**, where `package.json`
and `convex.json` live — never from inside `tools/linkedin/`.

- `npx vitest run --config tools/linkedin/vitest.config.ts governor` — the governor test suite
- `npx vitest run --config tools/linkedin/vitest.config.ts pacing` — the pacing/day-plan test suite
- `npx vitest run --config tools/linkedin/vitest.config.ts timezones` — the timezone lookup and feasibility test suite
- `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` — typecheck every Convex function under `convex/`
- `python3 -m tools.linkedin.test_reasons` — mirror test, `reasons.py` against `convex/reasons.ts`
- `python3 -m tools.linkedin.test_timezones` — mirror test, `timezones.py` against `convex/timezones.ts`
- `./tools/linkedin/deploy/deploy.sh` — plan only (default), prints the seven declared variables' presence (WPU16: `SLACK_BOT_TOKEN` and `SLACK_ALERTS_CHANNEL` replace `SLACK_WEBHOOK_URL`), the target deployment and the manual removal command for the retired `SLACK_WEBHOOK_URL`, no `npx` call
- `./tools/linkedin/deploy/deploy.sh --deploy` — pushes the seven declared variables and runs the dev push against `fine-ladybug-452`; refuses before any `npx` call if any variable is missing
- `./tools/linkedin/deploy/deploy.sh --dev --smoke` (or `--smoke` alone) — `npx convex run control:status` plus a dry-run two-person slot through the facade; writes `tools/linkedin/runs/<date>-wpu11-smoke.json` whether it passes or fails
- `./tools/linkedin/deploy/deploy.sh --backup` — weekly `npx convex export`, written to `$HOME/backups/linkedin-engine/` (mode 600 in a 700 dir), 8 snapshots retained, oldest deleted on write; never touches git
- `./tools/linkedin/deploy/deploy.sh --release-pause` — guard only, never an operator: refuses (exit 3) while `ENGINE_RESTORED_FROM_SNAPSHOT` is set, otherwise prints (never runs) the manual `control:resume` command
- `./tools/linkedin/deploy/deploy.sh --mark-restored` — stamps the restore marker; only WPU13's rehearsal calls this

## Seat onboarding (WPU17)

Three operator verbs in `convex/control.ts`, internal only (the facade can
never create a seat, PRD §4 F9). Run from the repo root against the dev
deployment `.env.local` names, after the deploy that ships them. `by` must name
the human whose decision authorises the act (`requireNamedHuman` refuses
`agent`, `engine`, `swarm`, `system` and empty); for tonight that is Luka's go
of 2026-09-24 17:53. **Run them in this order**: the removal refuses while any
campaign still points at the probe seat.

1. **Register the throwaway.** Reads `GET /accounts/{id}` live first: the
   account must exist, every `sources[].status` must be `OK`, and
   `connection_params.im.publicIdentifier` must equal the pinned identifier
   (`seats.ts` `PINNED_PUBLIC_IDENTIFIERS`, the code copy of decisions.md
   2026-09-18 09:49). Any failure returns its code and writes nothing. Then it
   inserts the seat in `provisioning` and moves it through `completeConnect`
   to `ramping` stage 1, the state the governor lets act. Caps default to PRD
   §2.3 (invites 16/day, 80/week; messages 25; profile views 30), human
   reserve 0, Mon to Fri. Idempotent on the Unipile account id: a re-run
   answers `registered: true, reason: "seat:already_registered"` and changes
   nothing.

   ```
   npx convex run control:registerSeat '{"unipileAccountId":"k199MovCTDSyNl5P-wajbQ","publicIdentifier":"mahan-javaheri-b70430173","seatId":"mahan-throwaway","owner":"mahan","timezone":"Asia/Dubai","by":"luka"}'
   ```

   Expect `registered: true`, `reason: null`, steps `verify`, `create`,
   `connect` all passed, `seat.governState: "ramping"`, `rampStage: 1`,
   `verification.proxyCountry: "ae"`. Orders for this seat carry
   `seatId: "mahan-throwaway"`. From here the poll cron reads the account
   (allowed by Luka's 17:53 go) and webhook Ms7g's deliveries match a seat.
2. **Re-bind the four draft campaigns.** Moves every campaign bound to the
   probe seat; only `seatId`, `updatedAt` and `updatedBy` change, the
   campaign ids stay. Enrollments keep their own seat. A re-run stops each
   campaign `seat:campaign_already_bound` and changes nothing.

   ```
   npx convex run control:rebindCampaigns '{"fromSeatId":"wpu11-probe-seat","toSeatId":"mahan-throwaway","by":"luka"}'
   ```

   Expect `rebound` to list `li-podcast-l4-owner-no-note`,
   `li-mentorship-l4-owner-no-note`, `li-sales-l3-ops-no-note`,
   `li-content-l2-manager-no-note`. The facade's `PUT /campaigns/{id}` also
   moves a binding (same id, `orders:campaignUpsert` patches `seatId`), so any
   later PUT of these rows must carry `seatId: "mahan-throwaway"`, or it
   re-binds them to the probe seat (or answers 400 once that seat is gone).
3. **Remove the synthetic probe seat.** Refuses unless the seat's account id
   carries the `SYNTHETIC-` marker, no campaign points at it, it is not
   halted, and Unipile answers **404** for its account (a 200 is
   `seat:real_account`, anything else `seat:account_unreadable`; nothing is
   written on any refusal). Then it retires the seat, deletes every row keyed
   to it (slots, cancelling any pending slot job, day plans, decisions,
   outbox, action events, observed invitations, enrollments, messages, its
   control rows) and the seat itself. `runs` rows stay: they are the ledger
   (90-day expiry). A run that stops half way leaves the seat `retired`;
   re-running continues.

   ```
   npx convex run control:removeSyntheticSeat '{"seatId":"wpu11-probe-seat","by":"luka"}'
   ```

   Expect `removed: true`, steps `verify`, `retire`, `purge`, `delete`, and
   `purged` counting what went (mostly `decisions` from the poll passes).

Every step that writes is one `runs` document, kind `seat`, with one balanced
`seat` stage row; its stop codes are `SEAT_STOPS` in `reasons.py` (source)
and `convex/reasons.ts` (mirror). Only a pinned throwaway is adopted this way:
a daily driver goes through `control:connectSeat` and its handoff gate.

## Module map

- `convex/governor.ts` — the root of trust: `decide(seat, actionType, now, windows, control)` behind the `peek`/`reserve` entry points, the six gate groups, the three verdicts
- `convex/pacing.ts` — the day-plan draw (drawn cap, jittered window, slots, min-gap sweep) and the rolling budget sums the governor reads
- `convex/timezones.ts` — mirror of `timezones.py`: the state-to-IANA lookup and the timezone feasibility check
- `convex/reasons.ts` — mirror of `reasons.py`: the closed reason and flag vocabulary every ledger stop cites

## Live contract facts (WPU3b, runs 2026-09-18: part A, 23 and 30)

Settled against the live DSN with the throwaway seat connected
(`tools/linkedin/runs/2026-09-18-wpu3b-30.json` is the authority; the 21
sanitised responses live in `fixtures/unipile/real/`). Applied to the probe
(`probe/http.py`); being applied to `convex/unipile.ts` by WPU3c:

- **We are a Unipile v1 tenant. v2 is a different API we cannot reach.** v1:
  base `UNIPILE_DSN + /api/v1`, header `X-API-KEY`, and the account is chosen
  with `account_id` as a QUERY param on GET/DELETE and a BODY field on POST.
  v2: base `https://api.unipile.com/v2/{account_id}/…`, its own organisation
  and key, beta; our key gets `401 api/invalid_credentials` there. Any
  account-in-path route on our DSN (`/api/v1/{account_id}/users/…`) 404s with
  a bare Nest "Cannot GET" (run 23). The earlier note that "v2 is only a docs
  label" was wrong: it was inferred from `/accounts`, `/webhooks` and `/chats`,
  which exist in both versions. Decision: `context/process/decisions.md`
  2026-09-18 13:43.
- **v1 route table** (each verified against developer.unipile.com/reference,
  all answered live in run 30): `GET /users/{identifier}?account_id` (profile,
  carries `provider_id` and `member_urn`), `GET /users/relations?account_id&limit&cursor`
  (the `cursor` is a string), `GET /users/invite/sent?account_id&limit&cursor`
  (v1 flat `InvitationSent` items: `id`, `invited_user_id`, `invited_user_public_id`,
  `parsed_datetime`; the page carries a `cursor`, PRD Q7 = yes), `POST /users/invite`
  JSON `{account_id, provider_id, message?}` → **HTTP 201** `UserInvitationSent`
  with no `usage` field on a first send (Q5 open), `DELETE /users/invite/sent/{id}?account_id`,
  `GET /chats?account_id`, `GET /chats/{chat_id}/messages` (`is_sender` is an
  int, not a bool), `POST /chats` multipart `{account_id, attendees_ids, text}`
  (422 `Recipient cannot be reached` until the recipient is first degree),
  `POST /chats/{chat_id}/messages` multipart `{text}`, `GET /accounts`,
  `GET /accounts/{id}` (no `status`, `is_locked`, `auto_proxy_country` or
  `metadata` on the live body), `GET /webhooks`, `POST /hosted/accounts/link`.
  There is no v1 webhook delivery log (`/webhooks/conversations/` is v2 only).
- **v1 webhooks are not HMAC-signed.** Ingress verifies a shared-secret header
  we set on the webhook registration (WPU3c); polling stays the source of truth.
- **Prefix is `/api/v1`.** Single source of truth: `API_PREFIX` in `unipile.ts`.
- **The DSN already carries its scheme.** `UNIPILE_DSN` in `.env` is
  `https://host:port`, not bare `host:port` — build the base URL through
  `normalizeBaseUrl()`, never by prepending `https://` yourself, or you get
  `https://https://…`.
- **Pagination envelope is `{object, items, cursor}`**, not `data`/`next_cursor`.
  `/accounts` additionally carries `total_count` and `status_counts`, which
  `Page<T>` models as `totalCount`/`statusCounts` (null on every other route).
- **`/chats` does not validate `account_id`** — a dead or bogus id still 200s
  with an empty list. `/accounts/{id}` does 404 properly on the same id. Never
  infer seat presence/absence from an empty `listChats` page alone; confirm
  via `getAccount` first. See the pitfall comment on `listChats` in `unipile.ts`.
- **`createHostedAuthLink()`** (new WPU3 method) posts to
  `/api/v1/hosted/accounts/link` and returns `{object: "HostedAuthUrl", url}`.
  That `url` is a bearer-token secret on par with `apiKey` — never log it, and
  any run report built from its result must redact it before writing anywhere.

## Gotchas

- `reasons.py` and `timezones.py` are the source and the `.ts` files are mirrors — the `.py` changes first and the mirror test fails until the `.ts` matches.
- `governor.ts` and `pacing.ts` import nothing from `_generated` and never touch `ctx`, `Date.now()` or `env`, which is what makes a simulated week a loop rather than a timer.
- There are no day buckets and no midnight reset — the 24-hour and 7-day windows are true rolling sums off `chargeAt`, and an unresolved row never ages out.
- There is no cross-seat slot de-collision and adding one is a defect (review F14).
- The governor is deliberately not `@convex-dev/rate-limiter`, and PRD §3.4 records why.
- **`npx convex deploy` targets PRODUCTION.** The dev push against
  `fine-ladybug-452` is `npx convex dev --once` (there is no
  `CONVEX_DEPLOY_KEY` in `.env` for it to authenticate as anything else —
  G13). Never run a bare `npx convex deploy` from this repo's tooling.
- **`_generated/api.d.ts` is stale** — it lists only the modules that
  existed when it was last regenerated (which needs a real deploy). A new
  module is reached with `makeFunctionReference("module:function")` by
  name string, never `internal.<module>.<function>`, until the next real
  deploy regenerates it (see `ops.ts`'s own header for the pattern:
  `http.ts`'s `RECEIVE_REF`, `events.ts`'s `PROCESS_REF`).
- **`crons.ts` must never contain the substring `"ops"`** — `ops.test.ts`
  asserts this, because `ops.ts`'s two probes are test/ops-only surface and
  must never become reachable from a cron, a slot, or a route.
- **`deploy.sh` and `test_deploy.sh` changed mid-run on 2026-09-19** (this
  package's own U1 landing the `npx convex dev --once` target-bug fix and
  the `--backup`/`--mark-restored`/`--release-pause` flags) — a live
  reminder that another unit in the same package can publish under you;
  re-read before trusting anything you captured about either file earlier
  in a session.
