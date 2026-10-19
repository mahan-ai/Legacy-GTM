// convex/tick.ts — WPU4 unit U4, half one: the reserve half of the six-step
// write path (PRD §3.4, §10.2 WPU4; review F1/F5; round two F4). `runSlot`
// is the ONE internalMutation a slot's `ctx.scheduler.runAt` job calls; it
// either reserves exactly one due step onto exactly one seat and schedules
// `send.run`, or expires the slot with a reason and writes nothing else.
//
// Built against `./sequence` (WPU4-U1) as landed — `evaluateStopRules` there
// is the ONE function that answers "control paused/dry-run, seat health,
// enrollment terminal, suppression hold, quarantine, outbox.noRetry,
// campaign live, providerId present, both windows open" all at once; this
// file's own job is to gather the inputs that function needs, walk the due
// queue in order, and do the atomic write once a row passes.
//
// Order inside `runSlot` is load-bearing, numbered to match the unit brief:
//   1. one `Date.now()` read
//   2. control, read first
//   3. the slot itself must be `open`
//   4. the seat's one-write-in-flight lane
//   5. the oldest ELIGIBLE enrollment off `by_seat_and_nextDueAt`, walked
//      through `sequence.nextStepFor` (which step is due) and
//      `sequence.evaluateStopRules` (may it go)
//   6. the actionKey / outbox claim-or-retry-arm
//   7. the fail-closed rolling-window read
//   8. `governor.decide` in reserve mode, one `decisions` row for every answer
//   9. the atomic reserve (actionEvents + outbox + seat + slot + enrollment
//      + `ctx.scheduler.runAfter(0, send.run, …)`), all one transaction
//  10. one `runs` row, `select` and `govern` stages, kept even unbalanced
//
// OPEN ISSUES, named rather than guessed:
//   - `totals` (the all-write-types rolling window governor.ts needs for
//     the total-actions cap and the 90s spacing floor) has no single index
//     to read it from — `actionEvents` only indexes `(seatId, actionType,
//     chargeAt)`, never a bare `(seatId, chargeAt)`. This file reads each
//     of the four write action types separately (bounded, `.take()`, never
//     `.collect()`) and unions them; schema.ts is outside this unit's
//     file list, so adding a dedicated index is a follow-up, not this pass.
//   - `sequence.nextStepFor` needs a `SequenceDefinition` (the loaded
//     campaign copy's step delays) for the `connected`/`m1_sent`/`m2_sent`
//     cases. `campaigns.steps` on the schema carries only `{stepId,
//     delayAfterDays}`, not the richer wire shape `loadSequence` parses —
//     `definitionFromCampaign` below builds the minimal synthetic
//     `SequenceDefinition` `nextStepFor` actually reads (`steps[].id`/
//     `delayBusinessDays`); the copy-validation half of `loadSequence`
//     (note length, variable binding, …) is WPU8/WPU9's ingestion path, not
//     this unit's.
//   - RESOLVED 2026-10-19 (S3) — `health.invitations` (the accept-rate
//     cohort) is read from `observedInvitations` by seats.ts
//     `loadAcceptCohort` on every invite reserve; whether a low rate halts
//     or only flags is governor.ts `ACCEPT_RATE_ENFORCED`.
//   - `health.checkpointCooldownUntil`/`pollCooldownUntil`: no field on
//     `seats` carries either yet, so both are passed `null`.
//   - the seat's holiday calendar (`seat.holidayCalendarId`) is not
//     resolved to a list of dates anywhere in this package yet; every
//     `SeatDescriptor.holidays` this file builds is `[]`.
//   - RESOLVED — dry run blocks only the fetch, never the reserve:
//     `evaluateStopRules` no longer checks `control.dryRun` at all (see its
//     own comment on rule 1); the dry-run gate lives solely in
//     `send.beginSend`, immediately before the fetch, per PRD §3.4. A
//     dry-run seat's candidates are now reserved, governed and scheduled to
//     `send.run` exactly like a live one — `send.beginSend`'s own dry-run
//     branch is what stops the network write, and `send.record` reverts the
//     outbox/enrollment to their pre-send state on that outcome rather than
//     marking the step permanently sent (review findings "dry run refuses
//     at select time" and "a dry run is recorded as a real send").
//   - `dayPlans`/`slots` are read exactly as `plan.ts` (WPU4-U3, a stub as
//     of this writing) is specified to write them; this file never imports
//     `plan.ts` (data only, per the unit brief), so its own tests build
//     `dayPlans`/`slots` fixtures directly.

import { v } from "convex/values";
import { internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx, QueryCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";
import { makeFunctionReference } from "convex/server";
import { readControl, readSuppressionVerdict } from "./control";
import { bumpFence, loadAcceptCohort } from "./seats";
import {
  SENDING_STATE_FOR,
  actionKeyOf,
  actionRowFromDoc,
  actionTypeForStep,
  attemptIdOf,
  campaignWindowFromDoc,
  evaluateStopRules,
  mayArmRetry,
  messageStepsFromCampaignSteps,
  nextStepFor,
  seatDescriptorFromDoc,
  transition,
  type EnrollmentState,
  type SequenceDefinition,
  type StepId,
} from "./sequence";
import { decide, peek as governorPeek, type ControlFlags, type Decision, type GovernorInput } from "./governor";
// `stageForReason` (send.ts) — no cycle: send.ts never imports tick.ts, it
// only reaches `send:run` through `makeFunctionReference` by wire name,
// same as this file does for `SEND_RUN_REF` below.
import { stageForReason } from "./send";
import {
  DAY_MS,
  DEFAULT_CAMPAIGN_WINDOW,
  MIN_GAP_SECONDS,
  WINDOW_ROW_CAP as PACING_WINDOW_ROW_CAP,
  isReadAction,
  oldestAgeOutAt,
  type ActionType,
  type CampaignWindow,
  type DayPlan,
  type Slot as PacingSlot,
  type WindowRows,
} from "./pacing";

// SELF-REFERENCE, same reason as send.ts's own LOAD_REF/BEGIN_SEND_REF/
// RECORD_REF: `_generated/api.d.ts` has no `send` entry yet and this unit
// may not regenerate it. Same wire name as `internal.send.run`.
const SEND_RUN_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; attemptId: string; fence: number }, null>("send:run");
// This file's own runSlot, for a slot re-armed later the same day (C1/C3).
const RUN_SLOT_SELF_REF = makeFunctionReference<"mutation", { slotId: Id<"slots"> }, unknown>("tick:runSlot");

// 2026-10-19 C1/C2: a slot the governor deferred was expired and lost. The
// invite day cap is a rolling 24h and the send window sits at the same hours
// every day, so yesterday's sends blocked today's first slots (6 lost
// 10-12..10-16); and slots are spaced 90s from their START while the
// governor wants 90s from the previous send's FINISH (1 lost). A slot
// deferred for either reason now stays open and re-runs at the instant the
// governor would allow it (the oldest counted send ages out, or the gap
// clears), if that is still before today's window close.
const RETRYABLE_DEFERS: ReadonlySet<string> = new Set(["govern:day_cap_spent", "govern:ramp_cap_spent", "govern:min_gap"]);

/** C3: the gap after `now` at which a message's replacement slot runs. */
const REPLACEMENT_SLOT_DELAY_MS = 2 * MIN_GAP_SECONDS * 1000;

async function rearmSlot(ctx: MutationCtx, slot: Doc<"slots">, at: number): Promise<void> {
  const jobId = await ctx.scheduler.runAt(at, RUN_SLOT_SELF_REF, { slotId: slot._id });
  await ctx.db.patch("slots", slot._id, { at, jobId });
}

export const SELECT_SCAN_CAP = 50;
export const WINDOW_ROW_CAP = PACING_WINDOW_ROW_CAP; // pacing.WINDOW_ROW_CAP
export const PINNED_ROW_CAP = 200;

// RECOVERY SCAN (review finding "nothing schedules m1 after an accept").
// `by_seat_and_nextDueAt` is invisible to a row whose `nextDueAt` was never
// set — which is exactly what an enrollment looks like the moment it lands
// in one of these states from OUTSIDE this package's own write path (e.g.
// WPU5's accept detection setting `state:"connected"`/`acceptDetectedAt`
// without also recomputing the due queue; `send.record` already does that
// recompute for every transition it drives itself, so these are the only
// states a row can be stuck in with no writer left to unstick it). Every
// tick, in addition to the primary due-queue scan, this seat's rows in
// these states are read via `by_state_and_nextDueAt` (unbounded by
// nextDueAt, exactly the idiom `detect.ts`'s own `scanAwaitingEnrollments`
// already uses to read a state regardless of that field), filtered in JS to
// this seat and to `nextDueAt === undefined`, and — the moment
// `sequence.nextStepFor` can compute a real due step from the row's own
// timestamps — the result is backfilled onto the enrollment so it never
// needs this recovery path again. This SETS `nextDueAt` for the first
// time; it never moves one already set (due is never re-anchored).
const RECOVERY_SCAN_CAP = 25;
// "planned" (2026-10-09): orders.ts inserts every new enrollment as
// planned with nextDueAt undefined "for the tick to set", but nothing else
// ever set it, so the first live day sent zero invites (22 planned rows,
// every slot select:nothing_due). The tests seeded nextDueAt, which hid it.
const RECOVERY_STATES: readonly EnrollmentState[] = ["planned", "connected", "m1_sent", "m2_sent", "accept_window_closed"];
// The states whose next step is a message (m1/m2/m3): walked first.
const MESSAGE_STATES: readonly EnrollmentState[] = ["connected", "m1_sent", "m2_sent"];

// 2026-10-19 S2: nothing ever moved a row out of `invite_sent`, so the
// 21-business-day withdraw (`nextStepFor`'s accept_window_closed branch) was
// unreachable and every unanswered invite stayed pending forever. Each tick
// now closes the accept window (`invite_sent` -> `accept_window_closed`, PRD
// 12 §5.3) on rows whose invite is `accept.window_days` calendar days old;
// the recovery scan below then backfills the withdraw due date, and the
// withdraw itself runs as an ordinary governed slot. The flip writes nothing
// to LinkedIn, so it closes rows of every seat (a paused seat's rows must not
// sit at the head of this scan forever). Oldest rows first.
export const ACCEPT_CHECK_DAYS = 7; // PRD 12 §5.2 `window_days: 7` (ACCEPT_CHECK_DAYS)
const ACCEPT_WINDOW_SCAN_CAP = 100;

async function closeAcceptWindows(ctx: MutationCtx, now: number): Promise<void> {
  const rows = await ctx.db
    .query("enrollments")
    .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", "invite_sent"))
    .take(ACCEPT_WINDOW_SCAN_CAP);
  const campaigns = new Map<string, Doc<"campaigns"> | null>();
  for (const row of rows) {
    if (row.inviteSentAt === undefined || row.endedAt !== undefined) continue;
    if (!campaigns.has(row.campaignId)) campaigns.set(row.campaignId, await loadCampaignByCampaignId(ctx, row.campaignId));
    const campaign = campaigns.get(row.campaignId);
    if (!campaign) continue;
    if (now < row.inviteSentAt + definitionFromCampaign(campaign).accept.windowDays * DAY_MS) continue;
    const t = transition(row.state, { kind: "accept_window_closed" });
    if (!t) continue;
    await ctx.db.patch("enrollments", row._id, {
      state: t.to,
      stateSince: now,
      updatedAt: now,
      nextStepId: undefined,
      nextDueAt: undefined,
    });
  }
}

const NINETY_DAYS_MS = 90 * DAY_MS;
const SEVEN_DAYS_MS = 7 * DAY_MS;
const WRITE_ACTION_TYPES: readonly ActionType[] = ["invite", "message", "profile_view", "withdraw"];

/** The minimal synthetic `SequenceDefinition` `sequence.nextStepFor` reads —
 * see the OPEN ISSUES note above. `id`/`seat`/`request`/`accept`/`end`/
 * `variables` are never read by `nextStepFor`'s `connected`/`m1_sent`/
 * `m2_sent` branches (the only ones that touch `definition` at all), so
 * they carry placeholder values here rather than a second copy-loading
 * pass this unit does not own. */
function definitionFromCampaign(campaign: Doc<"campaigns">): SequenceDefinition {
  return {
    id: campaign.campaignId,
    channel: "linkedin",
    variant: campaign.variant,
    seat: campaign.seatId as unknown as string,
    request: { maxChars: 300 },
    // PRD 12 §5.2's accept block (2026-10-19 S2: this was a 4-day / no-resume
    // placeholder nothing read; the tick's window close now reads it).
    accept: { windowDays: ACCEPT_CHECK_DAYS, withdrawAfterDays: 21, lateAcceptResumes: true },
    // Each m-step waits the PREVIOUS step's delayAfterDays (2026-10-09; see
    // sequence.ts `messageStepsFromCampaignSteps`).
    steps: messageStepsFromCampaignSteps(campaign.steps),
    end: { noReplyGraceDays: 14 },
    variables: [],
  };
}

async function loadCampaignByCampaignId(ctx: MutationCtx | QueryCtx, campaignId: string): Promise<Doc<"campaigns"> | null> {
  return await ctx.db
    .query("campaigns")
    .withIndex("by_campaignId", (q) => q.eq("campaignId", campaignId))
    .unique();
}

// ---------------------------------------------------------------------------
// The returns validator for `peek`, field-for-field with governor.ts's
// `Decision` type and schema.ts's `decisions.snapshot`.
// ---------------------------------------------------------------------------

const snapshotValidator = v.object({
  dayUsed: v.number(),
  dayCap: v.number(),
  weekUsed: v.number(),
  weekCeiling: v.number(),
  humanWeekUsed: v.number(),
  totalUsed: v.number(),
  totalCap: v.number(),
  pendingInvites: v.number(),
  acceptRate: v.union(v.number(), v.null()),
  acceptDenominator: v.number(),
  windowsAsOf: v.number(),
  rowsCounted: v.number(),
  seed: v.union(v.string(), v.null()),
  recipientTzSource: v.union(v.literal("state"), v.literal("default"), v.null()),
  dryRun: v.boolean(),
});

const decisionValidator = v.object({
  decisionId: v.string(),
  at: v.number(),
  seatId: v.string(),
  actionType: v.string(),
  ourActionId: v.union(v.string(), v.null()),
  mode: v.union(v.literal("peek"), v.literal("reserve")),
  verdict: v.union(v.literal("allow"), v.literal("defer"), v.literal("halt")),
  reason: v.union(v.string(), v.null()),
  nextEligibleAt: v.union(v.number(), v.null()),
  flags: v.array(v.string()),
  slotIndex: v.union(v.number(), v.null()),
  cost: v.number(),
  snapshot: snapshotValidator,
});

/** Read-only planning/dashboard entry point. Only meaningful for the three
 * read action types today — a write-type peek needs an enrollment/campaign
 * context this query does not build. */
export const peek = internalQuery({
  args: { seatId: v.id("seats"), actionType: v.string(), now: v.number() },
  returns: decisionValidator,
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`tick.peek: unknown seat ${args.seatId}`);
    const control = await readControl(ctx, args.seatId);
    const actionType = args.actionType as ActionType;
    if (!isReadAction(actionType)) {
      throw new Error(
        `tick.peek: "${actionType}" is a write action and needs a plan/recipient context this query does not build; call runSlot instead`,
      );
    }
    const input: Omit<GovernorInput, "mode"> = {
      seat: seatDescriptorFromDoc(seat),
      actionType,
      now: args.now,
      control: controlFlagsOf(control),
      cost: 1,
      plan: null,
      windows: emptyWindowRows(args.now),
      totals: emptyWindowRows(args.now),
      recipient: null,
      health: { pendingInvites: seat.pendingInvites, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
      seatAttemptInFlight: seat.activeAttemptId !== undefined,
    };
    const decision = governorPeek(input);
    return { ...decision, flags: [...decision.flags] };
  },
});

function controlFlagsOf(control: Awaited<ReturnType<typeof readControl>>): ControlFlags {
  return { globalPaused: control.globalPaused, seatPaused: control.seatPaused, dryRun: control.dryRun };
}

function emptyWindowRows(now: number): WindowRows {
  return { rows: [], atCap: false, asOf: now };
}

/** Reconstructs the governor's `DayPlan` shape from the persisted
 * `dayPlans` row and its sibling `slots` rows. `windows`/`pushedByMinGap`/
 * `droppedPastClose` are not columns on `dayPlans`, and governor.ts never
 * reads the first of those three at all — only `drawnCap`, `seed` and
 * `slots` are load-bearing for a reserve decision. */
async function loadDayPlan(ctx: MutationCtx | QueryCtx, planDoc: Doc<"dayPlans">, seatBusinessId: string): Promise<DayPlan> {
  const slotDocs = await ctx.db
    .query("slots")
    .withIndex("by_plan_and_index", (q) => q.eq("planId", planDoc._id))
    .take(500);
  const slots: PacingSlot[] = slotDocs.map((s) => ({
    index: s.index,
    atMs: s.at,
    state: s.state,
    consumedByEventId: s.consumedBy ?? null,
  }));
  return {
    seatId: seatBusinessId,
    localDate: planDoc.localDate,
    drawnCap: planDoc.drawnCap,
    seed: planDoc.randomSeed,
    drawnAt: planDoc.drawnAt,
    windows: [],
    slots,
    pushedByMinGap: 0,
    droppedPastClose: 0,
  };
}

type LedgerStop = { id: string; reason: string; detail?: string };

/**
 * WPU4f (the sixth root cause, found by sendpath.test.ts scenario (c) once
 * items 1-5 stopped masking it): the due-queue walk (step 5 below) can hold
 * MORE THAN ONE enrollment before it reserves a different one on the same
 * seat — a held enrollment's own outbox row can still be `due` on a LATER
 * tick (its state never advanced, only released), so a run that
 * successfully reserves enrollment B can carry, in the very same
 * `heldRows`, a skip for enrollment A evaluated earlier in the same walk.
 * `nextStepFor`/`evaluateStopRules`'s own return type
 * (`SequenceStop | SendStop | GovernStop | SelectStop`) makes that skip's
 * reason ANY stage's vocabulary, not just SELECT_STOPS's four codes — a
 * campaign-not-live skip is `sequence:copy_invalid`, for instance. Filing
 * every held row under stage "select" regardless of which closed list
 * actually owns its reason is exactly the per-stage-law violation
 * `assertLedgerBalanced` (sendpath.test.ts) exists to catch: it is not a
 * new defect at that reason's origin (`nextStepFor`/`evaluateStopRules`
 * are outside this file's allowed list and correctly return the reason
 * that describes what happened), it is this file mis-shelving it on write.
 *
 * The fix reuses `send.ts`'s own `stageForReason` — the SAME mechanism
 * WPU4f item 1 already established for the identical problem in
 * `writeSendRun` — to re-home each held row onto the stage whose closed
 * list contains its reason, as an ADDITIONAL stage in the same `runs`
 * document (never mutating `select`/`govern`, which keep exactly their
 * own vocabulary). `select` keeps only the rows that are genuinely
 * SELECT_STOPS (today, only "select:not_due" — a row recovered with a due
 * date still in the future). Every other reason gets its own stage entry,
 * `arrived === stops.length` and `passed === 0`, since none of those
 * candidates were reserved by THIS run.
 *
 * NOT applied to the two single-reason call sites below that pass a
 * literal, already-correct stage tag directly (step 2's "control:paused",
 * step 4's "govern:seat_locked"): both are keyed by the SEAT before any
 * enrollment is even in scope, a genuinely different fact from a held
 * CANDIDATE's own per-enrollment reason, and both cite a reason that
 * belongs to exactly one stage's closed list — no `stageForReason` lookup
 * needed.
 *
 * Review finding (WPU4f follow-up): step 4 used to file its stop as
 * `{stage: "select", reason: "outbox:seat_attempt_in_flight"}`, a reason
 * `reasons.py`'s `select` stage never carried (only `send` does) — a
 * TS-only addition to `reasons.ts`'s `SELECT_STOPS` had papered over the
 * mismatch, which `tools.linkedin.test_reasons` (`reasons.py` is the
 * source, `reasons.ts` the mirror — tools/CLAUDE.md) failed on in both
 * directions. Step 4 now cites `reasons.py`'s own `govern:seat_locked`
 * ("a seat blocked on an in-flight or unresolved attempt (I6)") under the
 * `govern` stage instead — the exact fact this check observes — so no
 * vocabulary change was needed on either side.
 */
function bucketHeldRows(rows: readonly LedgerStop[]): { selectStops: LedgerStop[]; extraStages: { name: string; stops: LedgerStop[] }[] } {
  const selectStops: LedgerStop[] = [];
  const extra = new Map<string, LedgerStop[]>();
  for (const row of rows) {
    const mapped = stageForReason(row.reason);
    const entry: LedgerStop = mapped.detail !== undefined ? { id: row.id, reason: mapped.reason, detail: mapped.detail } : { id: row.id, reason: mapped.reason };
    if (mapped.stage === "select") {
      selectStops.push(entry);
    } else {
      const list = extra.get(mapped.stage) ?? [];
      list.push(entry);
      extra.set(mapped.stage, list);
    }
  }
  return { selectStops, extraStages: Array.from(extra, ([name, stops]) => ({ name, stops })) };
}

async function writeSlotRun(
  ctx: MutationCtx,
  input: {
    slotId: Id<"slots">;
    seatId: Id<"seats"> | null;
    attemptId: string | null;
    now: number;
    selectArrived: number;
    selectPassed: number;
    selectStops: LedgerStop[];
    governArrived: number;
    governPassed: number;
    governStops: LedgerStop[];
    governFlags: LedgerStop[];
    applied: boolean;
    extraStages?: { name: string; stops: LedgerStop[] }[];
  },
): Promise<void> {
  type RunStage = { name: string; arrived: number; passed: number; stops: LedgerStop[]; flags: LedgerStop[]; seconds: number };
  const fixedStages: RunStage[] = [
    { name: "select", arrived: input.selectArrived, passed: input.selectPassed, stops: input.selectStops, flags: [], seconds: 0 },
    { name: "govern", arrived: input.governArrived, passed: input.governPassed, stops: input.governStops, flags: input.governFlags, seconds: 0 },
  ];
  // Review finding (WPU4f follow-up): `bucketHeldRows` re-homes a held
  // candidate's reason onto the stage that actually owns it, and a held
  // candidate's reason is routinely a GOVERN code (`govern:no_window_today`
  // is the common case — both `sequence.nextStepFor`'s `due()` and
  // `evaluateStopRules` rule 11 return it). Appending `extraStages` as
  // brand-new entries produced a SECOND "govern" entry alongside the fixed
  // one above whenever that happened — two documents named the same stage
  // in one `runs` row, which schema.ts's own comment ("ONE document per
  // run, one entry per stage") and `tools/ingest/ledger.py`'s
  // name-keyed dict (`self._stages[name]`) both assume can never occur.
  // Fixed by merging into the SAME-NAMED entry (by count and by
  // concatenating stops) whenever `extraStages` names a stage that
  // already exists — "select" included, in case a future caller ever
  // passes one — rather than blindly appending every extra stage.
  const byName = new Map<string, RunStage>(fixedStages.map((s) => [s.name, s]));
  for (const extra of input.extraStages ?? []) {
    const existing = byName.get(extra.name);
    if (existing) {
      existing.arrived += extra.stops.length;
      existing.stops = [...existing.stops, ...extra.stops];
    } else {
      byName.set(extra.name, { name: extra.name, arrived: extra.stops.length, passed: 0, stops: extra.stops, flags: [], seconds: 0 });
    }
  }
  const stages = Array.from(byName.values());
  const balanced = stages.every((s) => s.arrived === s.passed + s.stops.length);
  await ctx.db.insert("runs", {
    runId: `slot:${input.slotId}:${input.attemptId ?? "-"}`,
    kind: "slot",
    seatId: input.seatId ?? undefined,
    startedAt: input.now,
    endedAt: input.now,
    stages,
    applied: input.applied,
    balanced,
    expiresAt: input.now + NINETY_DAYS_MS,
  });
}

export const runSlot = internalMutation({
  args: { slotId: v.id("slots") },
  returns: v.object({
    reserved: v.boolean(),
    eventId: v.union(v.id("actionEvents"), v.null()),
    attemptId: v.union(v.string(), v.null()),
    stop: v.union(v.string(), v.null()),
    held: v.number(),
  }),
  handler: async (ctx, args) => {
    // 1. one clock read.
    const now = Date.now();

    const slot = await ctx.db.get("slots", args.slotId);
    if (!slot) {
      return { reserved: false, eventId: null, attemptId: null, stop: "select:nothing_due", held: 0 };
    }

    // 2. control, read first.
    const control = await readControl(ctx, slot.seatId);
    if (!control.mayCause) {
      // Per the unit brief: BOTH a pause and a `maxActionsPerTick !== 1`
      // invariant breach expire the slot under the SAME literal code,
      // "control:paused".
      if (slot.state === "open") {
        await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason: "control:paused" });
      }
      await writeSlotRun(ctx, {
        slotId: slot._id,
        seatId: slot.seatId,
        attemptId: null,
        now,
        selectArrived: 1,
        selectPassed: 0,
        selectStops: [{ id: String(slot._id), reason: "control:paused" }],
        governArrived: 0,
        governPassed: 0,
        governStops: [],
        governFlags: [],
        applied: false,
      });
      return { reserved: false, eventId: null, attemptId: null, stop: "control:paused", held: 0 };
    }

    // 3. the slot must still be open — cancelled, consumed or superseded by
    // a re-draw are all legal, quiet no-ops.
    if (slot.state !== "open") {
      return { reserved: false, eventId: null, attemptId: null, stop: null, held: 0 };
    }

    const seat = await ctx.db.get("seats", slot.seatId);
    if (!seat) throw new Error(`tick.runSlot: slot ${slot._id} names unknown seat ${slot.seatId}`);

    // 4. one write in flight per seat, whatever its age (review F1).
    //
    // This stop is keyed by the SEAT id, not re-filed under an
    // outbox/reserve stage keyed by the enrollment or outbox row: the lane
    // itself is a seat-scoped fact (one active attempt per seat), and at
    // this point in runSlot no enrollment has been selected yet — step 5
    // (the due-queue walk) hasn't run, so there is no enrollment/outbox row
    // in scope to key by.
    //
    // Filed on the `govern` stage as `govern:seat_locked` — reasons.py's
    // own code for exactly this fact ("a seat blocked on an in-flight or
    // unresolved attempt (I6)"). A prior revision filed this as
    // `{stage: "select", reason: "outbox:seat_attempt_in_flight"}` and
    // patched `reasons.ts` alone to admit it into `SELECT_STOPS`; that was
    // a TS-only vocabulary change against `tools.linkedin.reasons.py` (the
    // source of truth — tools/CLAUDE.md), and `tools.linkedin.test_reasons`
    // failed on the divergence. `govern:seat_locked` already exists on
    // both sides, so this needs no vocabulary edit at all.
    if (seat.activeAttemptId !== undefined) {
      await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason: "govern:seat_locked" });
      await writeSlotRun(ctx, {
        slotId: slot._id,
        seatId: seat._id,
        attemptId: null,
        now,
        selectArrived: 0,
        selectPassed: 0,
        selectStops: [],
        governArrived: 1,
        governPassed: 0,
        governStops: [{ id: String(seat._id), reason: "govern:seat_locked" }],
        governFlags: [],
        applied: false,
      });
      return { reserved: false, eventId: null, attemptId: null, stop: "govern:seat_locked", held: 0 };
    }

    const seatDescriptor = seatDescriptorFromDoc(seat);

    // 4b. close due accept windows (2026-10-19 S2), before the recovery scan
    // reads accept_window_closed rows.
    await closeAcceptWindows(ctx, now);

    // 5. the oldest ELIGIBLE enrollment.
    const dueCandidates = await ctx.db
      .query("enrollments")
      .withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", seat._id).gte("nextDueAt", 1).lte("nextDueAt", now))
      .take(SELECT_SCAN_CAP);

    // The recovery scan (see the constant's own comment): rows in a
    // schedulable state that no writer ever gave a `nextDueAt`, so
    // `by_seat_and_nextDueAt` alone would never surface them.
    const recoveredCandidates: Doc<"enrollments">[] = [];
    for (const state of RECOVERY_STATES) {
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", state))
        .take(RECOVERY_SCAN_CAP);
      for (const row of rows) {
        if (row.seatId === seat._id && row.nextDueAt === undefined) recoveredCandidates.push(row);
      }
    }
    // MESSAGES FIRST (review 2026-10-09). A slot does one action, slots come
    // from the invite number, and the walk stops at the first sendable row,
    // oldest due first. So a fresh accept's m1 (and m2, 3 business days on)
    // queued behind every older due invite: with 17 invites due and 4-6 slots
    // a day, "message 1 after they accept" waited days. A due m1/m2/m3 is
    // read by its own state (so it is seen even past SELECT_SCAN_CAP due
    // invites) and walked before any invite or withdrawal; the governor's
    // message cap still applies.
    const messageDue: Doc<"enrollments">[] = [];
    for (const state of MESSAGE_STATES) {
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", state).gte("nextDueAt", 1).lte("nextDueAt", now))
        .take(SELECT_SCAN_CAP);
      for (const row of rows) {
        if (row.seatId === seat._id) messageDue.push(row);
      }
    }
    const seenIds = new Set<string>();
    const walk = [...messageDue, ...dueCandidates, ...recoveredCandidates].filter((row) => {
      const key = String(row._id);
      if (seenIds.has(key)) return false;
      seenIds.add(key);
      return true;
    });
    const isMessageRow = (row: Doc<"enrollments">): boolean => (MESSAGE_STATES as readonly string[]).includes(row.state);
    // 2026-10-19 C5: a recovered row (no nextDueAt) used to be walked after
    // every due row, so 19 luka orders from 10-09 (the day-one bug) waited
    // behind every newer order and were never backfilled. Invites and
    // withdrawals are now walked together by age: due time, or the order's
    // own time for a row that has none yet.
    const age = (row: Doc<"enrollments">): number => row.nextDueAt ?? row.orderAcceptedAt;
    const candidates = [...walk.filter(isMessageRow), ...walk.filter((row) => !isMessageRow(row)).sort((a, b) => age(a) - age(b))];

    let chosen: Doc<"enrollments"> | null = null;
    let chosenStepId: StepId | null = null;
    let chosenCampaign: Doc<"campaigns"> | null = null;
    let chosenOutbox: Doc<"outbox"> | null = null;
    const heldRows: LedgerStop[] = [];

    for (const enrollment of candidates) {
      const campaign = await loadCampaignByCampaignId(ctx, enrollment.campaignId);
      const campaignWindow: CampaignWindow = campaign ? campaignWindowFromDoc(campaign) : DEFAULT_CAMPAIGN_WINDOW;
      const definition = campaign ? definitionFromCampaign(campaign) : null;

      const stepResult = definition
        ? nextStepFor({
            enrollment,
            definition,
            nowMs: now,
            seat: seatDescriptor,
            recipientZone: enrollment.recipientTimezone,
            campaignWindow,
            rng: Math.random,
          })
        : { stepId: null, reason: "sequence:copy_invalid" as const };

      if (stepResult.stepId === null) {
        heldRows.push({ id: String(enrollment._id), reason: stepResult.reason ?? "select:not_due" });
        continue;
      }

      // Backfill: this row reached us with no `nextDueAt` (the recovery
      // scan above) but `nextStepFor` could still compute a real due step
      // from its own timestamps — persist it now so every later tick finds
      // this row through the normal `by_seat_and_nextDueAt` index instead
      // of the recovery scan. Persisted UNCONDITIONALLY (even when the
      // computed step turns out not due yet, below) — this row otherwise
      // has no `nextDueAt` a future tick could ever schedule against.
      if (enrollment.nextDueAt === undefined) {
        const backfill: Record<string, unknown> = { nextStepId: stepResult.stepId, nextDueAt: stepResult.dueAt };
        if (stepResult.stepId === "withdraw") backfill.withdrawDueAt = stepResult.dueAt;
        await ctx.db.patch("enrollments", enrollment._id, backfill);

        // A recovered row's computed due step can land in the FUTURE (e.g.
        // m1 is due business days after the accept that was just detected)
        // — unlike a primary `by_seat_and_nextDueAt` candidate, which is
        // only ever read when its stored `nextDueAt` is already `<= now`.
        // Without this check every recovered row would fire the moment it
        // is first seen, ignoring its own delay entirely.
        if (stepResult.dueAt > now) {
          heldRows.push({ id: String(enrollment._id), reason: "select:not_due" });
          continue;
        }
      }

      const stepId = stepResult.stepId;
      const actionKey = actionKeyOf(enrollment.campaignId, enrollment.personId, stepId);
      const outboxRow = await ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
        .unique();

      const suppression = await readSuppressionVerdict(ctx, enrollment.personId, now);
      // review finding "suppression freshness is enforced at select time":
      // `suppressions` is push-only and the inline refresh (send.ts's
      // run() step 3) only ever runs AFTER a row is reserved — it can never
      // fire for a row this select-time check already stopped. Blocking
      // selection on "stale" here made every row unsendable
      // SUPPRESSION_MAX_AGE_MS after the last push, forever, since nothing
      // downstream of a stop here ever runs the refresh that would clear
      // it. Only a REAL verdict (do_not_contact/unsubscribed/
      // channel_window_open) blocks selection; a merely stale verdict is
      // let through so the row can be reserved and refreshed — beginSend's
      // own re-check (evaluateStopRules called again AFTER the refresh, in
      // send.ts) is what fails closed if the refresh could not resolve it.
      const selectSuppressionHold = suppression.hold === "sequence:suppression_stale" ? null : suppression.hold;

      const stopResult = evaluateStopRules({
        nowMs: now,
        enrollment,
        seat,
        control: { globalPaused: control.globalPaused, seatPaused: control.seatPaused, dryRun: control.dryRun, mayCause: control.mayCause },
        suppression: { hold: selectSuppressionHold },
        // review finding "no reply-state freshness gate at send time": the
        // same reasoning as `selectSuppressionHold` just above applies here
        // — nothing before a reserve ever refreshes `replyStateAsOf`
        // (send.ts's inline refresh only runs after this row is claimed),
        // so blocking SELECTION on staleness would make every message step
        // unreservable forever. `beginSend`'s own re-check, called AFTER
        // its refresh, is what fails this closed (sequence.ts's
        // `replyFreshness` field comment).
        replyFreshness: { hold: null },
        campaign: campaign ? { live: campaign.live, window: campaignWindow } : null,
        seatDescriptor,
        outbox: outboxRow ? { state: outboxRow.state, noRetry: outboxRow.noRetry } : null,
        stepId,
      });

      if (!stopResult.pass) {
        heldRows.push({ id: String(enrollment._id), reason: stopResult.reason });
        continue;
      }

      chosen = enrollment;
      chosenStepId = stepId;
      chosenCampaign = campaign;
      chosenOutbox = outboxRow;
      break;
    }

    // WPU4f: re-home every held candidate's own reason onto the stage
    // whose closed list actually owns it (see `bucketHeldRows`'s own
    // comment). Computed once, reused by every writeSlotRun call below the
    // walk — the SAME held rows, whatever this slot's ultimate outcome.
    const { selectStops: bucketedSelectStops, extraStages } = bucketHeldRows(heldRows);

    if (!chosen || !chosenStepId) {
      await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason: "select:nothing_due" });
      await writeSlotRun(ctx, {
        slotId: slot._id,
        seatId: seat._id,
        attemptId: null,
        now,
        selectArrived: bucketedSelectStops.length,
        selectPassed: 0,
        selectStops: bucketedSelectStops,
        governArrived: 0,
        governPassed: 0,
        governStops: [],
        governFlags: [],
        applied: false,
        extraStages,
      });
      return { reserved: false, eventId: null, attemptId: null, stop: "select:nothing_due", held: heldRows.length };
    }

    const enrollment = chosen;
    const stepId = chosenStepId;
    const actionKey = actionKeyOf(enrollment.campaignId, enrollment.personId, stepId);

    // 6. the outbox claim-or-retry-arm — a SLOT-level stop, not a
    // continue-the-scan hold: evaluateStopRules already proved this row is
    // otherwise eligible, so an already-claimed outbox row here means the
    // slot itself stops rather than the walk moving to the next candidate.
    let retryArmed = false;
    if (chosenOutbox) {
      const arm = mayArmRetry(chosenOutbox);
      if (!arm.armed) {
        await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason: "outbox:already_claimed" });
        await writeSlotRun(ctx, {
          slotId: slot._id,
          seatId: seat._id,
          attemptId: null,
          now,
          selectArrived: 1 + bucketedSelectStops.length,
          selectPassed: 1,
          selectStops: bucketedSelectStops,
          governArrived: 1,
          governPassed: 0,
          governStops: [{ id: String(enrollment._id), reason: "outbox:already_claimed" }],
          governFlags: [],
          applied: false,
          extraStages,
        });
        return { reserved: false, eventId: null, attemptId: null, stop: "outbox:already_claimed", held: heldRows.length };
      }
      retryArmed = true;
    }

    // 7. the window read, fail-closed.
    const sevenDaysAgo = now - SEVEN_DAYS_MS;
    const perType: Partial<Record<ActionType, Doc<"actionEvents">[]>> = {};
    let atCap = false;
    for (const t of WRITE_ACTION_TYPES) {
      const rows = await ctx.db
        .query("actionEvents")
        .withIndex("by_seat_and_actionType_and_chargeAt", (q) => q.eq("seatId", seat._id).eq("actionType", t).gte("chargeAt", sevenDaysAgo))
        .take(WINDOW_ROW_CAP);
      perType[t] = rows;
      if (rows.length >= WINDOW_ROW_CAP) atCap = true;
    }
    const pinnedReserved = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved").lt("chargeAt", sevenDaysAgo))
      .take(PINNED_ROW_CAP);
    const pinnedIndeterminate = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "indeterminate").lt("chargeAt", sevenDaysAgo))
      .take(PINNED_ROW_CAP);
    if (pinnedReserved.length >= PINNED_ROW_CAP || pinnedIndeterminate.length >= PINNED_ROW_CAP) atCap = true;
    const pinnedForSeat = [...pinnedReserved, ...pinnedIndeterminate].filter((r) => r.seatId === seat._id);

    if (atCap) {
      await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason: "govern:window_unreadable" });
      await writeSlotRun(ctx, {
        slotId: slot._id,
        seatId: seat._id,
        attemptId: null,
        now,
        selectArrived: 1 + bucketedSelectStops.length,
        selectPassed: 1,
        selectStops: bucketedSelectStops,
        governArrived: 1,
        governPassed: 0,
        governStops: [{ id: String(enrollment._id), reason: "govern:window_unreadable" }],
        governFlags: [],
        applied: false,
        extraStages,
      });
      return { reserved: false, eventId: null, attemptId: null, stop: "govern:window_unreadable", held: heldRows.length };
    }

    const actionType = actionTypeForStep(stepId);
    const windowById = new Map<string, Doc<"actionEvents">>();
    for (const r of perType[actionType] ?? []) windowById.set(String(r._id), r);
    for (const r of pinnedForSeat) if (r.actionType === actionType) windowById.set(String(r._id), r);
    const windows: WindowRows = { rows: Array.from(windowById.values()).map(actionRowFromDoc), atCap: false, asOf: now };

    const totalsById = new Map<string, Doc<"actionEvents">>();
    for (const t of WRITE_ACTION_TYPES) for (const r of perType[t] ?? []) totalsById.set(String(r._id), r);
    for (const r of pinnedForSeat) totalsById.set(String(r._id), r);
    const totals: WindowRows = { rows: Array.from(totalsById.values()).map(actionRowFromDoc), atCap: false, asOf: now };

    // 8. governor.decide, reserve mode.
    const campaignWindow: CampaignWindow = chosenCampaign ? campaignWindowFromDoc(chosenCampaign) : DEFAULT_CAMPAIGN_WINDOW;
    let plan: DayPlan | null = null;
    const planDoc = await ctx.db.get("dayPlans", slot.planId);
    if (planDoc) plan = await loadDayPlan(ctx, planDoc, seat.seatId);

    const governInput: GovernorInput = {
      seat: seatDescriptor,
      actionType,
      now,
      control: controlFlagsOf(control),
      mode: "reserve",
      cost: 1,
      plan,
      windows,
      totals,
      recipient: { zone: enrollment.recipientTimezone, tzSource: enrollment.recipientTzSource, campaignWindow },
      // 2026-10-19 S3: the real cohort (was `[]`, so the floor never fired).
      // Only an invite reads it; ACCEPT_RATE_ENFORCED decides flag vs halt.
      health: {
        pendingInvites: seat.pendingInvites,
        invitations: actionType === "invite" ? await loadAcceptCohort(ctx, seat._id, now) : [],
        checkpointCooldownUntil: null,
        pollCooldownUntil: null,
      },
      seatAttemptInFlight: false,
    };
    const decision = decide(governInput);

    await ctx.db.insert("decisions", {
      seatId: seat._id,
      at: now,
      actionType,
      actionKey,
      verdict: decision.verdict,
      reason: decision.reason ?? undefined,
      nextEligibleAt: decision.nextEligibleAt ?? undefined,
      snapshot: decision.snapshot,
      expiresAt: now + NINETY_DAYS_MS,
    });

    // 8b. An invite with no stored providerId spends one profile view first
    // (send.ts `run` resolves it by profile fetch, 2026-10-09). The view is a
    // metered LinkedIn action with its own caps (30/day, PRD §2.3), so the
    // governor answers for it too, on the same windows, before anything is
    // reserved. send.ts charges the view itself as a `profile_view`
    // actionEvents row once it has happened.
    let blocking: Decision | null = decision.verdict !== "allow" ? decision : null;
    if (blocking === null && stepId === "invite" && !enrollment.providerId) {
      const viewById = new Map<string, Doc<"actionEvents">>();
      for (const r of perType.profile_view ?? []) viewById.set(String(r._id), r);
      for (const r of pinnedForSeat) if (r.actionType === "profile_view") viewById.set(String(r._id), r);
      const viewDecision = decide({
        ...governInput,
        actionType: "profile_view",
        windows: { rows: Array.from(viewById.values()).map(actionRowFromDoc), atCap: false, asOf: now },
      });
      await ctx.db.insert("decisions", {
        seatId: seat._id,
        at: now,
        actionType: "profile_view",
        actionKey,
        verdict: viewDecision.verdict,
        reason: viewDecision.reason ?? undefined,
        nextEligibleAt: viewDecision.nextEligibleAt ?? undefined,
        snapshot: viewDecision.snapshot,
        expiresAt: now + NINETY_DAYS_MS,
      });
      if (viewDecision.verdict !== "allow") blocking = viewDecision;
    }

    if (blocking !== null) {
      const decision = blocking;
      // C1/C2: re-arm instead of expiring when the wait ends before today's
      // window closes (see RETRYABLE_DEFERS).
      let retryAt: number | null = null;
      if (decision.verdict === "defer" && decision.reason !== null && RETRYABLE_DEFERS.has(decision.reason)) {
        if (decision.reason === "govern:min_gap") {
          retryAt = decision.nextEligibleAt;
        } else {
          const blockedType = decision.actionType as ActionType;
          const rows = [...(perType[blockedType] ?? []), ...pinnedForSeat.filter((r) => r.actionType === blockedType)].map(actionRowFromDoc);
          retryAt = oldestAgeOutAt(rows, { at: now, windowMs: DAY_MS, actionType: blockedType });
        }
        const inToday = planDoc !== null && !planDoc.superseded && retryAt !== null && retryAt > now && retryAt < Date.parse(planDoc.windowClose);
        if (!inToday) retryAt = null;
      }
      if (retryAt !== null) {
        await rearmSlot(ctx, slot, retryAt);
      } else {
        await ctx.db.patch("slots", slot._id, { state: "expired", expiredReason: decision.reason ?? "govern:no_window_today" });
      }
      await writeSlotRun(ctx, {
        slotId: slot._id,
        seatId: seat._id,
        attemptId: null,
        now,
        selectArrived: 1 + bucketedSelectStops.length,
        selectPassed: 1,
        selectStops: bucketedSelectStops,
        governArrived: 1,
        governPassed: 0,
        governStops: [{ id: String(enrollment._id), reason: decision.reason ?? "govern:no_window_today" }],
        governFlags: decision.flags.map((f) => ({ id: String(enrollment._id), reason: f })),
        applied: false,
        extraStages,
      });
      return { reserved: false, eventId: null, attemptId: null, stop: decision.reason, held: heldRows.length };
    }

    // 9. the atomic reserve.
    const nextFence = await bumpFence(ctx, seat._id, now);
    const attemptId = attemptIdOf(actionKey, nextFence, now);

    const eventId = await ctx.db.insert("actionEvents", {
      seatId: seat._id,
      actionType,
      reservedAt: now,
      chargeAt: now,
      chargeBasis: "reserved",
      attemptId,
      source: "machine",
      cost: decision.cost,
      outcome: "reserved",
      actionKey,
      fence: nextFence,
      targetProviderId: enrollment.providerId,
    });

    const stepBody = enrollment.steps.find((s) => s.stepId === stepId);
    const outboxBodyHash = stepBody?.bodyHash ?? `${stepId}:no-body`;

    let outboxId: Id<"outbox">;
    if (chosenOutbox && retryArmed) {
      const priorAttempt = {
        attemptId: chosenOutbox.attemptId,
        claimedAt: chosenOutbox.claimedAt,
        endedAt: now,
        endState: chosenOutbox.state,
        errorType: chosenOutbox.errorType,
        reason: chosenOutbox.reason,
        fence: chosenOutbox.fence,
      };
      await ctx.db.patch("outbox", chosenOutbox._id, {
        state: "claimed",
        attemptId,
        fence: nextFence,
        claimedAt: now,
        sendingAt: undefined,
        sentAt: undefined,
        releasedAt: undefined,
        disposition: undefined,
        delivered: undefined,
        providerId: undefined,
        errorType: undefined,
        reason: undefined,
        retriesUsed: chosenOutbox.retriesUsed + 1,
        attemptHistory: [...chosenOutbox.attemptHistory, priorAttempt],
      });
      outboxId = chosenOutbox._id;
    } else {
      outboxId = await ctx.db.insert("outbox", {
        actionKey,
        seatId: seat._id,
        actionType,
        stepId,
        state: "claimed",
        attemptId,
        fence: nextFence,
        claimedAt: now,
        retriesUsed: 0,
        noRetry: false,
        attemptHistory: [],
        bodyHash: outboxBodyHash,
      });
    }

    await ctx.db.patch("seats", seat._id, {
      activeAttemptId: attemptId,
      activeAttemptEventId: eventId,
      activeAttemptOutboxId: outboxId,
      activeAttemptActionKey: actionKey,
      activeAttemptStartedAt: now,
      activeAttemptState: "in_flight",
      attemptsStarted: seat.attemptsStarted + 1,
      lastReserveAt: now,
      updatedAt: now,
    });

    await ctx.db.patch("slots", slot._id, { state: "consumed", consumedBy: eventId, consumedAt: now });

    // 2026-10-19 C3: slots are drawn from the invite number, so an m1/m2/m3
    // that takes one costs the day an invite. Add one slot back, a little
    // later the same day (inside today's window, else none).
    if (actionType === "message" && planDoc !== null && !planDoc.superseded && plan !== null) {
      const at = now + REPLACEMENT_SLOT_DELAY_MS;
      if (at < Date.parse(planDoc.windowClose)) {
        const nextIndex = plan.slots.reduce((max, s) => Math.max(max, s.index), -1) + 1;
        const replacementId = await ctx.db.insert("slots", {
          planId: planDoc._id,
          seatId: seat._id,
          index: nextIndex,
          at,
          state: "open",
          expiresAt: at + NINETY_DAYS_MS,
        });
        const replacement = await ctx.db.get("slots", replacementId);
        if (replacement) await rearmSlot(ctx, replacement, at);
      }
    }

    await ctx.db.patch("enrollments", enrollment._id, {
      state: SENDING_STATE_FOR[stepId],
      stateSince: now,
      updatedAt: now,
    });

    await ctx.scheduler.runAfter(0, SEND_RUN_REF, { eventId, attemptId, fence: nextFence });

    await writeSlotRun(ctx, {
      slotId: slot._id,
      seatId: seat._id,
      attemptId,
      now,
      selectArrived: 1 + bucketedSelectStops.length,
      selectPassed: 1,
      selectStops: bucketedSelectStops,
      governArrived: 1,
      governPassed: 1,
      governStops: [],
      governFlags: decision.flags.map((f) => ({ id: String(enrollment._id), reason: f })),
      applied: true,
      extraStages,
    });

    return { reserved: true, eventId, attemptId, stop: null, held: heldRows.length };
  },
});
