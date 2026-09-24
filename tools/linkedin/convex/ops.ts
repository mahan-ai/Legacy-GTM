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
  "probe:jobs_not_complete",
  "probe:no_open_slots",
  "probe:reserve_fn_missing",
  "probe:seat_lane_occupied",
  "probe:seat_not_eligible",
  "probe:seat_not_synthetic",
  "probe:seat_unknown",
  "probe:slot_pairs_mismatch",
  "probe:slot_seat_mismatch",
  "probe:teardown_id_mismatch",
] as const;
export type ProbeRefusal = (typeof PROBE_REFUSALS)[number];

import { v } from "convex/values";
import { internalQuery, internalMutation, internalAction } from "./_generated/server";
import type { ActionCtx } from "./_generated/server";
import { makeFunctionReference } from "convex/server";
import type { Id, Doc } from "./_generated/dataModel";
import { readControl } from "./control";
import { bumpFence, clearActiveAttemptIf, isSyntheticAccountId } from "./seats";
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
  // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity): the
  // three fields `plan.ts`'s `drawDayForSeat` itself gates a draw on
  // (governState in provisioning/halted/retired, `paused`, `isLocked`) —
  // added so raceProbe's mode "draw" branch can refuse up front on a seat
  // that would never insert a plan either way, instead of misreading every
  // resulting `plansCreated: 0` round as an atomicity violation.
  seatGovernState: string | null;
  seatPaused: boolean | null;
  seatIsLocked: boolean | null;
  // WPU17: true when the seat is bound to no real Unipile account (an
  // empty account id, or one carrying seats.ts's synthetic marker). Once
  // the synthetic `wpu11-probe-seat` is removed, the only seat left on the
  // dev deployment is the real throwaway, and the auto-resolution below
  // ("exactly one seat") would pick it. raceProbe refuses any seat for
  // which this is false: a probe never races a real seat's lane or plans.
  seatSynthetic: boolean | null;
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

type ProbeDayPlanState = {
  planIds: Id<"dayPlans">[];
  planCount: number;
  nonSupersededCount: number;
  openSlotIds: Id<"slots">[];
  truncated: boolean;
};

type ProbeResetResult = {
  refused: string | null;
  plansDeleted: number;
  slotsDeleted: number;
  jobsCancelled: number;
};

type RunSlotResult = {
  reserved: boolean;
  eventId: Id<"actionEvents"> | null;
  attemptId: string | null;
  stop: string | null;
  held: number;
};

// REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity): mode
// "slot" never checked that a caller-supplied `slotPairs` entry actually
// belongs to the seat this probe resolved. `tick:runSlot` resolves ITS OWN
// seat from the slot document (never from an argument), so a mismatched
// pair races a DIFFERENT seat's lane while this probe's own release/
// teardown targets only `seatId` — leaving the other seat's lane held with
// no owner and this probe's own `laneCleanOnExit` reading clean regardless,
// because it only re-reads its own seat. `null` `seatId` means "slot not
// found at all" — also a mismatch, never silently skipped.
type ProbeSlotSeatRow = { slotId: Id<"slots">; seatId: Id<"seats"> | null };

type ProbeLatenessRow = {
  jobId: Id<"_scheduled_functions">;
  state: string;
  scheduledTime: number;
  completedTime: number | null;
};

// Bounded-read caps (guidelines.md: withIndex + .take(CAP), never
// .collect()) for probeDayPlanState/probeResetDay's dayPlans/slots reads.
export const PROBE_PLAN_SCAN_CAP = 8;
export const PROBE_SLOT_SCAN_CAP = 50;

// ---------------------------------------------------------------------------
// Self-reference handles. `internal.ops.*` does not exist (see header) —
// these are the exact wire references `internal.ops.probeSeatState` etc.
// will resolve to once `_generated/` is regenerated. `DRAW_DAY` and
// `RUN_SLOT` reach WPU1's/WPU4's real mutations the same way, by name
// string — `internal.plan.*`/`internal.tick.*` are just as unavailable in
// the stale `_generated/api.d.ts` as `internal.ops.*` is.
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

const DRAW_DAY = makeFunctionReference<
  "mutation",
  { seatId: Id<"seats">; localDate: string },
  Id<"dayPlans"> | null
>("plan:drawDay");

const RUN_SLOT = makeFunctionReference<"mutation", { slotId: Id<"slots"> }, RunSlotResult>("tick:runSlot");

const PROBE_SLOT_SEATS = makeFunctionReference<
  "query",
  { slotIds: Id<"slots">[] },
  ProbeSlotSeatRow[]
>("ops:probeSlotSeats");

const PROBE_DAY_PLAN_STATE = makeFunctionReference<
  "query",
  { seatId: Id<"seats">; localDate: string },
  ProbeDayPlanState
>("ops:probeDayPlanState");

const PROBE_RESET_DAY = makeFunctionReference<
  "mutation",
  { seatId: Id<"seats">; localDate: string; planIds: Id<"dayPlans">[] },
  ProbeResetResult
>("ops:probeResetDay");

const PROBE_LATENESS = makeFunctionReference<
  "query",
  { jobIds: Id<"_scheduled_functions">[] },
  ProbeLatenessRow[]
>("ops:probeLateness");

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
    seatGovernState: v.union(v.string(), v.null()),
    seatPaused: v.union(v.boolean(), v.null()),
    seatIsLocked: v.union(v.boolean(), v.null()),
    seatSynthetic: v.union(v.boolean(), v.null()),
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
      seatGovernState: seat ? seat.governState : null,
      seatPaused: seat ? seat.paused : null,
      seatIsLocked: seat ? seat.isLocked : null,
      seatSynthetic: seat ? seat.unipileAccountId === "" || isSyntheticAccountId(seat.unipileAccountId) : null,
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

// REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity): a
// winning mode "slot" round's lane must be released by send:run's own
// dryRun branch of beginSend/record — never force-released while that
// scheduled run may still be asleep in its 400-1500ms jitter (send.ts step
// 2). `NATURAL_RELEASE_BUDGET_MS` sits comfortably past that ceiling, with
// room for the scheduler's own dispatch latency and the suppression/
// reply-state refresh calls send.run makes before it ever reaches
// beginSend. See the call site in mode "slot"'s round loop for the full
// failure this closes.
const NATURAL_RELEASE_BUDGET_MS = 8000;
const NATURAL_RELEASE_POLL_MS = 200;

async function waitForNaturalRelease(
  ctx: ActionCtx,
  seatId: Id<"seats">,
  attemptId: string,
): Promise<boolean> {
  const deadline = Date.now() + NATURAL_RELEASE_BUDGET_MS;
  for (;;) {
    const state = (await ctx.runQuery(STATE, { seatId })) as ProbeSeatState;
    if (state.activeAttemptId !== attemptId) return true;
    if (Date.now() >= deadline) return false;
    await new Promise<void>((resolve) => setTimeout(resolve, NATURAL_RELEASE_POLL_MS));
  }
}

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

// Q19 half one (the day-plan draw, part A). Every existing return path
// fills this with the same empty shape, exactly like emptyConcurrent()/
// emptySuspendedAttempt() above, so the lane-mode assertions ops.test.ts
// already has never have to know this field exists.
function emptyDraw() {
  return {
    ran: false,
    rounds: 0,
    plansCreated: 0,
    roundsWithExactlyOnePlan: 0,
    violations: [] as { round: number; plans: number }[],
  };
}

export const raceProbe = internalAction({
  args: {
    repeats: v.number(),
    seatId: v.optional(v.id("seats")),
    mode: v.optional(v.union(v.literal("lane"), v.literal("slot"), v.literal("draw"))),
    // Q19 half two (part B). One real, already-open slot-id PAIR per
    // requested round — this probe never invents one (see the mode "slot"
    // branch below). REVIEW FIX (2026-09-19, WPU11 confirmed finding, high
    // severity): this used to be a single optional slotIdA/slotIdB pair,
    // raced exactly once regardless of `repeats` — the returned `repeats`
    // echoed the caller's request while `slotStops` carried a single
    // round's histogram, so a committed "repeats: 50" result proved
    // nothing beyond n=1. A slot is single-use (tick:runSlot consumes it),
    // so honoring `repeats` for real requires one distinct open pair per
    // round; the caller (WPU11, drawing a real day plan on the dev
    // deployment) supplies exactly `repeats` pairs, and this refuses
    // rather than silently racing fewer rounds than requested.
    slotPairs: v.optional(v.array(v.object({ slotIdA: v.id("slots"), slotIdB: v.id("slots") }))),
  },
  returns: v.object({
    probe: v.literal("raceProbe"),
    refused: v.boolean(),
    reason: v.union(v.string(), v.null()),
    mode: v.union(v.literal("lane"), v.literal("slot"), v.literal("draw")),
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
    // Q19 half two — every `stop` code either of the two real runSlot
    // calls returned, keyed by code, and whether this round was even
    // capable of proving anything (see the mode "slot" branch's own
    // CRUCIAL HONESTY RULE comment).
    slotStops: v.record(v.string(), v.number()),
    slotConclusive: v.boolean(),
    // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity):
    // mode "slot" had no STRUCTURED violation channel — a double reserve
    // (the exact atomicity failure this probe exists to catch) only ever
    // showed up as a free-text `roundErrors` string, while `slotConclusive`
    // could still read `true` on that same round (see below). This is the
    // structured record a consumer reading only typed fields — the way
    // `concurrent.violations`/`draw.violations` already work — will see.
    slotViolations: v.array(v.object({ round: v.number(), reserved: v.number(), detail: v.string() })),
    // Q19 half one.
    draw: v.object({
      ran: v.boolean(),
      rounds: v.number(),
      plansCreated: v.number(),
      roundsWithExactlyOnePlan: v.number(),
      violations: v.array(v.object({ round: v.number(), plans: v.number() })),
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

    // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity):
    // `refuse` used to hardcode `laneCleanOnExit: true` unconditionally,
    // including for `probe:seat_lane_occupied` — raised precisely because
    // `state0.activeAttemptId !== null`, i.e. the lane is demonstrably NOT
    // clean. A refusal touches no reservation, so "clean on exit" can only
    // ever mean "clean as this probe found it" — read from the real
    // `activeAttemptId` on the seat state already fetched below, never
    // asserted blind. `state0` is assigned once, above every refuse() call
    // site in this function, so the closure always sees its real value by
    // the time it is invoked.
    let state0: ProbeSeatState | null = null;
    const refuse = (reason: string, seatId: Id<"seats"> | null, extraNotes: string[] = []) => ({
      probe: "raceProbe" as const,
      refused: true,
      reason,
      mode,
      seatId,
      repeats: args.repeats,
      concurrent: emptyConcurrent(),
      suspendedAttempt: emptySuspendedAttempt(),
      slotStops: {} as Record<string, number>,
      slotConclusive: false,
      slotViolations: [] as { round: number; reserved: number; detail: string }[],
      draw: emptyDraw(),
      roundErrors,
      laneCleanOnExit: state0 === null ? true : state0.activeAttemptId === null,
      notes: [...RACE_NOTES, ...extraNotes],
    });

    // (2) dryRun guard FIRST, having touched no reservation.
    state0 = (await ctx.runQuery(STATE, { seatId: args.seatId })) as ProbeSeatState;
    if (state0.dryRun !== true) {
      return refuse("probe:dry_run_not_engaged", state0.seatId);
    }

    // (3) unresolved seat.
    if (!state0.resolved || state0.seatId === null) {
      return refuse("probe:seat_unknown", null);
    }
    const seatId = state0.seatId;

    // (3b) WPU17: never race a seat bound to a real Unipile account (see
    // ProbeSeatState.seatSynthetic). Refused before any claim, so nothing
    // on that seat is touched.
    if (state0.seatSynthetic !== true) {
      return refuse("probe:seat_not_synthetic", seatId);
    }

    // (4) never stomp a real in-flight attempt.
    if (state0.activeAttemptId !== null) {
      return refuse("probe:seat_lane_occupied", seatId);
    }

    // (5) bounds.
    if (args.repeats < 1 || args.repeats > 200) {
      return refuse("probe:bad_bounds", seatId);
    }

    // (6a) MODE "slot" — Q19 half two, the real runSlot race (part B). This
    // probe never invents a slot to race: the caller (WPU11, on the real
    // dev deployment) must already have drawn a day plan and hand this one
    // real OPEN slot-id pair PER REQUESTED ROUND. Without any, this refuses
    // with the SAME code the placeholder used before tick:runSlot existed
    // — ops.test.ts's own frozen test 8 calls mode:"slot" with no slot ids
    // and pins that exact string, so it stays literally unchanged here.
    //
    // REVIEW FIX (2026-09-19, WPU11 confirmed findings, both high
    // severity): this branch used to accept a single slotIdA/slotIdB pair,
    // race it exactly once no matter what `repeats` said, and echo
    // `repeats` back verbatim — a committed "repeats: 50" result proved
    // the invariant on n=1. It also hardcoded `laneCleanOnExit: true` on
    // both return paths while a winning round leaves the seat's lane
    // genuinely held (tick:runSlot's real reservation), so the very next
    // probe call would refuse with probe:seat_lane_occupied for no reason
    // visible in the previous run's own evidence. Both are fixed together
    // below: one real race per supplied pair, an honest `repeats` (the
    // number of pairs actually raced), each winner's lane force-released
    // through clearActiveAttemptIf (the only function that frees a lane —
    // never hand-rolled) before the next round, and `laneCleanOnExit` read
    // back from the seat's actual final state.
    if (mode === "slot") {
      if (args.slotPairs === undefined || args.slotPairs.length === 0) {
        return refuse("probe:reserve_fn_missing", seatId, [
          "mode 'slot' needs one real, already-open slot-id pair PER REQUESTED ROUND (slotPairs[i].slotIdA/slotIdB) to race tick:runSlot directly — this probe never invents one. WPU11 draws a day plan on the real dev deployment and passes the pairs.",
        ]);
      }
      if (args.slotPairs.length !== args.repeats) {
        return refuse("probe:slot_pairs_mismatch", seatId, [
          `mode 'slot' needs exactly one slot-id pair per round: repeats=${args.repeats} but ${args.slotPairs.length} pair(s) were given. A slot is single-use (tick:runSlot consumes it on a win), so racing fewer rounds than requested would silently under-sample and this refuses rather than doing that.`,
        ]);
      }

      // Bound to a local const (rather than repeated `args.slotPairs`
      // property access) so TS keeps the non-undefined narrowing from the
      // two guards above across the whole loop below.
      const slotPairs = args.slotPairs;

      // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity):
      // re-read each supplied slot's OWN seatId BEFORE racing anything.
      // `tick:runSlot` resolves its seat from the slot document itself,
      // never from this probe's `seatId` argument, so a pair belonging to
      // a DIFFERENT seat would reserve on that other seat while every
      // release/teardown below targets only `seatId` — wedging the wrong
      // seat's lane with no owner, invisibly, because `laneCleanOnExit`
      // only re-reads this probe's own seat.
      const allSlotIds = slotPairs.flatMap((pair) => [pair.slotIdA, pair.slotIdB]);
      const slotSeatRows = (await ctx.runQuery(PROBE_SLOT_SEATS, { slotIds: allSlotIds })) as ProbeSlotSeatRow[];
      const mismatched = slotSeatRows.filter((row) => row.seatId !== seatId);
      if (mismatched.length > 0) {
        return refuse("probe:slot_seat_mismatch", seatId, [
          `${mismatched.length} of ${allSlotIds.length} supplied slot(s) do not belong to this probe's own seat (${seatId}): ${JSON.stringify(mismatched)}. tick:runSlot resolves its seat from the slot itself, so racing a mismatched pair would reserve on a different seat while this probe's release/teardown targets only its own — refusing before touching anything, per the guard order every other mode above already follows.`,
        ]);
      }

      const slotStops: Record<string, number> = {};
      const slotViolations: { round: number; reserved: number; detail: string }[] = [];
      let conclusiveRounds = 0;
      let reservingRounds = 0;
      // Every real attemptId a winning round claimed and has not yet
      // confirmed released — drained in `finally` no matter how the loop
      // exits, same shape as the lane-mode round loop below.
      const heldAttemptIds = new Set<string>();

      try {
        for (let round = 1; round <= slotPairs.length; round++) {
          const pair = slotPairs[round - 1];
          try {
            const [resultA, resultB] = await Promise.all([
              ctx.runMutation(RUN_SLOT, { slotId: pair.slotIdA }) as Promise<RunSlotResult>,
              ctx.runMutation(RUN_SLOT, { slotId: pair.slotIdB }) as Promise<RunSlotResult>,
            ]);
            const results = [resultA, resultB];
            const reservedCount = results.filter((r) => r.reserved).length;
            for (const r of results) {
              const code = r.stop ?? "reserved";
              slotStops[code] = (slotStops[code] ?? 0) + 1;
            }
            // CRUCIAL HONESTY RULE: a round where BOTH calls come back
            // reserved:false (e.g. stop:"select:nothing_due") proves
            // nothing — it means no eligible enrollment was due, not that
            // the invariant held. A round only counts as conclusive when
            // at least one call actually reserved.
            if (reservedCount >= 1) conclusiveRounds++;
            if (reservedCount !== 1) {
              const detail = `expected exactly one reserved runSlot, got ${reservedCount} (stops: ${JSON.stringify(results.map((r) => r.stop ?? "reserved"))})`;
              roundErrors.push({ round, message: detail });
              // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium
              // severity): a double (or higher) reservation is the
              // atomicity violation this probe exists to catch — record
              // it in the STRUCTURED channel, not only in free-text
              // `roundErrors`, which `slotConclusive` below never reads.
              // `reservedCount === 0` is merely inconclusive (nothing was
              // due), never a violation, so it is NOT recorded here.
              if (reservedCount >= 2) {
                slotViolations.push({ round, reserved: reservedCount, detail });
              }
            }

            // A winning reservation is a REAL side effect (tick:runSlot):
            // seats.activeAttemptId is set, an actionEvents row is
            // inserted with outcome:"reserved" and a real cost charge, the
            // outbox row is claimed, the enrollment is patched into a
            // sending state, and send:run is scheduled — dryRun-gated (the
            // guard above already required control.dryRun === true).
            //
            // REVIEW FIX (2026-09-19, WPU11 confirmed finding, high
            // severity): this used to force-release the lane via
            // clearActiveAttemptIf IMMEDIATELY, while that scheduled
            // send:run was still asleep in its own 400-1500ms jitter
            // (send.ts step 2). When it woke, `beginSend`'s identity/
            // fencing check (`seat.activeAttemptId !== args.attemptId`)
            // runs BEFORE the dryRun branch and found the lane this probe
            // had already cleared — so it returned `send:begin_refused`/
            // `attempt_or_fence_mismatch` instead of the harmless dryRun
            // path this file's own note below claims, and `record()` then
            // filed the row `needs_human`, `noRetry: true`, on a REAL
            // enrollment for every single win this probe raced (the
            // outbox patch runs before `record`'s retired-early-return, so
            // the row lands broken even though the enrollment transition
            // never completes). The fix: WAIT for send:run to release the
            // lane NATURALLY through its own dryRun branch of beginSend/
            // record — control.dryRun is already guaranteed true, this
            // whole function refused above unless it read that — rather
            // than racing it. Only if the natural release does not land
            // within a budget well past the 1500ms jitter ceiling (room
            // for the scheduler dispatch plus send.run's own suppression/
            // reply-state refresh calls first) does this fall back to a
            // force release — and that fallback is itself recorded as a
            // round error, since a lane that never resolves on its own is
            // evidence worth surfacing, not silently masking.
            for (const r of results) {
              if (r.reserved && r.attemptId) {
                reservingRounds++;
                heldAttemptIds.add(r.attemptId);
                const releasedNaturally = await waitForNaturalRelease(ctx, seatId, r.attemptId);
                if (releasedNaturally) {
                  heldAttemptIds.delete(r.attemptId);
                  continue;
                }
                roundErrors.push({
                  round,
                  message: `attempt ${r.attemptId} did not release naturally within ${NATURAL_RELEASE_BUDGET_MS}ms — send:run's own dryRun branch of beginSend/record never cleared the lane in time; force-releasing via clearActiveAttemptIf so the next round is not blocked, but this itself is evidence worth investigating rather than a clean outcome.`,
                });
                try {
                  const released = (await ctx.runMutation(RELEASE, {
                    seatId,
                    attemptId: r.attemptId,
                    now: Date.now(),
                  })) as ProbeReleaseResult;
                  if (released.cleared) heldAttemptIds.delete(r.attemptId);
                } catch (releaseErr) {
                  roundErrors.push({
                    round,
                    message: `fallback release of ${r.attemptId} failed: ${releaseErr instanceof Error ? releaseErr.message : String(releaseErr)}`,
                  });
                }
              }
            }
          } catch (err) {
            roundErrors.push({ round, message: err instanceof Error ? err.message : String(err) });
          }
        }

        const finalState = (await ctx.runQuery(STATE, { seatId })) as ProbeSeatState;

        return {
          probe: "raceProbe" as const,
          refused: false,
          reason: null,
          mode,
          seatId,
          repeats: slotPairs.length,
          concurrent: emptyConcurrent(),
          suspendedAttempt: emptySuspendedAttempt(),
          slotStops,
          // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium
          // severity): true only when EVERY round was BOTH conclusive
          // (at least one call actually reserved — a mix of conclusive
          // and inconclusive rounds cannot honestly be reported as "the
          // invariant is proven," only as partially sampled) AND free of
          // a recorded violation. Before this fix, `conclusiveRounds`
          // counted a double reserve (`reservedCount === 2`) the same as
          // a clean single reserve, so the one round that must be a
          // failure could still read `slotConclusive: true`.
          slotConclusive: conclusiveRounds === slotPairs.length && slotViolations.length === 0,
          slotViolations,
          draw: emptyDraw(),
          roundErrors,
          laneCleanOnExit: finalState.activeAttemptId === null,
          notes: [
            ...RACE_NOTES,
            `mode 'slot' ran ${slotPairs.length} real tick:runSlot round(s); ${reservingRounds} produced a genuine reservation (real actionEvents cost charge, claimed outbox row, a scheduled dryRun-gated send:run). Each winner's lane was awaited for its own scheduled send:run to release it naturally through beginSend/record's dryRun branch (budget ${NATURAL_RELEASE_BUDGET_MS}ms); a clearActiveAttemptIf force-release only ran as a fallback, and only when that natural release did not land in time (see roundErrors for any such case).`,
            `${conclusiveRounds} of ${slotPairs.length} round(s) were conclusive (at least one call actually reserved); an inconclusive round proves nothing about the invariant, only that no eligible enrollment was due at that moment.`,
          ],
        };
      } finally {
        // Any attempt this loop claimed and never confirmed released — a
        // release that itself threw, or an early return/throw anywhere
        // above — is released here, same posture as the lane-mode loop's
        // own `finally` below.
        for (const id of heldAttemptIds) {
          await ctx.runMutation(RELEASE, { seatId, attemptId: id, now: Date.now() });
        }
      }
    }

    // (6b) MODE "draw" — Q19 half one, the day-plan draw race (part A).
    // Every round races two `drawDay` mutations on the SAME synthetic
    // seat-local date (today + 365 days, computed once here — an action
    // may read the clock; the query/mutation handlers below never do),
    // then reads the result back and tears it down before the next round,
    // so a repeated draw never collides with the plan the previous round
    // left behind and can never touch a real seat-day (drawDay only ever
    // runs for today).
    if (mode === "draw") {
      // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity):
      // `plan.ts`'s `drawDayForSeat` returns null for BOTH racers — no
      // insert at all — when the seat's governState is
      // provisioning/halted/retired, or paused, or isLocked (its own §(3)
      // eligibility gate). This probe's guards above never checked that,
      // so every round on an ineligible seat (e.g. a freshly-deployed dev
      // seat still in "provisioning") came back `plans: 0` and was
      // recorded as a `draw.violations` entry — a total-failure read on an
      // insert-if-absent invariant that was never actually exercised.
      // Refuse up front instead: `plans: 0` (nothing drawn, seat
      // ineligible) and `plans: 2` (the real double-insert this probe
      // exists to catch) are different findings and must not collide.
      if (
        state0.seatGovernState === "provisioning" ||
        state0.seatGovernState === "halted" ||
        state0.seatGovernState === "retired" ||
        state0.seatPaused === true ||
        state0.seatIsLocked === true
      ) {
        return refuse("probe:seat_not_eligible", seatId, [
          `mode 'draw' refuses on a seat drawDayForSeat itself would draw nothing for: governState=${state0.seatGovernState}, paused=${state0.seatPaused}, isLocked=${state0.seatIsLocked}. Racing an ineligible seat produces plansCreated:0 every round, which is a legitimate no-op, not evidence about the insert-if-absent invariant — use an eligible seat (governState "active", not paused, not locked) to test this half of Q19.`,
        ]);
      }

      const localDate = new Date(Date.now() + 365 * 86_400_000).toISOString().slice(0, 10);
      const draw = emptyDraw();
      draw.ran = true;

      for (let round = 1; round <= args.repeats; round++) {
        draw.rounds++;
        // REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity):
        // the draw itself and the teardown used to share ONE try/catch, so
        // either (a) the `Promise.all` throwing (an OCC write conflict
        // escaping retry) skipped teardown entirely, or (b) a real insert
        // committed while its racer threw. Either way a real plan survived
        // into round N+1, whose two `drawDay` calls then BOTH hit
        // plan.ts's own "already drawn" guard and return null — recorded
        // below as `{round, plans: 0}`, up to `repeats - round` spurious
        // entries that collide with the real double-insert finding this
        // probe exists to catch (the same collision `probe:seat_not_
        // eligible` above already refuses to allow). Splitting the draw
        // from its teardown, and running the teardown UNCONDITIONALLY —
        // whether or not the draw itself threw — is what keeps every
        // later round starting from a genuinely clean seat-day.
        try {
          const [p1, p2] = await Promise.all([
            ctx.runMutation(DRAW_DAY, { seatId, localDate }) as Promise<Id<"dayPlans"> | null>,
            ctx.runMutation(DRAW_DAY, { seatId, localDate }) as Promise<Id<"dayPlans"> | null>,
          ]);
          const created = [p1, p2].filter((p) => p !== null).length;
          draw.plansCreated += created;
          if (created === 1) {
            draw.roundsWithExactlyOnePlan++;
          } else {
            draw.violations.push({ round, plans: created });
          }
        } catch (err) {
          roundErrors.push({
            round,
            message: `drawDay round failed: ${err instanceof Error ? err.message : String(err)}`,
          });
        }

        // ALWAYS read back and tear down whatever exists at this seatId +
        // localDate before the next round runs — a half-applied round
        // (one drawDay committed while the other's OCC conflict escaped
        // to the catch above) still leaves a real plan in place even
        // though `drawFailed` is true.
        let teardownOk = true;
        try {
          const state = (await ctx.runQuery(PROBE_DAY_PLAN_STATE, { seatId, localDate })) as ProbeDayPlanState;
          if (state.planIds.length > 0) {
            const reset = (await ctx.runMutation(PROBE_RESET_DAY, {
              seatId,
              localDate,
              planIds: state.planIds,
            })) as ProbeResetResult;
            if (reset.refused !== null) {
              roundErrors.push({ round, message: `probeResetDay refused: ${reset.refused}` });
              teardownOk = false;
            }
          }
        } catch (err) {
          roundErrors.push({
            round,
            message: `teardown after round failed: ${err instanceof Error ? err.message : String(err)}`,
          });
          teardownOk = false;
        }

        if (teardownOk === false) {
          // The seat-day is left contaminated and every further round
          // would silently under-sample against a plan this probe itself
          // could not clear — stop here rather than record up to
          // `args.repeats - round` more spurious `{plans: 0}` entries.
          roundErrors.push({
            round,
            message: "mode 'draw' stopped early: teardown could not clear the seat-day, further rounds would collide with the leftover plan",
          });
          break;
        }
        // Otherwise the seat-day is confirmed clean — the next round
        // starts fresh whether or not this round's own draw threw.
      }

      return {
        probe: "raceProbe" as const,
        refused: false,
        reason: null,
        mode,
        seatId,
        repeats: args.repeats,
        concurrent: emptyConcurrent(),
        suspendedAttempt: emptySuspendedAttempt(),
        slotStops: {},
        slotConclusive: false,
        slotViolations: [],
        draw,
        roundErrors,
        laneCleanOnExit: true,
        notes: RACE_NOTES,
      };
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
        slotStops: {},
        slotConclusive: false,
        slotViolations: [],
        draw: emptyDraw(),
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
// probeDayPlanState — Q19 half one (part A). Read-only snapshot of every
// dayPlans revision on one seat-local date (the mode "draw" branch's own
// synthetic date, always), plus every still-open slot under them. Bounded,
// no wall clock, no filter — withIndex + take(CAP) throughout.
// ---------------------------------------------------------------------------

export const probeDayPlanState = internalQuery({
  args: { seatId: v.id("seats"), localDate: v.string() },
  returns: v.object({
    planIds: v.array(v.id("dayPlans")),
    planCount: v.number(),
    nonSupersededCount: v.number(),
    openSlotIds: v.array(v.id("slots")),
    truncated: v.boolean(),
  }),
  handler: async (ctx, args) => {
    const plans = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) =>
        q.eq("seatId", args.seatId).eq("localDate", args.localDate),
      )
      .take(PROBE_PLAN_SCAN_CAP);

    let truncated = plans.length >= PROBE_PLAN_SCAN_CAP;
    const openSlotIds: Id<"slots">[] = [];
    for (const plan of plans) {
      const slots = await ctx.db
        .query("slots")
        .withIndex("by_plan_and_index", (q) => q.eq("planId", plan._id))
        .take(PROBE_SLOT_SCAN_CAP);
      if (slots.length >= PROBE_SLOT_SCAN_CAP) truncated = true;
      for (const slot of slots) {
        if (slot.state === "open") openSlotIds.push(slot._id);
      }
    }

    return {
      planIds: plans.map((p) => p._id),
      planCount: plans.length,
      nonSupersededCount: plans.filter((p) => !p.superseded).length,
      openSlotIds,
      truncated,
    };
  },
});

// ---------------------------------------------------------------------------
// probeSlotSeats — Q19 half two (part B). REVIEW FIX (2026-09-19, WPU11
// confirmed finding, medium severity): reads each supplied slot's OWN
// `seatId` back, direct `db.get`s only (bounded by construction — never a
// scan), so mode "slot" can refuse BEFORE racing anything if a caller
// supplied a slot that does not belong to the probe's own seat. `null`
// means the slot id does not resolve at all.
// ---------------------------------------------------------------------------

export const probeSlotSeats = internalQuery({
  args: { slotIds: v.array(v.id("slots")) },
  returns: v.array(v.object({ slotId: v.id("slots"), seatId: v.union(v.id("seats"), v.null()) })),
  handler: async (ctx, args) => {
    const rows: ProbeSlotSeatRow[] = [];
    for (const slotId of args.slotIds) {
      const slot = await ctx.db.get("slots", slotId);
      rows.push({ slotId, seatId: slot ? slot.seatId : null });
    }
    return rows;
  },
});

// ---------------------------------------------------------------------------
// probeResetDay — Q19 half one (part A). THIS IS THE ONLY FUNCTION IN THE
// PACKAGE THAT DELETES ROWS, so its guards are the design, checked in this
// order: (1) dryRun, read fresh off the global control row; (2) bounds on
// how many plan ids a single call may carry; (3) every id re-read and
// checked against the caller's own seatId/localDate BEFORE anything is
// deleted — a single mismatch refuses the WHOLE call, deleting nothing,
// rather than deleting the ids that did match. Only ids the mode "draw"
// branch itself just read back for its own synthetic (today + 365 days)
// date are ever passed here, so this can never reach a real seat-day.
// ---------------------------------------------------------------------------

export const probeResetDay = internalMutation({
  args: { seatId: v.id("seats"), localDate: v.string(), planIds: v.array(v.id("dayPlans")) },
  returns: v.object({
    refused: v.union(v.string(), v.null()),
    plansDeleted: v.number(),
    slotsDeleted: v.number(),
    jobsCancelled: v.number(),
  }),
  handler: async (ctx, args) => {
    // (1) dry-run guard, exactly like every other write path in this file
    // — the deployment-wide control row (readControl(ctx, null)), never an
    // argument the caller could set.
    const control = await readControl(ctx, null);
    if (control.dryRun !== true) {
      return { refused: "probe:dry_run_not_engaged", plansDeleted: 0, slotsDeleted: 0, jobsCancelled: 0 };
    }

    // (2) bounds.
    if (args.planIds.length > PROBE_PLAN_SCAN_CAP) {
      return { refused: "probe:bad_bounds", plansDeleted: 0, slotsDeleted: 0, jobsCancelled: 0 };
    }

    // (3) re-read and verify EVERY id before deleting ANY of them.
    const plans: Doc<"dayPlans">[] = [];
    for (const id of args.planIds) {
      const plan = await ctx.db.get("dayPlans", id);
      if (!plan || plan.seatId !== args.seatId || plan.localDate !== args.localDate) {
        return { refused: "probe:teardown_id_mismatch", plansDeleted: 0, slotsDeleted: 0, jobsCancelled: 0 };
      }
      plans.push(plan);
    }

    let slotsDeleted = 0;
    let jobsCancelled = 0;
    for (const plan of plans) {
      const slots = await ctx.db
        .query("slots")
        .withIndex("by_plan_and_index", (q) => q.eq("planId", plan._id))
        .take(PROBE_SLOT_SCAN_CAP);
      for (const slot of slots) {
        if (slot.jobId !== undefined) {
          try {
            await ctx.scheduler.cancel(slot.jobId);
            jobsCancelled++;
          } catch {
            // Cancelling an already-completed job throws (note 08 §2.6) —
            // the slot is deleted below regardless of whether its job was
            // still pending.
          }
        }
        await ctx.db.delete("slots", slot._id);
        slotsDeleted++;
      }
      await ctx.db.delete("dayPlans", plan._id);
    }

    return { refused: null, plansDeleted: plans.length, slotsDeleted, jobsCancelled };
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
  "MEASURED ARTIFACT, WPU11 execution pass 2026-09-19: on this deployment `_scheduled_functions.completedTime` does NOT carry the job's real wall-clock completion instant. It lags, converging to exactly the timestamp of the PREVIOUS job in the series, so `completedTime - scheduledTime` converges to MINUS ONE inter-job interval. Reproduced at two intervals in the same session: -36000 ms at a 36 s spacing (jobs 100, spanMinutes 60) and -9000 ms at a 9 s spacing (jobs 20, spanMinutes 3). Adding one interval back recovers a median that matches an independent source to within 2 ms, but its TAIL is contaminated whenever unrelated traffic commits between two jobs, so the correction is good for a median and not for a p90/p99. THE TRUSTWORTHY SOURCE IS THE DEPLOYMENT'S OWN FUNCTION LOG: `npx convex logs --history <n> --success --jsonl --deployment <name>`, filtered to `identifier: \"ops:probeTick\"`, `kind: \"Completion\"`, whose `timestamp` is real. Measured that way: p50 18 ms, p90 45 ms, p99 52 ms, max 52 ms over 20 jobs. See tools/linkedin/runs/2026-09-19-wpu11-q20-lateness-live.json.",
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

// ---------------------------------------------------------------------------
// probeLateness — Q20, the measurement's read half (part C). Reads each
// scheduled job through the two-argument system form (note 08 §2.7;
// guidelines' `_storage` example is the same shape). No wall clock. Bounded
// to 200 ids in one call — an empty array above that, never a throw, so a
// caller that mis-sizes its own batch gets an obviously-wrong (empty)
// answer rather than a crash.
// ---------------------------------------------------------------------------

export const probeLateness = internalQuery({
  args: { jobIds: v.array(v.id("_scheduled_functions")) },
  returns: v.array(
    v.object({
      jobId: v.id("_scheduled_functions"),
      state: v.string(),
      scheduledTime: v.number(),
      completedTime: v.union(v.number(), v.null()),
    }),
  ),
  handler: async (ctx, args) => {
    if (args.jobIds.length > 200) return [];

    const out: ProbeLatenessRow[] = [];
    for (const jobId of args.jobIds) {
      const job = await ctx.db.system.get("_scheduled_functions", jobId);
      if (!job) continue;
      out.push({
        jobId,
        state: job.state.kind,
        scheduledTime: job.scheduledTime,
        completedTime: job.completedTime ?? null,
      });
    }
    return out;
  },
});

// ---------------------------------------------------------------------------
// latenessMeasure — Q20, the measurement's action half (part C). An action
// times out at 10 minutes and latenessProbe's own span is 60 minutes, so
// the measurement can never be a sleep inside the same call — it is this
// SECOND call, made once the scheduled jobs have had time to fire.
//
// NAME THE QUANTITY HONESTLY: `completedTime - scheduledTime` is START
// LATENESS PLUS THE JOB'S OWN EXECUTION TIME, not a pure start delay.
//
// AND READ LATENESS_NOTES BEFORE TRUSTING THE NUMBER AT ALL. WPU11's live
// run found that `completedTime` on this deployment lags by exactly one
// inter-job interval, which makes this difference NEGATIVE and useless as
// published. This function is left as it is — it reports what the system
// table actually says, and rewriting it to "correct" the artifact would
// bake a guess into the measurement — but nothing may quote its
// percentiles as a scheduler lateness figure without the function-log
// cross-check LATENESS_NOTES names.
// `probeTick` is a no-op mutation, so the execution term is near zero here
// — but this number must never be reported as a pure start delay, in this
// file's own `notes` or in anything WPU11 writes from it.
// ---------------------------------------------------------------------------

export const latenessMeasure = internalAction({
  args: { jobIds: v.array(v.id("_scheduled_functions")) },
  returns: v.object({
    measured: v.boolean(),
    source: v.literal("_scheduled_functions"),
    bucketEdgesMs: v.array(v.number()),
    counts: v.array(v.number()),
    sampleCount: v.number(),
    p50Ms: v.union(v.number(), v.null()),
    p90Ms: v.union(v.number(), v.null()),
    p99Ms: v.union(v.number(), v.null()),
    maxMs: v.union(v.number(), v.null()),
    pending: v.number(),
    notes: v.array(v.string()),
  }),
  handler: async (ctx, args) => {
    const notes: string[] = [
      "This is START LATENESS PLUS the job's own execution time, not a pure start delay: probeTick is a no-op mutation so the execution term is near zero here, but the number must never be reported as a pure start delay.",
    ];

    const empty = {
      measured: false,
      source: "_scheduled_functions" as const,
      bucketEdgesMs: LATENESS_BUCKET_EDGES_MS,
      counts: LATENESS_BUCKET_EDGES_MS.map(() => 0),
      sampleCount: 0,
      p50Ms: null,
      p90Ms: null,
      p99Ms: null,
      maxMs: null,
      pending: 0,
    };

    if (args.jobIds.length > 200) {
      notes.push("probe:bad_bounds: more than 200 jobIds given; refusing to read any of them.");
      return { ...empty, notes };
    }

    const rows = (await ctx.runQuery(PROBE_LATENESS, { jobIds: args.jobIds })) as ProbeLatenessRow[];

    const foundIds = new Set(rows.map((r) => r.jobId));
    const missing = args.jobIds.filter((id) => !foundIds.has(id)).length;
    if (missing > 0) {
      notes.push(`${missing} of ${args.jobIds.length} jobIds named no _scheduled_functions row; excluded.`);
    }

    const samples: number[] = [];
    let pending = missing;
    for (const row of rows) {
      if (row.completedTime === null) {
        pending++;
        continue;
      }
      samples.push(row.completedTime - row.scheduledTime);
    }

    if (pending > missing) {
      notes.push(
        `probe:jobs_not_complete: ${pending - missing} of ${rows.length} read rows have not completed yet; excluded from the distribution below.`,
      );
    }

    samples.sort((a, b) => a - b);
    const counts = LATENESS_BUCKET_EDGES_MS.map(() => 0);
    for (const sample of samples) {
      let bucket = LATENESS_BUCKET_EDGES_MS.length - 1;
      for (let i = 0; i < LATENESS_BUCKET_EDGES_MS.length; i++) {
        const nextEdge = LATENESS_BUCKET_EDGES_MS[i + 1];
        if (nextEdge === undefined || sample < nextEdge) {
          bucket = i;
          break;
        }
      }
      counts[bucket]++;
    }

    const percentile = (p: number): number | null => {
      if (samples.length === 0) return null;
      const idx = Math.min(samples.length - 1, Math.floor((p / 100) * samples.length));
      return samples[idx];
    };

    return {
      measured: pending === 0,
      source: "_scheduled_functions" as const,
      bucketEdgesMs: LATENESS_BUCKET_EDGES_MS,
      counts,
      sampleCount: samples.length,
      p50Ms: percentile(50),
      p90Ms: percentile(90),
      p99Ms: percentile(99),
      maxMs: samples.length > 0 ? samples[samples.length - 1] : null,
      pending,
      notes,
    };
  },
});
