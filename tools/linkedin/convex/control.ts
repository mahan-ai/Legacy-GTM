/**
 * control.ts — every gate a write path must consult BEFORE it causes an
 * effect, and nothing that causes one (WPU2 unit boundary).
 *
 * This file owns three things:
 *   1. `readControl` — the global + seat kill switch, read fresh (no cache,
 *      §7.11) at the top of every mutation that is about to CAUSE a new
 *      external effect (invariant I12).
 *   2. `readSuppressionVerdict` — the one true suppression rule. A later
 *      package (WPU4/WPU5's `suppression.ts`, which owns the Attio refresh
 *      *action*) MUST call this helper rather than re-deriving the hold
 *      logic — the monotonic write, the sticky localHold, and the
 *      no-row-means-unknown default all live here and only here.
 *   3. `readOrderTombstone` — the abandoned-orderKey read WPU9's orders.ts
 *      consults in the same transaction it would insert an enrollment,
 *      including when no enrollment exists yet (round two F5).
 *
 * What this file deliberately does NOT hold: the Attio refresh action
 * (suppression.ts), orders.create / the cancel route (orders.ts), or
 * abandonAttempt. Those packages CALL into this file; they do not
 * reimplement it.
 *
 * The one hard invariant baked into every verb below: ABSENCE IS NEVER AN
 * ANSWER. A missing global control row reads as paused. A missing
 * suppressions row reads as unknown, and unknown holds the write. A fresh
 * deployment therefore sends nothing until a named human runs `resume`,
 * and a person this engine has never checked is never contacted on the
 * strength of that silence.
 *
 * maxActionsPerTick is PINNED AT 1 (S34): every verb in this file that
 * writes a control row writes 1, never anything else. A stored value other
 * than 1 is not honoured — it is reported as invariant breach
 * "max_actions_per_tick" and readControl refuses to cause. Two actions in
 * one tick on one seat is exactly the second-write-in-flight invariant I6
 * forbids, and this file has no fencing token strong enough to allow it.
 *
 * mayCause vs mayRecord (review F2): a pause blocks CAUSING a new effect
 * and never blocks RECORDING one. send.record, the reconciler, the polls
 * and the mirror repair must stay callable while paused — that is why
 * `mayRecord` is unconditionally `true`. Callers that record a result are
 * responsible for never using that record to advance a stopped sequence;
 * that is their rule, not this file's.
 *
 * Two representations of "is this seat paused", by design: the `control`
 * table's seat-scope row (scope = the seat's `seatId` string) is what
 * `readControl` reads to gate a write path, fresh, every time. `seats.paused`
 * / `seats.pauseReason` are a mirror of that same fact for cheap direct
 * reads (the `status` query and any dashboard over the seats table) — kept
 * in sync by `seatPause` / `seatResume` in the same transaction as the
 * control-row write, so the two can never drift.
 */
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalMutation, internalQuery, MutationCtx, QueryCtx } from "./_generated/server";
import { Id } from "./_generated/dataModel";

// ---------------------------------------------------------------------------
// Constants (§6.2, S34)
// ---------------------------------------------------------------------------

/** A suppressions row older than this is stale and holds the write (§6.2). */
export const SUPPRESSION_MAX_AGE_MS = 15 * 60 * 1000;

/** Bounded seat scan for a global operation — never `.collect()` seats. */
export const SEAT_SCAN_CAP = 100;

/**
 * Bounded open-slot read per seat per batch — never `.collect()` slots.
 *
 * Sized so SEAT_SCAN_CAP * OPEN_SLOT_BATCH stays well under Convex's
 * per-transaction limits (note 08 §1.5: 32,000 documents scanned, 16,000
 * written — docs.convex.dev/production/state/limits). `pause` runs one
 * page of this arithmetic INLINE, in the same transaction as the
 * control-row write: at 100 seats * 100 slots that is at most 10,000
 * patched documents (well under the 16,000 write cap) and at most ~20,100
 * scanned (seat page + slot query + one scheduled-function lookup per
 * slot, well under the 32,000 read cap). `status` runs the same seats *
 * slots product read-only. Anything past this page goes through the
 * existing `cancelOpenSlotsBatch` continuation, never a bigger inline
 * batch.
 */
export const OPEN_SLOT_BATCH = 100;

const FIVE_DAYS_MS = 5 * 24 * 60 * 60 * 1000;

const GLOBAL_SCOPE = "global";

// ---------------------------------------------------------------------------
// readControl
// ---------------------------------------------------------------------------

export type ControlRead = {
  globalPaused: boolean;
  seatPaused: boolean;
  dryRun: boolean;
  maxActionsPerTick: number;
  /** !globalPaused && !seatPaused && maxActionsPerTick === 1 */
  mayCause: boolean;
  /** ALWAYS true (review F2) — a pause never blocks recording a result. */
  mayRecord: boolean;
  pauseScope: "global" | "seat" | null;
  reason: "control:paused" | "control:dry_run" | null;
  invariantBreach: "max_actions_per_tick" | "missing_global_row" | "missing_seat_row" | null;
};

/** Reads a scope's control row by the `by_scope` index. Not exported: every
 * caller that needs a control row goes through `readControl`, which is the
 * one place the global-row-missing and maxActionsPerTick rules are applied. */
async function readControlRow(ctx: MutationCtx | QueryCtx, scope: string) {
  return await ctx.db
    .query("control")
    .withIndex("by_scope", (q) => q.eq("scope", scope))
    .unique();
}

/**
 * The kill switch, read fresh in the same transaction as the write it is
 * about to gate. Every mutation reads committed state at its start (§7.11),
 * so there is no cache layer to bypass here — this function only adds the
 * invariant rules on top of a plain read.
 *
 * Reads the `global` row first, then — when `seatId` is given — looks the
 * seat up to find its `seatId` string (the seats table's business key, not
 * its Convex `_id`) and reads that scope's row too. Both reads happen in
 * the same transaction as the caller's.
 */
export async function readControl(
  ctx: MutationCtx | QueryCtx,
  seatId: Id<"seats"> | null,
): Promise<ControlRead> {
  const globalRow = await readControlRow(ctx, GLOBAL_SCOPE);

  let seatRow: Awaited<ReturnType<typeof readControlRow>> = null;
  let seatUnresolved = false;
  if (seatId !== null) {
    const seat = await ctx.db.get("seats", seatId);
    if (seat) {
      seatRow = await readControlRow(ctx, seat.seatId);
    } else {
      // The caller passed an Id<"seats"> that does not resolve to a seat
      // document — a restore that dropped the row, a seat retired between
      // reserve and beginSend, a bad argument upstream. Absence is never an
      // answer (this file's own header, lines 23-28): fail closed exactly
      // like a missing global row, never fall through to "not paused".
      seatUnresolved = true;
    }
  }

  // Absence is never an answer: a missing global row is a fresh deployment
  // (or a data-loss event) and both send nothing until a named human runs
  // `resume`.
  if (!globalRow) {
    return {
      globalPaused: true,
      seatPaused: seatRow?.paused ?? seatUnresolved,
      dryRun: false,
      maxActionsPerTick: 1,
      mayCause: false,
      mayRecord: true,
      pauseScope: "global",
      reason: "control:paused",
      invariantBreach: "missing_global_row",
    };
  }

  if (seatUnresolved) {
    return {
      globalPaused: globalRow.paused,
      seatPaused: true,
      dryRun: globalRow.dryRun,
      maxActionsPerTick: 1,
      mayCause: false,
      mayRecord: true,
      pauseScope: "seat",
      reason: "control:paused",
      invariantBreach: "missing_seat_row",
    };
  }

  const globalPaused = globalRow.paused;
  const seatPaused = seatRow?.paused ?? false;
  const dryRun = globalRow.dryRun;

  // maxActionsPerTick is pinned at 1 everywhere this file writes it. Check
  // whichever row is actually in play (global always; the seat row too when
  // one was read) and report the first offending value.
  let maxActionsPerTick = 1;
  let invariantBreach: ControlRead["invariantBreach"] = null;
  if (globalRow.maxActionsPerTick !== 1) {
    maxActionsPerTick = globalRow.maxActionsPerTick;
    invariantBreach = "max_actions_per_tick";
  } else if (seatRow && seatRow.maxActionsPerTick !== 1) {
    maxActionsPerTick = seatRow.maxActionsPerTick;
    invariantBreach = "max_actions_per_tick";
  }

  let pauseScope: ControlRead["pauseScope"] = null;
  let reason: ControlRead["reason"] = null;
  if (globalPaused) {
    pauseScope = "global";
    reason = "control:paused";
  } else if (seatPaused) {
    pauseScope = "seat";
    reason = "control:paused";
  } else if (dryRun) {
    reason = "control:dry_run";
  }

  return {
    globalPaused,
    seatPaused,
    dryRun,
    maxActionsPerTick,
    mayCause: !globalPaused && !seatPaused && maxActionsPerTick === 1,
    mayRecord: true,
    pauseScope,
    reason,
    invariantBreach,
  };
}

// ---------------------------------------------------------------------------
// Upsert helper for control rows (used by pause/resume/seatPause/seatResume/
// setDryRun — every verb that writes a control row goes through this so the
// "missing row defaults to paused" rule can never be undone by a partial
// insert from one of the less-central verbs, e.g. setDryRun running before
// any pause/resume has ever touched a scope).
// ---------------------------------------------------------------------------

type ControlPatch = Partial<{
  paused: boolean;
  dryRun: boolean;
  engagedBy: string;
  engagedAt: number;
  reason: string;
  maxActionsPerTick: number;
  updatedAt: number;
}>;

async function upsertControlRow(ctx: MutationCtx, scope: string, patch: ControlPatch) {
  const existing = await readControlRow(ctx, scope);
  if (existing) {
    await ctx.db.patch("control", existing._id, patch);
    return existing._id;
  }
  // A brand-new row defaults to paused: a scope with no history should never
  // become active as a side effect of, say, setDryRun running first.
  return await ctx.db.insert("control", {
    scope,
    paused: true,
    dryRun: false,
    engagedBy: "",
    engagedAt: 0,
    reason: "",
    maxActionsPerTick: 1,
    updatedAt: 0,
    ...patch,
  });
}

// ---------------------------------------------------------------------------
// Open-slot cancellation (pause / seatPause behaviour)
// ---------------------------------------------------------------------------

async function cancelOpenSlotsForSeat(
  ctx: MutationCtx,
  seatId: Id<"seats">,
  expiredReason: "govern:kill_switch_global" | "govern:kill_switch_seat",
) {
  const slots = await ctx.db
    .query("slots")
    .withIndex("by_seat_and_state_and_at", (q) => q.eq("seatId", seatId).eq("state", "open"))
    .take(OPEN_SLOT_BATCH);

  let cancelled = 0;
  for (const slot of slots) {
    if (slot.jobId) {
      // Cancelling a completed scheduled function throws and would roll the
      // whole pause back (2.6) — read its state first and cancel only a
      // still-pending job.
      const job = await ctx.db.system.get("_scheduled_functions", slot.jobId);
      if (job && job.state.kind === "pending") {
        await ctx.scheduler.cancel(slot.jobId);
      }
    }
    // A cancelled job means this slot will never run: leaving it "open"
    // would make the day plan lie. Never touch a "consumed" slot — it isn't
    // read by this query (the index range is pinned to state "open") so
    // that invariant (I9) holds by construction, not by a runtime check.
    await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason, jobId: undefined });
    cancelled++;
  }
  return { cancelled, more: slots.length === OPEN_SLOT_BATCH };
}

async function cancelOpenSlotsGlobal(ctx: MutationCtx, cursor: string | null) {
  // Paginated, not a bare `.take(SEAT_SCAN_CAP)` with no cursor: without a
  // cursor this reads the exact same first SEAT_SCAN_CAP seats on every
  // self-schedule (nothing about a seat document changes when its slots are
  // cancelled), so at >=SEAT_SCAN_CAP seats `more` was permanently true and
  // seat #(SEAT_SCAN_CAP + 1) onward was never reached.
  const page = await ctx.db
    .query("seats")
    .withIndex("by_seatId")
    .paginate({ numItems: SEAT_SCAN_CAP, cursor });
  let cancelled = 0;
  let seatOverflowed = false; // this page's own seat had >OPEN_SLOT_BATCH open slots
  for (const seat of page.page) {
    const result = await cancelOpenSlotsForSeat(ctx, seat._id, "govern:kill_switch_global");
    cancelled += result.cancelled;
    if (result.more) seatOverflowed = true;
  }
  // A seat that overflowed its own slot batch still has open slots on THIS
  // page — retry the same page (same cursor) before advancing, rather than
  // treating the page as consumed.
  if (seatOverflowed) {
    return { cancelled, more: true, continueCursor: cursor };
  }
  return { cancelled, more: !page.isDone, continueCursor: page.isDone ? null : page.continueCursor };
}

/**
 * Continuation worker for a slot-cancellation batch that came back full —
 * either a whole-deployment pause with more than SEAT_SCAN_CAP seats, or one
 * seat with more than OPEN_SLOT_BATCH open slots. `pause` and `seatPause`
 * run the first batch inline (in the same transaction as the control-row
 * write) and only reach for this to finish the rest.
 */
export const cancelOpenSlotsBatch = internalMutation({
  args: {
    scope: v.union(v.literal("global"), v.literal("seat")),
    seatId: v.optional(v.id("seats")),
    reason: v.string(),
    // "global" scope only: where the seat scan left off. Absent/null means
    // start (or restart, on a per-seat slot overflow) from the top.
    cursor: v.optional(v.union(v.string(), v.null())),
  },
  returns: v.object({ cancelled: v.number(), more: v.boolean() }),
  handler: async (ctx, args) => {
    let result: { cancelled: number; more: boolean; continueCursor?: string | null };
    if (args.scope === "seat") {
      if (!args.seatId) throw new Error("cancelOpenSlotsBatch: scope 'seat' requires seatId");
      result = await cancelOpenSlotsForSeat(ctx, args.seatId, "govern:kill_switch_seat");
    } else {
      result = await cancelOpenSlotsGlobal(ctx, args.cursor ?? null);
    }
    if (result.more) {
      await ctx.scheduler.runAfter(0, internal.control.cancelOpenSlotsBatch, {
        scope: args.scope,
        seatId: args.seatId,
        reason: args.reason,
        cursor: args.scope === "global" ? (result.continueCursor ?? null) : undefined,
      });
    }
    return { cancelled: result.cancelled, more: result.more };
  },
});

// ---------------------------------------------------------------------------
// pause / resume / seatPause / seatResume / setDryRun
// ---------------------------------------------------------------------------

export const pause = internalMutation({
  args: { by: v.string(), reason: v.string() },
  returns: v.object({ cancelled: v.number(), more: v.boolean() }),
  handler: async (ctx, args) => {
    const now = Date.now();
    await upsertControlRow(ctx, GLOBAL_SCOPE, {
      paused: true,
      engagedBy: args.by,
      engagedAt: now,
      reason: args.reason,
      maxActionsPerTick: 1,
      updatedAt: now,
    });
    const result = await cancelOpenSlotsGlobal(ctx, null);
    if (result.more) {
      await ctx.scheduler.runAfter(0, internal.control.cancelOpenSlotsBatch, {
        scope: "global" as const,
        reason: args.reason,
        cursor: result.continueCursor ?? null,
      });
    }
    return { cancelled: result.cancelled, more: result.more };
  },
});

export const resume = internalMutation({
  args: { by: v.string(), reason: v.string() },
  returns: v.null(),
  handler: async (ctx, args) => {
    const now = Date.now();
    await upsertControlRow(ctx, GLOBAL_SCOPE, {
      paused: false,
      engagedBy: args.by,
      engagedAt: now,
      reason: args.reason,
      maxActionsPerTick: 1,
      updatedAt: now,
    });
    // A seat coming back must not inherit a plan drawn for a day it did not
    // work (§3.9). This never touches the seats table itself — resume does
    // not, and must not, clear governState "halted" or any activeAttempt*
    // field (I6, review F1): a seat blocked on an uncertain attempt is a
    // reconciliation, not a pause.
    await ctx.scheduler.runAfter(0, internal.plan.drawAllSeats, {});
    return null;
  },
});

export const seatPause = internalMutation({
  args: { seatId: v.id("seats"), by: v.string(), reason: v.string() },
  returns: v.object({ cancelled: v.number(), more: v.boolean() }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`seatPause: unknown seat ${args.seatId}`);
    const now = Date.now();
    await upsertControlRow(ctx, seat.seatId, {
      paused: true,
      engagedBy: args.by,
      engagedAt: now,
      reason: args.reason,
      maxActionsPerTick: 1,
      updatedAt: now,
    });
    // Mirror the fact onto the seat doc itself so status (and anything else
    // reading seats directly) sees it without a control-table join. Kept in
    // the same transaction as the control-row write, so the two never drift.
    await ctx.db.patch("seats", args.seatId, { paused: true, pauseReason: args.reason });
    const result = await cancelOpenSlotsForSeat(ctx, args.seatId, "govern:kill_switch_seat");
    if (result.more) {
      await ctx.scheduler.runAfter(0, internal.control.cancelOpenSlotsBatch, {
        scope: "seat" as const,
        seatId: args.seatId,
        reason: args.reason,
      });
    }
    return result;
  },
});

export const seatResume = internalMutation({
  args: {
    seatId: v.id("seats"),
    by: v.string(),
    reason: v.string(),
    rampResetLocalDate: v.optional(v.string()),
  },
  returns: v.object({ rampReset: v.boolean() }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`seatResume: unknown seat ${args.seatId}`);
    const now = Date.now();

    // The 5-day dormancy clock is write-based (schema.ts's own comment on
    // `lastWriteAt`: "90s floor and 5-day dormancy"), never pause-based.
    // `control.engagedAt` is stamped forward on EVERY control-row write,
    // including a repeat `seatPause` on an already-paused seat, so an
    // operator (or an automated halt path) re-pausing daily would keep a
    // seat dormant for weeks reading as "paused under an hour ago" and
    // never trip this rule. `seats.lastWriteAt` only moves on an actual
    // completed action, which is what "dormant" is supposed to mean. No
    // `lastWriteAt` at all (a seat that has never completed a write, e.g.
    // brand new) has no dormancy evidence to act on and is not treated as
    // dormant by this rule.
    const wasPausedOver5Days = seat.lastWriteAt !== undefined && now - seat.lastWriteAt > FIVE_DAYS_MS;

    await upsertControlRow(ctx, seat.seatId, {
      paused: false,
      engagedBy: args.by,
      engagedAt: now,
      reason: args.reason,
      maxActionsPerTick: 1,
      updatedAt: now,
    });

    let rampReset = false;
    const seatPatch: Record<string, unknown> = { paused: false, pauseReason: undefined };
    if (wasPausedOver5Days) {
      // Computing the seat-local date needs WPU1's timezones module, which
      // this unit may not import. Fail closed rather than guess: refuse by
      // naming the missing argument.
      if (!args.rampResetLocalDate) {
        throw new Error(
          "seatResume: seat was paused more than 5 days; rampResetLocalDate is required to reset ramp to W1",
        );
      }
      seatPatch.rampStage = 1;
      seatPatch.rampStageStartedOn = args.rampResetLocalDate;
      rampReset = true;
    }
    // This never touches governState, activeAttemptId, or activeAttemptState:
    // un-halting is a separate, deliberately annoying act, and a seat blocked
    // on an uncertain attempt is a reconciliation, not a pause (I6, review
    // F1). The only fields patched here are paused/pauseReason and, on the
    // 5-day rule, rampStage/rampStageStartedOn.
    await ctx.db.patch("seats", args.seatId, seatPatch);

    await ctx.scheduler.runAfter(0, internal.plan.drawAllSeats, {});
    return { rampReset };
  },
});

export const setDryRun = internalMutation({
  args: { dryRun: v.boolean(), by: v.string(), reason: v.string() },
  returns: v.null(),
  handler: async (ctx, args) => {
    const now = Date.now();
    await upsertControlRow(ctx, GLOBAL_SCOPE, {
      dryRun: args.dryRun,
      engagedBy: args.by,
      engagedAt: now,
      reason: args.reason,
      maxActionsPerTick: 1,
      updatedAt: now,
    });
    return null;
  },
});

// ---------------------------------------------------------------------------
// status
// ---------------------------------------------------------------------------

type StatusSeat = {
  _id: Id<"seats">;
  seatId: string;
  governState: string;
  unipileStatus: string;
  isLocked: boolean;
  paused: boolean;
  pauseReason: string | null;
  activeAttemptId: string | null;
  activeAttemptState: string | null;
  activeAttemptActionKey: string | null;
  activeAttemptStartedAt: number | null;
  attemptsStarted: number;
  attemptsResolved: number;
  lastAttemptResolvedAt: number | null;
  healthCheckedAt: number | null;
  observedInvitesAsOf: number | null;
  pendingInvitesAsOf: number | null;
  openSlots: number;
  openSlotsTruncated: boolean;
  blocked: boolean;
};

const statusSeatValidator = v.object({
  _id: v.id("seats"),
  seatId: v.string(),
  governState: v.string(),
  unipileStatus: v.string(),
  isLocked: v.boolean(),
  paused: v.boolean(),
  pauseReason: v.union(v.string(), v.null()),
  activeAttemptId: v.union(v.string(), v.null()),
  activeAttemptState: v.union(v.string(), v.null()),
  activeAttemptActionKey: v.union(v.string(), v.null()),
  activeAttemptStartedAt: v.union(v.number(), v.null()),
  attemptsStarted: v.number(),
  attemptsResolved: v.number(),
  lastAttemptResolvedAt: v.union(v.number(), v.null()),
  healthCheckedAt: v.union(v.number(), v.null()),
  observedInvitesAsOf: v.union(v.number(), v.null()),
  pendingInvitesAsOf: v.union(v.number(), v.null()),
  openSlots: v.number(),
  openSlotsTruncated: v.boolean(),
  blocked: v.boolean(),
});

export const status = internalQuery({
  args: { now: v.number() },
  returns: v.object({
    now: v.number(),
    global: v.union(
      v.object({
        paused: v.boolean(),
        dryRun: v.boolean(),
        maxActionsPerTick: v.number(),
        engagedBy: v.string(),
        engagedAt: v.number(),
        reason: v.string(),
        updatedAt: v.number(),
      }),
      v.null(),
    ),
    seats: v.array(statusSeatValidator),
    blockedSeats: v.number(),
    seatsTruncated: v.boolean(),
  }),
  handler: async (ctx, args) => {
    // A query must not read the wall clock; `now` is the caller's clock,
    // echoed back so it travels with the rest of the snapshot.
    const globalRow = await readControlRow(ctx, GLOBAL_SCOPE);

    const seatDocs = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP);
    const seatsTruncated = seatDocs.length === SEAT_SCAN_CAP;

    let blockedSeats = 0;
    const seats: StatusSeat[] = [];
    for (const seat of seatDocs) {
      // A blocked seat looks exactly like a quiet one unless this is
      // reported, so this read is bounded but never skipped.
      const openSlots = await ctx.db
        .query("slots")
        .withIndex("by_seat_and_state_and_at", (q) => q.eq("seatId", seat._id).eq("state", "open"))
        .take(OPEN_SLOT_BATCH);

      const blocked = seat.activeAttemptId !== undefined;
      if (blocked) blockedSeats++;

      seats.push({
        _id: seat._id,
        seatId: seat.seatId,
        governState: seat.governState,
        unipileStatus: seat.unipileStatus,
        isLocked: seat.isLocked,
        paused: seat.paused,
        pauseReason: seat.pauseReason ?? null,
        activeAttemptId: seat.activeAttemptId ?? null,
        activeAttemptState: seat.activeAttemptState ?? null,
        activeAttemptActionKey: seat.activeAttemptActionKey ?? null,
        activeAttemptStartedAt: seat.activeAttemptStartedAt ?? null,
        attemptsStarted: seat.attemptsStarted,
        attemptsResolved: seat.attemptsResolved,
        lastAttemptResolvedAt: seat.lastAttemptResolvedAt ?? null,
        healthCheckedAt: seat.healthCheckedAt ?? null,
        observedInvitesAsOf: seat.observedInvitesAsOf ?? null,
        pendingInvitesAsOf: seat.pendingInvitesAsOf ?? null,
        openSlots: openSlots.length,
        openSlotsTruncated: openSlots.length === OPEN_SLOT_BATCH,
        blocked,
      });
    }

    return {
      now: args.now,
      global: globalRow
        ? {
            paused: globalRow.paused,
            dryRun: globalRow.dryRun,
            maxActionsPerTick: globalRow.maxActionsPerTick,
            engagedBy: globalRow.engagedBy ?? "",
            engagedAt: globalRow.engagedAt ?? 0,
            reason: globalRow.reason ?? "",
            updatedAt: globalRow.updatedAt,
          }
        : null,
      seats,
      blockedSeats,
      seatsTruncated,
    };
  },
});

// ---------------------------------------------------------------------------
// Suppression verdict (round two F1)
// ---------------------------------------------------------------------------

export type SuppressionVerdict = {
  state: "clear" | "suppressed" | "unknown";
  reasons: string[];
  observedAt: number | null;
  ageMs: number | null;
  localHold: boolean;
  emailWindowOpenUntil: number | null;
  hold:
    | null
    | "sequence:suppression_stale"
    | "sequence:do_not_contact"
    | "sequence:unsubscribed"
    | "sequence:channel_window_open";
  holdDetail: string | null;
};

/** Maps a single suppression/local-hold reason string to its closed hold
 * code. Unrecognised reasons fall back to do_not_contact — the conservative
 * choice, since anything logged as a reason to hold is, at minimum, a
 * reason not to guess "clear". */
function holdCodeForReason(reason: string | undefined): SuppressionVerdict["hold"] {
  if (reason === "unsubscribed") return "sequence:unsubscribed";
  if (reason === "email_window_open") return "sequence:channel_window_open";
  return "sequence:do_not_contact";
}

/**
 * The one true suppression rule (round two F1). No row means unknown, and
 * unknown holds the write — this is what makes "the engine may never write
 * a clear it did not read" enforceable everywhere a send is about to
 * happen, not just at recordSuppression's write path.
 */
export async function readSuppressionVerdict(
  ctx: MutationCtx | QueryCtx,
  personId: string,
  now: number,
  maxAgeMs: number = SUPPRESSION_MAX_AGE_MS,
): Promise<SuppressionVerdict> {
  const row = await ctx.db
    .query("suppressions")
    .withIndex("by_personId", (q) => q.eq("personId", personId))
    .unique();

  if (!row) {
    return {
      state: "unknown",
      reasons: [],
      observedAt: null,
      ageMs: null,
      localHold: false,
      emailWindowOpenUntil: null,
      hold: "sequence:suppression_stale",
      holdDetail: "no_row",
    };
  }

  const ageMs = now - row.observedAt;
  const localHold = row.localHold;
  const emailWindowOpenUntil = row.emailWindowOpenUntil ?? null;
  const base = {
    state: row.state,
    reasons: row.reasons,
    observedAt: row.observedAt,
    ageMs,
    localHold,
    emailWindowOpenUntil,
  };

  // localHold holds regardless of state.
  if (localHold) {
    return { ...base, hold: holdCodeForReason(row.localHoldReason), holdDetail: row.localHoldReason ?? null };
  }

  if (row.state === "suppressed") {
    return { ...base, hold: holdCodeForReason(row.reasons[0]), holdDetail: null };
  }

  if (emailWindowOpenUntil !== null && emailWindowOpenUntil > now) {
    return { ...base, hold: "sequence:channel_window_open", holdDetail: null };
  }

  if (row.state === "clear") {
    if (ageMs > maxAgeMs) {
      return { ...base, hold: "sequence:suppression_stale", holdDetail: "stale" };
    }
    return { ...base, hold: null, holdDetail: null };
  }

  // Explicit state "unknown" on a row that does exist.
  return { ...base, hold: "sequence:suppression_stale", holdDetail: null };
}

// ---------------------------------------------------------------------------
// recordSuppression / releaseSuppression
// ---------------------------------------------------------------------------

const suppressionStateValidator = v.union(v.literal("clear"), v.literal("suppressed"), v.literal("unknown"));
const suppressionSourceValidator = v.union(v.literal("push"), v.literal("engine_refresh"));

export const recordSuppression = internalMutation({
  args: {
    personId: v.string(),
    state: suppressionStateValidator,
    reasons: v.array(v.string()),
    emailWindowOpenUntil: v.optional(v.number()),
    observedAt: v.number(),
    source: suppressionSourceValidator,
    localHold: v.optional(v.boolean()),
    localHoldReason: v.optional(v.string()),
    lastRefreshError: v.optional(v.string()),
  },
  returns: v.object({ applied: v.boolean(), rejected: v.union(v.literal("stale_observation"), v.null()) }),
  handler: async (ctx, args) => {
    const now = Date.now();
    const existing = await ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", args.personId))
      .unique();

    if (!existing) {
      if (args.lastRefreshError !== undefined) {
        // Same rule as the update path below, for the population it matters
        // most for: a failed refresh may never write a verdict it did not
        // actually read, even for a person with no prior row. Insert an
        // explicit "unknown" row (never `args.state`) so
        // `readSuppressionVerdict` holds this person rather than reading a
        // missing row as unknown by accident on the next call and holding
        // for the wrong reason — and remember the failed attempt.
        await ctx.db.insert("suppressions", {
          personId: args.personId,
          state: "unknown",
          reasons: [],
          observedAt: args.observedAt,
          source: args.source,
          localHold: args.localHold ?? false,
          localHoldReason: args.localHoldReason,
          lastRefreshAttemptAt: now,
          lastRefreshError: args.lastRefreshError,
          updatedAt: now,
        });
        return { applied: false, rejected: null };
      }
      // No row and the refresh succeeded: insert with the supplied values.
      await ctx.db.insert("suppressions", {
        personId: args.personId,
        state: args.state,
        reasons: args.reasons,
        emailWindowOpenUntil: args.emailWindowOpenUntil,
        observedAt: args.observedAt,
        source: args.source,
        localHold: args.localHold ?? false,
        localHoldReason: args.localHoldReason,
        lastRefreshAttemptAt: undefined,
        lastRefreshError: undefined,
        updatedAt: now,
      });
      return { applied: true, rejected: null };
    }

    const stale = args.observedAt < existing.observedAt;

    if (stale) {
      // Python's push and the engine's own refresh race by construction and
      // the loser must never undo the winner — but that rule (PRD §3.3 rule
      // 2, monotonic observedAt) governs the VERDICT only: state, reasons,
      // emailWindowOpenUntil, observedAt. localHold is a different rule
      // (rule 3): it outlives any later clear and is cleared only by a
      // named human via releaseSuppression. A stop word the engine itself
      // observed at an earlier timestamp than the stored row must still
      // stick, even though the verdict that arrived with it is rejected.
      const patch: Record<string, unknown> = {};
      if (args.lastRefreshError !== undefined) {
        patch.lastRefreshAttemptAt = now;
        patch.lastRefreshError = args.lastRefreshError;
      }
      if (args.localHold === true) {
        patch.localHold = true;
        patch.localHoldReason = args.localHoldReason;
      }
      if (Object.keys(patch).length > 0) {
        patch.updatedAt = now;
        await ctx.db.patch("suppressions", existing._id, patch);
      }
      return { applied: false, rejected: "stale_observation" as const };
    }

    if (args.lastRefreshError !== undefined) {
      // The observation time clears the monotonic check, but the refresh
      // itself failed: the engine may never write a `clear` (or any other
      // verdict) it did not actually read. Record the attempt and leave the
      // verdict alone.
      await ctx.db.patch("suppressions", existing._id, {
        lastRefreshAttemptAt: now,
        lastRefreshError: args.lastRefreshError,
        updatedAt: now,
      });
      return { applied: false, rejected: null };
    }

    const patch: Record<string, unknown> = {
      state: args.state,
      reasons: args.reasons,
      emailWindowOpenUntil: args.emailWindowOpenUntil,
      observedAt: args.observedAt,
      source: args.source,
      updatedAt: now,
    };
    // localHold is sticky: a patch may set it true, never false. Only
    // releaseSuppression clears it.
    if (args.localHold === true) {
      patch.localHold = true;
      patch.localHoldReason = args.localHoldReason;
    }
    await ctx.db.patch("suppressions", existing._id, patch);
    return { applied: true, rejected: null };
  },
});

export const releaseSuppression = internalMutation({
  args: { personId: v.string(), by: v.string(), reason: v.string() },
  returns: v.object({ released: v.boolean() }),
  handler: async (ctx, args) => {
    const existing = await ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", args.personId))
      .unique();
    if (!existing || !existing.localHold) {
      return { released: false };
    }
    const now = Date.now();
    await ctx.db.patch("suppressions", existing._id, {
      localHold: false,
      localHoldReason: undefined,
      releasedBy: args.by,
      releasedAt: now,
      updatedAt: now,
    });
    return { released: true };
  },
});

// ---------------------------------------------------------------------------
// Order tombstone read (round two F5)
// ---------------------------------------------------------------------------

/**
 * Reads an abandoned orderKey's tombstone, if one exists. WPU9's
 * `orders.create` calls this in the same transaction it would insert the
 * enrollment — including when no enrollment exists yet — so a cancellation
 * recorded for an order that never actually landed still refuses a later,
 * racing create. Writing a tombstone is WPU7's `abandonAttempt`, not this
 * file: this file only reads.
 */
export async function readOrderTombstone(
  ctx: MutationCtx | QueryCtx,
  orderKey: string,
): Promise<{ orderKey: string; by: string; reason: string; at: number } | null> {
  const row = await ctx.db
    .query("orderTombstones")
    .withIndex("by_orderKey", (q) => q.eq("orderKey", orderKey))
    .unique();
  if (!row) return null;
  return { orderKey: row.orderKey, by: row.by, reason: row.reason, at: row.at };
}
