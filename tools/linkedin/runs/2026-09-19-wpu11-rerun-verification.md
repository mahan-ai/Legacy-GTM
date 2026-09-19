# WPU11 re-verification (this session, test writer/runner role, no code-editing rights)

Re-ran the full acceptance suite and every required live command against
`fine-ladybug-452` from a clean start. Purpose: confirm the prior WPU11
pass's evidence still holds today, not assume it from the committed reports
alone.

## Fixture audit (against this session's FIXTURES REQUIRED spec)

Every fixture the spec described was already present, verbatim, in the
working tree from the prior pass — nothing needed to be added:

- `test_smoke.py`: success fixture (two accepted orders, `FIXTURE_PERSON_IDS`,
  `applied: false` / `select` stage / `control:dry_run` stops), refusal
  fixture (`dryRun: false` → exit 1 + report still written), unbalanced
  fixture (`arrived: 3` vs 2 rows → `-unaccounted-` row, exit 1) — all present
  (`test_smoke.py:76-96, 337-362, 392-435`).
- `test_deploy.sh`: case 10 (in-repo `LINKEDIN_BACKUP_DIR` refusal), case 11
  (10 pre-created dated `.zip` files, retention arithmetic), case 12
  (PATH-shimmed `npx` stub for the restore-guard non-empty/empty
  `ENGINE_RESTORED_FROM_SNAPSHOT` cases) — all present.
- `ops.ts` draw probe: synthetic seat-day at `localDate = today + 365 days`,
  no fixture row inserted, `plan:drawDay` creates and `probeResetDay` deletes
  exactly the probed ids — present (`ops.ts:643-705`).

**One fixture in the spec is now moot, not missing: crons.test.ts case 6/7.**
The spec assumes a fifth `crons.ts` cron wired to `alerts.sweepStandingAlerts`
and asks for functional tests of it in `crons.test.ts`. That cron was added
earlier today and then **removed as a confirmed defect**
(`2026-09-19-wpu11-review-fixes-patch.md`, findings 1+2): `poll.ts` already
calls `alerts.runStandingAlertsSweep` inline every 30 minutes since WPU10, so
the fifth cron was a second, un-deduped path to the same sweep — a direct
violation of the decided MVP bound ("at most two Slack lines per event",
decisions.md 2026-09-18 19:53). `crons.ts` is back to four crons;
`crons.test.ts` now asserts that structurally (four names, no `ops`
substring, no sweep wiring). The functional case-6/case-7 coverage this
spec wanted lives in `alerts.test.ts` (`describe("sweepStandingAlerts...")`,
lines ~652-711) using the exact same `seatDoc()` factory, `SLACK_WEBHOOK_URL`
stub and `vi.stubGlobal("fetch", ...)` pattern the spec describes — a
disconnected seat produces exactly one alert `runs` row, a healthy seat
produces zero, no network call escapes the stub. **I did not re-add the
fifth cron to satisfy this spec's literal fixture location** — doing so would
re-introduce the confirmed double-fire defect. Flagged here per the
guardrail ("if something needs a decision only Luka can make, stop and write
it as an open issue"): `decisions.md`'s 2026-09-19 04:22 entry authorizing a
fifth cron is superseded by this finding and should be corrected or
annotated; no other action taken since I have no edit rights on that file.

## Suite re-run (fresh, this session)

- `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` — clean, 0 errors.
- `npx vitest run --config tools/linkedin/vitest.config.ts` — **26 files,
  1046 tests passed.** One unhandled-rejection warning from `sendpath.test.ts`
  (`convexTest` "Unexpected scheduled function state... canceled") — this is
  the same pre-existing, documented, unrelated warning noted in the prior
  review-fixes pass; it does not fail any test and reproduces identically on
  an untouched file.
- `bash -n deploy.sh` / `bash -n test_deploy.sh` / `py_compile smoke.py` /
  `py_compile test_smoke.py` — all clean.
- `python3 tools/linkedin/deploy/test_smoke.py` — **PASS, 14 checks ok.**
- `bash tools/linkedin/deploy/test_deploy.sh` — **18 passed, 0 failed.**
- `python3 -m tools.linkedin.test_daily` — **PASS, 10 checks ok.**

## Live commands against fine-ladybug-452 (fresh, this session, real env sourced from `.env`)

All four reproduce the exact blocker recorded in the prior pass — same
missing variables, same "No functions found" server response, nothing
invented or assumed stale:

1. `./tools/linkedin/deploy/deploy.sh --dev --smoke` → exit 0 (script itself
   didn't crash), plan mode correctly shows `UNIPILE_WEBHOOK_SECRET`,
   `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL` all `MISSING`; smoke call 1
   (`control:status`) fails: `Could not find function for 'control:status'...
   No functions found.` Report written:
   `tools/linkedin/runs/2026-09-19-wpu11-smoke-4.json`.
2. `npx convex run control:status` → same "No functions found" — confirms
   independently of the wrapper script that nothing has ever actually been
   pushed to `fine-ladybug-452`.
3. `npx convex run ops:raceProbe '{"repeats":50}'` → same "No functions
   found." **Q19 stays INCONCLUSIVE** — unchanged from
   `2026-09-19-wpu11-q19-race.json`.
4. `npx convex run ops:latenessProbe '{"jobs":100,"spanMinutes":60}'` → same
   "No functions found." **Q20 stays INCONCLUSIVE** — unchanged from
   `2026-09-19-wpu11-q20-lateness.json`.

## Verdict

No regression, no new defect, nothing to weaken. The package's test
coverage is complete and green offline; the only thing separating Q19/Q20
from a real answer is the same three missing `.env` values recorded since
this morning. Root cause confirmed independently, not assumed: `deploy.sh
--deploy` correctly refuses before any `npx` call (checked again this
session), so `npx convex dev --once` has never actually run against this
deployment, hence zero functions exist there and every downstream `npx
convex run ...` call fails identically regardless of which function is
named.

**Open issue for Luka (blocking, unchanged from this morning):** supply
`UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL` in `.env`.
Until then, re-running this package produces the same evidence, not new
evidence — there is no test-writing or test-running action left that
substitutes for the missing secrets.

**Open issue for whoever owns `decisions.md` (non-blocking):** the
2026-09-19 04:22 entry authorizing a fifth `crons.ts` cron for the
standing-alert sweep is superseded by a same-day finding that the sweep
already had a caller (`poll.ts`, inline, since WPU10); the cron was removed
as a defect fix. The entry should be corrected or annotated as superseded so
a future reader doesn't re-add it.
