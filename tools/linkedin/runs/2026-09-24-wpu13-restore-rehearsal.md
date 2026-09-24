# WPU13 restore rehearsal, 2026-09-24

**Verdict: passed.** Ledger balanced. PRD §3.7 steps 1 to 6 ran end to end
on an isolated local Convex backend, restored from the dev snapshot
`snap-c25c3632fca0`. Step 7 (release) was held back by rule.
**Measured recovery time: 25.88 s** (`rtoSeconds`).

- Ledger report: `2026-09-24-wpu13-restore-rehearsal-2.json`
- The earlier `2026-09-24-wpu13-restore-rehearsal.json` is the first attempt
  (14:41Z). It stopped at step 0; it is kept as the record of that failure.

```
./tools/linkedin/deploy/restore-rehearsal.sh --run --target wpu13-restore-20260924 \
  --live local-standin --snapshot-id snap-c25c3632fca0 --by luka --create-target \
  --reconcile-key --gap-fixture tools/linkedin/deploy/fixtures/restore/gap_cohort.json
```

Run 15:11:21Z to 15:12:04Z. `--by luka`: Luka is the operator of record. An
agent session ran the rehearsal under the goal loop.

## What ran where

- **Target.** The Convex CLI's own `convex-local-backend` binary (cached
  release `precompiled-2026-07-06`). It ran inside the run's workdir, outside
  git, and was deleted at the end. The CLI addressed it as self-hosted:
  `CONVEX_SELF_HOSTED_URL` on 127.0.0.1 plus an admin key minted by the
  binary. Every CLI call ran from an isolated workspace, so `.env.local` and
  the project link were never read. `.env.local` had the same sha256 before
  and after the run.
- **No network.** The backend was bound to loopback with its telemetry
  beacon off. Every action `fetch` went through a proxy on 127.0.0.1:9,
  where nothing listens. All seven declared variables were placeholders. The
  Unipile DSN was a dead local port and was never the real DSN. No real
  Unipile, Slack or Attio key reached the target.
- **Live.** `fine-ladybug-452` was not read. A second local backend, the live
  stand-in, was restored verbatim from the same snapshot, then paused by hand
  with `control:pause` (OI-2). Step 1 read that stand-in. Its setup took
  10.4 s and is not counted in the RTO.
- **Code pushed.** The working tree's `tools/linkedin/convex/` at 15:11Z,
  with WPU16's Slack-app variables. Its digest (`e81e0f21…`, in
  `targetEvidence.functionsDigest`) is identical to commit `3050ad6`'s
  `tools/linkedin/convex/`.
- **The gap is simulated (OI-1).** The dev snapshot has no enrollments.
  `gap_cohort.json` adds six synthetic rows to the run's own copy of the
  snapshot, dated as of the snapshot:
  - one outbox row that was in flight at the snapshot;
  - the probe seat switched to `ramping`;
  - one open slot in today's plan.

  The evidence that anything was "delivered in the gap" comes from the
  fixture: one FakeUnipile invitation and one Attio `linkedin_activities`
  row. There were no LinkedIn actions and no real reads.

## The six steps

| Step | Result | Seconds |
|---|---|---|
| 0 | Target started. Marked `ENGINE_RESTORE_TARGET`. `control` set to paused + dryRun before any code existed | 1.5 |
| 1 | Live stand-in: paused (by luka, 15:11:31Z), zero open slots, zero attempt lanes | 0.7 |
| 2 | Isolation checked (marker set, zero seats). 7 placeholders set, code pushed, snapshot imported. Pause and dryRun re-applied by hand and confirmed. The target's `UNIPILE_API_KEY` was confirmed to be this run's placeholder | 16.7 |
| 3 | 4 enrollments quarantined, plus the surviving outbox row. 2 exempt (terminal; not yet due). Everything landed as the transform predicted | 0.7 |
| 4 | `poll:run` ran, which is PRD 5.5's own path. Its provider reads failed locally (`poll:failPoll`). Outcomes below | 3.5 |
| 5 | Target still paused. Restore marker present. No resume | 1.0 |
| 6 | `plan:redrawDay` drew a fresh plan for the seat. The snapshot's open slot for today reads expired and was never consumed | 1.7 |

Step 4 outcomes:

- **R1: sent.** An invite with no surviving outbox row. The FakeUnipile
  provider read shows it went out in the gap. Recorded sent; exactly one
  outbox row.
- **R3: sent.** m1 matched an Attio activity with identical text. Recorded
  sent; exactly one outbox row.
- **R4: absent.** It fell due only after live was paused. Quarantine cleared.
- **R2: held.** In flight at the snapshot, and its outbox row survived. There
  was no evidence either way. Held as `needs_human`, and its prior state
  (`m1_sending`, next step m1) is kept in the report.

**Proofs, all ok:**

- `control_reapplied`
- `quarantine_landed`
- `no_second_send`: 2 delivered steps, each with exactly one sent row.
- `no_snapshot_slot_replayed`
- `future_work_regenerated`: drawn.
- `born_paused`: 40 function executions on the target, none before the
  paused control row landed. No `send:*` function ran.

**RTO.** 25.88 s from the driver's start to the end of step 6. Step 0 is
included. The stand-in setup (10.4 s) and teardown are excluded. The whole
run took 43.7 s.

## Defects this rehearsal found (fixed in `tools/linkedin/deploy/`)

1. **Target form.** `CONVEX_DEPLOYMENT=local:<name>` cannot work. CLI 1.46
   treats `local:` as part of the linked cloud project, which is why step 0
   failed at 14:41Z. The fix: a local backend addressed as self-hosted
   (`localtarget.py`). Anonymous mode was not enough: it runs the backend only
   for the length of one command, and `import`/`export`/`data` refuse a
   backend that is not already running.
2. **`quarantinedAt` was written as a JSON integer.** A Convex snapshot import
   reads a bare integer as int64, and `v.number()` rejects it. A real restore
   with any quarantined row would have failed at import. It is now written as
   a float (`quarantine.py`), and `test_quarantine` checks for it. Seeded rows
   get the same treatment.
3. **Interval crons fire the moment code is pushed.** Observed:
   `plan:drawAllSeats` and `poll:run` ran within a second of the push. The
   target is now paused and dry-run before any code exists; the
   `born_paused` proof covers this.
4. **Target secrets.** The target used to receive the real Unipile DSN and the
   pre-WPU16 `SLACK_WEBHOOK_URL`. It now gets a dead local DSN and
   placeholders for all seven declared variables. A test pins that list to
   `convex.config.ts`.

## Limits: what this run does not prove

- Step 1 read a stand-in restored from the snapshot. It did not read dev's
  current state.
- The gap data is six synthetic rows, and the evidence for it comes from
  fixtures. No real provider history or Attio row was reconciled.
- The RTO is machine time for an 80 KB, 15-table snapshot. A real restore
  also waits for a human to review every `needs_human` row, and the import
  grows with the data.
- **Found by reading the engine, not exercised here.** Take a step that was
  delivered and whose outbox row survived the restore (R2's shape with
  positive evidence). `reconcile:applyQuarantineResolution` "delivered"
  leaves that row `quarantined`: it never edits a row it did not create. The
  `no_second_send` proof expects one `sent` row, so it would flag this case.
  It is safe, since the row carries `noRetry`, but it is untidy. It is for
  the owner of `reconcile.ts`.
- OI-4 is unchanged: an order created during the gap has no snapshot row to
  quarantine. It is reported, never written.

## Teardown

Both backends were stopped, and their databases, workspaces and logs were
deleted with the workdir. No `convex-local-backend` process is left running
and no rehearsal directory remains under the backup dir. The snapshot itself
is untouched.
