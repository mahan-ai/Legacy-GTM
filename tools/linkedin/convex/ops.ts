// ops.ts (WPU11a, unit U3) — the two race-probe functions WPU11 invokes on
// the dev deployment: `ops:raceProbe` (review F1, Q19) and
// `ops:latenessProbe` (review F14, Q20). Ground truth: PRD §3.7 (deploy
// variables), §10.2 WPU11a/WPU11, §11.2 Q19/Q20; research note 08 §4.6,
// §4.8, §6.5, §6.7, §6.8, §6.10; review findings F1, F14 (both review
// rounds); `_generated/ai/guidelines.md`.
//
// TEST-ONLY SURFACE. Nothing here is reachable from a route, a slot or a
// cron — every function is `internalQuery`/`internalMutation`/
// `internalAction`, and `raceProbe`/`latenessProbe` both refuse before
// touching anything unless the global control document's `dryRun` flag
// already reads `true`: a probe fired against a live deployment mid-send
// refuses before it touches a single reservation.
//
// `_generated/api.d.ts` is committed and lists only the modules that exist
// today; it is not in this package's `files_allowed` and regenerating it
// needs a real deployment, which this package may not reach. So
// `internal.ops.*` DOES NOT EXIST yet. Every self-reference — raceProbe
// calling its own probeClaim/probeRelease/probeSeatState, and
// latenessProbe scheduling its own probeTick — goes through
// `makeFunctionReference` by name string, exactly like `http.ts`'s
// `RECEIVE_REF` and `events.ts`'s `PROCESS_REF` already do for the same
// reason. `ops.test.ts` references both probes the same way, never through
// `internal.ops.*`.
//
// PROBE DIAGNOSTICS AND NOT A LEDGER STAGE VOCABULARY: the codes below are
// this file's own refusal reasons, reported back to the caller so a human
// reading a probe result knows why it stopped. The probes write no ledger
// rows and balance no stage — WPU11 writes the run report that the
// dev-deployment probe run produces. `reasons.py`/`reasons.ts` stay the one
// closed engine vocabulary (tools/CLAUDE.md: "Python first, TypeScript
// mirrors"; its mirror test fails on any divergence) and are not touched
// here — this list lives only in ops.ts.
export const PROBE_REFUSALS = [
  "probe:bad_bounds",
  "probe:dry_run_not_engaged",
  "probe:reserve_fn_missing",
  "probe:seat_lane_occupied",
  "probe:seat_unknown",
] as const;
export type ProbeRefusal = (typeof PROBE_REFUSALS)[number];

import { v } from "convex/values";
import { internalQuery, internalMutation, internalAction } from "./_generated/server";
import { makeFunctionReference } from "convex/server";
import type { Id, Doc } from "./_generated/dataModel";
import { readControl } from "./control";
import { bumpFence, clearActiveAttemptIf } from "./seats";
import { SEND_STOPS } from "./reasons";

// The one ENGINE code the claim path cites. Typed against `SEND_STOPS`'s
// own union rather than a bare string literal: if `outbox:seat_attempt_in_
// flight` is ever removed from `reasons.ts`, this line stops compiling
// instead of silently drifting. `ops.test.ts`'s structural test 10 checks
// the same fact at the value level.
const SEAT_ATTEMPT_IN_FLIGHT: (typeof SEND_STOPS)[number] = "outbox:seat_attempt_in_flight";

// ---------------------------------------------------------------------------
// Shared TS shapes (kept next to the validators they mirror, for the
// `makeFunctionReference` generics below and for raceProbe's internal
// bookkeeping).
// ---------------------------------------------------------------------------

type ProbeSeatState = {
  resolved: boolean;
  seatId: Id<"seats"> | null;
  seatKey: string | null;
  seatCount: number;
  dryRun: boolean;
  globalPaused: boolean;
  activeAttemptId: string | null;
  activeAttemptState: string | null;
  fence: number | null;
  attemptsStarted: number | null;
  attemptsResolved: number | null;
};

type ProbeClaimReason = "outbox:seat_attempt_in_flight" | "probe:dry_run_not_engaged" | "probe:seat_unknown" | null;

type ProbeClaimResult = {
  claimed: boolean;
  reason: ProbeClaimReason;
  fence: number | null;
  heldBy: string | null;
  wrote: boolean;
};

type ProbeReleaseResult = { cleared: boolean; currentAttemptId: string | null };

// ---------------------------------------------------------------------------
// Self-reference handles. `internal.ops.*` does not exist (see header) —
// these are the exact wire references `internal.ops.probeSeatState` etc.
// will resolve to once `_generated/` is regenerated.
// ---------------------------------------------------------------------------

const STATE = makeFunctionReference<"query", { seatId?: Id<"seats"> }, ProbeSeatState>("ops:probeSeatState");

const CLAIM = makeFunctionReference<
  "mutation",
  { seatId: Id<"seats">; attemptId: string; now: number },
  ProbeClaimResult
>("ops:probeClaim");

const RELEASE = makeFunctionReference<
  "mutation",
  { seatId: Id<"seats">; attemptId: string; now: number },
  ProbeReleaseResult
>("ops:probeRelease");

const TICK = makeFunctionReference<
  "mutation",
  { index: number; seatDay: string; intendedRunAt: number },
  null
>("ops:probeTick");

// ---------------------------------------------------------------------------
// probeSeatState — read-only snapshot of one seat's lane, or the resolved
// seat when no seatId is given. Reads no wall clock.
// ---------------------------------------------------------------------------

export const probeSeatState = internalQuery({
  args: { seatId: v.optional(v.id("seats")) },
  returns: v.object({
    resolved: v.boolean(),
    seatId: v.union(v.id("seats"), v.null()),
    seatKey: v.union(v.string(), v.null()),
    seatCount: v.number(),
    dryRun: v.boolean(),
    globalPaused: v.boolean(),
    activeAttemptId: v.union(v.string(), v.null()),
    activeAttemptState: v.union(v.string(), v.null()),
    fence: v.union(v.number(), v.null()),
    attemptsStarted: v.union(v.number(), v.null()),
    attemptsResolved: v.union(v.number(), v.null()),
  }),
  handler: async (ctx, args) => {
    let seat: Doc<"seats"> | null = null;
    let seatCount: number;

    if (args.seatId !== undefined) {
      seat = await ctx.db.get("seats", args.seatId);
      seatCount = seat ? 1 : 0;
    } else {
      // Bounded: take(2) is enough to tell "exactly one" from "0 or 2+"
      // without ever risking an unbounded scan (guidelines.md).
      const seats = await ctx.db.query("seats").take(2);
      seatCount = seats.length >= 2 ? 2 : seats.length;
      seat = seats.length === 1 ? seats[0] : null;
    }

    // dryRun/globalPaused come from the control row at the scope of the
    // argument actually given (args.seatId ?? null) — not the seat this
    // query may have auto-resolved — so a caller with no seatId always
    // reads the deployment-wide picture, exactly what latenessProbe needs.
    const control = await readControl(ctx, args.seatId ?? null);

    return {
      resolved: seat !== null,
      seatId: seat ? seat._id : null,
      seatKey: seat ? seat.seatId : null,
      seatCount,
      dryRun: control.dryRun,
      globalPaused: control.globalPaused,
      activeAttemptId: seat?.activeAttemptId ?? null,
      activeAttemptState: seat?.activeAttemptState ?? null,
      fence: seat ? seat.fence : null,
      attemptsStarted: seat ? seat.attemptsStarted : null,
      attemptsResolved: seat ? seat.attemptsResolved : null,
    };
  },
});

// ---------------------------------------------------------------------------
// probeClaim — a FAITHFUL MINIMAL REPLICA of the lane-claim clause of
// WPU4's `tick.runSlot`, and nothing else. WPU4 owns the authoritative
// version; this exists only so raceProbe has something real to race
// against before WPU4 lands. Defence in depth: raceProbe already refused
// on dryRun before calling this, and this mutation refuses again on its
// own — the same posture control.ts documents for every write path.
// ---------------------------------------------------------------------------

export const probeClaim = internalMutation({
  args: { seatId: v.id("seats"), attemptId: v.string(), now: v.number() },
  returns: v.object({
    claimed: v.boolean(),
    reason: v.union(
      v.literal("outbox:seat_attempt_in_flight"),
      v.literal("probe:dry_run_not_engaged"),
      v.literal("probe:seat_unknown"),
      v.null(),
    ),
    fence: v.union(v.number(), v.null()),
    heldBy: v.union(v.string(), v.null()),
    wrote: v.boolean(),
  }),
  handler: async (ctx, args) => {
    const control = await readControl(ctx, args.seatId);
    if (control.dryRun !== true) {
      return { claimed: false, reason: "probe:dry_run_not_engaged" as const, fence: null, heldBy: null, wrote: false };
    }

    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) {
      return { claimed: false, reason: "probe:seat_unknown" as const, fence: null, heldBy: null, wrote: false };
    }

    // WHATEVER ITS AGE — no timeout releases a lane.
    if (seat.activeAttemptId !== undefined) {
      return {
        claimed: false,
        reason: SEAT_ATTEMPT_IN_FLIGHT,
        fence: null,
        heldBy: seat.activeAttemptId,
        wrote: false,
      };
    }

    await ctx.db.patch("seats", seat._id, {
      activeAttemptId: args.attemptId,
      activeAttemptState: "in_flight",
      activeAttemptActionKey: "ops-probe#" + args.attemptId,
      activeAttemptStartedAt: args.now,
      attemptsStarted: seat.attemptsStarted + 1,
      updatedAt: args.now,
    });
    // bumpFence runs ONLY on a successful claim — a refusal above leaves
    // fence untouched, which is what makes the F1 "writes nothing"
    // assertion meaningful.
    const fence = await bumpFence(ctx, seat._id, args.now);

    return { claimed: true, reason: null, fence, heldBy: null, wrote: true };
  },
});

// ---------------------------------------------------------------------------
// probeRelease — delegates entirely to `clearActiveAttemptIf`, the ONLY
// function in the codebase that frees a lane. Never hand-roll the clear.
// ---------------------------------------------------------------------------

export const probeRelease = internalMutation({
  args: { seatId: v.id("seats"), attemptId: v.string(), now: v.number() },
  returns: v.object({ cleared: v.boolean(), currentAttemptId: v.union(v.string(), v.null()) }),
  handler: async (ctx, args) => {
    return await clearActiveAttemptIf(ctx, { seatId: args.seatId, attemptId: args.attemptId, at: args.now });
  },
});

// ---------------------------------------------------------------------------
// probeTick — latenessProbe's scheduled callee. Reads nothing, writes
// nothing, returns null. The lateness measurement comes from the
// `_scheduled_functions` system table in WPU11, not from a row this probe
// invents (no table may be added; schema.ts is not in files_allowed).
// ---------------------------------------------------------------------------

export const probeTick = internalMutation({
  args: { index: v.number(), seatDay: v.string(), intendedRunAt: v.number() },
  returns: v.null(),
  handler: async () => null,
});

// ---------------------------------------------------------------------------
// raceProbe — review F1 / note 08 Q19. Fires two concurrent reservations
// on one seat inside one action, `repeats` times, and carries the F1
// suspended-attempt branch as a required step, never optional.
// ---------------------------------------------------------------------------

const RACE_NOTES: string[] = [
  "convex-test does not simulate the OCC retry path (note 08 §6.5): these counts prove the dryRun guard, the argument validators, the outcome counting and the F1 refusal branch on the in-memory backend — they do not and cannot prove the concurrency claim itself, which is exactly why WPU11 repeats the same call against the real dev deployment.",
  "No cross-seat de-collision is measured or added here (review F14).",
];

function emptyConcurrent() {
  return {
    rounds: 0,
    allowed: 0,
    refused: 0,
    refusedByReason: {} as Record<string, number>,
    violations: [] as { round: number; allowed: number; detail: string }[],
  };
}

function emptySuspendedAttempt() {
  return {
    ran: false,
    secondRefused: false,
    secondReason: null as string | null,
    secondWroteNothing: false,
    laneFreedExactlyOnce: false,
    attemptsResolvedDelta: 0,
  };
}

export const raceProbe = internalAction({
  args: {
    repeats: v.number(),
    seatId: v.optional(v.id("seats")),
    mode: v.optional(v.union(v.literal("lane"), v.literal("slot"))),
  },
  returns: v.object({
    probe: v.literal("raceProbe"),
    refused: v.boolean(),
    reason: v.union(v.string(), v.null()),
    mode: v.union(v.literal("lane"), v.literal("slot")),
    seatId: v.union(v.id("seats"), v.null()),
    repeats: v.number(),
    concurrent: v.object({
      rounds: v.number(),
      allowed: v.number(),
      refused: v.number(),
      refusedByReason: v.record(v.string(), v.number()),
      violations: v.array(v.object({ round: v.number(), allowed: v.number(), detail: v.string() })),
    }),
    suspendedAttempt: v.object({
      ran: v.boolean(),
      secondRefused: v.boolean(),
      secondReason: v.union(v.string(), v.null()),
      secondWroteNothing: v.boolean(),
      laneFreedExactlyOnce: v.boolean(),
      attemptsResolvedDelta: v.number(),
    }),
    roundErrors: v.array(v.object({ round: v.number(), message: v.string() })),
    laneCleanOnExit: v.boolean(),
    notes: v.array(v.string()),
  }),
  handler: async (ctx, args) => {
    // (1) An action may read the wall clock; the probeQuery/mutation
    // handlers above never do.
    const runId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const mode = args.mode ?? "lane";
    const roundErrors: { round: number; message: string }[] = [];

    const refuse = (reason: string, seatId: Id<"seats"> | null, extraNotes: string[] = []) => ({
      probe: "raceProbe" as const,
      refused: true,
      reason,
      mode,
      seatId,
      repeats: args.repeats,
      concurrent: emptyConcurrent(),
      suspendedAttempt: emptySuspendedAttempt(),
      roundErrors,
      laneCleanOnExit: true,
      notes: [...RACE_NOTES, ...extraNotes],
    });

    // (2) dryRun guard FIRST, having touched no reservation.
    const state0 = (await ctx.runQuery(STATE, { seatId: args.seatId })) as ProbeSeatState;
    if (state0.dryRun !== true) {
      return refuse("probe:dry_run_not_engaged", state0.seatId);
    }

    // (3) unresolved seat.
    if (!state0.resolved || state0.seatId === null) {
      return refuse("probe:seat_unknown", null);
    }
    const seatId = state0.seatId;

    // (4) never stomp a real in-flight attempt.
    if (state0.activeAttemptId !== null) {
      return refuse("probe:seat_lane_occupied", seatId);
    }

    // (5) bounds.
    if (args.repeats < 1 || args.repeats > 200) {
      return refuse("probe:bad_bounds", seatId);
    }

    // (6) mode "slot" belongs to WPU4's tick:runSlot, not built at this
    // package's dependency level (WPU11a depends only on WPU2 and WPU7).
    if (mode === "slot") {
      return refuse("probe:reserve_fn_missing", seatId, [
        "mode 'slot' needs WPU4's tick:runSlot as the real reservation entry point; WPU4 does not exist at this package's dependency level and its signature must not be guessed here — WPU11, which has WPU4, completes this branch.",
      ]);
    }

    const concurrent = emptyConcurrent();
    const suspendedAttempt = emptySuspendedAttempt();
    // Every attempt id this probe has successfully claimed and not yet
    // released, across BOTH the round loop and the F1 branch — the single
    // set `finally` (9) drains on the way out. Before this fix only the F1
    // branch ever populated a (singular) held-id variable, so a round that
    // claimed an attempt and then threw or failed to release it — most of
    // all the double-allow case this probe exists to detect, where BOTH
    // attemptA and attemptB claim and only one was ever released — left the
    // lane wedged with no recovery path at all.
    const heldAttemptIds = new Set<string>();

    try {
      // (7) LANE MODE, `repeats` rounds.
      for (let round = 1; round <= args.repeats; round++) {
        concurrent.rounds++;
        const attemptA = `probe-${runId}-${round}-a`;
        const attemptB = `probe-${runId}-${round}-b`;
        try {
          const [resultA, resultB] = await Promise.all([
            ctx.runMutation(CLAIM, { seatId, attemptId: attemptA, now: Date.now() }) as Promise<ProbeClaimResult>,
            ctx.runMutation(CLAIM, { seatId, attemptId: attemptB, now: Date.now() }) as Promise<ProbeClaimResult>,
          ]);
          const results = [resultA, resultB];
          const allowedCount = results.filter((r) => r.claimed).length;
          concurrent.allowed += allowedCount;
          concurrent.refused += results.length - allowedCount;
          for (const r of results) {
            if (!r.claimed && r.reason) {
              concurrent.refusedByReason[r.reason] = (concurrent.refusedByReason[r.reason] ?? 0) + 1;
            }
          }
          if (allowedCount !== 1) {
            concurrent.violations.push({
              round,
              allowed: allowedCount,
              detail: `expected exactly one allow, got ${allowedCount}`,
            });
          }
          // Release EVERY claimed attempt this round, never just "the
          // winner" — on the double-allow violation this probe is built to
          // catch, BOTH resultA and resultB can come back claimed, and the
          // old single-winner ternary released only one of the two,
          // leaving the other wedging the lane with no owner ("no timeout
          // releases a lane"). Each claimed id is tracked in
          // `heldAttemptIds` before its release is attempted, so a release
          // that itself throws still leaves the id somewhere `finally` (9)
          // will find and clean up, instead of disappearing into this
          // round's own catch block below.
          const claimedThisRound: string[] = [];
          if (resultA.claimed) claimedThisRound.push(attemptA);
          if (resultB.claimed) claimedThisRound.push(attemptB);
          for (const id of claimedThisRound) heldAttemptIds.add(id);
          for (const id of claimedThisRound) {
            try {
              await ctx.runMutation(RELEASE, { seatId, attemptId: id, now: Date.now() });
              heldAttemptIds.delete(id);
            } catch (releaseErr) {
              roundErrors.push({
                round,
                message: `release of ${id} failed: ${releaseErr instanceof Error ? releaseErr.message : String(releaseErr)}`,
              });
            }
          }
        } catch (err) {
          // An OCC write conflict (or any other throw) surfaces here as
          // evidence rather than as a self-assessment.
          roundErrors.push({ round, message: err instanceof Error ? err.message : String(err) });
        }
      }

      // (8) THE F1 BRANCH — required, never skipped, never behind a flag.
      const attemptA = `probe-${runId}-f1-a`;
      const attemptB = `probe-${runId}-f1-b`;

      const claimA = (await ctx.runMutation(CLAIM, {
        seatId,
        attemptId: attemptA,
        now: Date.now(),
      })) as ProbeClaimResult;
      if (claimA.claimed) heldAttemptIds.add(attemptA);

      const snapshot = (await ctx.runQuery(STATE, { seatId })) as ProbeSeatState;

      // DELIBERATELY DO NOT RELEASE A — the first reservation's send is
      // suspended by simply never resolving it. Nothing is scheduled.
      const claimB = (await ctx.runMutation(CLAIM, {
        seatId,
        attemptId: attemptB,
        now: Date.now(),
      })) as ProbeClaimResult;
      // Expected to refuse (that's the whole point of this branch) — but if
      // the invariant this probe checks is itself broken and B claims too,
      // it is still tracked here so `finally` can recover it rather than
      // leaving a second wedged attempt this branch's own code never
      // otherwise releases.
      if (claimB.claimed) heldAttemptIds.add(attemptB);

      const snapshotAfterB = (await ctx.runQuery(STATE, { seatId })) as ProbeSeatState;
      const secondWroteNothing =
        snapshotAfterB.activeAttemptId === snapshot.activeAttemptId &&
        snapshotAfterB.activeAttemptState === snapshot.activeAttemptState &&
        snapshotAfterB.fence === snapshot.fence &&
        snapshotAfterB.attemptsStarted === snapshot.attemptsStarted &&
        snapshotAfterB.attemptsResolved === snapshot.attemptsResolved;

      suspendedAttempt.ran = true;
      suspendedAttempt.secondRefused = claimB.claimed === false;
      suspendedAttempt.secondReason = claimB.reason;
      suspendedAttempt.secondWroteNothing = secondWroteNothing;

      const releaseFirst = (await ctx.runMutation(RELEASE, {
        seatId,
        attemptId: attemptA,
        now: Date.now(),
      })) as ProbeReleaseResult;
      heldAttemptIds.delete(attemptA);
      const stateAfterFirstRelease = (await ctx.runQuery(STATE, { seatId })) as ProbeSeatState;
      const releaseSecond = (await ctx.runMutation(RELEASE, {
        seatId,
        attemptId: attemptA,
        now: Date.now(),
      })) as ProbeReleaseResult;

      suspendedAttempt.laneFreedExactlyOnce = releaseFirst.cleared === true && releaseSecond.cleared === false;
      suspendedAttempt.attemptsResolvedDelta =
        (stateAfterFirstRelease.attemptsResolved ?? 0) - (snapshot.attemptsResolved ?? 0);

      const finalState = (await ctx.runQuery(STATE, { seatId })) as ProbeSeatState;

      return {
        probe: "raceProbe" as const,
        refused: false,
        reason: null,
        mode,
        seatId,
        repeats: args.repeats,
        concurrent,
        suspendedAttempt,
        roundErrors,
        laneCleanOnExit: finalState.activeAttemptId === null,
        notes: RACE_NOTES,
      };
    } finally {
      // (9) Any attempt this probe claimed and never resolved — a
      // never-released double-allow winner, a release that itself threw,
      // or an early return/throw anywhere above — is released here.
      for (const id of heldAttemptIds) {
        await ctx.runMutation(RELEASE, { seatId, attemptId: id, now: Date.now() });
      }
    }
  },
});

// ---------------------------------------------------------------------------
// latenessProbe — review F14 / note 08 Q20. Schedules N runAt slots spread
// across spanMinutes and returns the SHAPE the lateness distribution will
// fill once real jobs have actually fired. It measures nothing that would
// justify cross-seat coordination, because none is being added (F14).
// ---------------------------------------------------------------------------

const LATENESS_BUCKET_EDGES_MS = [0, 1000, 5000, 15000, 60000, 300000];

const LATENESS_NOTES: string[] = [
  "measures nothing that would justify cross-seat coordination, because none is being added (review F14); WPU11 fills lateness.counts by reading _scheduled_functions once real jobs have fired.",
];

export const latenessProbe = internalAction({
  args: { seatDay: v.optional(v.string()), jobs: v.number(), spanMinutes: v.number() },
  returns: v.object({
    probe: v.literal("latenessProbe"),
    refused: v.boolean(),
    reason: v.union(v.string(), v.null()),
    seatDay: v.string(),
    jobs: v.number(),
    spanMinutes: v.number(),
    scheduledAt: v.number(),
    scheduled: v.array(
      v.object({ index: v.number(), jobId: v.id("_scheduled_functions"), intendedRunAt: v.number() }),
    ),
    lateness: v.object({
      measured: v.boolean(),
      source: v.literal("_scheduled_functions"),
      bucketEdgesMs: v.array(v.number()),
      counts: v.array(v.number()),
      sampleCount: v.number(),
      p50Ms: v.union(v.number(), v.null()),
      p90Ms: v.union(v.number(), v.null()),
      p99Ms: v.union(v.number(), v.null()),
      maxMs: v.union(v.number(), v.null()),
    }),
    crossSeatDeCollision: v.literal("not_measured_review_F14"),
    notes: v.array(v.string()),
  }),
  handler: async (ctx, args) => {
    const scheduledAt = Date.now();
    // seatDay is optional on the wire (WPU11's own acceptance command,
    // `npx convex run ops:latenessProbe '{"jobs":100,"spanMinutes":60}'`,
    // never passes it — review F14/note 08 §6.10) but every self-call below
    // (TICK, the returned shape) still wants a real string, never
    // `undefined`. Defaulted here, once, off the current UTC date — still a
    // free-form "<seatKey>:<localDate>"-shaped label this probe never
    // parses, just no longer a required argument.
    const seatDay = args.seatDay ?? `probe:${new Date(scheduledAt).toISOString().slice(0, 10)}`;
    const emptyLateness = {
      measured: false,
      source: "_scheduled_functions" as const,
      bucketEdgesMs: LATENESS_BUCKET_EDGES_MS,
      counts: LATENESS_BUCKET_EDGES_MS.map(() => 0),
      sampleCount: 0,
      p50Ms: null,
      p90Ms: null,
      p99Ms: null,
      maxMs: null,
    };

    const refuse = (reason: string) => ({
      probe: "latenessProbe" as const,
      refused: true,
      reason,
      seatDay,
      jobs: args.jobs,
      spanMinutes: args.spanMinutes,
      scheduledAt,
      scheduled: [],
      lateness: emptyLateness,
      crossSeatDeCollision: "not_measured_review_F14" as const,
      notes: LATENESS_NOTES,
    });

    // Guard on dryRun exactly as raceProbe does — no seatId is passed, so
    // this reads the deployment-wide control row only (probeSeatState's
    // seatId ?? null rule).
    const state = (await ctx.runQuery(STATE, {})) as ProbeSeatState;
    if (state.dryRun !== true) {
      return refuse("probe:dry_run_not_engaged");
    }

    if (args.jobs < 1 || args.jobs > 200 || args.spanMinutes < 1 || args.spanMinutes > 180) {
      return refuse("probe:bad_bounds");
    }

    const scheduled: { index: number; jobId: Id<"_scheduled_functions">; intendedRunAt: number }[] = [];
    for (let i = 0; i < args.jobs; i++) {
      const intendedRunAt = scheduledAt + Math.round((i * args.spanMinutes * 60000) / args.jobs);
      const jobId = await ctx.scheduler.runAt(intendedRunAt, TICK, {
        index: i,
        seatDay,
        intendedRunAt,
      });
      scheduled.push({ index: i, jobId, intendedRunAt });
    }

    return {
      probe: "latenessProbe" as const,
      refused: false,
      reason: null,
      seatDay,
      jobs: args.jobs,
      spanMinutes: args.spanMinutes,
      scheduledAt,
      scheduled,
      lateness: emptyLateness,
      crossSeatDeCollision: "not_measured_review_F14" as const,
      notes: LATENESS_NOTES,
    };
  },
});
