# LinkedIn engine build history

Covers: the WPU11 deploy log (2026-09-19 dev deployment to
fine-ladybug-452, probe reports, defects found, status lines) and the
dated DONE tables for the two-real-seats setup.
Moved verbatim from tools/linkedin/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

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
