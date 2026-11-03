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
 *
 * === WPU7 (U2) extension ===
 *
 * WPU7 adds every registered function this package needs beyond WPU2's
 * kill switch and suppression verdict: `halt`, `haltFromSend`, `release`,
 * `dormancyCheck`, the extended `seatResume`, the four human-resolution
 * verbs (`resolveAttempt`, `abandonAttempt`, `resolveEnrollment`,
 * `releaseSuppression`, already WPU2's but now human-only), the connect/
 * handoff verbs, `recordSeatStatus` / `recordCheckpoint` /
 * `recordPendingInvites`, `seatReport`, and the extended `status` /
 * `statusNow`. It lives here — not in a new file — because
 * `convex/_generated/api.d.ts` is committed, is not in this unit's
 * `files_allowed`, and imports `typeof control`: every new export of this
 * file appears in `internal.control.*` with zero codegen, while a new
 * module would not and would break `tsc` (see the WPU7 brief's own
 * reasoning, repeated here so the next reader does not "fix" this by
 * splitting the file). `seats.ts` (U1) stays a function-free library:
 * `governState`, `unipileStatus`, halt/checkpoint/connect/ramp mechanics
 * and the read-only report helpers all live there and this file only calls
 * into them — control.ts MUST NOT reimplement any seat-state logic, and
 * seats.ts never imports this file (a one-way dependency, checked by
 * `tsc` alone: a cycle would fail to compile).
 *
 * Every verb below is an `internalMutation`, `internalQuery` or (WPU17's
 * two verbs that must read Unipile live, `registerSeat` and
 * `removeSyntheticSeat`) `internalAction` — never `mutation`, `query` or
 * `action` — with a full argument validator and a full `returns`
 * validator, so nothing here is reachable from the public internet,
 * exactly like the kill switch. The operator surface is stated once, here,
 * because every verb in this file obeys it:
 *
 *   npx convex run control:<verb> '<json>'
 *
 * run from the repo root (where `package.json` and `convex.json` live).
 * This is the ONLY supported way to touch a control document, a seat's
 * paused flag or a halt.
 *
 * Human-only enforcement (§2.4's three rules — recorded who, when, why;
 * never reachable from application code; read fresh, never cached —
 * extended past the kill switch to five more verbs): `release`,
 * `resolveAttempt`, `abandonAttempt`, `resolveEnrollment` and
 * `releaseSuppression` all call `requireNamedHuman` first. `halt` and
 * `haltFromSend` are deliberately NOT human-only: the governor sets a halt
 * itself, immediately, `by: "engine"` — only CLEARING one is a human act.
 */
import { v } from "convex/values";
import { internal } from "./_generated/api";
import { internalAction, internalMutation, internalQuery, MutationCtx, QueryCtx } from "./_generated/server";
import { Id, Doc } from "./_generated/dataModel";
import { localDateKey, seatDayKey } from "./timezones";
import { getAccount, loadConfigFromEnv } from "./unipile";
import { validateSeat, RAMP_CAPS } from "./pacing";
import { bodyHash, preflightNote, seatDescriptorFromDoc, TERMINAL_STATES } from "./sequence";
import { SEAT_STOPS } from "./reasons";
import { CLOSED_NOT_SENT_DISPOSITIONS } from "./errors";
import type { SeatStop } from "./reasons";
import {
  PROXY_COUNTRY,
  HALT_REASONS,
  CHECKPOINT_TYPES,
  TERMINAL_ENROLLMENT_OUTCOMES,
  // Not in section A's literal import line either, but connectSeat's own
  // `refused` field is this file's own closed-list echo of beginConnect's
  // return, so it needs the same array HALT_REASONS/CHECKPOINT_TYPES/
  // TERMINAL_ENROLLMENT_OUTCOMES already get built from.
  CONNECT_REFUSALS,
  SEAT_ALERTS,
  SEAT_ALERTS_EXTRA,
  FIVE_DAYS_MS,
  // Not spelled out in the WPU7 brief's own "exact shared contract" import
  // line (its section A), but required by `readHandoffRecord`'s own
  // contract (it throws unless the scope string carries this prefix) — so
  // it comes from seats.ts too, same as everything else in this block,
  // rather than this file re-deriving the "handoff:" namespace convention.
  HANDOFF_SCOPE_PREFIX,
  applyHalt,
  applyRelease,
  applyRampReset,
  applyUnipileStatus,
  setGovernState,
  applyCheckpoint,
  beginConnect,
  completeConnect,
  expireConnectIntent,
  rollbackHandoff,
  bumpFence,
  clearActiveAttemptIf,
  recordPendingInvites as applyPendingInvites,
  readHandoffRecord,
  dormancyVerdict,
  daysSinceLastWrite,
  evaluateSeatAlerts,
  buildSeatReportRow,
  SEAT_REPORT_NOTES,
  // Not spelled out in the WPU7 brief's own "exact shared contract" import
  // line (its section A), but required by `haltFromSend` (section C.2) and
  // explicitly forbidden to reimplement here ("control.ts MUST NOT
  // reimplement any seat-state logic") — so it comes from seats.ts too,
  // same as everything else in this block, rather than a second copy of the
  // error-code-to-halt-reason mapping living in this file.
  haltReasonForErrorCode,
  // WPU17 seat onboarding (section at the end of this file).
  PINNED_PUBLIC_IDENTIFIERS,
  isSyntheticAccountId,
  DEFAULT_SEAT_CAPS,
  THROWAWAY_HUMAN_RESERVE,
  DEFAULT_ACTIVE_DAYS,
  verifyAdoptableAccount,
  // The two real seats (2026-10-08).
  DAILY_DRIVER_SEATS,
  DAILY_DRIVER_HUMAN_RESERVE,
  rosterSeat,
  clampInvitesPerDay,
  dailyDriverCaps,
  proxyMismatchDetail,
  // Per-seat proxy country and the note gate (2026-10-08).
  PROXY_MISMATCH_PAUSE,
  expectedProxyCountryOf,
  normalizeProxyCountry,
  seatSendsNotes,
} from "./seats";
import type {
  GovernState,
  UnipileStatus,
  HaltReason,
  CheckpointType,
  ConnectMethod,
  SeatKind,
  HandoffAttestation,
  SeatAlert,
  TerminalEnrollmentOutcome,
} from "./seats";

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

// FIVE_DAYS_MS is imported from seats.ts (U1) rather than re-derived here —
// it is the same 5-day dormancy/pause-reset window seats.ts's own
// `dormancyVerdict` and `applyRampReset` use, and control.ts's job is to
// call into that logic, never to duplicate the constant behind it.

const GLOBAL_SCOPE = "global";

// ---------------------------------------------------------------------------
// Human-only enforcement (§2.4's three rules on the kill switch — recorded
// who/when/why, unreachable from application code — extended past `halt`/
// `release` to `resolveAttempt`, `abandonAttempt`, `resolveEnrollment` and
// `releaseSuppression`). `halt` and `haltFromSend` are deliberately NOT on
// this list: the governor sets a halt itself, immediately, by "engine";
// only CLEARING one is a human act.
// ---------------------------------------------------------------------------

/** Actor strings that can never satisfy "a named human" — checked
 * case-insensitively, after trimming, so "Agent", " agent ", "AGENT" and ""
 * are all caught. */
export const HUMAN_ONLY_FORBIDDEN_ACTORS = ["", "agent", "engine", "swarm", "system"] as const;

function requireNamedHuman(by: string, verb: string): void {
  const key = by.trim().toLowerCase();
  if ((HUMAN_ONLY_FORBIDDEN_ACTORS as readonly string[]).includes(key)) {
    throw new Error(`${verb}: requires a named human 'by' (got ${JSON.stringify(by)})`);
  }
}

// ---------------------------------------------------------------------------
// Shared validators — built from seats.ts's own const arrays wherever one
// exists (item 17's promise: the validator and the array are provably the
// same set), spelled out where seats.ts exports no array to build from
// (unipileStatus mirrors schema.ts's own literal union verbatim).
// ---------------------------------------------------------------------------

// Exported (not just local) so control.test.ts's item-17 set-equality tests
// can inspect `.members` directly, rather than only exercising the argument
// validator through a live mutation call for every array member.
export const haltReasonValidator = v.union(...HALT_REASONS.map((r) => v.literal(r)));
export const checkpointTypeValidator = v.union(...CHECKPOINT_TYPES.map((c) => v.literal(c)));
export const terminalEnrollmentOutcomeValidator = v.union(...TERMINAL_ENROLLMENT_OUTCOMES.map((o) => v.literal(o)));
// SeatAlert (seats.ts) is an OBJECT, not a bare string literal — id plus the
// severity/latency seats.ts's own ALERT_META table stamps on every alert it
// builds.
const seatAlertValidator = v.object({
  id: v.union(...[...SEAT_ALERTS, ...SEAT_ALERTS_EXTRA].map((a) => v.literal(a))),
  severity: v.union(v.literal("page"), v.literal("notify"), v.literal("escalate")),
  seatId: v.string(),
  detail: v.string(),
  latency: v.union(v.literal("immediate"), v.literal("minutes"), v.literal("same_business_day"), v.literal("daily_digest")),
});
const unipileStatusValidator = v.union(
  v.literal("running"),
  v.literal("errored"),
  v.literal("disconnected"),
  v.literal("degraded"),
  v.literal("partial"),
  v.literal("paused"),
);

// schema.ts's `seats.caps` record shape, verbatim (D's own instruction).
const capsValidator = v.record(
  v.string(),
  v.object({
    dayMax: v.number(),
    weekMax: v.optional(v.number()),
    randomisationFloorPct: v.number(),
    hardStopDay: v.number(),
    hardStopWeek: v.optional(v.number()),
  }),
);

// `status`'s own compact projection of seats.ts's full HandoffRecord (which
// carries by/at/note/the raw attestation too) — the same {recorded,
// limitation, oldProvider} shape seats.ts's own SeatReportRow.handoff
// already uses, so `status` and `seatReport` agree on what "handoff" means
// without this file re-deriving HandoffRecord's full shape.
const handoffValidator = v.union(
  v.object({
    recorded: v.boolean(),
    limitation: v.union(v.literal("one_session_unproven"), v.null()),
    oldProvider: v.union(v.string(), v.null()),
  }),
  v.null(),
);

// The seven action types schema.ts's `caps` record documents — the same
// seven `status` sums a rolling 24h `cost` for, per seat, per type.
const STATUS_ACTION_TYPES = [
  "invite",
  "message",
  "profile_view",
  "withdraw",
  "poll_relations",
  "poll_invites",
  "poll_messages",
] as const;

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
  // "govern:seat_halted" widens this for WPU7's `halt` verb (C.1): it is
  // already in reasons.ts's closed GOVERN_STOPS vocabulary, not a new code.
  expiredReason: "govern:kill_switch_global" | "govern:kill_switch_seat" | "govern:seat_halted",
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
    // "seat" scope only: which closed code to expire the slots with —
    // `seatPause` still means "govern:kill_switch_seat" by default, `halt`
    // passes "govern:seat_halted" explicitly. Never used for "global" scope.
    expiredReason: v.optional(
      v.union(v.literal("govern:kill_switch_seat"), v.literal("govern:seat_halted")),
    ),
    // "global" scope only: where the seat scan left off. Absent/null means
    // start (or restart, on a per-seat slot overflow) from the top.
    cursor: v.optional(v.union(v.string(), v.null())),
  },
  returns: v.object({ cancelled: v.number(), more: v.boolean() }),
  handler: async (ctx, args) => {
    let result: { cancelled: number; more: boolean; continueCursor?: string | null };
    if (args.scope === "seat") {
      if (!args.seatId) throw new Error("cancelOpenSlotsBatch: scope 'seat' requires seatId");
      result = await cancelOpenSlotsForSeat(ctx, args.seatId, args.expiredReason ?? "govern:kill_switch_seat");
    } else {
      result = await cancelOpenSlotsGlobal(ctx, args.cursor ?? null);
    }
    if (result.more) {
      await ctx.scheduler.runAfter(0, internal.control.cancelOpenSlotsBatch, {
        scope: args.scope,
        seatId: args.seatId,
        reason: args.reason,
        expiredReason: args.scope === "seat" ? (args.expiredReason ?? "govern:kill_switch_seat") : undefined,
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
    // OPTIONAL as of WPU7 (C.5): when omitted, seats.applyRampReset computes
    // the seat-local date itself from the seat's own IANA zone
    // (timezones.ts's `localDateKey`), rather than refusing as WPU2 did.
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
    // seats.ts's applyRampReset moves governState to "ramping" for every
    // non-retired seat, with NO special case for "halted" (halted->ramping
    // is itself an allowed transition, per GOVERN_TRANSITIONS — it is
    // `release`'s own transition) OR for "provisioning" (provisioning->
    // ramping is ALSO an allowed transition — it is `completeConnect`'s own
    // transition, gated on unipileAccountId/isLocked/proxy-country/
    // firstReadOk). seatResume must never touch governState "halted" (I6,
    // review F1): un-halting is `release`'s deliberately separate act. And
    // it must never touch "provisioning" either (later review pass): a
    // seat can sit paused-and-provisioning for any length of time mid
    // handoff (rollbackHandoff moves a live seat back to provisioning
    // without ever touching lastWriteAt, so an old completed-write
    // timestamp from before the rollback can already be 5+ days stale) —
    // ramping it here would promote a seat completeConnect never validated
    // straight past that gate. So THIS FILE supplies the guard
    // applyRampReset does not: skip the 5-day rule entirely for either
    // state, rather than trust a helper shared with `release` and
    // `completeConnect` to know which caller it is.
    if (wasPausedOver5Days && seat.governState !== "halted" && seat.governState !== "provisioning") {
      // seats.applyRampReset does the ramp-to-W1 patch itself (rampStage,
      // rampStageStartedOn, governState "ramping") — this file only decides
      // WHEN to call it and WHICH cause to record. "pause_over_5_days"
      // distinguishes this call site from dormancyCheck's
      // "dormant_over_5_days" in the audit trail, even though both land on
      // the same ramp-W1 outcome.
      // applyRampReset itself declines (no patch at all) for a retired seat
      // — this file's own "halted" guard above does not cover "retired",
      // so `rampReset` must reflect applyRampReset's OWN verdict, never be
      // hardcoded true, or a retired seat's seatResume call would falsely
      // report a reset that never touched the seat document.
      const ramp = await applyRampReset(ctx, {
        seatId: args.seatId,
        cause: "pause_over_5_days",
        localDate: args.rampResetLocalDate,
        at: now,
      });
      rampReset = ramp.reset;
    } else if (seat.governState === "paused") {
      // Review finding: governState "paused" is set ONLY by
      // seats.applyUnipileStatus's own engine branch (errored / degraded /
      // partial / inactive_subscription) — seatPause never touches this
      // axis, it only ever mirrors the operator kill switch onto
      // `seats.paused`/`pauseReason` below. That means THIS function's own
      // unconditional `pauseReason: undefined` patch, a few lines down, is
      // the only place that ever destroys the exact signal
      // applyUnipileStatus's auto-recovery branch reads
      // (`pauseReason?.startsWith("unipile:")`) to decide whether a later
      // "running" report may lift the pause. Without this branch, a
      // seatResume issued while the seat has not yet been dormant 5 days
      // wipes that signal and leaves governState "paused" forever — no
      // code path ever calls setGovernState(seat, "ramping") for it again.
      // seatResume is therefore a second, symmetric exit for an engine
      // pause, mirroring applyUnipileStatus's own non-reset branch exactly
      // (plain move to "ramping", rampStage untouched — this is a resume,
      // not a reset). Never fires for governState "halted": un-halting
      // stays `release`'s separate, deliberate act (I6, review F1).
      await setGovernState(ctx, seat, "ramping", now, {});
    }
    // This file only ever patches paused/pauseReason on the seat here, and
    // touches governState only through the two branches immediately above
    // (the 5-day reset, or lifting an engine pause) — never activeAttemptId
    // or activeAttemptState, and never governState "halted": un-halting is
    // a separate, deliberately annoying act (`release`), and a seat
    // blocked on an uncertain attempt is a reconciliation, not a pause (I6,
    // review F1).
    await ctx.db.patch("seats", args.seatId, { paused: false, pauseReason: undefined });

    await ctx.scheduler.runAfter(0, internal.plan.drawAllSeats, {});
    return { rampReset };
  },
});

// ---------------------------------------------------------------------------
// halt / haltFromSend — the seat-scope kill switch (§2.4, §4.3's halt
// triggers). NOT human-only: the governor sets a halt itself, immediately,
// `by: "engine"`. Only CLEARING one (`release`, below) is a human act.
// ---------------------------------------------------------------------------

/** Strips the two separators this file uses to fold `by`/`note` into a
 * seat's `haltedDetail` (halt writes no control row of its own — see
 * `halt`'s own comment below for why), so a later split on "|"/"=" is
 * unambiguous even if a human's own note happens to contain either. */
function sanitizeForFold(s: string): string {
  return s.replace(/[|=]/g, "_");
}

function foldHaltDetail(detail: string | undefined, by: string, note: string): string {
  return `${detail ?? ""}|by=${sanitizeForFold(by)}|note=${sanitizeForFold(note)}`;
}

export const halt = internalMutation({
  args: {
    seatId: v.id("seats"),
    reason: haltReasonValidator,
    detail: v.optional(v.string()),
    by: v.string(),
    note: v.string(),
  },
  returns: v.object({
    halted: v.boolean(),
    changed: v.boolean(),
    reason: v.string(),
    detail: v.union(v.string(), v.null()),
    haltedAt: v.number(),
    cancelledSlots: v.number(),
    more: v.boolean(),
  }),
  handler: async (ctx, args) => {
    const now = Date.now();
    // Halting writes no control row: a halt is a fact about the SEAT
    // (governState, haltedReason/haltedDetail/haltedAt — schema.ts), not
    // about a control scope, and this file may not add a second
    // representation of the same fact (the file header's "two
    // representations... by design" is about paused, not halted). `by` and
    // `note` therefore have nowhere else to live, so they are folded into
    // `detail`, sanitised of the "|"/"=" separators so a later split is
    // unambiguous. `applyHalt` itself is idempotent and first-reason-wins
    // (§4.4's "Compare-and-set on state... preserves the first reason"), so
    // a losing call's folded detail is simply discarded along with its
    // reason.
    const foldedDetail = foldHaltDetail(args.detail, args.by, args.note);
    const result = await applyHalt(ctx, { seatId: args.seatId, reason: args.reason, detail: foldedDetail, at: now });
    const cancelResult = await cancelOpenSlotsForSeat(ctx, args.seatId, "govern:seat_halted");
    if (cancelResult.more) {
      await ctx.scheduler.runAfter(0, internal.control.cancelOpenSlotsBatch, {
        scope: "seat" as const,
        seatId: args.seatId,
        reason: args.reason,
        expiredReason: "govern:seat_halted" as const,
      });
    }
    return {
      halted: result.halted,
      changed: result.changed,
      reason: result.reason,
      detail: result.detail,
      haltedAt: result.haltedAt,
      cancelledSlots: cancelResult.cancelled,
      more: cancelResult.more,
    };
  },
});

export const haltFromSend = internalMutation({
  args: {
    seatId: v.id("seats"),
    code: v.string(),
    detail: v.optional(v.string()),
    by: v.string(),
    now: v.optional(v.number()),
  },
  returns: v.object({
    halted: v.boolean(),
    changed: v.boolean(),
    reason: v.union(v.string(), v.null()),
    ignored: v.boolean(),
  }),
  handler: async (ctx, args) => {
    const now = args.now ?? Date.now();
    const mapped = haltReasonForErrorCode(args.code);
    if (mapped === null) {
      // The six `api/*` gateway codes are an integration fault, never a
      // per-seat halt — write nothing at all, not even a slot cancellation.
      return { halted: false, changed: false, reason: null, ignored: true };
    }
    const foldedDetail = foldHaltDetail(args.detail, args.by, `send:${args.code}`);
    const result = await applyHalt(ctx, { seatId: args.seatId, reason: mapped, detail: foldedDetail, at: now });
    return { halted: result.halted, changed: result.changed, reason: result.reason, ignored: false };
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
// release — human-only, un-halts a seat. Deliberately annoying (§2.4): a
// named human, a recorded reason, and the seat ALWAYS comes back at ramping
// stage 1, never at its pre-incident volume, and never clears an uncertain
// attempt (a reconciliation, not a pause — I6, review F1).
// ---------------------------------------------------------------------------

export const release = internalMutation({
  args: { seatId: v.id("seats"), by: v.string(), reason: v.string() },
  returns: v.object({
    released: v.boolean(),
    refused: v.union(v.literal("not_halted"), v.null()),
    governState: v.string(),
    rampStage: v.number(),
    rampStageStartedOn: v.string(),
    previousReason: v.union(v.string(), v.null()),
    attemptStillBlocking: v.union(v.string(), v.null()),
    planRedrawScheduled: v.boolean(),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "release");
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`release: unknown seat ${args.seatId}`);
    const now = Date.now();
    const result = await applyRelease(ctx, { seatId: args.seatId, by: args.by, note: args.reason, at: now });
    // A seat coming back must not inherit a plan drawn for a day it did not
    // work (§3.9) — scheduled unconditionally, mirroring `resume`'s own
    // unconditional re-draw, because a caller cannot tell from `refused`
    // alone whether today's plan is already stale for this seat.
    await ctx.scheduler.runAfter(0, internal.plan.drawAllSeats, {});
    return { ...result, planRedrawScheduled: true };
  },
});

// ---------------------------------------------------------------------------
// dormancyCheck — the write-based (never pause-based) 5-day dormancy reset,
// called at plan-draw time (§4.4's "silently throws away four weeks of
// ramp" gap). NOT human-only: this is plan.drawDay's own preflight, not an
// operator verb.
// ---------------------------------------------------------------------------

export const dormancyCheck = internalMutation({
  args: { seatId: v.id("seats"), now: v.number() },
  returns: v.object({
    days: v.union(v.number(), v.null()),
    warn: v.boolean(),
    reset: v.boolean(),
    from: v.string(),
    to: v.string(),
    rampStageStartedOn: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args) => {
    // Contract with WPU4 (stated here because plan.ts is a stub this
    // package does not own): plan.drawDay MUST call
    // internal.control.dormancyCheck for each seat before drawing that
    // seat's plan. The reset is specified to happen at plan-draw time, and
    // this is the only place that preflight can live.
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`dormancyCheck: unknown seat ${args.seatId}`);
    // dormancyVerdict is a PURE function over the seat doc — no ctx, no
    // await — mirroring the rest of seats.ts's "no ctx, no Date.now(), no
    // fetch" pure-function section.
    const verdict = dormancyVerdict(seat, args.now);
    const from = seat.governState;
    let rampStageStartedOn: string | null = null;
    if (verdict.reset) {
      const reset = await applyRampReset(ctx, { seatId: args.seatId, at: args.now, cause: "dormant_over_5_days" });
      rampStageStartedOn = reset.rampStageStartedOn;
    }
    return {
      days: verdict.days,
      warn: verdict.warn,
      reset: verdict.reset,
      from,
      to: verdict.reset ? "ramping" : from,
      rampStageStartedOn,
    };
  },
});

// ---------------------------------------------------------------------------
// status — extended by WPU7 (section D). Stays a pure, wall-clock-free
// internalQuery; `statusNow`, below, is the only thing allowed to read
// Date.now() and it does so in a write-free internalMutation, exactly like
// report.ts's `daily`.
//
// A silently stalled seat looks exactly like a quiet one — every field this
// query adds exists to make that distinction visible without a second tool.
// ---------------------------------------------------------------------------

// The PRD names no number anywhere for "how stale is a reserved event
// allowed to get before the reconciler should have looked at it" — this
// default equals the poll cron's own cadence (crons.ts), so a healthy
// system never reports a false positive here. WPU5 owns reconcile.ts and
// may pass a different `reconcileHorizonMs` per call; this is only the
// default status uses when the caller omits one.
export const RECONCILE_HORIZON_MS = 30 * 60 * 1000;

// Bounding, in the style OPEN_SLOT_BATCH already documents above. At the
// real fleet size (two to five seats) every seat gets full detail; these
// caps only bite if the fleet grows far past what this engine is sized for
// today, and even then they degrade to "cheap axes only", never a failed
// query. Per detail-tier seat this query reads at most:
//   7 (STATUS_ACTION_TYPES) * STATUS_ROLLING_ROW_CAP   -- today's counts
//   + OPEN_SLOT_BATCH                                  -- open slots
//   + 5                                                -- day-plan revisions
// documents, plus ONE global read of STATUS_RESERVED_CAP (reserved rows
// past the reconcile horizon) and THREE reads of STATUS_HELD_CAP each (the
// held-enrollment states) shared across the whole query, not per seat. At
// STATUS_DETAIL_SEAT_CAP = 10 that product is checked against Convex's
// 32,000-document read ceiling by the test at the bottom of this file (note
// 08 §1.5).
export const STATUS_ROLLING_ROW_CAP = 200;
export const STATUS_DETAIL_SEAT_CAP = 10;
export const STATUS_HELD_CAP = 100;
export const STATUS_RESERVED_CAP = 200;

const DAY_MS_STATUS = 24 * 60 * 60 * 1000;

const heldEnrollmentStates = ["needs_human", "invite_indeterminate", "paused_seat_halted"] as const;
const heldOutboxStates = ["needs_human", "quarantined", "sending"] as const;

const heldEnrollmentRowValidator = v.object({
  _id: v.id("enrollments"),
  enrollmentId: v.string(),
  seatId: v.id("seats"),
  state: v.string(),
  reason: v.union(v.string(), v.null()),
});

const heldOutboxRowValidator = v.object({
  _id: v.id("outbox"),
  actionKey: v.string(),
  seatId: v.id("seats"),
  state: v.string(),
  reason: v.union(v.string(), v.null()),
});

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
  // --- WPU7 additions below ---
  connectPhase: string | null;
  checkpointType: string | null;
  connectIntentExpiresAt: number | null;
  rampStage: number;
  rampStageStartedOn: string;
  timezone: string;
  proxyCountry: string;
  /** 2026-10-08: the country this seat's proxy must egress from. */
  expectedProxyCountry: string;
  /** Unipile's premiumFeatures as last read; null = never read. */
  premiumFeatures: string[] | null;
  /** Whether this seat's `note` campaigns take orders (the note gate). */
  notesAllowed: boolean;
  caps: Record<string, { dayMax: number; weekMax?: number; randomisationFloorPct: number; hardStopDay: number; hardStopWeek?: number }>;
  humanReserve: number;
  localDate: string;
  drawnCapToday: number | null;
  dayPlanRevision: number | null;
  pendingInvites: number;
  acceptRate30d: number;
  acceptDenominator30d: number;
  daysSinceLastWrite: number | null;
  dormancyWarn: boolean;
  haltedAt: number | null;
  haltedReason: string | null;
  haltedDetail: string | null;
  releasedBy: string | null;
  releasedAt: number | null;
  todayCounts: Record<string, number>;
  todayCountsTruncated: boolean;
  blockedOnUncertainAttempt: boolean;
  handoff: { recorded: boolean; limitation: "one_session_unproven" | null; oldProvider: string | null } | null;
  alerts: SeatAlert[];
  detail: boolean;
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
  connectPhase: v.union(v.string(), v.null()),
  checkpointType: v.union(v.string(), v.null()),
  connectIntentExpiresAt: v.union(v.number(), v.null()),
  rampStage: v.number(),
  rampStageStartedOn: v.string(),
  timezone: v.string(),
  proxyCountry: v.string(),
  expectedProxyCountry: v.string(),
  premiumFeatures: v.union(v.array(v.string()), v.null()),
  notesAllowed: v.boolean(),
  caps: capsValidator,
  humanReserve: v.number(),
  localDate: v.string(),
  drawnCapToday: v.union(v.number(), v.null()),
  dayPlanRevision: v.union(v.number(), v.null()),
  pendingInvites: v.number(),
  acceptRate30d: v.number(),
  acceptDenominator30d: v.number(),
  daysSinceLastWrite: v.union(v.number(), v.null()),
  dormancyWarn: v.boolean(),
  haltedAt: v.union(v.number(), v.null()),
  haltedReason: v.union(v.string(), v.null()),
  haltedDetail: v.union(v.string(), v.null()),
  releasedBy: v.union(v.string(), v.null()),
  releasedAt: v.union(v.number(), v.null()),
  todayCounts: v.record(v.string(), v.number()),
  todayCountsTruncated: v.boolean(),
  blockedOnUncertainAttempt: v.boolean(),
  handoff: handoffValidator,
  alerts: v.array(seatAlertValidator),
  detail: v.boolean(),
});

// Explicit type for `status`'s full return shape — `statusNow` annotates
// its own `ctx.runQuery(internal.control.status, ...)` call with this,
// which is the guidelines' documented workaround for the same-file
// circularity a same-module `ctx.runQuery` call otherwise hits (this file
// calling into `internal.control.*`, whose type comes from `api.d.ts`,
// which imports `typeof control` right back).
type StatusResult = {
  now: number;
  global: {
    paused: boolean;
    dryRun: boolean;
    maxActionsPerTick: number;
    engagedBy: string;
    engagedAt: number;
    reason: string;
    updatedAt: number;
  } | null;
  seats: StatusSeat[];
  blockedSeats: number;
  seatsTruncated: boolean;
  detailTruncated: boolean;
  reconcileHorizonMs: number;
  reservedOlderThanHorizon: {
    total: number;
    bySeatId: Record<string, number>;
    rowIds: Id<"actionEvents">[];
    truncated: boolean;
  };
  heldEnrollments: Array<{
    _id: Id<"enrollments">;
    enrollmentId: string;
    seatId: Id<"seats">;
    state: string;
    reason: string | null;
  }>;
  heldEnrollmentsByReason: Record<string, number>;
  heldOutbox: Array<{ _id: Id<"outbox">; actionKey: string; seatId: Id<"seats">; state: string; reason: string | null }>;
  heldTruncated: boolean;
};

export const status = internalQuery({
  args: {
    now: v.number(),
    seatId: v.optional(v.id("seats")),
    reconcileHorizonMs: v.optional(v.number()),
  },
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
    detailTruncated: v.boolean(),
    reconcileHorizonMs: v.number(),
    reservedOlderThanHorizon: v.object({
      total: v.number(),
      bySeatId: v.record(v.string(), v.number()),
      rowIds: v.array(v.id("actionEvents")),
      truncated: v.boolean(),
    }),
    heldEnrollments: v.array(heldEnrollmentRowValidator),
    heldEnrollmentsByReason: v.record(v.string(), v.number()),
    heldOutbox: v.array(heldOutboxRowValidator),
    heldTruncated: v.boolean(),
  }),
  handler: async (ctx, args) => {
    // A query must not read the wall clock; `now` is the caller's clock,
    // echoed back so it travels with the rest of the snapshot.
    const now = args.now;
    const reconcileHorizonMs = args.reconcileHorizonMs ?? RECONCILE_HORIZON_MS;
    const globalRow = await readControlRow(ctx, GLOBAL_SCOPE);

    let seatDocs;
    let seatsTruncated: boolean;
    if (args.seatId !== undefined) {
      const one = await ctx.db.get("seats", args.seatId);
      seatDocs = one ? [one] : [];
      seatsTruncated = false;
    } else {
      seatDocs = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP);
      seatsTruncated = seatDocs.length === SEAT_SCAN_CAP;
    }

    let blockedSeats = 0;
    let detailTruncated = false;
    const seats: StatusSeat[] = [];
    for (let index = 0; index < seatDocs.length; index++) {
      const seat = seatDocs[index];
      const detail = index < STATUS_DETAIL_SEAT_CAP;
      if (!detail) detailTruncated = true;

      // A blocked seat looks exactly like a quiet one unless this is
      // reported, so this read is bounded but never skipped, detail tier or
      // not.
      const openSlots = await ctx.db
        .query("slots")
        .withIndex("by_seat_and_state_and_at", (q) => q.eq("seatId", seat._id).eq("state", "open"))
        .take(OPEN_SLOT_BATCH);

      const blocked = seat.activeAttemptId !== undefined;
      if (blocked) blockedSeats++;
      const blockedOnUncertainAttempt = seat.activeAttemptState === "uncertain";

      const cheapRow: StatusSeat = {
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
        connectPhase: seat.connectPhase ?? null,
        checkpointType: seat.checkpointType ?? null,
        connectIntentExpiresAt: seat.connectIntentExpiresAt ?? null,
        rampStage: seat.rampStage,
        rampStageStartedOn: seat.rampStageStartedOn,
        timezone: seat.timezone,
        proxyCountry: seat.proxyCountry,
        expectedProxyCountry: expectedProxyCountryOf(seat),
        premiumFeatures: seat.premiumFeatures ?? null,
        notesAllowed: seatSendsNotes(seat),
        caps: seat.caps,
        humanReserve: seat.humanReserve,
        localDate: seatDayKey(now, seat.timezone),
        drawnCapToday: null,
        dayPlanRevision: null,
        pendingInvites: seat.pendingInvites,
        acceptRate30d: seat.acceptRate30d,
        acceptDenominator30d: seat.acceptDenominator30d,
        daysSinceLastWrite: daysSinceLastWrite(seat.lastWriteAt, now),
        dormancyWarn: false,
        haltedAt: seat.haltedAt ?? null,
        haltedReason: seat.haltedReason ?? null,
        haltedDetail: seat.haltedDetail ?? null,
        releasedBy: seat.releasedBy ?? null,
        releasedAt: seat.releasedAt ?? null,
        todayCounts: {},
        todayCountsTruncated: false,
        blockedOnUncertainAttempt,
        handoff: null,
        alerts: [],
        detail,
      };

      if (!detail) {
        // Seats past STATUS_DETAIL_SEAT_CAP get the cheap axes only.
        seats.push(cheapRow);
        continue;
      }

      // --- Detail-tier reads, bounded, only for the first
      // STATUS_DETAIL_SEAT_CAP seats (index order) ---

      // dormancyVerdict is PURE (seat doc + now, no ctx) — same rule as
      // dormancyCheck's own call above.
      const dormancy = dormancyVerdict(seat, now);
      cheapRow.dormancyWarn = dormancy.warn;

      const revisions = await ctx.db
        .query("dayPlans")
        .withIndex("by_seat_and_localDate_and_revision", (q) =>
          q.eq("seatId", seat._id).eq("localDate", cheapRow.localDate),
        )
        .order("desc")
        .take(5);
      const currentPlan = revisions.find((p) => !p.superseded) ?? null;
      cheapRow.drawnCapToday = currentPlan?.drawnCap ?? null;
      cheapRow.dayPlanRevision = currentPlan?.revision ?? null;

      const todayCounts: Record<string, number> = {};
      let todayCountsTruncated = false;
      for (const actionType of STATUS_ACTION_TYPES) {
        const rows = await ctx.db
          .query("actionEvents")
          .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
            q.eq("seatId", seat._id).eq("actionType", actionType).gte("chargeAt", now - DAY_MS_STATUS),
          )
          .take(STATUS_ROLLING_ROW_CAP);
        todayCounts[actionType] = rows.reduce((sum, r) => sum + r.cost, 0);
        if (rows.length === STATUS_ROLLING_ROW_CAP) todayCountsTruncated = true;
      }
      cheapRow.todayCounts = todayCounts;
      cheapRow.todayCountsTruncated = todayCountsTruncated;

      // readHandoffRecord requires the "handoff:" scope prefix and returns
      // the FULL HandoffRecord (by/at/note/the raw attestation); status's
      // own field is the compact {recorded, limitation, oldProvider}
      // projection, same shape seats.ts's own SeatReportRow.handoff uses.
      const handoffRecord = await readHandoffRecord(ctx, `${HANDOFF_SCOPE_PREFIX}${seat.seatId}`);
      cheapRow.handoff = handoffRecord
        ? { recorded: true, limitation: handoffRecord.limitation, oldProvider: handoffRecord.oldProvider }
        : null;
      cheapRow.alerts = evaluateSeatAlerts(seat, now);

      seats.push(cheapRow);
    }

    // One global read of reserved rows older than the reconcile horizon —
    // shared across the whole snapshot, not per seat (D's own bounding).
    const reservedRows = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved").lt("chargeAt", now - reconcileHorizonMs))
      .take(STATUS_RESERVED_CAP);
    const bySeatId: Record<string, number> = {};
    for (const row of reservedRows) {
      const key = String(row.seatId);
      bySeatId[key] = (bySeatId[key] ?? 0) + 1;
    }
    const reservedOlderThanHorizon = {
      total: reservedRows.length,
      bySeatId,
      rowIds: reservedRows.map((r) => r._id),
      truncated: reservedRows.length === STATUS_RESERVED_CAP,
    };

    // Held enrollments, three states, bounded per state.
    const heldEnrollments: Array<{
      _id: Id<"enrollments">;
      enrollmentId: string;
      seatId: Id<"seats">;
      state: string;
      reason: string | null;
    }> = [];
    const heldEnrollmentsByReason: Record<string, number> = {};
    let heldTruncated = false;
    for (const state of heldEnrollmentStates) {
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", state))
        .take(STATUS_HELD_CAP);
      if (rows.length === STATUS_HELD_CAP) heldTruncated = true;
      for (const row of rows) {
        const reason = row.stopReason ?? row.terminalReason ?? null;
        heldEnrollments.push({ _id: row._id, enrollmentId: row.enrollmentId, seatId: row.seatId, state: row.state, reason });
        const key = reason ?? row.state;
        heldEnrollmentsByReason[key] = (heldEnrollmentsByReason[key] ?? 0) + 1;
      }
    }

    // Held outbox rows, three states, bounded per state.
    const heldOutbox: Array<{ _id: Id<"outbox">; actionKey: string; seatId: Id<"seats">; state: string; reason: string | null }> = [];
    for (const state of heldOutboxStates) {
      const rows = await ctx.db
        .query("outbox")
        .withIndex("by_state_and_sendingAt", (q) => q.eq("state", state))
        .take(STATUS_HELD_CAP);
      if (rows.length === STATUS_HELD_CAP) heldTruncated = true;
      for (const row of rows) {
        heldOutbox.push({ _id: row._id, actionKey: row.actionKey, seatId: row.seatId, state: row.state, reason: row.reason ?? null });
      }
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
      detailTruncated,
      reconcileHorizonMs,
      reservedOlderThanHorizon,
      heldEnrollments,
      heldEnrollmentsByReason,
      heldOutbox,
      heldTruncated,
    };
  },
});

// statusNow — the documented operator read (`npx convex run
// control:statusNow '{}'`, or `'{"seatId":"..."}'` for the runbook's step
// 2). `status` itself must stay wall-clock-free (it is a query), so this
// internalMutation reads Date.now() once and hands it to `status` via
// `ctx.runQuery` — the same same-file-circularity workaround report.ts's
// `daily` already uses (an internalMutation whose only job is a legal clock
// read; it performs no writes of its own).
export const statusNow = internalMutation({
  args: { seatId: v.optional(v.id("seats")) },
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
    detailTruncated: v.boolean(),
    reconcileHorizonMs: v.number(),
    reservedOlderThanHorizon: v.object({
      total: v.number(),
      bySeatId: v.record(v.string(), v.number()),
      rowIds: v.array(v.id("actionEvents")),
      truncated: v.boolean(),
    }),
    heldEnrollments: v.array(heldEnrollmentRowValidator),
    heldEnrollmentsByReason: v.record(v.string(), v.number()),
    heldOutbox: v.array(heldOutboxRowValidator),
    heldTruncated: v.boolean(),
  }),
  handler: async (ctx, args) => {
    const now = Date.now();
    const result: StatusResult = await ctx.runQuery(internal.control.status, { now, seatId: args.seatId });
    return result;
  },
});

// ---------------------------------------------------------------------------
// recordSeatStatus / recordCheckpoint / recordPendingInvites — thin
// delegates to seats.ts. All three RECORD; none may CAUSE, so none of them
// may call readControl (review F2). WPU5's reconciler and WPU6's webhook
// path call these while paused or halted, on purpose — that is the entire
// point of the mayCause/mayRecord split.
// ---------------------------------------------------------------------------

export const recordSeatStatus = internalMutation({
  args: {
    seatId: v.id("seats"),
    unipileStatus: unipileStatusValidator,
    isLocked: v.boolean(),
    detail: v.optional(v.string()),
    productsConnectionStatus: v.optional(v.string()),
    now: v.optional(v.number()),
  },
  returns: v.object({
    unipileStatus: v.string(),
    governState: v.string(),
    haltApplied: v.union(v.string(), v.null()),
    pauseApplied: v.union(v.string(), v.null()),
    autoRecovered: v.boolean(),
    alerts: v.array(seatAlertValidator),
  }),
  handler: async (ctx, args) => {
    const now = args.now ?? Date.now();
    return await applyUnipileStatus(ctx, {
      seatId: args.seatId,
      unipileStatus: args.unipileStatus,
      isLocked: args.isLocked,
      detail: args.detail,
      productsConnectionStatus: args.productsConnectionStatus,
      at: now,
    });
  },
});

export const recordCheckpoint = internalMutation({
  args: {
    seatId: v.id("seats"),
    checkpointType: checkpointTypeValidator,
    source: v.union(v.literal("connect"), v.literal("ongoing")),
    now: v.optional(v.number()),
  },
  returns: v.object({
    phase: v.union(v.string(), v.null()),
    haltApplied: v.union(v.string(), v.null()),
    alerts: v.array(seatAlertValidator),
  }),
  handler: async (ctx, args) => {
    // There is deliberately NO verb that SOLVES a checkpoint (§4.5): only a
    // human, on LinkedIn or Unipile itself, does that. This verb only
    // records that one appeared and lets seats.ts decide what it does to
    // governState.
    const now = args.now ?? Date.now();
    return await applyCheckpoint(ctx, { seatId: args.seatId, checkpointType: args.checkpointType, source: args.source, at: now });
  },
});

export const recordPendingInvites = internalMutation({
  args: { seatId: v.id("seats"), pendingInvites: v.number(), asOf: v.number() },
  returns: v.object({ pendingInvites: v.number(), alerts: v.array(seatAlertValidator) }),
  handler: async (ctx, args) => {
    return await applyPendingInvites(ctx, { seatId: args.seatId, pendingInvites: args.pendingInvites, asOf: args.asOf });
  },
});

// ---------------------------------------------------------------------------
// connectSeat / completeConnectSeat / expireConnectIntentSeat /
// rollbackSeatHandoff — human-driven connect/handoff verbs. Deliberately
// NOT gated on readControl: connecting a seat during a global pause is
// legitimate (you reconnect before you resume), and a Unipile account
// connect is not a LinkedIn action (§4.1, round two F8).
//
// Review finding: a plain connect (no halt or engine-pause in play) stays
// ungated — the connect flow's own refusal (a seat still connected at
// another provider) is the safety property that matters there, not who
// typed the command. But `beginConnect` (seats.ts) treats a `halted` or
// engine-`paused` seat's reconnect as THE act that clears that block —
// its own doc comment says so verbatim: "the human is `by`, the reason is
// `note`". Nothing enforced that until now, so `connectSeat` is exactly
// like `release`/`resolveAttempt`/`abandonAttempt`/`resolveEnrollment`/
// `releaseSuppression` for that one case: `requireNamedHuman` gates it,
// checked here (not inside seats.ts, which control.ts already imports
// from — the reverse import would cycle) before delegating.
// ---------------------------------------------------------------------------

// seats.ts's own `HandoffAttestation` type, verbatim (imported as a TS type
// above; this is its runtime validator twin, since a type import carries no
// runtime shape to build v.object from).
const handoffAttestationValidator = v.object({
  oldProvider: v.string(),
  accountConnected: v.boolean(),
  campaignsPausedAt: v.union(v.number(), v.null()),
  quietConfirmedAt: v.union(v.number(), v.null()),
  accountDisconnectedAt: v.union(v.number(), v.null()),
  // §9.5 stage 5 step 3: whether the old vendor's session appeared on
  // LinkedIn's own "Where you're signed in" page — recorded even when the
  // answer is "we could not tell" (round two F8's "records the limitation
  // rather than the plan claiming the invariant holds").
  sessionsCheckedAt: v.union(v.number(), v.null()),
  vendorSessionAppeared: v.union(v.literal("yes"), v.literal("no"), v.literal("unknown")),
});

export const connectSeat = internalMutation({
  args: {
    seatId: v.id("seats"),
    method: v.union(v.literal("hosted_auth"), v.literal("cookie")),
    seatKind: v.union(v.literal("throwaway"), v.literal("daily_driver")),
    attestation: v.optional(handoffAttestationValidator),
    by: v.string(),
    note: v.string(),
  },
  returns: v.object({
    connecting: v.boolean(),
    refused: v.union(...CONNECT_REFUSALS.map((r) => v.literal(r)), v.null()),
    limitation: v.union(v.literal("one_session_unproven"), v.null()),
    connectIntentExpiresAt: v.union(v.number(), v.null()),
    handoffScope: v.union(v.string(), v.null()),
    authLinkRequest: v.union(
      v.object({
        type: v.union(v.literal("create"), v.literal("reconnect")),
        accountId: v.union(v.string(), v.null()),
        proxyCountry: v.string(),
        notice: v.string(),
      }),
      v.null(),
    ),
  }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`connectSeat: unknown seat ${args.seatId}`);
    // A halted or engine-paused seat un-halts/un-pauses as a SIDE EFFECT of
    // this call succeeding (beginConnect's own `wasHalted || wasEnginePaused`
    // branch) — that is a kill-switch clear in every sense §2.4 cares about,
    // so it needs a named human exactly like every other verb that clears
    // one, engine callers (an automated reconnect path) included.
    if (seat.governState === "halted" || seat.governState === "paused") {
      requireNamedHuman(args.by, "connectSeat");
    }
    return await beginConnect(ctx, {
      seatId: args.seatId,
      method: args.method,
      seatKind: args.seatKind,
      attestation: args.attestation ?? null,
      by: args.by,
      note: args.note,
      at: Date.now(),
    });
  },
});

export const completeConnectSeat = internalMutation({
  args: {
    seatId: v.id("seats"),
    unipileAccountId: v.string(),
    unipileStatus: unipileStatusValidator,
    isLocked: v.boolean(),
    autoProxyCountry: v.union(v.string(), v.null()),
    firstReadOk: v.boolean(),
  },
  returns: v.object({
    connected: v.boolean(),
    refused: v.union(...CONNECT_REFUSALS.map((r) => v.literal(r)), v.literal("seat:first_read_failed"), v.null()),
    governState: v.string(),
  }),
  handler: async (ctx, args) => {
    return await completeConnect(ctx, {
      seatId: args.seatId,
      unipileAccountId: args.unipileAccountId,
      unipileStatus: args.unipileStatus,
      isLocked: args.isLocked,
      autoProxyCountry: args.autoProxyCountry,
      firstReadOk: args.firstReadOk,
      at: Date.now(),
    });
  },
});

export const expireConnectIntentSeat = internalMutation({
  args: { seatId: v.id("seats") },
  returns: v.object({ expired: v.boolean() }),
  handler: async (ctx, args) => {
    return await expireConnectIntent(ctx, { seatId: args.seatId, at: Date.now() });
  },
});

export const rollbackSeatHandoff = internalMutation({
  args: { seatId: v.id("seats"), by: v.string(), reason: v.string() },
  returns: v.object({
    rolledBack: v.boolean(),
    governState: v.string(),
    unipileStatus: v.string(),
    nextStep: v.string(),
  }),
  handler: async (ctx, args) => {
    // A rollback is sequential in the OTHER direction (disconnect Unipile,
    // then reconnect the old vendor) — same reasoning as connectSeat: this
    // is itself a reconnect action, not a LinkedIn send, so it is not
    // gated on readControl either.
    //
    // Same connectSeat exception applies here too: `rollbackHandoff`
    // (seats.ts) clears a halt as part of its own halted -> provisioning
    // transition, which is a kill-switch clear §2.4 cares about, so it
    // needs a named human exactly when a halt is actually in play.
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`rollbackSeatHandoff: unknown seat ${args.seatId}`);
    if (seat.governState === "halted") {
      requireNamedHuman(args.by, "rollbackSeatHandoff");
    }
    return await rollbackHandoff(ctx, { seatId: args.seatId, by: args.by, reason: args.reason, at: Date.now() });
  },
});

// ---------------------------------------------------------------------------
// seatReport — the daily days-since-last-write report (§4.4's "a ramp reset
// should never be something we discover from the cap"). Bounded, never
// `.collect()`. Field-for-field with seats.ts's own `SeatReportRow` type.
// ---------------------------------------------------------------------------

const seatReportRowValidator = v.object({
  seatId: v.string(),
  owner: v.string(),
  connectMethod: v.union(v.literal("hosted_auth"), v.literal("cookie")),
  reconnect: v.literal("human_only"),
  cookieRetryLadderApplies: v.boolean(),
  unipileStatus: v.string(),
  governState: v.string(),
  rampStage: v.number(),
  rampStageStartedOn: v.string(),
  proxyCountry: v.string(),
  daysSinceLastWrite: v.union(v.number(), v.null()),
  dormancyWarnAtDay3: v.boolean(),
  dormancyResetAtDay5: v.boolean(),
  pendingInvites: v.number(),
  acceptRate30d: v.number(),
  acceptDenominator30d: v.number(),
  haltedAt: v.union(v.number(), v.null()),
  haltedReason: v.union(v.string(), v.null()),
  releasedBy: v.union(v.string(), v.null()),
  blockedOnAttempt: v.union(v.string(), v.null()),
  handoff: handoffValidator,
  alerts: v.array(seatAlertValidator),
  notes: v.array(v.string()),
});

// seats.ts's SeatReportRow.notes is `readonly string[]` (SEAT_REPORT_NOTES
// itself, echoed per row); the `v.array` validator infers a mutable
// `string[]`. Copying into a fresh array satisfies both without this file
// touching seats.ts's own type.
function toMutableReportRow(row: ReturnType<typeof buildSeatReportRow>) {
  return { ...row, notes: [...row.notes] };
}

export const seatReport = internalQuery({
  args: { now: v.number(), seatId: v.optional(v.id("seats")) },
  returns: v.object({
    now: v.number(),
    notes: v.array(v.string()),
    rows: v.array(seatReportRowValidator),
    truncated: v.boolean(),
  }),
  handler: async (ctx, args) => {
    if (args.seatId !== undefined) {
      const seat = await ctx.db.get("seats", args.seatId);
      if (!seat) return { now: args.now, notes: [...SEAT_REPORT_NOTES], rows: [], truncated: false };
      const handoff = await readHandoffRecord(ctx, `${HANDOFF_SCOPE_PREFIX}${seat.seatId}`);
      return {
        now: args.now,
        notes: [...SEAT_REPORT_NOTES],
        rows: [toMutableReportRow(buildSeatReportRow(seat, handoff, args.now))],
        truncated: false,
      };
    }
    const seatDocs = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP);
    const rows = [];
    for (const seat of seatDocs) {
      const handoff = await readHandoffRecord(ctx, `${HANDOFF_SCOPE_PREFIX}${seat.seatId}`);
      rows.push(toMutableReportRow(buildSeatReportRow(seat, handoff, args.now)));
    }
    return { now: args.now, notes: [...SEAT_REPORT_NOTES], rows, truncated: seatDocs.length === SEAT_SCAN_CAP };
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
    // Human-only as of WPU7 (section B) — this verb ALREADY satisfied round
    // two F1 (the only thing that clears a localHold); the only change here
    // is the same `requireNamedHuman` gate every other resolution verb gets.
    requireNamedHuman(args.by, "releaseSuppression");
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
// resolveAttempt / abandonAttempt / resolveEnrollment — the human-resolution
// runbook (§5.5, G12, round two F9). All three are human-only, all three
// record who/when/why, and NONE consult readControl: they RECORD, they
// never CAUSE (review F2) — a paused or halted seat still accepts every one
// of these.
// ---------------------------------------------------------------------------

function refusedResolveAttempt(
  refused:
    | "no_active_attempt"
    | "not_current_attempt"
    | "missing_observed_sent_at"
    | "enrollment_seat_mismatch"
    | "enrollment_attempt_mismatch",
) {
  return {
    resolved: false as const,
    refused,
    outboxState: null,
    eventOutcome: null,
    eventChargeAt: null,
    eventChargeBasis: null,
    laneCleared: false,
    enrollmentState: null,
    enrollmentAdvanced: false,
  };
}

// PRD §5.3's transition table, applied to a late/human-confirmed
// observation exactly as a same-tick provider success would have applied
// it — keyed on the outbox row's own `stepId` (§5.5: "invite | m1 | m2 |
// m3 | withdraw"), NEVER on the enrollment's current state. The whole
// reason resolveAttempt exists is that the enrollment can be sitting in
// `needs_human` with no reliable record of which state it left; the
// outbox row it is resolving always still knows which step it was.
// `withdraw` is the one terminal member — §5.3: "withdrawal succeeds ->
// withdrawn (terminal)" — TERMINAL_ENROLLMENT_OUTCOMES (seats.ts) already
// carries "withdrawn" for exactly this.
const STEP_SENT_STATE: Record<string, { state: Doc<"enrollments">["state"]; terminal: boolean }> = {
  invite: { state: "invite_sent", terminal: false },
  m1: { state: "m1_sent", terminal: false },
  m2: { state: "m2_sent", terminal: false },
  m3: { state: "m3_sent", terminal: false },
  withdraw: { state: "withdrawn", terminal: true },
};

// The not_sent mirror: PRD §5.3's own source state for the `_sending` row
// that just failed to prove out. For scheduling purposes "not sent" is
// indistinguishable from "never attempted" — the budget stays charged
// regardless (that is the actionEvents patch below, not this one) — so the
// enrollment goes back exactly where write-ahead would have found it
// before claiming this step, matching the table's own sources: `planned ->
// invite_sending`, `connected -> m1_sending`, `m1_sent -> m2_sending`,
// `m2_sent -> m3_sending`, `accept_window_closed -> withdraw`.
const STEP_NOT_SENT_STATE: Record<string, Doc<"enrollments">["state"]> = {
  invite: "planned",
  m1: "connected",
  m2: "m1_sent",
  m3: "m2_sent",
  withdraw: "accept_window_closed",
};

// The per-step observed-fact fields §5.3's row for that step already names
// (`m1SentAt`/`m1MessageId`, ...) — the same columns a same-tick success
// would have set, now filled from what the human actually saw in LinkedIn.
function sentStepFields(stepId: string, observedSentAt: number, externalId: string | undefined): Partial<Doc<"enrollments">> {
  switch (stepId) {
    case "invite":
      return { inviteSentAt: observedSentAt, invitationId: externalId };
    case "m1":
      return { m1SentAt: observedSentAt, m1MessageId: externalId };
    case "m2":
      return { m2SentAt: observedSentAt, m2MessageId: externalId };
    case "m3":
      return { m3SentAt: observedSentAt, m3MessageId: externalId };
    case "withdraw":
      return { withdrawnAt: observedSentAt };
    default:
      return {};
  }
}

export const resolveAttempt = internalMutation({
  args: {
    seatId: v.id("seats"),
    attemptId: v.string(),
    enrollmentId: v.id("enrollments"),
    outcome: v.union(v.literal("sent"), v.literal("not_sent")),
    externalId: v.optional(v.string()),
    observedSentAt: v.optional(v.number()),
    by: v.string(),
    note: v.string(),
  },
  returns: v.object({
    resolved: v.boolean(),
    refused: v.union(
      v.literal("no_active_attempt"),
      v.literal("not_current_attempt"),
      v.literal("missing_observed_sent_at"),
      v.literal("enrollment_seat_mismatch"),
      v.literal("enrollment_attempt_mismatch"),
      v.null(),
    ),
    outboxState: v.union(v.string(), v.null()),
    eventOutcome: v.union(v.string(), v.null()),
    eventChargeAt: v.union(v.number(), v.null()),
    eventChargeBasis: v.union(v.string(), v.null()),
    laneCleared: v.boolean(),
    // null only when the enrollment had already ended for an unrelated
    // reason before this call (F3's "late evidence... restarts nothing" —
    // the engine never resurrects a sequence a human or a stop rule
    // ended), in which case `enrollmentAdvanced` is false and the outbox /
    // actionEvents facts above are still recorded.
    enrollmentState: v.union(v.string(), v.null()),
    enrollmentAdvanced: v.boolean(),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "resolveAttempt");
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`resolveAttempt: unknown seat ${args.seatId}`);

    if (seat.activeAttemptId === undefined) {
      return refusedResolveAttempt("no_active_attempt");
    }
    if (seat.activeAttemptId !== args.attemptId) {
      return refusedResolveAttempt("not_current_attempt");
    }
    if (args.outcome === "sent" && args.observedSentAt === undefined) {
      return refusedResolveAttempt("missing_observed_sent_at");
    }

    // Unlike abandonAttempt, an already-ended enrollment does NOT refuse
    // the whole call: §5.5's "late evidence" rule says the fact is still
    // recorded on outbox/actionEvents even when "the sequence stays
    // cancelled" — only the enrollment-state advance below is skipped for
    // it. A genuinely wrong enrollmentId (wrong seat) is a caller mistake,
    // not that case, so it still refuses.
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) throw new Error(`resolveAttempt: unknown enrollment ${args.enrollmentId}`);
    if (enrollment.seatId !== args.seatId) {
      return refusedResolveAttempt("enrollment_seat_mismatch");
    }

    // enrollment.seatId alone is not enough: a seat runs one enrollment at a
    // time but a caller can still name a DIFFERENT enrollment that happens
    // to sit on the same seat (e.g. pasting the wrong id from a Slack
    // line). The attempt's own binding is `seat.activeAttemptActionKey` =
    // `<campaignId>#<personId>#<stepId>`, and `enrollments.enrollmentId` is
    // the `<campaignId>#<personId>` prefix of that same key — so the named
    // enrollment must actually be the one the live attempt is for.
    if (seat.activeAttemptActionKey === undefined) {
      throw new Error(`resolveAttempt: seat ${args.seatId} has activeAttemptId but no activeAttemptActionKey`);
    }
    if (!seat.activeAttemptActionKey.startsWith(`${enrollment.enrollmentId}#`)) {
      return refusedResolveAttempt("enrollment_attempt_mismatch");
    }

    // The schema sets activeAttemptOutboxId/activeAttemptEventId together
    // with activeAttemptId (§3.3) — a mismatch here is data corruption this
    // verb cannot repair, not a normal refusal.
    const outboxId = seat.activeAttemptOutboxId;
    const eventId = seat.activeAttemptEventId;
    if (!outboxId || !eventId) {
      throw new Error(`resolveAttempt: seat ${args.seatId} has activeAttemptId but no outbox/event id`);
    }
    const outbox = await ctx.db.get("outbox", outboxId);
    const event = await ctx.db.get("actionEvents", eventId);
    if (!outbox || !event) {
      throw new Error(`resolveAttempt: seat ${args.seatId}'s active attempt's outbox/event row is missing`);
    }

    const now = Date.now();
    let outboxState: string;
    let eventOutcome: string;
    let eventChargeAt: number;
    let eventChargeBasis: string;
    let enrollmentState: string | null = enrollment.state;
    let enrollmentAdvanced = false;
    const stillOpen = enrollment.endedAt === undefined;

    if (args.outcome === "sent") {
      const observedSentAt = args.observedSentAt as number;
      const reason = `resolveAttempt:sent|by=${sanitizeForFold(args.by)}|note=${sanitizeForFold(args.note)}`;
      await ctx.db.patch("outbox", outboxId, {
        state: "sent",
        sentAt: observedSentAt,
        providerId: args.externalId,
        reason,
        attemptHistory: [
          ...outbox.attemptHistory,
          { attemptId: args.attemptId, claimedAt: outbox.claimedAt, endedAt: now, endState: "sent", reason, fence: outbox.fence },
        ],
      });
      // Anchored to the send time the human actually observed and NEVER
      // moved backwards (round two F4): `Math.max`, never a bare assign.
      eventChargeAt = Math.max(event.chargeAt, observedSentAt);
      await ctx.db.patch("actionEvents", eventId, {
        outcome: "sent",
        externalId: args.externalId,
        completedAt: observedSentAt,
        resolvedAt: now,
        chargeBasis: "observed",
        chargeAt: eventChargeAt,
      });
      outboxState = "sent";
      eventOutcome = "sent";
      eventChargeBasis = "observed";

      if (stillOpen) {
        const transition = STEP_SENT_STATE[outbox.stepId];
        if (transition === undefined) {
          throw new Error(`resolveAttempt: outbox ${outboxId} has unrecognised stepId ${outbox.stepId}`);
        }
        const fields = sentStepFields(outbox.stepId, observedSentAt, args.externalId);
        if (transition.terminal) {
          await ctx.db.patch("enrollments", args.enrollmentId, {
            state: transition.state,
            stateSince: now,
            terminalOutcome: transition.state as TerminalEnrollmentOutcome,
            terminalReason: reason,
            endedAt: now,
            nextStepId: undefined,
            nextDueAt: undefined,
            updatedAt: now,
            ...fields,
          });
        } else {
          await ctx.db.patch("enrollments", args.enrollmentId, {
            state: transition.state,
            stateSince: now,
            updatedAt: now,
            ...fields,
          });
        }
        enrollmentState = transition.state;
        enrollmentAdvanced = true;
      }
    } else {
      const reason = `resolveAttempt:not_sent|by=${sanitizeForFold(args.by)}|note=${sanitizeForFold(args.note)}`;
      await ctx.db.patch("outbox", outboxId, {
        state: "released",
        releasedAt: now,
        disposition: "retry_once",
        retriesUsed: 0,
        noRetry: false,
        reason,
        attemptHistory: [
          ...outbox.attemptHistory,
          { attemptId: args.attemptId, claimedAt: outbox.claimedAt, endedAt: now, endState: "released", reason, fence: outbox.fence },
        ],
      });
      // The attempt happened even if the artefact did not: outcome moves to
      // "indeterminate" (still counted — pacing.countsAgainstBudget counts
      // reserved/sent/indeterminate) and resolvedAt is set (so the row can
      // finally age out of the rolling window), but chargeAt/chargeBasis are
      // UNCHANGED — no patch of either field.
      await ctx.db.patch("actionEvents", eventId, { outcome: "indeterminate", resolvedAt: now });
      outboxState = "released";
      eventOutcome = "indeterminate";
      eventChargeAt = event.chargeAt;
      eventChargeBasis = event.chargeBasis;

      // "The step becomes eligible at a later slot under a fresh reserve"
      // (PRD §5.5 step 5): the outbox side of that is the retry_once /
      // retriesUsed:0 / noRetry:false patch above, already sufficient for
      // the reserve mutation's own "released row goes back to claimed"
      // rule. What was missing is the ENROLLMENT side — a due-step scan
      // reads `enrollments.nextDueAt`, never the outbox table directly, so
      // parking the enrollment at `needs_human` with nextDueAt cleared (as
      // it arrived here) meant no scan would ever reconsider it regardless
      // of the outbox row's own eligibility. Returning it to the step's own
      // pre-send state with `nextDueAt: now` makes it immediately due
      // again, exactly "a later slot" rather than a freshly recomputed
      // multi-day delay this verb has no campaign config to compute.
      if (stillOpen) {
        const preState = STEP_NOT_SENT_STATE[outbox.stepId];
        if (preState === undefined) {
          throw new Error(`resolveAttempt: outbox ${outboxId} has unrecognised stepId ${outbox.stepId}`);
        }
        await ctx.db.patch("enrollments", args.enrollmentId, {
          state: preState,
          stateSince: now,
          nextStepId: outbox.stepId,
          nextDueAt: now,
          updatedAt: now,
        });
        enrollmentState = preState;
        enrollmentAdvanced = true;
      }
    }

    const clearResult = await clearActiveAttemptIf(ctx, { seatId: args.seatId, attemptId: args.attemptId, at: now });

    return {
      resolved: true,
      refused: null,
      outboxState,
      eventOutcome,
      eventChargeAt,
      eventChargeBasis,
      laneCleared: clearResult.cleared,
      enrollmentState,
      enrollmentAdvanced,
    };
  },
});

function abandonRefused(
  refused: "no_active_attempt" | "not_current_attempt" | "enrollment_seat_mismatch" | "enrollment_attempt_mismatch",
  fence: number,
) {
  return {
    abandoned: false as const,
    refused,
    fence,
    enrollmentState: null,
    outboxNoRetry: false,
    laneCleared: false,
    tombstoneOrderKey: null,
  };
}

export const abandonAttempt = internalMutation({
  args: {
    seatId: v.id("seats"),
    attemptId: v.string(),
    enrollmentId: v.id("enrollments"),
    terminal: terminalEnrollmentOutcomeValidator,
    by: v.string(),
    reason: v.string(),
  },
  returns: v.object({
    abandoned: v.boolean(),
    refused: v.union(
      v.literal("no_active_attempt"),
      v.literal("not_current_attempt"),
      v.literal("enrollment_seat_mismatch"),
      v.literal("enrollment_attempt_mismatch"),
      v.null(),
    ),
    fence: v.number(),
    enrollmentState: v.union(v.string(), v.null()),
    outboxNoRetry: v.boolean(),
    laneCleared: v.boolean(),
    tombstoneOrderKey: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "abandonAttempt");
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`abandonAttempt: unknown seat ${args.seatId}`);

    if (seat.activeAttemptId === undefined) {
      return abandonRefused("no_active_attempt", seat.fence);
    }
    if (seat.activeAttemptId !== args.attemptId) {
      return abandonRefused("not_current_attempt", seat.fence);
    }
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) throw new Error(`abandonAttempt: unknown enrollment ${args.enrollmentId}`);
    if (enrollment.seatId !== args.seatId) {
      return abandonRefused("enrollment_seat_mismatch", seat.fence);
    }
    // Same binding check as resolveAttempt: enrollment.seatId matching is
    // not enough to prove this is the enrollment the LIVE attempt is for —
    // only `seat.activeAttemptActionKey`'s `<campaignId>#<personId>#`
    // prefix, compared against `enrollment.enrollmentId`, proves that. Get
    // this wrong here specifically and abandonAttempt terminates the wrong
    // enrollment AND writes a permanent orderTombstones row for its
    // orderKey (step 5 below) while the real stuck enrollment stays in
    // needs_human forever.
    if (seat.activeAttemptActionKey === undefined) {
      throw new Error(`abandonAttempt: seat ${args.seatId} has activeAttemptId but no activeAttemptActionKey`);
    }
    if (!seat.activeAttemptActionKey.startsWith(`${enrollment.enrollmentId}#`)) {
      return abandonRefused("enrollment_attempt_mismatch", seat.fence);
    }
    // Review finding: this used to refuse the WHOLE call here
    // (`enrollment.endedAt !== undefined`), which reproduced the exact F9
    // failure abandonAttempt exists to close. `resolveEnrollment` is a
    // supported, documented verb that ends a `needs_human` enrollment
    // WITHOUT freeing the lane (round two F9: "resolveEnrollment stays for
    // ... ending a needs_human enrollment on a seat whose lane is already
    // free" — but nothing stops a human running it on one whose lane is
    // NOT free yet). Once that happens, this was the only verb left that
    // could ever bump the fence / clear activeAttemptId / mark
    // outbox.noRetry for that attempt, and it was refusing. The enrollment
    // side of step (2) below is therefore the only part that becomes a
    // no-op when the enrollment already ended by some other route — steps
    // (1) and (3)-(6), all about the ATTEMPT and the LANE rather than the
    // enrollment, always run.
    const enrollmentAlreadyEnded = enrollment.endedAt !== undefined;

    const outboxId = seat.activeAttemptOutboxId;
    const eventId = seat.activeAttemptEventId;
    if (!outboxId || !eventId) {
      throw new Error(`abandonAttempt: seat ${args.seatId} has activeAttemptId but no outbox/event id`);
    }
    const outbox = await ctx.db.get("outbox", outboxId);
    const event = await ctx.db.get("actionEvents", eventId);
    if (!outbox || !event) {
      throw new Error(`abandonAttempt: seat ${args.seatId}'s active attempt's outbox/event row is missing`);
    }

    const now = Date.now();

    // THE ORDER IS THE WHOLE POINT (round two F9) — one transaction, in
    // exactly this sequence, never reordered:

    // (1) Bump the fence FIRST. The old local invocation's `beginSend` and
    // `record` can no longer issue or authorise another request under a
    // fence that is now stale.
    const fence = await bumpFence(ctx, args.seatId, now);

    // (2) End the enrollment with a terminal outcome — skipped when it is
    // already ended (the review-finding fix above): re-patching a terminal
    // outcome someone else already recorded (resolveEnrollment, most
    // likely) would either silently overwrite their reason with this
    // call's, or "resurrect" a sequence a human already closed, which the
    // engine must never do (F3's own rule, applied here to a human verb).
    if (!enrollmentAlreadyEnded) {
      await ctx.db.patch("enrollments", args.enrollmentId, {
        state: args.terminal,
        stateSince: now,
        terminalOutcome: args.terminal,
        terminalReason: "sequence:abandoned_uncertain",
        stopReason: "sequence:abandoned_uncertain",
        endedAt: now,
        nextStepId: undefined,
        nextDueAt: undefined,
        updatedAt: now,
      });
    }

    // (3) KEEP THE BUDGET CHARGE: the attempt happened even if we can never
    // know what it did. chargeAt is UNCHANGED.
    await ctx.db.patch("actionEvents", eventId, {
      outcome: "indeterminate",
      resolvedAt: now,
      errorType: "abandoned",
    });

    // (4) outbox.noRetry PERMANENTLY — schema's own comment: "Set by
    // abandonAttempt and never cleared".
    const reason = `abandonAttempt|by=${sanitizeForFold(args.by)}|reason=${sanitizeForFold(args.reason)}`;
    await ctx.db.patch("outbox", outboxId, {
      noRetry: true,
      state: "abandoned",
      releasedAt: now,
      reason,
      attemptHistory: [
        ...outbox.attemptHistory,
        { attemptId: args.attemptId, claimedAt: outbox.claimedAt, endedAt: now, endState: "abandoned", reason, fence: outbox.fence },
      ],
    });

    // (5) Insert-if-absent an orderTombstones row for the enrollment's
    // orderKey — control.ts's own readOrderTombstone header already names
    // abandonAttempt as the writer.
    const existingTombstone = await readOrderTombstone(ctx, enrollment.orderKey);
    if (!existingTombstone) {
      await ctx.db.insert("orderTombstones", {
        orderKey: enrollment.orderKey,
        by: args.by,
        reason: "sequence:abandoned_uncertain",
        at: now,
      });
    }

    // (6) AND THEN, only then, release the lane — conditionally on it still
    // naming this attempt.
    //
    // The mirror rule this depends on, owned by WPU4: a `record` carrying a
    // RETIRED attempt id is not globally rejected as stale — it MAY write
    // the fact (the outbox terminal state, the discovered externalId, the
    // event's resolvedAt and re-anchored chargeAt, an Attio activity row)
    // and it MAY NEVER write activeAttemptId, enrollments.state, nextDueAt
    // or any scheduled follow-up. A retired attempt can prove what it did;
    // it can never decide what happens next.
    const clearResult = await clearActiveAttemptIf(ctx, { seatId: args.seatId, attemptId: args.attemptId, at: now });
    const laneCleared = clearResult.cleared;

    return {
      abandoned: true,
      refused: null,
      fence,
      // Whatever it already was when step (2) above was skipped — this
      // call did not decide it — otherwise the terminal outcome this call
      // itself just recorded.
      enrollmentState: enrollmentAlreadyEnded ? enrollment.state : args.terminal,
      outboxNoRetry: true,
      laneCleared,
      tombstoneOrderKey: enrollment.orderKey,
    };
  },
});

export const resolveEnrollment = internalMutation({
  args: {
    enrollmentId: v.id("enrollments"),
    terminal: terminalEnrollmentOutcomeValidator,
    by: v.string(),
    reason: v.string(),
  },
  returns: v.object({
    resolved: v.boolean(),
    refused: v.union(v.literal("not_needs_human"), v.literal("already_ended"), v.null()),
    state: v.string(),
    laneTouched: v.literal(false),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "resolveEnrollment");
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) throw new Error(`resolveEnrollment: unknown enrollment ${args.enrollmentId}`);
    if (enrollment.endedAt !== undefined) {
      return { resolved: false, refused: "already_ended" as const, state: enrollment.state, laneTouched: false as const };
    }
    if (enrollment.state !== "needs_human") {
      return { resolved: false, refused: "not_needs_human" as const, state: enrollment.state, laneTouched: false as const };
    }
    const now = Date.now();
    await ctx.db.patch("enrollments", args.enrollmentId, {
      state: args.terminal,
      stateSince: now,
      terminalOutcome: args.terminal,
      terminalReason: sanitizeForFold(args.reason),
      endedAt: now,
      nextStepId: undefined,
      nextDueAt: undefined,
      updatedAt: now,
    });
    // Deliberately touches nothing but enrollments — this function body
    // contains no db access on any other table, so a fixed-by-a-human row
    // here never frees anything downstream on its own (a source-inspection
    // test in control.test.ts checks the raw text of this function for the
    // one string that would prove otherwise).
    return { resolved: true, refused: null, state: args.terminal, laneTouched: false as const };
  },
});

/**
 * 2026-10-23: one-off repair for outbox rows the old `send.record` parked at
 * `needs_human` although the send certainly never went out and the
 * enrollment was already closed — the same rule `record` now applies when
 * it writes the row (`CLOSED_NOT_SENT_DISPOSITIONS`). Such a row moves to
 * `failed`, which stops its every-30-minutes `row_needs_human` alert.
 * Dry run unless `apply: true`. Touches the outbox only, never the lane.
 */
export const closeNotSentOutbox = internalMutation({
  args: { by: v.string(), apply: v.optional(v.boolean()) },
  returns: v.object({ applied: v.boolean(), rowIds: v.array(v.id("outbox")) }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "closeNotSentOutbox");
    const rows = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "needs_human"))
      .take(200);
    const closable = rows.filter(
      (r) => r.delivered === "no" && r.disposition !== undefined && CLOSED_NOT_SENT_DISPOSITIONS.has(r.disposition),
    );
    if (args.apply === true) {
      for (const r of closable) await ctx.db.patch("outbox", r._id, { state: "failed" });
    }
    return { applied: args.apply === true, rowIds: closable.map((r) => r._id) };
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

// ===========================================================================
// WPU17 — seat onboarding (decisions.md 2026-09-24 17:53 and 2026-09-18
// 09:49; PRD §4.3's axis-2 table, §4 F9).
//
// Three operator verbs, each run by a named human through the Convex CLI
// and never reachable from the facade (F9: the facade credential can never
// create a seat or release control):
//
//   registerSeat          adopt an already-connected Unipile account as a
//                         seat. Verifies it live (GET /accounts/{id}) before
//                         any write; a refused verification writes nothing.
//                         Then: insert in `provisioning` (the lifecycle's
//                         entry state), leave it through seats.ts's
//                         `completeConnect` into `ramping` stage 1, the
//                         state the governor lets write (group 1 stops only
//                         provisioning, halted, paused and retired).
//                         Idempotent on the Unipile account id.
//   rebindCampaigns       move campaigns from one seat to another, keeping
//                         every campaign id. Enrollments keep their own
//                         seat (a lead never changes seat mid-sequence).
//   removeSyntheticSeat   retire and delete a hand-seeded probe seat and
//                         everything keyed to it. Refuses any seat whose
//                         account is not synthetic-marked, or that Unipile
//                         answers for (a real account), or that campaigns
//                         still reference (re-bind first).
//
// Order on a deployment: registerSeat -> rebindCampaigns -> removeSyntheticSeat.
//
// Ledger: every step that writes is one `runs` document, kind "seat", with
// one balanced "seat" stage row whose stop codes come from reasons.ts's
// closed SEAT_STOPS (reasons.py is the source). A refusal decided before any
// write (a failed live verification, a precondition) writes nothing and
// returns its code to the operator instead.
//
// What removal deliberately leaves: `runs` rows (the ledger, 90-day
// expiry, and the record of this very removal; a dangling `seatId` on them
// is never dereferenced) and `webhookReceipts` (keyed by an account id
// string, not by the seat document, 30-day expiry).
// ===========================================================================

const SEAT_RUN_TTL_MS = 90 * 24 * 60 * 60 * 1000;

/** The campaigns table mirrors the Campaigns tab (tens of rows). A scan that
 * comes back full is refused rather than decided on a truncated read. */
export const CAMPAIGN_SCAN_CAP = 500;

/** Documents deleted per purge transaction (removeSyntheticSeat). */
export const PURGE_BATCH = 256;

/** Upper bound on purge transactions per removeSyntheticSeat call. A call
 * that hits it throws; re-running the verb continues where it stopped. */
export const PURGE_MAX_CALLS = 1000;

/** The seat-keyed tables removeSyntheticSeat empties through their seat
 * index, in this order (slots before the day plans they point at).
 * `messages` has no seat index and is scanned last, page by page. */
export const PURGE_TABLES = [
  "slots",
  "dayPlans",
  "decisions",
  "outbox",
  "actionEvents",
  "observedInvitations",
  "enrollments",
] as const;
type PurgeTable = (typeof PURGE_TABLES)[number];

type SeatVerb = "register" | "remove" | "rebind" | "cap" | "proxy" | "days";
type SeatStep = { step: string; passed: boolean; reason: string | null; detail: string | null };
type SeatStopRow = { id: string; reason: SeatStop; detail?: string };

const seatStepValidator = v.object({
  step: v.string(),
  passed: v.boolean(),
  reason: v.union(v.string(), v.null()),
  detail: v.union(v.string(), v.null()),
});

/** Fails closed on a code reasons.ts does not carry (the ledger law: an
 * unknown code raises). completeConnect's return type is wider than the
 * four codes it can actually hand back here, so its refusal goes through
 * this before it reaches a runs row. */
function asSeatStop(code: string): SeatStop {
  if (!(SEAT_STOPS as readonly string[]).includes(code)) {
    throw new Error(`asSeatStop: "${code}" is not in reasons.ts SEAT_STOPS (add it to reasons.py first)`);
  }
  return code as SeatStop;
}

function sanitizeRunIdPart(s: string): string {
  return s.replace(/[:\s]/g, "_");
}

/** One runs document per step, one "seat" stage row, balanced by
 * construction (arrived = passed + stops) and computed honestly anyway. */
async function writeSeatRun(
  ctx: MutationCtx,
  run: {
    verb: SeatVerb;
    step: string;
    subject: string;
    by: string;
    at: number;
    seatId?: Id<"seats">;
    arrived: number;
    passed: number;
    stops: SeatStopRow[];
  },
): Promise<Id<"runs">> {
  const stops = run.stops.map((s) => (s.detail === undefined ? { id: s.id, reason: s.reason } : { id: s.id, reason: s.reason, detail: s.detail }));
  return await ctx.db.insert("runs", {
    runId: `seat:${run.verb}:${run.step}:${sanitizeRunIdPart(run.subject)}:by=${sanitizeRunIdPart(run.by)}:${run.at}`,
    kind: "seat",
    seatId: run.seatId,
    startedAt: run.at,
    endedAt: run.at,
    stages: [{ name: "seat", arrived: run.arrived, passed: run.passed, stops, flags: [], seconds: 0 }],
    applied: run.passed > 0,
    balanced: run.arrived === run.passed + stops.length,
    expiresAt: run.at + SEAT_RUN_TTL_MS,
  });
}

function passedStep(step: string, detail: string | null = null): SeatStep {
  return { step, passed: true, reason: null, detail };
}

function stoppedStep(step: string, reason: SeatStop, detail: string | null = null): SeatStep {
  return { step, passed: false, reason, detail };
}

/** seats.seatId is a business key the index does not enforce as unique;
 * two rows answering one key is a data fault, never guessed past. */
async function seatByKey(ctx: MutationCtx | QueryCtx, seatKey: string): Promise<Doc<"seats"> | null> {
  const rows = await ctx.db
    .query("seats")
    .withIndex("by_seatId", (q) => q.eq("seatId", seatKey))
    .take(2);
  if (rows.length > 1) throw new Error(`seat key "${seatKey}" is held by more than one seat document`);
  return rows[0] ?? null;
}

async function campaignsBoundTo(ctx: MutationCtx | QueryCtx, seatId: Id<"seats">): Promise<Doc<"campaigns">[]> {
  const rows = await ctx.db.query("campaigns").withIndex("by_campaignId").take(CAMPAIGN_SCAN_CAP);
  if (rows.length === CAMPAIGN_SCAN_CAP) {
    throw new Error(`campaigns table reached CAMPAIGN_SCAN_CAP (${CAMPAIGN_SCAN_CAP}); refusing to decide on a truncated scan`);
  }
  return rows.filter((c) => c.seatId === seatId);
}

// ---------------------------------------------------------------------------
// registerSeat / applySeatRegistration
// ---------------------------------------------------------------------------

const registeredSeatValidator = v.union(
  v.object({
    _id: v.id("seats"),
    seatId: v.string(),
    unipileAccountId: v.string(),
    governState: v.string(),
    rampStage: v.number(),
    rampStageStartedOn: v.string(),
  }),
  v.null(),
);

const registrationResultValidator = v.object({
  /** The seat now sits in a state the governor lets write (ramping/active). */
  registered: v.boolean(),
  /** null when this call itself made the seat sendable; otherwise the
   * deciding stop code (seat:already_registered on the idempotent re-run). */
  reason: v.union(v.string(), v.null()),
  seat: registeredSeatValidator,
  steps: v.array(seatStepValidator),
});

type RegisteredSeat = { _id: Id<"seats">; seatId: string; unipileAccountId: string; governState: string; rampStage: number; rampStageStartedOn: string };
type RegistrationResult = { registered: boolean; reason: string | null; seat: RegisteredSeat | null; steps: SeatStep[] };
type RegisterSeatResult = RegistrationResult & {
  verification: {
    presence: string;
    proxyCountry: string | null;
    expectedProxyCountry: string;
    premiumFeatures: string[] | null;
    sourceStatuses: string[];
  } | null;
};

function summarizeSeat(seat: Doc<"seats">): RegisteredSeat {
  return {
    _id: seat._id,
    seatId: seat.seatId,
    unipileAccountId: seat.unipileAccountId,
    governState: seat.governState,
    rampStage: seat.rampStage,
    rampStageStartedOn: seat.rampStageStartedOn,
  };
}

function isSendable(state: GovernState): boolean {
  return state === "ramping" || state === "active";
}

type SeatCaps = Doc<"seats">["caps"];

type RegistrationConfig = {
  seatId: string;
  owner: string;
  label: string;
  timezone: string;
  activeDays: number[];
  caps: SeatCaps;
  humanReserve: number;
};

/** Argument validation, before any network call or write. Throws on a
 * malformed call (an operator typo, not a governed outcome). The caps and
 * timezone are checked by the SAME adapter and validator the governor runs
 * on every decision (sequence.ts `seatDescriptorFromDoc`, pacing.ts
 * `validateSeat`), so a seat that registers is a seat the governor accepts;
 * an invalid IANA zone raises here, at seat creation (PRD §2.3). */
function resolveRegistrationConfig(args: {
  unipileAccountId: string;
  publicIdentifier: string;
  owner: string;
  timezone: string;
  seatId?: string;
  label?: string;
  activeDays?: number[];
  caps?: SeatCaps;
  humanReserve?: number;
}): RegistrationConfig {
  if (args.unipileAccountId.trim() === "" || args.unipileAccountId !== args.unipileAccountId.trim()) {
    throw new Error("registerSeat: unipileAccountId must be a non-empty id with no surrounding whitespace");
  }
  if (isSyntheticAccountId(args.unipileAccountId)) {
    throw new Error("registerSeat: a synthetic-marked account id is never registered as a real seat");
  }
  const seatId = args.seatId ?? args.publicIdentifier;
  // "global" is the control table's deployment-wide scope, and a colon is
  // the handoff scope namespace's separator (seats.ts HANDOFF_SCOPE_PREFIX):
  // a seat key may collide with neither.
  if (seatId.trim() === "" || seatId.includes(":") || seatId === "global") {
    throw new Error(`registerSeat: seatId ${JSON.stringify(seatId)} must be non-empty, contain no ":" and not be "global"`);
  }
  if (args.owner.trim() === "") throw new Error("registerSeat: owner is required");
  const activeDays = args.activeDays ?? [...DEFAULT_ACTIVE_DAYS];
  if (
    activeDays.length === 0 ||
    new Set(activeDays).size !== activeDays.length ||
    activeDays.some((d) => !Number.isInteger(d) || d < 0 || d > 6)
  ) {
    throw new Error(`registerSeat: activeDays must be distinct weekdays 0..6, got ${JSON.stringify(activeDays)}`);
  }
  const caps: SeatCaps = args.caps ?? {
    invite: { ...DEFAULT_SEAT_CAPS.invite },
    message: { ...DEFAULT_SEAT_CAPS.message },
    profile_view: { ...DEFAULT_SEAT_CAPS.profile_view },
  };
  const humanReserve = args.humanReserve ?? THROWAWAY_HUMAN_RESERVE;
  const config: RegistrationConfig = {
    seatId,
    owner: args.owner,
    label: args.label ?? seatId,
    timezone: args.timezone,
    activeDays,
    caps,
    humanReserve,
  };
  const provisional = {
    seatId,
    timezone: config.timezone,
    governState: "provisioning",
    rampStage: 1,
    caps,
    humanReserve,
    activeDays,
  } as unknown as Doc<"seats">;
  validateSeat(seatDescriptorFromDoc(provisional));
  return config;
}

const seatKindValidator = v.union(v.literal("throwaway"), v.literal("daily_driver"));

/**
 * Adopts an already-connected Unipile account as a seat. Two kinds:
 *
 * - `throwaway` (the default, WPU17): the pinned throwaway only
 *   (PINNED_PUBLIC_IDENTIFIERS), humanReserve 0, lands in `ramping`.
 * - `daily_driver` (Luka, 2026-10-08: no trial, two real seats): a seatId and
 *   owner on seats.ts DAILY_DRIVER_SEATS (`luka-main`/luka,
 *   `mahan-main`/mahan), the planner's per-seat `invitesPerDay` (required,
 *   0 to 16; 0 = no invitations), humanReserve 8, and the seat's own
 *   `expectedProxyCountry` (required, e.g. "GB"). Unipile's proxy must read
 *   that country before anything is written: a missing or foreign country
 *   refuses `seat:proxy_country_mismatch` with the observed country in
 *   `verification.proxyCountry` and the fix in the step's detail, and the
 *   engine holds no half-made seat. On success the seat is `active`: there
 *   is no ramp, the planner's number is the pace. The account read's
 *   `premiumFeatures` is stored (the note gate's input).
 *   A roster row with `takesOver` relabels the existing seat record on the
 *   same Unipile account in place (mahan-throwaway -> mahan-main), so one
 *   account never holds two seat records; see applySeatRegistration.
 *
 * Both kinds verify the account live first (exists, every source OK,
 * `publicIdentifier` matches the account) and are idempotent on the Unipile
 * account id.
 */
export const registerSeat = internalAction({
  args: {
    unipileAccountId: v.string(),
    publicIdentifier: v.string(),
    by: v.string(),
    owner: v.string(),
    timezone: v.string(),
    seatId: v.optional(v.string()),
    label: v.optional(v.string()),
    activeDays: v.optional(v.array(v.number())),
    caps: v.optional(capsValidator),
    humanReserve: v.optional(v.number()),
    seatKind: v.optional(seatKindValidator),
    /** daily_driver only: the planner's invites a day for this seat. */
    invitesPerDay: v.optional(v.number()),
    /** The country this seat's proxy must egress from ("GB", "FR", ...).
     * Required for a daily driver; a throwaway defaults to AE. */
    expectedProxyCountry: v.optional(v.string()),
  },
  returns: v.object({
    registered: v.boolean(),
    reason: v.union(v.string(), v.null()),
    seat: registeredSeatValidator,
    steps: v.array(seatStepValidator),
    verification: v.union(
      v.object({
        presence: v.string(),
        proxyCountry: v.union(v.string(), v.null()),
        expectedProxyCountry: v.string(),
        premiumFeatures: v.union(v.array(v.string()), v.null()),
        sourceStatuses: v.array(v.string()),
      }),
      v.null(),
    ),
    /** daily_driver only: the invite day cap written, and what was asked
     * when the 16 ceiling cut it down. */
    dailyCap: v.union(v.object({ invitesPerDay: v.number(), clampedFrom: v.union(v.number(), v.null()) }), v.null()),
  }),
  handler: async (ctx, args): Promise<RegisterSeatResult & { dailyCap: { invitesPerDay: number; clampedFrom: number | null } | null }> => {
    requireNamedHuman(args.by, "registerSeat");
    const seatKind: SeatKind = args.seatKind ?? "throwaway";

    let config: RegistrationConfig;
    let dailyCap: { invitesPerDay: number; clampedFrom: number | null } | null = null;
    let expectedProxyCountry: string = PROXY_COUNTRY;
    if (seatKind === "daily_driver") {
      // Operator typos throw (as resolveRegistrationConfig does); a governed
      // refusal comes back as a stop code instead.
      if (args.seatId === undefined) {
        throw new Error("registerSeat: a daily driver needs its roster seatId (luka-main, mahan-main or filip-main)");
      }
      if (args.invitesPerDay === undefined) {
        throw new Error("registerSeat: a daily driver needs invitesPerDay, the planner's number for this seat (0 to 16)");
      }
      if (args.caps !== undefined) {
        throw new Error("registerSeat: a daily driver's caps come from invitesPerDay; do not pass caps");
      }
      if (args.expectedProxyCountry === undefined) {
        throw new Error('registerSeat: a daily driver needs expectedProxyCountry, the country its proxy must egress from (e.g. "GB")');
      }
      expectedProxyCountry = normalizeProxyCountry(args.expectedProxyCountry);
      dailyCap = clampInvitesPerDay(args.invitesPerDay);
      config = resolveRegistrationConfig({
        ...args,
        caps: dailyDriverCaps(dailyCap.invitesPerDay),
        humanReserve: args.humanReserve ?? DAILY_DRIVER_HUMAN_RESERVE,
      });
    } else {
      if (args.invitesPerDay !== undefined) {
        throw new Error("registerSeat: invitesPerDay is for daily drivers only (seatKind: \"daily_driver\")");
      }
      if (args.expectedProxyCountry !== undefined) expectedProxyCountry = normalizeProxyCountry(args.expectedProxyCountry);
      config = resolveRegistrationConfig(args);
    }

    const refused = (
      reason: SeatStop,
      detail: string,
      verification: RegisterSeatResult["verification"] = null,
    ) => ({
      registered: false,
      reason,
      seat: null,
      steps: [stoppedStep("verify", reason, detail)],
      verification,
      dailyCap,
    });

    if (seatKind === "daily_driver") {
      // Luka 2026-10-08 is the decisions.md entry for these two seats; the
      // roster is its code-side copy. Refused before any network call.
      if (rosterSeat(config.seatId, config.owner) === null) {
        const roster = DAILY_DRIVER_SEATS.map((s) => `${s.seatId}/${s.owner}`).join(", ");
        return refused("seat:not_on_roster", `seatId=${config.seatId} owner=${config.owner} is not on the roster (${roster})`);
      }
      // A pinned throwaway identifier is never a daily driver, unless the
      // roster row itself takes that account over (Luka 2026-10-08: the
      // `mahan-throwaway` account is Mahan's main).
      const takesOver = rosterSeat(config.seatId, config.owner)?.takesOver;
      if (PINNED_PUBLIC_IDENTIFIERS.includes(args.publicIdentifier) && takesOver?.publicIdentifier !== args.publicIdentifier) {
        return refused("seat:not_on_roster", "that publicIdentifier is the pinned throwaway, never a daily driver");
      }
    } else if (!PINNED_PUBLIC_IDENTIFIERS.includes(args.publicIdentifier)) {
      // decisions.md 2026-09-18 09:49: refuse any identifier Luka has not
      // pinned, before the account is even read.
      return refused("seat:identifier_not_pinned", "publicIdentifier is not in seats.ts PINNED_PUBLIC_IDENTIFIERS");
    }

    // The live verification. Nothing has been written yet, and a refusal
    // below returns without writing anything.
    const result = await getAccount(loadConfigFromEnv(args.unipileAccountId), { accountId: args.unipileAccountId });
    const verdict = verifyAdoptableAccount({
      accountId: args.unipileAccountId,
      publicIdentifier: args.publicIdentifier,
      result,
    });
    if (!verdict.ok) return refused(verdict.reason, verdict.detail);
    const verification = {
      presence: verdict.presence,
      proxyCountry: verdict.proxyCountry,
      expectedProxyCountry,
      premiumFeatures: verdict.premiumFeatures,
      sourceStatuses: verdict.sourceStatuses,
    };

    // A real seat never gets a seat row while its proxy is outside its own
    // expected country (or unreported): this is where the throwaway got
    // stuck half-made in `provisioning` on 2026-09-24. Refuse here, write
    // nothing, say why.
    if (seatKind === "daily_driver" && verdict.proxyCountry !== expectedProxyCountry) {
      return refused("seat:proxy_country_mismatch", proxyMismatchDetail(verdict.proxyCountry, expectedProxyCountry), verification);
    }

    const applied: RegistrationResult = await ctx.runMutation(internal.control.applySeatRegistration, {
      unipileAccountId: args.unipileAccountId,
      publicIdentifier: args.publicIdentifier,
      by: args.by,
      ...config,
      autoProxyCountry: verdict.proxyCountry,
      expectedProxyCountry,
      premiumFeatures: verdict.premiumFeatures ?? [],
      seatKind,
    });
    return { ...applied, verification, dailyCap };
  },
});

/** registerSeat's write half. Called only by registerSeat, AFTER its live
 * verification passed: never run it by hand, it cannot re-read Unipile. */
export const applySeatRegistration = internalMutation({
  args: {
    unipileAccountId: v.string(),
    publicIdentifier: v.string(),
    by: v.string(),
    seatId: v.string(),
    owner: v.string(),
    label: v.string(),
    timezone: v.string(),
    activeDays: v.array(v.number()),
    caps: capsValidator,
    humanReserve: v.number(),
    autoProxyCountry: v.union(v.string(), v.null()),
    /** The seat's own expected proxy country (normalised by registerSeat);
     * omitted = AE, the pre-2026-10-08 pin. */
    expectedProxyCountry: v.optional(v.string()),
    /** The account read's premiumFeatures ([] = free); omitted = not read. */
    premiumFeatures: v.optional(v.array(v.string())),
    seatKind: v.optional(seatKindValidator),
  },
  returns: registrationResultValidator,
  handler: async (ctx, args): Promise<RegistrationResult> => {
    requireNamedHuman(args.by, "applySeatRegistration");
    const dailyDriver = args.seatKind === "daily_driver";
    const expectedProxyCountry = normalizeProxyCountry(args.expectedProxyCountry ?? PROXY_COUNTRY);
    const roster = dailyDriver ? rosterSeat(args.seatId, args.owner) : null;
    const takesOver = roster?.takesOver;
    if (dailyDriver) {
      if (
        roster === null ||
        (PINNED_PUBLIC_IDENTIFIERS.includes(args.publicIdentifier) && takesOver?.publicIdentifier !== args.publicIdentifier)
      ) {
        throw new Error("applySeatRegistration: a daily driver must be on seats.ts DAILY_DRIVER_SEATS");
      }
      if (args.autoProxyCountry !== expectedProxyCountry) {
        throw new Error("applySeatRegistration: a daily driver's proxy must read its expected country (registerSeat refuses first)");
      }
    } else if (!PINNED_PUBLIC_IDENTIFIERS.includes(args.publicIdentifier)) {
      throw new Error("applySeatRegistration: publicIdentifier is not pinned");
    }
    const now = Date.now();
    const steps: SeatStep[] = [];
    const base = { verb: "register" as const, subject: args.unipileAccountId, by: args.by, at: now };

    // Two to five seat documents (schema.ts); a full scan page means the
    // idempotency lookup below could miss a duplicate, so refuse.
    const seatDocs = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP);
    if (seatDocs.length === SEAT_SCAN_CAP) {
      throw new Error(`applySeatRegistration: seats table reached SEAT_SCAN_CAP (${SEAT_SCAN_CAP}); refusing an idempotency check on a truncated scan`);
    }
    let seat = seatDocs.find((s) => s.unipileAccountId === args.unipileAccountId) ?? null;

    // Step 1, verify: the live read registerSeat already passed.
    await writeSeatRun(ctx, { ...base, step: "verify", seatId: seat?._id, arrived: 1, passed: 1, stops: [] });
    steps.push(passedStep("verify"));

    // Step 2, create: enter `provisioning`, unless this account already
    // has a seat (idempotent on unipileAccountId).
    //
    // Step 2 as a TAKEOVER (Luka 2026-10-08): the roster row names the
    // record this seat replaces on the same Unipile account
    // (mahan-throwaway -> mahan-main). The record is relabelled in place:
    // same document, same account, so one account never holds two seat
    // records, and everything keyed to the document (its campaigns, runs,
    // decisions) stays attached. Only a record that never left
    // `provisioning` (it can never have written to LinkedIn) is taken over;
    // anything else stops `seat:not_provisioning` for a human to look at.
    if (seat !== null && takesOver !== undefined && seat.seatId === takesOver.seatId && seat.seatId !== args.seatId) {
      const from = seat.seatId;
      let reason: SeatStop | null = null;
      let detail = "";
      if (seat.governState !== "provisioning") {
        reason = "seat:not_provisioning";
        detail = `seatId=${from} governState=${seat.governState}: only a never-connected record is taken over`;
      } else if (seatDocs.some((s) => s.seatId === args.seatId && s._id !== seat?._id)) {
        reason = "seat:seat_id_taken";
        detail = `seatId=${args.seatId} is held by another account`;
      }
      if (reason !== null) {
        await writeSeatRun(ctx, {
          ...base,
          step: "create",
          seatId: seat._id,
          arrived: 1,
          passed: 0,
          stops: [{ id: args.unipileAccountId, reason, detail }],
        });
        steps.push(stoppedStep("create", reason, detail));
        return { registered: false, reason, seat: summarizeSeat(seat), steps };
      }
      await ctx.db.patch("seats", seat._id, {
        seatId: args.seatId,
        owner: args.owner,
        label: args.label,
        timezone: args.timezone,
        activeDays: args.activeDays,
        caps: args.caps,
        humanReserve: args.humanReserve,
        rampStageStartedOn: localDateKey(now, args.timezone),
        expectedProxyCountry,
        proxyCountry: args.autoProxyCountry ?? "unknown",
        ...(args.premiumFeatures !== undefined ? { premiumFeatures: args.premiumFeatures } : {}),
        updatedAt: now,
      });
      // A seat-scoped kill-switch row is keyed by the business seatId: it
      // moves with the seat, so a pause set on the old key still holds.
      const controlRow = await readControlRow(ctx, from);
      if (controlRow) await ctx.db.patch("control", controlRow._id, { scope: args.seatId });
      const bound = (await campaignsBoundTo(ctx, seat._id)).length;
      const relabel = `relabelled ${from} -> ${args.seatId} (same Unipile account, one seat record; ${bound} campaign(s) stay bound)`;
      await writeSeatRun(ctx, { ...base, step: "create", seatId: seat._id, arrived: 1, passed: 1, stops: [] });
      steps.push(passedStep("create", relabel));
      seat = await ctx.db.get("seats", seat._id);
      if (!seat) throw new Error("applySeatRegistration: the relabelled seat vanished mid-transaction");
    } else if (seat !== null) {
      const detail = `seatId=${seat.seatId} governState=${seat.governState}`;
      await writeSeatRun(ctx, {
        ...base,
        step: "create",
        seatId: seat._id,
        arrived: 1,
        passed: 0,
        stops: [{ id: args.unipileAccountId, reason: "seat:already_registered", detail }],
      });
      steps.push(stoppedStep("create", "seat:already_registered", detail));
    } else {
      if (seatDocs.some((s) => s.seatId === args.seatId)) {
        const detail = `seatId=${args.seatId} is held by another account`;
        await writeSeatRun(ctx, {
          ...base,
          step: "create",
          arrived: 1,
          passed: 0,
          stops: [{ id: args.unipileAccountId, reason: "seat:seat_id_taken", detail }],
        });
        steps.push(stoppedStep("create", "seat:seat_id_taken", detail));
        return { registered: false, reason: "seat:seat_id_taken", seat: null, steps };
      }
      const id = await ctx.db.insert("seats", {
        seatId: args.seatId,
        unipileAccountId: args.unipileAccountId,
        owner: args.owner,
        label: args.label,
        unipileStatus: "running",
        isLocked: false,
        governState: "provisioning",
        rampStage: 1,
        rampStageStartedOn: localDateKey(now, args.timezone),
        timezone: args.timezone,
        activeDays: args.activeDays,
        caps: args.caps,
        humanReserve: args.humanReserve,
        // The country the registration read observed (lower-case), and the
        // seat's own expected country (2026-10-08, per seat).
        proxyCountry: args.autoProxyCountry ?? "unknown",
        expectedProxyCountry,
        ...(args.premiumFeatures !== undefined ? { premiumFeatures: args.premiumFeatures } : {}),
        fence: 0,
        attemptsStarted: 0,
        attemptsResolved: 0,
        healthCheckedAt: now,
        pollState: {},
        acceptRate30d: 0,
        acceptDenominator30d: 0,
        pendingInvites: 0,
        paused: false,
        updatedAt: now,
      });
      await writeSeatRun(ctx, { ...base, step: "create", seatId: id, arrived: 1, passed: 1, stops: [] });
      steps.push(passedStep("create", `seatId=${args.seatId} governState=provisioning`));
      seat = await ctx.db.get("seats", id);
      if (!seat) throw new Error("applySeatRegistration: the inserted seat vanished mid-transaction");
    }

    if (isSendable(seat.governState)) {
      return { registered: true, reason: "seat:already_registered", seat: summarizeSeat(seat), steps };
    }

    // Step 3, connect: the WPU7 transition out of `provisioning`. The live
    // 200 is the first successful read, `sources` all OK is Unipile's
    // `running`, and v1 carries no lock signal (unipile.ts seatPresenceOf).
    // A halted, paused or retired seat is refused here (seat:not_provisioning):
    // registering never clears a halt; `release` does, by a named human.
    const connect = await completeConnect(ctx, {
      seatId: seat._id,
      unipileAccountId: args.unipileAccountId,
      unipileStatus: "running",
      isLocked: false,
      autoProxyCountry: args.autoProxyCountry,
      firstReadOk: true,
      at: now,
    });
    if (connect.connected) {
      await writeSeatRun(ctx, { ...base, step: "connect", seatId: seat._id, arrived: 1, passed: 1, stops: [] });
      steps.push(passedStep("connect", `provisioning -> ${connect.governState}`));
      if (dailyDriver) {
        // Step 4, activate (2026-10-08): a real seat sends at the planner's
        // pace from its first day. There is no ramp to climb, so it leaves
        // completeConnect's `ramping` for `active` in the same transaction;
        // rampStage reads 4 ("ramp complete") so no report shows a stage
        // the engine no longer enforces.
        const connected = await ctx.db.get("seats", seat._id);
        if (!connected) throw new Error("applySeatRegistration: the seat vanished mid-transaction");
        await setGovernState(ctx, connected, "active", now, { rampStage: RAMP_CAPS.length });
        await writeSeatRun(ctx, { ...base, step: "activate", seatId: seat._id, arrived: 1, passed: 1, stops: [] });
        steps.push(passedStep("activate", "ramping -> active (no ramp; the planner sets the pace)"));
      }
    } else {
      const reason = asSeatStop(connect.refused ?? "seat:not_provisioning");
      const detail =
        reason === "seat:proxy_country_mismatch"
          ? proxyMismatchDetail(args.autoProxyCountry, expectedProxyCountryOf(seat))
          : `governState=${connect.governState}`;
      await writeSeatRun(ctx, {
        ...base,
        step: "connect",
        seatId: seat._id,
        arrived: 1,
        passed: 0,
        stops: [{ id: args.unipileAccountId, reason, detail }],
      });
      steps.push(stoppedStep("connect", reason, detail));
    }

    const finalSeat = await ctx.db.get("seats", seat._id);
    if (!finalSeat) throw new Error("applySeatRegistration: the seat vanished mid-transaction");
    const sendable = isSendable(finalSeat.governState);
    const lastStop = steps[steps.length - 1];
    return {
      registered: sendable,
      reason: connect.connected ? null : lastStop.reason,
      seat: summarizeSeat(finalSeat),
      steps,
    };
  },
});

// ---------------------------------------------------------------------------
// rebindCampaigns
// ---------------------------------------------------------------------------

export const rebindCampaigns = internalMutation({
  args: {
    fromSeatId: v.string(), // business keys, e.g. "wpu11-probe-seat"
    toSeatId: v.string(),
    by: v.string(),
    /** Omitted: every campaign bound to fromSeatId. */
    campaignIds: v.optional(v.array(v.string())),
  },
  returns: v.object({
    refused: v.union(v.string(), v.null()),
    rebound: v.array(v.string()),
    stops: v.array(v.object({ id: v.string(), reason: v.string(), detail: v.union(v.string(), v.null()) })),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "rebindCampaigns");
    const from = await seatByKey(ctx, args.fromSeatId);
    const to = await seatByKey(ctx, args.toSeatId);
    if (!from || !to) return { refused: "seat:unknown", rebound: [], stops: [] };
    if (to.governState === "retired") return { refused: "seat:seat_retired", rebound: [], stops: [] };

    const now = Date.now();
    let candidates: { id: string; doc: Doc<"campaigns"> | null }[];
    if (args.campaignIds !== undefined) {
      candidates = [];
      for (const campaignId of args.campaignIds) {
        const rows = await ctx.db
          .query("campaigns")
          .withIndex("by_campaignId", (q) => q.eq("campaignId", campaignId))
          .take(2);
        if (rows.length > 1) throw new Error(`rebindCampaigns: campaign "${campaignId}" is held by more than one document`);
        candidates.push({ id: campaignId, doc: rows[0] ?? null });
      }
    } else {
      candidates = (await campaignsBoundTo(ctx, from._id)).map((doc) => ({ id: doc.campaignId, doc }));
    }

    const rebound: string[] = [];
    const stops: SeatStopRow[] = [];
    for (const { id, doc } of candidates) {
      if (doc !== null && doc.seatId === to._id) {
        stops.push({ id, reason: "seat:campaign_already_bound", detail: `bound to ${to.seatId}` });
        continue;
      }
      if (doc === null || doc.seatId !== from._id) {
        stops.push({ id, reason: "seat:campaign_not_on_seat", detail: doc === null ? "unknown campaign" : `not bound to ${from.seatId}` });
        continue;
      }
      // Only the binding moves: the campaign id, its copy, window, steps,
      // live flag and status are untouched.
      await ctx.db.patch("campaigns", doc._id, { seatId: to._id, updatedAt: now, updatedBy: args.by });
      rebound.push(id);
    }

    await writeSeatRun(ctx, {
      verb: "rebind",
      step: "rebind",
      subject: `${from.seatId}->${to.seatId}`,
      by: args.by,
      at: now,
      seatId: to._id,
      arrived: candidates.length,
      passed: rebound.length,
      stops,
    });
    return {
      refused: null,
      rebound,
      stops: stops.map((s) => ({ id: s.id, reason: s.reason, detail: s.detail ?? null })),
    };
  },
});

// ---------------------------------------------------------------------------
// setSeatDailyInvites (2026-10-08) — the planner's number reaches the seat.
//
// Luka: "the planner will dictate the pace". The planner tab's `LinkedIn
// total` is the day's number, raised by hand; split across the two seats it
// becomes each seat's invites a day. This verb writes that number into the
// seat's `caps.invite.dayMax`, capped at the 16 ceiling (PRD §2.3), and
// redraws today's plan when its window has not opened yet, so a morning
// change applies the same evening. The governor draws 80 to 100% of it each day (PRD §2.3's daily
// randomisation) and never lets more than 16 through. Every other cap and
// halt is untouched. Keyed by the seat's business id (`luka-main`), the
// same key orders and campaigns use.
// ---------------------------------------------------------------------------

export const setSeatDailyInvites = internalMutation({
  args: { seatId: v.string(), invitesPerDay: v.number(), by: v.string(), randomisationFloorPct: v.optional(v.number()), invitesPerWeek: v.optional(v.number()) },
  returns: v.object({
    refused: v.union(v.string(), v.null()),
    changed: v.boolean(),
    seatId: v.string(),
    invitesPerDay: v.union(v.number(), v.null()),
    previous: v.union(v.number(), v.null()),
    clampedFrom: v.union(v.number(), v.null()),
    redrawScheduled: v.boolean(),
    /** true: today's sends use the new number; false: from tomorrow's draw
     * (today's window had already opened). */
    appliesToday: v.boolean(),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "setSeatDailyInvites");
    const { invitesPerDay, clampedFrom } = clampInvitesPerDay(args.invitesPerDay);
    const seat = await seatByKey(ctx, args.seatId);
    const base = { refused: null, seatId: args.seatId, clampedFrom, redrawScheduled: false, appliesToday: false };
    if (!seat) return { ...base, refused: "seat:unknown", changed: false, invitesPerDay: null, previous: null };
    if (seat.governState === "retired") {
      return { ...base, refused: "seat:seat_retired", changed: false, invitesPerDay: null, previous: null };
    }
    const invite = seat.caps.invite;
    if (invite === undefined) throw new Error(`setSeatDailyInvites: seat ${seat.seatId} carries no invite caps`);
    const previous = invite.dayMax;
    // The day's draw is 80..100% of dayMax (pacing.ts). An operator may pin
    // the floor (100 = exactly dayMax; Luka 2026-11-03, a day that must send
    // its full number). 50..100 only.
    const floor = args.randomisationFloorPct ?? invite.randomisationFloorPct;
    if (!Number.isInteger(floor) || floor < 50 || floor > 100) {
      throw new Error(`randomisationFloorPct must be a whole number from 50 to 100, got ${String(floor)}`);
    }
    // The rolling 7-day number (weekMax; the governor's ceiling is weekMax
    // minus the human reserve). Luka 2026-11-03: 30 a day every weekday.
    const weekMax = args.invitesPerWeek ?? invite.weekMax;
    if (weekMax !== undefined && (!Number.isInteger(weekMax) || weekMax < 1 || weekMax > 200)) {
      throw new Error(`invitesPerWeek must be a whole number from 1 to 200, got ${String(weekMax)}`);
    }
    if (previous === invitesPerDay && floor === invite.randomisationFloorPct && weekMax === invite.weekMax) {
      return { ...base, changed: false, invitesPerDay, previous };
    }

    const now = Date.now();
    const caps = {
      ...seat.caps,
      invite: {
        ...invite,
        dayMax: invitesPerDay,
        hardStopDay: Math.max(invite.hardStopDay, invitesPerDay),
        randomisationFloorPct: floor,
        ...(weekMax !== undefined
          ? { weekMax, hardStopWeek: Math.max(invite.hardStopWeek ?? 0, weekMax + 10) }
          : {}),
      },
    };
    // The same adapter and validator the governor runs on every decision.
    validateSeat(seatDescriptorFromDoc({ ...seat, caps }));
    await ctx.db.patch("seats", seat._id, { caps, updatedAt: now });
    await writeSeatRun(ctx, {
      verb: "cap",
      step: "set",
      subject: `${seat.seatId}=${invitesPerDay}`,
      by: args.by,
      at: now,
      seatId: seat._id,
      arrived: 1,
      passed: 1,
      stops: [],
    });

    // When does the new number bite? No plan drawn yet today: at today's
    // draw. A plan drawn from the old number whose window has NOT opened
    // yet: redraw it now, so a morning change applies this evening. A
    // window already open: from tomorrow's draw, never a mid-window redraw,
    // because a redraw scatters slots across the WHOLE day's window and the
    // ones already in the past would all fire at once (a burst spaced only
    // by the 90-second floor, exactly the pattern pacing exists to avoid).
    const localDate = seatDayKey(now, seat.timezone);
    const current = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", seat._id).eq("localDate", localDate))
      .order("desc")
      .first();
    let redrawScheduled = false;
    let appliesToday = current === null;
    if (current !== null && !current.superseded && isSendable(seat.governState) && Date.parse(current.windowOpen) > now) {
      await ctx.scheduler.runAfter(0, internal.plan.redrawDay, {
        seatId: seat._id,
        localDate,
        reason: "cap:planner_daily_invites",
      });
      redrawScheduled = true;
      appliesToday = true;
    }
    return { ...base, changed: true, invitesPerDay, previous, redrawScheduled, appliesToday };
  },
});

// ---------------------------------------------------------------------------
// setSeatProxyCountry (2026-10-08) — change a seat's expected proxy country.
//
// Luka: the proxy country is per seat (luka-main GB while he is in the UK,
// mahan-main FR), set at registration and changeable later. This verb is the
// "later": when an owner moves, the operator sets the new country here. The
// hourly health read then holds or frees the seat against the new value.
//
// Fail closed, never open: if the seat is sending and the country its last
// read OBSERVED differs from the new setting, it is paused right now with the
// same engine pause the hourly read uses (PROXY_MISMATCH_PAUSE), and the
// owner is paged by the standing-alert sweep. A seat already held for its
// proxy is NOT freed here even when the last observation matches the new
// setting: only a fresh health read lifts the hold (within the hour).
// ---------------------------------------------------------------------------

export const setSeatProxyCountry = internalMutation({
  args: { seatId: v.string(), country: v.string(), by: v.string() },
  returns: v.object({
    refused: v.union(v.string(), v.null()),
    changed: v.boolean(),
    seatId: v.string(),
    expectedProxyCountry: v.union(v.string(), v.null()),
    previous: v.union(v.string(), v.null()),
    /** The country the seat's last health read observed. */
    observedProxyCountry: v.union(v.string(), v.null()),
    /** true when this call paused a sending seat (observed != new setting). */
    pausedNow: v.boolean(),
  }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "setSeatProxyCountry");
    const country = normalizeProxyCountry(args.country);
    const seat = await seatByKey(ctx, args.seatId);
    const none = { seatId: args.seatId, expectedProxyCountry: null, previous: null, observedProxyCountry: null, pausedNow: false };
    if (!seat) return { ...none, refused: "seat:unknown", changed: false };
    if (seat.governState === "retired") return { ...none, refused: "seat:seat_retired", changed: false };
    const previous = expectedProxyCountryOf(seat);
    const result = { refused: null, seatId: seat.seatId, expectedProxyCountry: country, previous, observedProxyCountry: seat.proxyCountry };
    if (seat.expectedProxyCountry === country) return { ...result, changed: false, pausedNow: false };

    const now = Date.now();
    await ctx.db.patch("seats", seat._id, { expectedProxyCountry: country, updatedAt: now });
    let pausedNow = false;
    if (isSendable(seat.governState) && seat.proxyCountry !== country) {
      const fresh = await ctx.db.get("seats", seat._id);
      if (!fresh) throw new Error("setSeatProxyCountry: the seat vanished mid-transaction");
      await setGovernState(ctx, fresh, "paused", now, { pauseReason: PROXY_MISMATCH_PAUSE });
      pausedNow = true;
    }
    await writeSeatRun(ctx, {
      verb: "proxy",
      step: "set",
      subject: `${seat.seatId}=${country}`,
      by: args.by,
      at: now,
      seatId: seat._id,
      arrived: 1,
      passed: 1,
      stops: [],
    });
    return { ...result, changed: true, pausedNow };
  },
});

// ---------------------------------------------------------------------------
// removeSyntheticSeat / syntheticSeatState / retireSyntheticSeat /
// purgeRetiredSeatBatch / deleteRetiredSeat
// ---------------------------------------------------------------------------

/** The preconditions, shared by the read-only pre-check and the retire
 * transaction that re-checks them. First refusal wins. `retired` is
 * accepted: a removal that stopped half way resumes. */
async function removalRefusal(ctx: MutationCtx | QueryCtx, seat: Doc<"seats"> | null): Promise<SeatStop | null> {
  if (!seat) return "seat:unknown";
  if (!isSyntheticAccountId(seat.unipileAccountId)) return "seat:not_synthetic";
  if ((await campaignsBoundTo(ctx, seat._id)).length > 0) return "seat:campaigns_bound";
  // GOVERN_TRANSITIONS.halted has no edge to retired: a named human
  // releases the halt first (`control:release`), never this verb.
  if (seat.governState === "halted") return "seat:not_retirable";
  return null;
}

/** Throws unless the seat exists, is retired and is synthetic-marked: the
 * purge and delete helpers never touch a live or real seat, whoever calls
 * them. */
async function requireRetiredSyntheticSeat(ctx: MutationCtx, seatDocId: Id<"seats">, verb: string): Promise<Doc<"seats">> {
  const seat = await ctx.db.get("seats", seatDocId);
  if (!seat) throw new Error(`${verb}: unknown seat ${seatDocId}`);
  if (seat.governState !== "retired" || !isSyntheticAccountId(seat.unipileAccountId)) {
    throw new Error(`${verb}: seat ${seat.seatId} is not a retired synthetic seat (governState=${seat.governState})`);
  }
  return seat;
}

export const syntheticSeatState = internalQuery({
  args: { seatId: v.string() },
  returns: v.object({
    refusal: v.union(v.string(), v.null()),
    seatDocId: v.union(v.id("seats"), v.null()),
    unipileAccountId: v.union(v.string(), v.null()),
    governState: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args) => {
    const seat = await seatByKey(ctx, args.seatId);
    return {
      refusal: await removalRefusal(ctx, seat),
      seatDocId: seat?._id ?? null,
      unipileAccountId: seat?.unipileAccountId ?? null,
      governState: seat?.governState ?? null,
    };
  },
});

type SyntheticSeatState = {
  refusal: string | null;
  seatDocId: Id<"seats"> | null;
  unipileAccountId: string | null;
  governState: string | null;
};

type RetireResult = { refusal: string | null; steps: SeatStep[] };

export const retireSyntheticSeat = internalMutation({
  args: { seatDocId: v.id("seats"), by: v.string() },
  returns: v.object({ refusal: v.union(v.string(), v.null()), steps: v.array(seatStepValidator) }),
  handler: async (ctx, args): Promise<RetireResult> => {
    requireNamedHuman(args.by, "retireSyntheticSeat");
    const seat = await ctx.db.get("seats", args.seatDocId);
    const refusal = await removalRefusal(ctx, seat);
    if (refusal !== null || !seat) return { refusal: refusal ?? "seat:unknown", steps: [] };

    const now = Date.now();
    const base = { verb: "remove" as const, subject: seat.seatId, by: args.by, at: now };
    // Step 1, verify: removeSyntheticSeat's live GET answered 404.
    await writeSeatRun(ctx, { ...base, step: "verify", arrived: 1, passed: 1, stops: [] });
    // Step 2, retire: PRD §4.3 "an operator retires the seat". Governor
    // group 1 stops a retired seat's reads and writes alike, so nothing
    // polls or plans it while its rows are purged.
    const from = seat.governState;
    await setGovernState(ctx, seat, "retired", now);
    await writeSeatRun(ctx, { ...base, step: "retire", arrived: 1, passed: 1, stops: [] });
    return {
      refusal: null,
      steps: [passedStep("verify", "GET /accounts/{id} answered 404"), passedStep("retire", `${from} -> retired`)],
    };
  },
});

type PurgeBatchResult = { table: string | null; deleted: number; done: boolean; messagesCursor: string | null };

async function purgeTableBatch(ctx: MutationCtx, table: PurgeTable, seatId: Id<"seats">): Promise<number> {
  switch (table) {
    case "slots": {
      const rows = await ctx.db
        .query("slots")
        .withIndex("by_seat_and_state_and_at", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) {
        // A deleted slot must never fire: cancel a still-pending job first
        // (cancelling a completed one throws, so read its state).
        if (row.jobId) {
          const job = await ctx.db.system.get("_scheduled_functions", row.jobId);
          if (job && job.state.kind === "pending") await ctx.scheduler.cancel(row.jobId);
        }
        await ctx.db.delete("slots", row._id);
      }
      return rows.length;
    }
    case "dayPlans": {
      const rows = await ctx.db
        .query("dayPlans")
        .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) await ctx.db.delete("dayPlans", row._id);
      return rows.length;
    }
    case "decisions": {
      const rows = await ctx.db
        .query("decisions")
        .withIndex("by_seat_and_at", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) await ctx.db.delete("decisions", row._id);
      return rows.length;
    }
    case "outbox": {
      const rows = await ctx.db
        .query("outbox")
        .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) await ctx.db.delete("outbox", row._id);
      return rows.length;
    }
    case "actionEvents": {
      const rows = await ctx.db
        .query("actionEvents")
        .withIndex("by_seat_and_actionType_and_chargeAt", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) await ctx.db.delete("actionEvents", row._id);
      return rows.length;
    }
    case "observedInvitations": {
      const rows = await ctx.db
        .query("observedInvitations")
        .withIndex("by_seat_and_invitedUserId", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) await ctx.db.delete("observedInvitations", row._id);
      return rows.length;
    }
    case "enrollments": {
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", seatId))
        .take(PURGE_BATCH);
      for (const row of rows) await ctx.db.delete("enrollments", row._id);
      return rows.length;
    }
    default: {
      const exhaustive: never = table;
      throw new Error(`purgeTableBatch: unknown table ${String(exhaustive)}`);
    }
  }
}

/** One bounded batch per call: the first seat-indexed table that still has
 * rows, else one page of the `messages` scan (no seat index there). */
export const purgeRetiredSeatBatch = internalMutation({
  args: { seatDocId: v.id("seats"), messagesCursor: v.union(v.string(), v.null()) },
  returns: v.object({
    table: v.union(v.string(), v.null()),
    deleted: v.number(),
    done: v.boolean(),
    messagesCursor: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args): Promise<PurgeBatchResult> => {
    const seat = await requireRetiredSyntheticSeat(ctx, args.seatDocId, "purgeRetiredSeatBatch");
    for (const table of PURGE_TABLES) {
      const deleted = await purgeTableBatch(ctx, table, seat._id);
      if (deleted > 0) return { table, deleted, done: false, messagesCursor: args.messagesCursor };
    }
    const page = await ctx.db
      .query("messages")
      .withIndex("by_expiresAt")
      .paginate({ numItems: PURGE_BATCH, cursor: args.messagesCursor });
    let deleted = 0;
    for (const row of page.page) {
      if (row.seatId === seat._id) {
        await ctx.db.delete("messages", row._id);
        deleted += 1;
      }
    }
    return {
      table: "messages",
      deleted,
      done: page.isDone,
      messagesCursor: page.isDone ? null : page.continueCursor,
    };
  },
});

type DeleteResult = { steps: SeatStep[]; controlRowsDeleted: number };

export const deleteRetiredSeat = internalMutation({
  args: { seatDocId: v.id("seats"), by: v.string(), purged: v.record(v.string(), v.number()) },
  returns: v.object({ steps: v.array(seatStepValidator), controlRowsDeleted: v.number() }),
  handler: async (ctx, args): Promise<DeleteResult> => {
    requireNamedHuman(args.by, "deleteRetiredSeat");
    const seat = await requireRetiredSyntheticSeat(ctx, args.seatDocId, "deleteRetiredSeat");
    if ((await campaignsBoundTo(ctx, seat._id)).length > 0) {
      throw new Error(`deleteRetiredSeat: campaigns still reference ${seat.seatId}; re-bind them first`);
    }
    for (const table of PURGE_TABLES) {
      if ((await purgeTableProbe(ctx, table, seat._id)) > 0) {
        throw new Error(`deleteRetiredSeat: ${table} still holds rows for ${seat.seatId}; the purge is incomplete`);
      }
    }

    // The seat's own control rows: its kill-switch scope and the two
    // handoff scopes seats.ts owns.
    let controlRowsDeleted = 0;
    for (const scope of [seat.seatId, `${HANDOFF_SCOPE_PREFIX}${seat.seatId}`, `${HANDOFF_SCOPE_PREFIX}${seat.seatId}:rollback`]) {
      const rows = await ctx.db
        .query("control")
        .withIndex("by_scope", (q) => q.eq("scope", scope))
        .take(10);
      for (const row of rows) {
        await ctx.db.delete("control", row._id);
        controlRowsDeleted += 1;
      }
    }
    await ctx.db.delete("seats", seat._id);

    const now = Date.now();
    const base = { verb: "remove" as const, subject: seat.seatId, by: args.by, at: now };
    const purgedTotal = Object.values(args.purged).reduce((a, b) => a + b, 0) + controlRowsDeleted;
    // Step 3, purge: every row keyed to the seat, one ledger row each.
    await writeSeatRun(ctx, { ...base, step: "purge", arrived: purgedTotal, passed: purgedTotal, stops: [] });
    // Step 4, delete: the seat document itself.
    await writeSeatRun(ctx, { ...base, step: "delete", arrived: 1, passed: 1, stops: [] });
    const counts = Object.entries({ ...args.purged, control: controlRowsDeleted })
      .filter(([, n]) => n > 0)
      .map(([t, n]) => `${t}=${n}`)
      .join(" ");
    return {
      steps: [passedStep("purge", counts === "" ? "nothing keyed to the seat" : counts), passedStep("delete", `seat ${seat.seatId} deleted`)],
      controlRowsDeleted,
    };
  },
});

/** Whether a seat-indexed table still holds any row for the seat. */
async function purgeTableProbe(ctx: MutationCtx, table: PurgeTable, seatId: Id<"seats">): Promise<number> {
  switch (table) {
    case "slots":
      return (await ctx.db.query("slots").withIndex("by_seat_and_state_and_at", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    case "dayPlans":
      return (await ctx.db.query("dayPlans").withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    case "decisions":
      return (await ctx.db.query("decisions").withIndex("by_seat_and_at", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    case "outbox":
      return (await ctx.db.query("outbox").withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    case "actionEvents":
      return (await ctx.db.query("actionEvents").withIndex("by_seat_and_actionType_and_chargeAt", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    case "observedInvitations":
      return (await ctx.db.query("observedInvitations").withIndex("by_seat_and_invitedUserId", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    case "enrollments":
      return (await ctx.db.query("enrollments").withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", seatId)).first()) ? 1 : 0;
    default: {
      const exhaustive: never = table;
      throw new Error(`purgeTableProbe: unknown table ${String(exhaustive)}`);
    }
  }
}

type RemovalResult = {
  removed: boolean;
  reason: string | null;
  seatId: string;
  purged: Record<string, number>;
  steps: SeatStep[];
};

export const removeSyntheticSeat = internalAction({
  args: { seatId: v.string(), by: v.string() },
  returns: v.object({
    removed: v.boolean(),
    reason: v.union(v.string(), v.null()),
    seatId: v.string(),
    purged: v.record(v.string(), v.number()),
    steps: v.array(seatStepValidator),
  }),
  handler: async (ctx, args): Promise<RemovalResult> => {
    requireNamedHuman(args.by, "removeSyntheticSeat");
    const refused = (reason: string, detail: string | null): RemovalResult => ({
      removed: false,
      reason,
      seatId: args.seatId,
      purged: {},
      steps: [{ step: "verify", passed: false, reason, detail }],
    });

    const state: SyntheticSeatState = await ctx.runQuery(internal.control.syntheticSeatState, { seatId: args.seatId });
    if (state.refusal !== null || state.seatDocId === null || state.unipileAccountId === null) {
      return refused(state.refusal ?? "seat:unknown", state.governState === null ? null : `governState=${state.governState}`);
    }

    // The live proof that the account is not real: Unipile must answer 404.
    // A 200 means the account exists, whatever its id looks like; any other
    // failure proves nothing either way. Nothing is written on either.
    const accountId = state.unipileAccountId;
    const result = await getAccount(loadConfigFromEnv(accountId), { accountId });
    if (result.ok) return refused("seat:real_account", "GET /accounts/{id} answered 200: the account exists in Unipile");
    if (result.status !== 404) {
      return refused("seat:account_unreadable", `GET /accounts/{id} failed: status=${String(result.status)} code=${result.error.code}`);
    }

    const retire: RetireResult = await ctx.runMutation(internal.control.retireSyntheticSeat, { seatDocId: state.seatDocId, by: args.by });
    if (retire.refusal !== null) return refused(retire.refusal, "the seat changed between the pre-check and the retire");

    const purged: Record<string, number> = {};
    let messagesCursor: string | null = null;
    let done = false;
    for (let call = 0; call < PURGE_MAX_CALLS && !done; call++) {
      const batch: PurgeBatchResult = await ctx.runMutation(internal.control.purgeRetiredSeatBatch, {
        seatDocId: state.seatDocId,
        messagesCursor,
      });
      if (batch.table !== null && batch.deleted > 0) purged[batch.table] = (purged[batch.table] ?? 0) + batch.deleted;
      messagesCursor = batch.messagesCursor;
      done = batch.done;
    }
    if (!done) {
      throw new Error(`removeSyntheticSeat: the purge did not finish within ${PURGE_MAX_CALLS} batches; the seat is retired, re-run to continue`);
    }

    const deleted: DeleteResult = await ctx.runMutation(internal.control.deleteRetiredSeat, {
      seatDocId: state.seatDocId,
      by: args.by,
      purged,
    });
    if (deleted.controlRowsDeleted > 0) purged.control = deleted.controlRowsDeleted;
    return { removed: true, reason: null, seatId: args.seatId, purged, steps: [...retire.steps, ...deleted.steps] };
  },
});

// ─────────────────────────────────────── send days (Luka, 2026-10-10)
// Luka: "do whatever you need to go live to those 12". Seats and campaigns
// default to Mon-Fri; these two verbs let a named human widen (or restore)
// the days. Validation is the same adapter the governor runs. A redraw is
// a separate, explicit step (plan.redrawDay), never implied here.
const daysValidator = v.array(v.number());
function checkDays(days: number[], verb: string): void {
  if (days.length === 0 || new Set(days).size !== days.length || days.some((d) => !Number.isInteger(d) || d < 0 || d > 6)) {
    throw new Error(`${verb}: days must be distinct weekdays 0..6, got ${JSON.stringify(days)}`);
  }
}

export const setSeatActiveDays = internalMutation({
  args: { seatId: v.string(), activeDays: daysValidator, by: v.string() },
  returns: v.object({ seatId: v.string(), previous: v.array(v.number()), activeDays: v.array(v.number()) }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "setSeatActiveDays");
    checkDays(args.activeDays, "setSeatActiveDays");
    const seat = await seatByKey(ctx, args.seatId);
    if (!seat) throw new Error(`setSeatActiveDays: unknown seat ${args.seatId}`);
    const activeDays = [...args.activeDays].sort((a, b) => a - b);
    validateSeat(seatDescriptorFromDoc({ ...seat, activeDays }));
    const now = Date.now();
    await ctx.db.patch("seats", seat._id, { activeDays, updatedAt: now });
    await writeSeatRun(ctx, {
      verb: "days", step: "set", subject: `${seat.seatId}=${activeDays.join(",")}`,
      by: args.by, at: now, seatId: seat._id, arrived: 1, passed: 1, stops: [],
    });
    return { seatId: seat.seatId, previous: [...(seat.activeDays ?? [])], activeDays };
  },
});

export const setCampaignSendDays = internalMutation({
  args: { campaignId: v.string(), days: daysValidator, by: v.string() },
  returns: v.object({ campaignId: v.string(), previous: v.array(v.number()), days: v.array(v.number()) }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "setCampaignSendDays");
    checkDays(args.days, "setCampaignSendDays");
    const campaign = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", args.campaignId))
      .unique();
    if (!campaign) throw new Error(`setCampaignSendDays: unknown campaign ${args.campaignId}`);
    const sw = campaign.sendWindow;
    if (!sw) throw new Error(`setCampaignSendDays: campaign ${args.campaignId} has no sendWindow`);
    const days = [...args.days].sort((a, b) => a - b);
    await ctx.db.patch("campaigns", campaign._id, { sendWindow: { ...sw, days } });
    return { campaignId: args.campaignId, previous: [...(sw.days ?? [])], days };
  },
});

// ---------------------------------------------------------------------------
// amendStepCasing (bug hunt 2026-10-19 P1): the queued sales m1 texts were
// stamped with a lowercase sentence start. This rewrites ONE unsent step's
// text when the change is letter case only (same text ignoring case), so it
// can never change what the approved message says. Refused once the step has
// an outbox row (claimed, sending or sent) or the enrollment has ended.
// ---------------------------------------------------------------------------
export const amendStepCasing = internalMutation({
  args: { orderKey: v.string(), stepId: v.string(), text: v.string(), by: v.string(), reason: v.string() },
  returns: v.object({ changed: v.boolean(), enrollmentId: v.string() }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "amendStepCasing");
    const enrollment = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", args.orderKey))
      .unique();
    if (!enrollment) throw new Error(`amendStepCasing: no enrollment for orderKey ${args.orderKey}`);
    if (enrollment.endedAt !== undefined) throw new Error(`amendStepCasing: enrollment ${enrollment.enrollmentId} has ended`);
    const step = enrollment.steps.find((s) => s.stepId === args.stepId);
    if (!step) throw new Error(`amendStepCasing: no step ${args.stepId} on ${enrollment.enrollmentId}`);
    if (step.text.toLowerCase() !== args.text.toLowerCase()) {
      throw new Error("amendStepCasing: refused, the new text differs by more than letter case");
    }
    const actionKey = `${enrollment.campaignId}#${enrollment.personId}#${args.stepId}`;
    const outbox = await ctx.db
      .query("outbox")
      .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
      .first();
    if (outbox) throw new Error(`amendStepCasing: refused, ${actionKey} already has an outbox row (${outbox.state})`);
    if (step.text === args.text) return { changed: false, enrollmentId: enrollment.enrollmentId };
    const steps = enrollment.steps.map((s) =>
      s.stepId === args.stepId ? { ...s, text: args.text, bodyHash: bodyHash(args.text) } : s,
    );
    await ctx.db.patch("enrollments", enrollment._id, { steps, updatedAt: Date.now() });
    console.log(`amendStepCasing ${enrollment.enrollmentId} ${args.stepId} by ${args.by}: ${args.reason}`);
    return { changed: true, enrollmentId: enrollment.enrollmentId };
  },
});

// ---------------------------------------------------------------------------
// amendStepText (2026-10-19 b): a Luka-approved copy edit to ONE unsent step
// (P5: Stephanie Haefner's m1 said "my cofounder Luka hosts" twice). Unlike
// amendStepCasing, any text change is allowed, so it needs two things on the
// record: a named human `by` and `approval`, Luka's own quoted words. The
// same refusals: the step has an outbox row (claimed, sending, sent,
// released, anything), or the enrollment has ended. An invite note must
// still pass the note preflight. Recomputes bodyHash; logs one `runs` row
// (kind "amend", 90-day TTL like every run) plus a console line.
// `orderImmutableHash` is never patched (schema.ts), so a re-POST of the
// original order still replays idempotently and does not undo the edit.
// ---------------------------------------------------------------------------
const AMEND_RUN_TTL_MS = 90 * 24 * 60 * 60 * 1000;

export const amendStepText = internalMutation({
  args: {
    orderKey: v.string(),
    stepId: v.string(),
    text: v.string(),
    by: v.string(),
    approval: v.string(),
    reason: v.string(),
  },
  returns: v.object({ changed: v.boolean(), enrollmentId: v.string(), bodyHash: v.string() }),
  handler: async (ctx, args) => {
    requireNamedHuman(args.by, "amendStepText");
    if (args.approval.trim() === "") throw new Error("amendStepText: refused, approval must quote Luka's words");
    if (args.text.trim() === "") throw new Error("amendStepText: refused, the new text is empty");
    const enrollment = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", args.orderKey))
      .unique();
    if (!enrollment) throw new Error(`amendStepText: no enrollment for orderKey ${args.orderKey}`);
    if (
      enrollment.endedAt !== undefined ||
      enrollment.state === "replied" ||
      (TERMINAL_ENROLLMENT_OUTCOMES as readonly string[]).includes(enrollment.state)
    ) {
      throw new Error(`amendStepText: enrollment ${enrollment.enrollmentId} has ended (${enrollment.state})`);
    }
    const step = enrollment.steps.find((s) => s.stepId === args.stepId);
    if (!step) throw new Error(`amendStepText: no step ${args.stepId} on ${enrollment.enrollmentId}`);
    const actionKey = `${enrollment.campaignId}#${enrollment.personId}#${args.stepId}`;
    const outbox = await ctx.db
      .query("outbox")
      .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
      .first();
    if (outbox) throw new Error(`amendStepText: refused, ${actionKey} already has an outbox row (${outbox.state})`);
    if (args.stepId === "invite" && !preflightNote(args.text).ok) {
      throw new Error("amendStepText: refused, the invite note fails the note preflight (too long)");
    }
    const newHash = bodyHash(args.text);
    if (step.text === args.text) return { changed: false, enrollmentId: enrollment.enrollmentId, bodyHash: step.bodyHash };
    const now = Date.now();
    const steps = enrollment.steps.map((s) =>
      s.stepId === args.stepId ? { ...s, text: args.text, bodyHash: newHash } : s,
    );
    await ctx.db.patch("enrollments", enrollment._id, { steps, updatedAt: now });
    await ctx.db.insert("runs", {
      runId: `amend:${sanitizeRunIdPart(enrollment.enrollmentId)}:${args.stepId}:by=${sanitizeRunIdPart(args.by)}:${now}`,
      kind: "amend",
      seatId: enrollment.seatId,
      startedAt: now,
      endedAt: now,
      stages: [
        {
          name: "amend",
          arrived: 1,
          passed: 1,
          stops: [],
          flags: [
            {
              id: `${enrollment.enrollmentId}#${args.stepId}`,
              reason: "amend:approved_copy_edit",
              detail: `by=${args.by} oldHash=${step.bodyHash} newHash=${newHash} approval=${JSON.stringify(args.approval)} reason=${JSON.stringify(args.reason)}`,
            },
          ],
          seconds: 0,
        },
      ],
      applied: true,
      balanced: true,
      expiresAt: now + AMEND_RUN_TTL_MS,
    });
    console.log(
      `amendStepText ${enrollment.enrollmentId} ${args.stepId} by ${args.by} (${step.bodyHash} -> ${newHash}): approval=${JSON.stringify(args.approval)} reason=${args.reason}`,
    );
    return { changed: true, enrollmentId: enrollment.enrollmentId, bodyHash: newHash };
  },
});

// ---------------------------------------------------------------------------
// reopenCancelledInvite (2026-10-19 c): puts back ONE enrollment that an
// operator cancelled (`sequence:order_cancelled`) after its invite had already
// gone out, so the pending invite is not wasted. JJ Bistricer and Craig D
// Hanson were cancelled for a sensitive opener while their invites were
// pending; a fresh order cannot help (it would start `planned` and try to
// re-invite, which Unipile refuses). The row returns to `invite_sent` with
// its ORIGINAL `inviteSentAt`, so the 7-day accept window (tick.ts
// closeAcceptWindows) and the 21-business-day withdraw keep counting from the
// real invite, and accept detection (detect.ts, provider-id join) treats it
// like any other invite_sent row. The m1 text (and its bodyHash) is replaced
// with the Luka-approved text. `orderImmutableHash` is never patched.
//
// Refuses: a non-human `by`, a blank approval or text, a row never invited,
// a row still live, a row that ended for any reason but an operator cancel
// (replied, unsubscribed, do-not-contact, withdrawn, accepted), another live
// enrollment for the same person (the duplicate-profile rule), any outbox
// row for m1/m2/m3/withdraw, a withdrawn or otherwise resolved invitation,
// and a suppressed person. Logs one `runs` row (kind "reopen").
// ---------------------------------------------------------------------------
const REOPEN_LATER_STEPS = ["m1", "m2", "m3", "withdraw"] as const;
const REOPEN_PERSON_SCAN_CAP = 20;

export const reopenCancelledInvite = internalMutation({
  args: {
    orderKey: v.string(),
    m1Text: v.string(),
    by: v.string(),
    approval: v.string(),
    reason: v.string(),
  },
  returns: v.object({
    enrollmentId: v.string(),
    state: v.string(),
    inviteSentAt: v.number(),
    oldM1BodyHash: v.string(),
    m1BodyHash: v.string(),
  }),
  handler: async (ctx, args) => {
    const refuse = (why: string): never => {
      throw new Error(`reopenCancelledInvite: refused, ${why}`);
    };
    requireNamedHuman(args.by, "reopenCancelledInvite");
    if (args.approval.trim() === "") refuse("approval must quote Luka's words");
    if (args.m1Text.trim() === "") refuse("the new m1 text is empty");
    const enrollment = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", args.orderKey))
      .unique();
    if (!enrollment) throw new Error(`reopenCancelledInvite: no enrollment for orderKey ${args.orderKey}`);
    const id = enrollment.enrollmentId;
    if (enrollment.inviteSentAt === undefined) refuse(`${id} was never invited (no inviteSentAt)`);
    const inviteSentAt = enrollment.inviteSentAt as number;
    if (enrollment.endedAt === undefined) refuse(`${id} has not ended (${enrollment.state})`);
    if (enrollment.stopReason !== "sequence:order_cancelled" || enrollment.state !== "unreachable") {
      refuse(`${id} ended as ${enrollment.state} (${enrollment.stopReason ?? "no stopReason"}), not an operator cancel`);
    }
    if (enrollment.acceptDetectedAt !== undefined) refuse(`${id} was accepted`);
    if (enrollment.replyDetectedAt !== undefined) refuse(`${id} has a reply`);
    if (enrollment.withdrawnAt !== undefined) refuse(`${id}'s invite was withdrawn`);
    if (enrollment.m1SentAt !== undefined) refuse(`${id} already sent m1`);
    const m1 = enrollment.steps.find((s) => s.stepId === "m1");
    if (!m1) refuse(`${id} has no m1 step`);

    // Duplicate-profile rule (orders.ts step c): one live enrollment per person.
    const others = await ctx.db
      .query("enrollments")
      .withIndex("by_personId_and_state", (q) => q.eq("personId", enrollment.personId))
      .take(REOPEN_PERSON_SCAN_CAP);
    const live = others.find((e) => e._id !== enrollment._id && e.endedAt === undefined && !TERMINAL_STATES.includes(e.state));
    if (live) refuse(`${enrollment.personId} already has a live enrollment ${live.enrollmentId} (${live.state})`);

    for (const stepId of REOPEN_LATER_STEPS) {
      const actionKey = `${enrollment.campaignId}#${enrollment.personId}#${stepId}`;
      const row = await ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
        .first();
      if (row) refuse(`${actionKey} has an outbox row (${row.state})`);
    }

    if (enrollment.providerId !== undefined) {
      const providerId = enrollment.providerId;
      const observed = await ctx.db
        .query("observedInvitations")
        .withIndex("by_seat_and_invitedUserId", (q) => q.eq("seatId", enrollment.seatId).eq("invitedUserId", providerId))
        .unique();
      if (observed?.resolution !== undefined || observed?.acceptConfirmedAt !== undefined) {
        refuse(`the invitation is no longer pending (${observed?.resolution ?? "accept confirmed"})`);
      }
    }

    const suppression = await ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", enrollment.personId))
      .unique();
    if (suppression && (suppression.state === "suppressed" || suppression.localHold)) {
      refuse(`${enrollment.personId} is suppressed (${[...suppression.reasons, suppression.localHoldReason ?? ""].filter(Boolean).join(", ")})`);
    }

    const now = Date.now();
    const oldHash = (m1 as { bodyHash: string }).bodyHash;
    const newHash = bodyHash(args.m1Text);
    const steps = enrollment.steps.map((s) => (s.stepId === "m1" ? { ...s, text: args.m1Text, bodyHash: newHash } : s));
    await ctx.db.patch("enrollments", enrollment._id, {
      state: "invite_sent",
      stateSince: now,
      updatedAt: now,
      steps,
      endedAt: undefined,
      stopReason: undefined,
      terminalOutcome: undefined,
      terminalReason: undefined,
      nextStepId: undefined,
      nextDueAt: undefined,
    });
    await ctx.db.insert("runs", {
      runId: `reopen:${sanitizeRunIdPart(id)}:by=${sanitizeRunIdPart(args.by)}:${now}`,
      kind: "reopen",
      seatId: enrollment.seatId,
      startedAt: now,
      endedAt: now,
      stages: [
        {
          name: "reopen",
          arrived: 1,
          passed: 1,
          stops: [],
          flags: [
            {
              id: `${id}#m1`,
              reason: "reopen:cancelled_invite",
              detail: `by=${args.by} inviteSentAt=${inviteSentAt} oldHash=${oldHash} newHash=${newHash} approval=${JSON.stringify(args.approval)} reason=${JSON.stringify(args.reason)}`,
            },
          ],
          seconds: 0,
        },
      ],
      applied: true,
      balanced: true,
      expiresAt: now + AMEND_RUN_TTL_MS,
    });
    console.log(`reopenCancelledInvite ${id} by ${args.by} (m1 ${oldHash} -> ${newHash}): approval=${JSON.stringify(args.approval)} reason=${args.reason}`);
    return { enrollmentId: id, state: "invite_sent", inviteSentAt, oldM1BodyHash: oldHash, m1BodyHash: newHash };
  },
});
