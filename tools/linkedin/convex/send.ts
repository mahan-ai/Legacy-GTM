// convex/send.ts — WPU4 unit U4, half two: the six-step write path's
// execution half (PRD §3.4; review F1/F2/F7; round two F1/F3/F4/F9).
// `tick.runSlot` reserves and schedules `send.run`; this file does the
// jitter, the inline suppression refresh (and, for m2/m3, the inline
// reply-state freshness refresh — PRD §6.2, review F6), the conditional
// `beginSend` re-check, the ONE fetch, and the idempotent fenced `record`.
//
// Built against `./sequence` (WPU4-U1) as landed: `evaluateStopRules` there
// is the single re-check both `tick.ts` (at select time) and `beginSend`
// (immediately before the fetch, review F2) call — this file adds only the
// attempt/fence identity check `evaluateStopRules` does not know about
// (that is a lane-ownership fact, not a stop rule) on top of it.
//
// FORWARD REFERENCES (PRD §3.4's downstream hooks). `convex/attio.ts`
// (WPU8) and `convex/alerts.ts` (WPU10) do not exist yet. Referenced here
// exactly the way `events.ts` references `events:process` — by wire name,
// through `makeFunctionReference`, gated behind `SCHEDULE_DOWNSTREAM` so a
// test can assert the JOB WAS SCHEDULED without draining it (the target
// module is absent until WPU8/WPU10 land):
//   - `attio:mirror`  — `{ eventId: Id<"actionEvents"> }` -> null. Scheduled
//     on a `sent` outcome. WPU8 must export an `action` at this name.
//   - `alerts:slack`  — `{ eventId: Id<"actionEvents">; kind: string }` ->
//     null. Scheduled on an `indeterminate` outcome (kind: "indeterminate")
//     or a penalty charge (kind: "penalty"). WPU10 must export an `action`
//     at this name.
//
// OPEN ISSUES, named rather than guessed:
//   - The full disposition table (PRD §5.5/§5.6) is wired faithfully for
//     `retry_once`, `halt_seat`, `halt_campaign` (which additionally pauses
//     `campaigns.live` in this same `record` mutation — gate condition 2)
//     and the terminal `terminate` path; the two remaining dispositions
//     this file's own tests do not exercise (`terminate_step`, `defer`)
//     fall through to `sequence.transition`'s own generic "revert to
//     pre-send state, keep the row's place" handling, which is a safe
//     default but has not been independently checked against every PRD
//     §5.6 rule row by row.
//   - `sequence.ts`'s `TransitionResult.stepReached`/halt-resume stash
//     convention wants a dedicated free-text field the schema does not
//     carry (no `stepReached` column on `enrollments`); this file stores it
//     on `indeterminateStep` as the closest existing fit and only for the
//     `indeterminate` branch, where that field's own name already matches.
//     A `sent`/`definitely_not_sent` transition's `stepReached` is
//     otherwise NOT persisted anywhere — a follow-up owning schema.ts
//     should add the dedicated field note 03/PRD §5.3 assumes exists.
//   - Whether dry run should block the reserve itself or only the fetch:
//     see the OPEN ISSUES note in tick.ts. This file's `beginSend` dry-run
//     branch is exercised by a fixture that constructs a `reserved` event
//     directly, per that same note.

import { v } from "convex/values";
import { internalAction, internalMutation, internalQuery } from "./_generated/server";
import type { ActionCtx, MutationCtx, QueryCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";
import { internal } from "./_generated/api";
import { makeFunctionReference } from "convex/server";
import { readControl, readSuppressionVerdict } from "./control";
import { clearActiveAttemptIf } from "./seats";
import { refreshSuppressionIfStale } from "./suppression";
import {
  SENDING_SWEEP_AGE_MS,
  SENDING_STATE_FOR,
  budgetTimestampInvariant,
  campaignWindowFromDoc,
  evaluateStopRules,
  isMaybeSent,
  nextStepFor,
  seatDescriptorFromDoc,
  type SequenceDefinition,
  type StepId,
  transition,
  type EnrollmentState,
  verifyOutcome,
} from "./sequence";
import { type Disposition, type UnipileErrorCode } from "./errors";
import {
  loadConfigFromEnv,
  listChatMessages,
  sendInvitation,
  sendMessage,
  startChat,
  withdrawInvitation,
  type Message,
  type UnipileConfig,
  type UnipileResult,
} from "./unipile";
// WPU15c: the messages poll's own fold, so the pre-send refresh resolves a
// reply through the SAME store + detect path the hourly poll uses.
import { foldChatMessages } from "./poll";
import { DAY_MS, DEFAULT_CAMPAIGN_WINDOW, type CampaignWindow } from "./pacing";
// `FRESHNESS_REPLY_MS` is reconcile.ts's (WPU5) own exported constant —
// imported by VALUE, never redeclared here, so the 5-minute PRD §6.2
// budget this file's reply-state refresh enforces (review finding "no
// reply-state freshness gate at send time") can never drift from the
// budget reconcile.ts's own 30-minute poll pass already enforces on the
// SAME field. This is a value import of an already-public export, not an
// edit to reconcile.ts, and does not create a cycle (reconcile.ts imports
// nothing from send.ts).
import { FRESHNESS_REPLY_MS } from "./reconcile";
import { REASONS } from "./reasons";

export const SCHEDULE_DOWNSTREAM = true;

// See the FORWARD REFERENCES note above.
const ATTIO_MIRROR = makeFunctionReference<"action", { eventId: Id<"actionEvents"> }, null>("attio:mirror");
const SLACK_ALERT = makeFunctionReference<"action", { eventId: Id<"actionEvents">; kind: string }, null>("alerts:slack");

// SELF-REFERENCE into reconcile.ts (WPU5), same reason as ATTIO_MIRROR/
// SLACK_ALERT above and the SELF-REFERENCE note below: reconcile.ts's own
// `applyFreshness` mutation is the ONE writer of `enrollments.replyStateAsOf`
// (reconcile.ts's 30-minute poll pass calls it under this exact wire name);
// this file reuses it rather than forking a second writer of that field.
const APPLY_FRESHNESS_REF = makeFunctionReference<
  "mutation",
  {
    kind: "seat_health" | "reply_state";
    seatId: Id<"seats">;
    enrollmentId?: Id<"enrollments">;
    ok: boolean;
    asOf: number;
    unipileStatus?: string;
    isLocked?: boolean;
    now: number;
  },
  { patched: boolean; held: boolean; stop: string | null }
>("reconcile:applyFreshness");

// The two message steps that always carry an established chatId by the
// time they are due (successFieldsFor's "m1" case writes `chatId` onto the
// enrollment the moment m1 sends) — the only steps PRD §6.2's reply-state
// freshness budget can be checked against. `m1` itself fires FROM
// "connected", before any chat exists: there is no conversation a reply
// could have landed in yet, so it is deliberately excluded rather than
// gated on a `chatId` that is always absent (which would block m1 forever,
// not just when stale).
const REPLY_FRESHNESS_STEP_IDS: ReadonlySet<StepId> = new Set(["m2", "m3"]);

// SELF-REFERENCE (same reason as events.ts's PROCESS_REF, ops.ts's
// STATE/CLAIM/RELEASE/TICK, http.ts's RECEIVE_REF): `_generated/api.d.ts` is
// committed and lists only the modules that existed at its last
// regeneration — it has no `send` entry yet, and this unit may not
// regenerate it. `internal.send.*` is unusable until that regeneration
// happens; these three references carry the exact same wire name
// (`"send:load"`/`"send:beginSend"`/`"send:record"`) and become
// interchangeable with `internal.send.*` the moment it exists.
type Order = {
  eventId: Id<"actionEvents">;
  outcome: string;
  fence: number;
  attemptId: string | undefined;
  dryRun: boolean;
  seatId: Id<"seats">;
  unipileAccountId: string;
  personId: string | null;
  attioRecordId: string | null;
  stepId: string | null;
  providerId: string | null;
  chatId: string | null;
  invitationId: string | null;
  text: string | null;
  enrollmentId: Id<"enrollments"> | null;
  replyStateAsOf: number | null;
  orderAcceptedAt: number | null;
};

const LOAD_REF = makeFunctionReference<"query", { eventId: Id<"actionEvents">; now: number }, Order | null>("send:load");
const BEGIN_SEND_REF = makeFunctionReference<
  "mutation",
  { eventId: Id<"actionEvents">; attemptId: string; fence: number },
  { authorized: boolean; reason: string | null; detail: string | null; dryRun: boolean }
>("send:beginSend");
const RECORD_REF = makeFunctionReference<"mutation", Record<string, unknown>, unknown>("send:record");

const NINETY_DAYS_MS = 90 * DAY_MS;

// ---------------------------------------------------------------------------
// Shared context resolution — actionEvents/outbox carry only `actionKey`
// (`<campaignId>#<personId>#<stepId>`); this parses it back once the outbox
// row's own `stepId` field tells us where the two `#`-delimited halves
// split (campaignId/personId are never assumed to be free of "#", but this
// system's own ids never contain one).
// ---------------------------------------------------------------------------

function parseActionKey(actionKey: string, stepId: StepId): { campaignId: string; personId: string } | null {
  const suffix = `#${stepId}`;
  if (!actionKey.endsWith(suffix)) return null;
  const head = actionKey.slice(0, actionKey.length - suffix.length);
  const idx = head.indexOf("#");
  if (idx === -1) return null;
  return { campaignId: head.slice(0, idx), personId: head.slice(idx + 1) };
}

async function loadCampaignByCampaignId(ctx: MutationCtx | QueryCtx, campaignId: string): Promise<Doc<"campaigns"> | null> {
  return await ctx.db
    .query("campaigns")
    .withIndex("by_campaignId", (q) => q.eq("campaignId", campaignId))
    .unique();
}

/** Mirrors tick.ts's own synthetic-definition adapter (see its OPEN ISSUES
 * note) — kept as a second copy rather than a shared export because the two
 * files own separate concerns and this unit's guardrails name no shared
 * "sequence definition adapter" file. */
function definitionFromCampaign(campaign: Doc<"campaigns">): SequenceDefinition {
  return {
    id: campaign.campaignId,
    channel: "linkedin",
    variant: campaign.variant,
    seat: campaign.seatId as unknown as string,
    request: { maxChars: 300 },
    accept: { windowDays: 4, withdrawAfterDays: 21, lateAcceptResumes: false },
    steps: campaign.steps
      .filter((s): s is { stepId: "m1" | "m2" | "m3"; delayAfterDays: number } => s.stepId === "m1" || s.stepId === "m2" || s.stepId === "m3")
      .map((s) => ({ id: s.stepId, anchor: "on_accept" as const, delayBusinessDays: s.delayAfterDays, body: "" })),
    end: { noReplyGraceDays: 14 },
    variables: [],
  };
}

type Context = {
  seat: Doc<"seats">;
  outbox: Doc<"outbox"> | null;
  stepId: StepId | null;
  campaign: Doc<"campaigns"> | null;
  campaignWindow: CampaignWindow;
  enrollment: Doc<"enrollments"> | null;
};

async function resolveContext(ctx: MutationCtx | QueryCtx, event: Doc<"actionEvents">): Promise<Context | null> {
  const seat = await ctx.db.get("seats", event.seatId);
  if (!seat) return null;

  if (!event.actionKey) {
    return { seat, outbox: null, stepId: null, campaign: null, campaignWindow: DEFAULT_CAMPAIGN_WINDOW, enrollment: null };
  }

  const outbox = await ctx.db
    .query("outbox")
    .withIndex("by_actionKey", (q) => q.eq("actionKey", event.actionKey!))
    .unique();
  if (!outbox) {
    return { seat, outbox: null, stepId: null, campaign: null, campaignWindow: DEFAULT_CAMPAIGN_WINDOW, enrollment: null };
  }
  const stepId = outbox.stepId as StepId;
  const parsed = parseActionKey(event.actionKey, stepId);
  if (!parsed) {
    return { seat, outbox, stepId, campaign: null, campaignWindow: DEFAULT_CAMPAIGN_WINDOW, enrollment: null };
  }

  const campaign = await loadCampaignByCampaignId(ctx, parsed.campaignId);
  const campaignWindow = campaign ? campaignWindowFromDoc(campaign) : DEFAULT_CAMPAIGN_WINDOW;

  const candidates = await ctx.db
    .query("enrollments")
    .withIndex("by_personId_and_state", (q) => q.eq("personId", parsed.personId))
    .take(20);
  const enrollment = candidates.find((e) => e.campaignId === parsed.campaignId) ?? null;

  return { seat, outbox, stepId, campaign, campaignWindow, enrollment };
}

// ---------------------------------------------------------------------------
// load
// ---------------------------------------------------------------------------

const orderValidator = v.object({
  eventId: v.id("actionEvents"),
  outcome: v.string(),
  fence: v.number(),
  attemptId: v.optional(v.string()),
  dryRun: v.boolean(),
  seatId: v.id("seats"),
  unipileAccountId: v.string(),
  personId: v.union(v.string(), v.null()),
  attioRecordId: v.union(v.string(), v.null()),
  stepId: v.union(v.string(), v.null()),
  providerId: v.union(v.string(), v.null()),
  chatId: v.union(v.string(), v.null()),
  invitationId: v.union(v.string(), v.null()),
  text: v.union(v.string(), v.null()),
  enrollmentId: v.union(v.id("enrollments"), v.null()),
  replyStateAsOf: v.union(v.number(), v.null()),
  orderAcceptedAt: v.union(v.number(), v.null()),
});

export const load = internalQuery({
  args: { eventId: v.id("actionEvents"), now: v.number() },
  returns: v.union(orderValidator, v.null()),
  handler: async (ctx, args) => {
    const event = await ctx.db.get("actionEvents", args.eventId);
    if (!event) return null;
    const context = await resolveContext(ctx, event);
    if (!context) return null;
    const { seat, stepId, enrollment } = context;

    const control = await readControl(ctx, seat._id);
    const step = stepId
      ? enrollment?.steps.find((s) => s.stepId === stepId)
      : undefined;

    return {
      eventId: event._id,
      outcome: event.outcome,
      fence: event.fence,
      attemptId: event.attemptId,
      dryRun: control.dryRun,
      seatId: seat._id,
      unipileAccountId: seat.unipileAccountId,
      personId: enrollment?.personId ?? null,
      attioRecordId: enrollment?.attioRecordId ?? null,
      stepId: stepId,
      providerId: enrollment?.providerId ?? null,
      chatId: enrollment?.chatId ?? null,
      invitationId: enrollment?.invitationId ?? null,
      text: step?.text ?? null,
      enrollmentId: enrollment?._id ?? null,
      replyStateAsOf: enrollment?.replyStateAsOf ?? null,
      orderAcceptedAt: enrollment?.orderAcceptedAt ?? null,
    };
  },
});

// ---------------------------------------------------------------------------
// beginSend
// ---------------------------------------------------------------------------

async function releaseClaim(
  ctx: MutationCtx,
  input: { seat: Doc<"seats">; outbox: Doc<"outbox"> | null; enrollment: Doc<"enrollments"> | null; stepId: StepId | null; attemptId: string; now: number },
): Promise<void> {
  if (input.outbox) {
    // review finding "a begin_refused release can never be re-claimed":
    // nothing was ever attempted against Unipile on this path (beginSend
    // refused BEFORE the one fetch), so — exactly like record()'s own
    // dry-run branch below — this release must not spend the row's one
    // real retry. `disposition: "retry_once"` + `retriesUsed: 0` is what
    // lets `mayArmRetry` arm a re-claim the next time `evaluateStopRules`
    // independently passes this row again; leaving `disposition: undefined`
    // (the old behaviour) made `mayArmRetry` refuse forever, and tick.ts's
    // step 6 treats that refusal as a SLOT-level stop rather than a
    // continue — so the seat's oldest due row, which is exactly this one,
    // jammed the whole seat's queue permanently on a single transient
    // refusal (a pause, a stale suppression verdict, a seat-health blip).
    await ctx.db.patch("outbox", input.outbox._id, {
      state: "released",
      releasedAt: input.now,
      reason: "send:begin_refused",
      disposition: "retry_once",
      retriesUsed: 0,
      noRetry: input.outbox.noRetry,
    });
  }
  await clearActiveAttemptIf(ctx, { seatId: input.seat._id, attemptId: input.attemptId, at: input.now });
  if (input.enrollment && input.stepId) {
    // `write_ahead`'s own transition only fires FORWARD (pre-send ->
    // sending); reverting is that same map read backwards, so it is looked
    // up directly rather than replayed through `transition`. GUARDED,
    // exactly the way `sequence.transition`'s own "definitely_not_sent"
    // case guards it (`if (from !== SENDING_STATE_FOR[stepId]) return
    // null`): only revert when the row is STILL in the sending state THIS
    // attempt itself put it in. A reply (or any other terminal event) can
    // land between the reserve and this re-check and has already moved the
    // enrollment on — evaluateStopRules is what caught that and sent us
    // here, so blindly overwriting the state back to "planned"/etc. would
    // resurrect a sequence a reply already ended (review F2; round two
    // F9's sibling rule for the reserve side).
    if (input.enrollment.state === SENDING_STATE_FOR[input.stepId]) {
      await ctx.db.patch("enrollments", input.enrollment._id, { state: PRE_SEND_STATE[input.stepId], updatedAt: input.now });
    }
  }
}

const PRE_SEND_STATE: Record<StepId, EnrollmentState> = {
  invite: "planned",
  m1: "connected",
  m2: "m1_sent",
  m3: "m2_sent",
  withdraw: "accept_window_closed",
};

// Deterministic precedence for a reason that appears in more than one
// stage's closed list (today only outbox:seat_attempt_in_flight, which U4
// adds to SELECT_STOPS while ops.ts keeps it in SEND_STOPS — see
// reasons.ts's own comment at SELECT_STOPS for why that is not drift).
const STAGE_PRECEDENCE: readonly (keyof typeof REASONS)[] = ["record", "send", "sequence", "events", "govern", "select"];

/**
 * Files a ledger stop reason under the stage whose closed list actually
 * owns it (tools/CLAUDE.md's per-stage law), rather than under whichever
 * stage happened to write the row. When no stage's closed list contains
 * the reason — today exactly the two synthetic non-deliveries documented
 * in errors.ts:219-235 (`outbox:claim_never_sent` from
 * `classifyClaimNeverSent`, `send:not_dispatched` from
 * `UNIPILE_NETWORK_TABLE.connection_failed`) — the vocabulary stays closed
 * by filing it as `send:rejected` with the original string preserved in
 * `detail` (schema.ts's stop shape allows free-text `detail`). Never
 * throws: `record` writing down a fact must not be able to crash on a
 * reason string it doesn't recognise.
 */
export function stageForReason(reason: string): { stage: string; reason: string; detail?: string } {
  for (const stage of STAGE_PRECEDENCE) {
    const closedList = REASONS[stage] as readonly string[];
    if (closedList.includes(reason)) return { stage, reason };
  }
  return { stage: "send", reason: "send:rejected", detail: reason };
}

type LedgerStop = { id: string; reason: string; detail?: string };

function stopsForRun(eventId: Id<"actionEvents">, stop: string | null, defaultStage: string): { stageName: string; stops: LedgerStop[] } {
  if (stop === null) return { stageName: defaultStage, stops: [] };
  const mapped = stageForReason(stop);
  const entry: LedgerStop = mapped.detail !== undefined ? { id: String(eventId), reason: mapped.reason, detail: mapped.detail } : { id: String(eventId), reason: mapped.reason };
  return { stageName: mapped.stage, stops: [entry] };
}

async function writeSendRun(
  ctx: MutationCtx,
  input: { eventId: Id<"actionEvents">; seatId: Id<"seats">; attemptId: string; now: number; stop: string | null },
): Promise<void> {
  const passed = input.stop === null ? 1 : 0;
  const { stageName, stops } = stopsForRun(input.eventId, input.stop, "send");
  await ctx.db.insert("runs", {
    runId: `send:${input.eventId}:${input.attemptId}`,
    kind: "send",
    seatId: input.seatId,
    startedAt: input.now,
    endedAt: input.now,
    stages: [{ name: stageName, arrived: 1, passed, stops, flags: [], seconds: 0 }],
    applied: passed === 1,
    balanced: true,
    expiresAt: input.now + NINETY_DAYS_MS,
  });
}

/**
 * `record`'s own balanced ledger row (WPU4f item 1/CHANGE 3) — modelled on
 * `writeSendRun` but with `kind: "record"` (NEVER "send": sendpath.test.ts
 * (a) finds the beginSend row by `kind === "send"` and (e) asserts exactly
 * two such rows; a "record" kind here would corrupt both). `applied`
 * reflects whether THIS record call actually delivered (`outcome ===
 * "sent"`), independent of `record`'s own return value of the same name
 * (mode "current"/"retired" both "apply" the fact in that sense; this
 * field answers a narrower question — did the send happen).
 */
async function writeRecordRun(
  ctx: MutationCtx,
  input: { eventId: Id<"actionEvents">; seatId: Id<"seats">; attemptId: string; now: number; stop: string | null; applied: boolean },
): Promise<void> {
  const passed = input.stop === null ? 1 : 0;
  const { stageName, stops } = stopsForRun(input.eventId, input.stop, "record");
  await ctx.db.insert("runs", {
    runId: `record:${input.eventId}:${input.attemptId}`,
    kind: "record",
    seatId: input.seatId,
    startedAt: input.now,
    endedAt: input.now,
    stages: [{ name: stageName, arrived: 1, passed, stops, flags: [], seconds: 0 }],
    applied: input.applied,
    balanced: true,
    expiresAt: input.now + NINETY_DAYS_MS,
  });
}

export const beginSend = internalMutation({
  args: { eventId: v.id("actionEvents"), attemptId: v.string(), fence: v.number() },
  returns: v.object({
    authorized: v.boolean(),
    reason: v.union(v.string(), v.null()),
    detail: v.union(v.string(), v.null()),
    dryRun: v.boolean(),
  }),
  handler: async (ctx, args) => {
    const now = Date.now();
    const event = await ctx.db.get("actionEvents", args.eventId);
    if (!event) return { authorized: false, reason: "send:begin_refused", detail: "event_missing", dryRun: false };

    const context = await resolveContext(ctx, event);
    if (!context) return { authorized: false, reason: "send:begin_refused", detail: "seat_missing", dryRun: false };
    const { seat, outbox, stepId, campaign, campaignWindow, enrollment } = context;

    // Identity/fencing — not a stop rule, a lane-ownership fact.
    if (seat.activeAttemptId !== args.attemptId || seat.fence !== args.fence) {
      await writeSendRun(ctx, { eventId: event._id, seatId: seat._id, attemptId: args.attemptId, now, stop: "send:begin_refused" });
      return { authorized: false, reason: "send:begin_refused", detail: "attempt_or_fence_mismatch", dryRun: false };
    }

    const control = await readControl(ctx, seat._id);

    // Dry run gets its own non-destructive branch: nothing is released, the
    // reserve stands exactly as it is, and `record` finishes the row as a
    // simulated send (see the module's OPEN ISSUES note).
    if (control.dryRun && !control.globalPaused && !control.seatPaused) {
      return { authorized: false, reason: null, detail: "dry_run", dryRun: true };
    }

    if (!enrollment || !stepId) {
      await releaseClaim(ctx, { seat, outbox, enrollment, stepId, attemptId: args.attemptId, now });
      await writeSendRun(ctx, { eventId: event._id, seatId: seat._id, attemptId: args.attemptId, now, stop: "send:begin_refused" });
      return { authorized: false, reason: "send:begin_refused", detail: "no_enrollment", dryRun: false };
    }

    const suppression = await readSuppressionVerdict(ctx, enrollment.personId, now);

    // review finding "no reply-state freshness gate at send time" (PRD
    // §6.2, review F6, gate condition 1). Read fresh off THIS enrollment
    // doc, exactly the way `suppression` above is re-read fresh rather than
    // trusted from `order` — `run()`'s inline refresh (step 3b) already ran
    // by the time this mutation is called and, on success, patched
    // `replyStateAsOf` through reconcile.ts's `applyFreshness`; this is the
    // re-check that actually enforces the budget against whatever that call
    // left behind. Only m2/m3 carry an established chatId to have a reply
    // land in (see `REPLY_FRESHNESS_STEP_IDS`'s own comment) — every other
    // step passes `hold: null` and is unaffected.
    let replyFreshnessHold: null | "sequence:reply_state_stale" = null;
    if (REPLY_FRESHNESS_STEP_IDS.has(stepId)) {
      const asOf = enrollment.replyStateAsOf;
      if (asOf === undefined || now - asOf > FRESHNESS_REPLY_MS) {
        replyFreshnessHold = "sequence:reply_state_stale";
      }
    }

    const stop = evaluateStopRules({
      nowMs: now,
      enrollment,
      seat,
      control: { globalPaused: control.globalPaused, seatPaused: control.seatPaused, dryRun: control.dryRun, mayCause: control.mayCause },
      suppression: { hold: suppression.hold },
      replyFreshness: { hold: replyFreshnessHold },
      campaign: campaign ? { live: campaign.live, window: campaignWindow } : null,
      seatDescriptor: seatDescriptorFromDoc(seat),
      outbox: outbox ? { state: outbox.state, noRetry: outbox.noRetry } : null,
      stepId,
    });

    if (!stop.pass) {
      await releaseClaim(ctx, { seat, outbox, enrollment, stepId, attemptId: args.attemptId, now });
      await writeSendRun(ctx, { eventId: event._id, seatId: seat._id, attemptId: args.attemptId, now, stop: stop.reason });
      return { authorized: false, reason: "send:begin_refused", detail: stop.reason, dryRun: false };
    }

    // All pass: commit claimed -> sending and re-anchor chargeAt to THIS
    // commit instant, forward only.
    if (outbox) {
      await ctx.db.patch("outbox", outbox._id, { state: "sending", sendingAt: now });
    }
    await ctx.db.patch("actionEvents", event._id, { chargeAt: now, chargeBasis: "begin_send" });
    const patched = await ctx.db.get("actionEvents", event._id);
    if (patched) budgetTimestampInvariant(patched);

    await writeSendRun(ctx, { eventId: event._id, seatId: seat._id, attemptId: args.attemptId, now, stop: null });
    return { authorized: true, reason: null, detail: null, dryRun: false };
  },
});

// ---------------------------------------------------------------------------
// run — the action. Six steps, nothing checked between 2 and 4.
// ---------------------------------------------------------------------------

type RecordCallArgs = {
  outcome: "sent" | "indeterminate" | "failed";
  externalId?: string;
  chatId?: string;
  providerSentAt?: number;
  errorType?: string;
  reason?: string;
  delivered?: "no" | "yes" | "unknown";
  disposition?: string;
  usagePct?: number;
};

async function performOneFetch(
  order: NonNullable<Awaited<ReturnType<typeof loadOrder>>>,
): Promise<RecordCallArgs> {
  const cfg = loadConfigFromEnv(order.unipileAccountId);
  let result: UnipileResult<{ invitationId: string } | { withdrawn: true } | { chatId: string | null; messageId: string | null } | { messageId: string | null }>;

  if (order.stepId === "invite") {
    const message = order.text && order.text.length > 0 ? order.text : undefined;
    result = await sendInvitation(cfg, { userId: order.providerId!, message });
  } else if (order.stepId === "m1") {
    result = await startChat(cfg, { userIds: [order.providerId!], text: order.text ?? "" });
  } else if (order.stepId === "m2" || order.stepId === "m3") {
    result = await sendMessage(cfg, { chatId: order.chatId!, text: order.text ?? "" });
  } else {
    result = await withdrawInvitation(cfg, { requestId: order.invitationId! });
  }

  if (result.ok) {
    if (order.stepId === "invite") {
      const data = result.data as { invitationId: string };
      return { outcome: "sent", externalId: data.invitationId };
    }
    if (order.stepId === "withdraw") {
      return { outcome: "sent" };
    }
    if (order.stepId === "m1") {
      const data = result.data as { chatId: string | null; messageId: string | null };
      return { outcome: "sent", externalId: data.messageId ?? undefined, chatId: data.chatId ?? undefined };
    }
    const data = result.data as { messageId: string | null };
    return { outcome: "sent", externalId: data.messageId ?? undefined };
  }

  const c = result.error;
  // review finding "uncertain provider outcomes are recorded as failed":
  // certainty and disposition are two fields (round two F3) and must never
  // collapse into one. `isIndeterminateSend` is a NARROWER, separate
  // concept — reconcile.ts's own "does this enter the verify-before-retry
  // polling recipe" gate — and gating THIS outcome on it let every other
  // delivered:"unknown" code (internal_error/500, provider_server_error/
  // 502-503, proxy_error, an unmatched 422, a dropped connection) fall
  // through to "failed" below even though the write may already have
  // landed. Route on `delivered` itself: "unknown" always means
  // "indeterminate" here, so record() keeps the seat's lane blocked and
  // keeps the attempt charged (I6/F1, F3) instead of freeing the lane and
  // dropping the charge for a send whose outcome nobody actually knows.
  if (c.delivered === "unknown") {
    return { outcome: "indeterminate", errorType: c.code, reason: c.reason, delivered: "unknown", disposition: c.disposition };
  }
  // delivered === "no": certainly not delivered. Built from
  // sequence.verifyOutcome on the UnipileFail, per the unit brief.
  const verified = verifyOutcome({ kind: "certainly_not_delivered", classification: c });
  if (verified.action === "apply_disposition") {
    return { outcome: "failed", errorType: c.code, reason: verified.reason, delivered: verified.delivered, disposition: verified.disposition };
  }
  // verifyOutcome never returns "promote_sent" or "needs_human" for a
  // "certainly_not_delivered" input (see its own body) — this branch is
  // unreachable in practice; kept for exhaustiveness rather than an
  // unchecked cast.
  return { outcome: "failed", errorType: c.code, reason: c.reason, delivered: c.delivered, disposition: c.disposition };
}

async function loadOrder(ctx: ActionCtx, eventId: Id<"actionEvents">, now: number) {
  return await ctx.runQuery(LOAD_REF, { eventId, now });
}

/** WPU15c: the pre-send conversation read. A page of 20 covers any real
 * sequence conversation (m1, a reply or two); the cap bounds a runaway
 * chat, and running out of pages before reaching the known point holds. */
const REPLY_REFRESH_PAGE_LIMIT = 20;
const REPLY_REFRESH_PAGE_CAP = 5;

/**
 * Reads one conversation newest page first (the order reconcile.ts's
 * `findOutboundMatchInChat` already relies on), paging only while a page is
 * full and every message on it is still newer than `sinceMs`. Returns every
 * message read, or `null` when a page failed or the cap ran out before the
 * read reached `sinceMs` or the start of the chat: an incomplete read is not
 * an observation (PRD §6.2, "an incomplete snapshot is unknown").
 */
async function readConversationSince(cfg: UnipileConfig, chatId: string, sinceMs: number): Promise<Message[] | null> {
  const messages: Message[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < REPLY_REFRESH_PAGE_CAP; page++) {
    const res = await listChatMessages(cfg, { chatId, limit: REPLY_REFRESH_PAGE_LIMIT, cursor });
    if (!res.ok) return null;
    messages.push(...res.data.items);
    const reachedKnown = res.data.items.some((m) => m.timestamp !== undefined && Date.parse(m.timestamp) <= sinceMs);
    if (reachedKnown || res.data.items.length < REPLY_REFRESH_PAGE_LIMIT || res.data.cursor === null) return messages;
    cursor = res.data.cursor;
  }
  return null;
}

/**
 * THE REPLY-STATE FRESHNESS REFRESH (PRD §6.2, review F6, gate condition 1:
 * "beginSend authorised a follow-up on an hour-old reply observation",
 * decisions.md 2026-09-18 18:07). `run()` awaits this between the jitter
 * and `beginSend`, same shape as `refreshSuppressionIfStale`: an inline
 * action-side helper, never a scheduled job, so it spends none of PRD
 * §3.6's eight concurrency slots.
 *
 *   1. Inside budget already (`replyStateAsOf` within `FRESHNESS_REPLY_MS`
 *      of now) skips the network call entirely.
 *   2. Otherwise it READS the conversation back to the enrollment's start
 *      (`knownSince`, its `orderAcceptedAt`: nothing older can be a reply to
 *      this sequence) and folds every message it read through poll.ts's
 *      `foldChatMessages`, the hourly poll's own store + detect path
 *      (WPU15c). A prospect's reply is stored and `resolveReply` stops the
 *      enrollment right here, so `beginSend` refuses `sequence:replied`;
 *      our own messages are attributed ours and stop nothing; what is
 *      already stored and settled is skipped (idempotent, no double stop or
 *      mirror). Before WPU15c this made one limit-1 read, kept only
 *      `res.ok` and stamped fresh, so a reply waited for the hourly poll.
 *   3. ONLY a complete read that folded cleanly is `ok`. The result goes
 *      through reconcile.ts's `applyFreshness` (`kind: "reply_state"`), the
 *      one writer of `replyStateAsOf`; `ok:false` writes nothing, so the
 *      clock stays stale and `beginSend` holds the step
 *      (`sequence:reply_state_stale`), late, never sent on unfresh evidence.
 *   4. A thrown read or fold fails closed to `ok:false`.
 */
async function refreshReplyStateIfStale(
  ctx: ActionCtx,
  args: {
    enrollmentId: Id<"enrollments">;
    seatId: Id<"seats">;
    eventId: Id<"actionEvents">;
    chatId: string;
    unipileAccountId: string;
    replyStateAsOf: number | null;
    knownSince: number;
    nowMs: number;
  },
): Promise<void> {
  if (args.replyStateAsOf !== null && args.nowMs - args.replyStateAsOf <= FRESHNESS_REPLY_MS) {
    return;
  }
  const cfg = loadConfigFromEnv(args.unipileAccountId);
  let ok = false;
  try {
    const messages = await readConversationSince(cfg, args.chatId, args.knownSince);
    if (messages !== null) {
      // `eventId` is the send attempt this read belongs to; applyMessages
      // takes the governing event but writes nothing to it.
      await foldChatMessages(ctx, {
        seatId: args.seatId,
        eventId: args.eventId,
        chatId: args.chatId,
        messages,
        cutoff: args.knownSince,
        now: args.nowMs,
        enrollmentId: args.enrollmentId,
      });
      ok = true;
    }
  } catch {
    ok = false;
  }
  await ctx.runMutation(APPLY_FRESHNESS_REF, {
    kind: "reply_state",
    seatId: args.seatId,
    enrollmentId: args.enrollmentId,
    ok,
    asOf: args.nowMs,
    now: args.nowMs,
  });
}

export const run = internalAction({
  args: { eventId: v.id("actionEvents"), attemptId: v.string(), fence: v.number() },
  returns: v.null(),
  handler: async (ctx, args) => {
    // 1. load. Return immediately when the event is not reserved, when
    // order.fence !== fence, or when order.attemptId !== attemptId —
    // re-entry or a zombie.
    const order = await loadOrder(ctx, args.eventId, Date.now());
    if (!order) return null;
    if (order.outcome !== "reserved") return null;
    if (order.fence !== args.fence) return null;
    if (order.attemptId !== args.attemptId) return null;

    // 2. JITTER: 400 to 1500 ms. NOTHING is checked here and nothing may
    // be, because the world can change inside it; that is precisely why
    // steps 3 and 4 exist.
    await new Promise<void>((resolve) => setTimeout(resolve, 400 + Math.floor(Math.random() * 1101)));

    // 3. THE SUPPRESSION REFRESH — an inline helper call, never
    // ctx.scheduler/ctx.runAction, so it spends none of the eight
    // concurrency slots. Skipped only on a dry run. Never branched on: a
    // failure writes lastRefreshError and step 4 refuses on its own.
    if (!order.dryRun && order.personId && order.attioRecordId) {
      await refreshSuppressionIfStale(ctx, { personId: order.personId, attioRecordId: order.attioRecordId, nowMs: Date.now() });
    }

    // 3b. THE REPLY-STATE FRESHNESS REFRESH — see refreshReplyStateIfStale's
    // own doc comment. Skipped on a dry run (nothing is about to be sent),
    // for a non-message step, and for a null chatId (m1 has none yet — see
    // REPLY_FRESHNESS_STEP_IDS). Never branched on here either: a failed
    // refresh writes nothing and beginSend's own re-check refuses on its
    // own, same pattern as the suppression refresh just above.
    if (
      !order.dryRun &&
      order.enrollmentId &&
      order.chatId &&
      order.orderAcceptedAt !== null &&
      order.stepId !== null &&
      REPLY_FRESHNESS_STEP_IDS.has(order.stepId as StepId)
    ) {
      await refreshReplyStateIfStale(ctx, {
        enrollmentId: order.enrollmentId,
        seatId: order.seatId,
        eventId: args.eventId,
        chatId: order.chatId,
        unipileAccountId: order.unipileAccountId,
        replyStateAsOf: order.replyStateAsOf,
        knownSince: order.orderAcceptedAt,
        nowMs: Date.now(),
      });
    }

    // 4. beginSend.
    const gate = await ctx.runMutation(BEGIN_SEND_REF, { eventId: args.eventId, attemptId: args.attemptId, fence: args.fence });
    if (!gate.authorized) {
      if (gate.dryRun) {
        await ctx.runMutation(RECORD_REF, { eventId: args.eventId, attemptId: args.attemptId, fence: args.fence, outcome: "dry_run" });
      } else {
        await ctx.runMutation(RECORD_REF, {
          eventId: args.eventId,
          attemptId: args.attemptId,
          fence: args.fence,
          outcome: "failed",
          reason: "send:begin_refused",
          delivered: "no",
          disposition: "defer",
        });
      }
      return null;
    }

    // 5. THE ONE FETCH, at most once, never retried by Convex.
    let outcomeArgs: RecordCallArgs;
    try {
      outcomeArgs = await performOneFetch(order);
    } catch {
      // Same certainty/disposition rule as performOneFetch above: a thrown
      // fetch is delivered:"unknown" (the write may have reached the wire
      // before the connection died), so this is "indeterminate", never
      // "failed" — a "failed" outcome here would free the seat's lane and
      // drop the charge for a send whose outcome nobody actually knows.
      outcomeArgs = { outcome: "indeterminate", errorType: "connection_dropped", reason: "send:rejected", delivered: "unknown", disposition: "needs_human" };
    }

    // 6. record.
    await ctx.runMutation(RECORD_REF, {
      eventId: args.eventId,
      attemptId: args.attemptId,
      fence: args.fence,
      ...outcomeArgs,
    });
    if (outcomeArgs.disposition === "halt_seat") {
      await ctx.runMutation(internal.control.haltFromSend, {
        seatId: order.seatId,
        code: outcomeArgs.errorType ?? "unknown",
        detail: outcomeArgs.reason,
        by: "send:run",
      });
    }
    return null;
  },
});

// ---------------------------------------------------------------------------
// record — idempotent and fenced. Runs while paused.
// ---------------------------------------------------------------------------

export const record = internalMutation({
  args: {
    eventId: v.id("actionEvents"),
    attemptId: v.string(),
    fence: v.number(),
    outcome: v.union(v.literal("sent"), v.literal("indeterminate"), v.literal("failed"), v.literal("dry_run")),
    externalId: v.optional(v.string()),
    chatId: v.optional(v.string()),
    providerSentAt: v.optional(v.number()),
    observedSendAt: v.optional(v.number()),
    errorType: v.optional(v.string()),
    delivered: v.optional(v.union(v.literal("no"), v.literal("yes"), v.literal("unknown"))),
    disposition: v.optional(v.string()),
    reason: v.optional(v.string()),
    usagePct: v.optional(v.number()),
    source: v.optional(v.union(v.literal("send"), v.literal("reconciler"), v.literal("human"))),
  },
  returns: v.object({
    applied: v.boolean(),
    mode: v.union(v.literal("current"), v.literal("retired"), v.literal("noop")),
    laneCleared: v.boolean(),
    enrollmentAdvanced: v.boolean(),
    stop: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args) => {
    const now = Date.now();
    const event = await ctx.db.get("actionEvents", args.eventId);
    if (!event) return { applied: false, mode: "noop" as const, laneCleared: false, enrollmentAdvanced: false, stop: null };

    // noop: already resolved (a second call), or a stale fence naming a row
    // these arguments do not own.
    if (event.resolvedAt !== undefined) {
      return { applied: false, mode: "noop" as const, laneCleared: false, enrollmentAdvanced: false, stop: null };
    }
    if (event.fence !== args.fence) {
      return { applied: false, mode: "noop" as const, laneCleared: false, enrollmentAdvanced: false, stop: null };
    }

    const seat = await ctx.db.get("seats", event.seatId);
    if (!seat) throw new Error(`send.record: unknown seat ${event.seatId}`);

    // THE ZOMBIE GUARD checks the SEAT's current attempt, not this event's
    // own fence against its own argument (round two F9).
    const retired = seat.activeAttemptId !== args.attemptId;

    const context = await resolveContext(ctx, event);
    const stepId = context?.stepId ?? null;
    const enrollment = context?.enrollment ?? null;
    const campaign = context?.campaign ?? null;
    const campaignWindow = context?.campaignWindow ?? DEFAULT_CAMPAIGN_WINDOW;
    const outbox = context?.outbox ?? null;

    // review findings "record() does not itself enforce 'an unknown
    // delivery never clears the lane'" and "an indeterminate record sets
    // resolvedAt": `args.delivered === "unknown"` paired with
    // outcome:"failed" means EXACTLY the same thing as outcome:"indeterminate"
    // everywhere below — nobody actually knows whether the write landed,
    // regardless of what string the caller put in `args.outcome`. The
    // translation performOneFetch already does (delivered:"unknown" ->
    // outcome:"indeterminate") covers the send.run path; `record` is also a
    // public internalMutation reachable from the reconciler and from human
    // control verbs, so the invariant belongs here too, not only in that
    // one caller (round two F1/F3; decisions.md 2026-09-18 18:07 gate 3).
    const isIndeterminate = args.outcome === "indeterminate" || (args.outcome === "failed" && args.delivered === "unknown");

    // The record-stage ledger row's own stop (WPU4f item 1/CHANGE 3): the
    // caller's own free-text reason, or null when this record call carries
    // none (a dry_run with no reason, or a plain "sent" outcome). Computed
    // once, used at every applied exit below — never on the three noop
    // early-returns above, which arrived nowhere near the record stage.
    const recordStop = args.reason ?? null;

    // Re-anchor chargeAt forward to the trusted send time: the provider's
    // own timestamp if given, else the commit instant beginSend already
    // anchored (chargeBasis "begin_send"), else the observation time.
    let chargeAt = event.chargeAt;
    let chargeBasis: "reserved" | "begin_send" | "provider_timestamp" | "observed" = event.chargeBasis;
    if (args.outcome === "sent" || args.outcome === "dry_run") {
      if (args.providerSentAt !== undefined) {
        chargeAt = args.providerSentAt;
        chargeBasis = "provider_timestamp";
      } else if (event.chargeBasis === "begin_send") {
        chargeBasis = "begin_send"; // already anchored to the commit instant
      } else if (args.observedSendAt !== undefined) {
        chargeAt = args.observedSendAt;
        chargeBasis = "observed";
      } else {
        chargeAt = now;
        chargeBasis = "observed";
      }
    }
    if (chargeAt < event.chargeAt) chargeAt = event.chargeAt; // forward only, defensive

    // Always-writable facts, for BOTH "current" and "retired" (round two F9).
    // `resolvedAt` STAYS ABSENT on an indeterminate outcome — the same
    // invariant reconcile.ts's own sweep documents for this exact field
    // ("the row never ages out of a window") and sweepMaybeSent below keeps
    // — so an indeterminate row stays pinned in every rolling budget window
    // until a human resolves it, instead of quietly aging out (review
    // finding "an indeterminate record sets resolvedAt").
    await ctx.db.patch("actionEvents", event._id, {
      outcome: args.outcome,
      externalId: args.externalId,
      errorType: args.errorType,
      usagePct: args.usagePct,
      completedAt: now,
      resolvedAt: isIndeterminate ? undefined : now,
      chargeAt,
      chargeBasis,
    });

    // `beginSend`'s own refusal path (PRD §3.4) already released this row
    // CLEANLY — state "released", `reason: "send:begin_refused"`,
    // `disposition` unset — before `record` is ever called for that same
    // failure; the outcome:"failed"/disposition:"defer" call `run()` makes
    // right afterward exists to close out the ACTIONEVENT, not to re-decide
    // an outbox row `beginSend` already finished. So an already-`released`
    // row is left exactly as `beginSend` left it — only a row still
    // `claimed`/`sending` (the ONE-FETCH path's own outcome) gets its state
    // decided here.
    if (outbox && outbox.state !== "released") {
      if (args.outcome === "dry_run") {
        // A dry run NEVER touched the network — PRD §2.4 layer 3: "only the
        // network write is skipped". Marking this row "sent" would trip
        // invariant I13 ("a step with a sent row is never attempted again,
        // full stop") for a step that was never really attempted, burning
        // it forever. Release the claim back exactly the way a `retry_once`
        // disposition would (review finding "a dry run is recorded as a
        // real send") — `retriesUsed` reset to 0 so the rehearsal never
        // spends the one real retry a later genuine failure is owed.
        await ctx.db.patch("outbox", outbox._id, {
          state: "released",
          releasedAt: now,
          sendingAt: undefined,
          sentAt: undefined,
          providerId: undefined,
          errorType: undefined,
          reason: "control:dry_run",
          disposition: "retry_once",
          delivered: undefined,
          usagePct: args.usagePct,
          retriesUsed: 0,
          noRetry: outbox.noRetry,
        });
      } else {
        const outboxState =
          args.outcome === "sent"
            ? "sent"
            : isIndeterminate
              ? "needs_human"
              : args.disposition === "retry_once"
                ? "released"
                : args.disposition === "halt_seat" || args.disposition === "halt_campaign"
                  ? "needs_human"
                  : "needs_human";
        await ctx.db.patch("outbox", outbox._id, {
          state: outboxState,
          sentAt: args.outcome === "sent" ? now : undefined,
          releasedAt: outboxState === "released" ? now : undefined,
          providerId: args.externalId,
          errorType: args.errorType,
          reason: args.reason,
          disposition: args.disposition,
          delivered: args.delivered,
          usagePct: args.usagePct,
          noRetry: args.disposition !== undefined && args.disposition !== "retry_once" ? true : outbox.noRetry,
        });
      }
    }

    // A `rate_limit`/`provider_429`-class penalty: a SECOND actionEvents row
    // at cost 5, counted separately from the send itself.
    if (args.reason === "send:api_429" || args.reason === "send:provider_429") {
      await ctx.db.insert("actionEvents", {
        seatId: seat._id,
        actionType: event.actionType,
        reservedAt: now,
        chargeAt: now,
        chargeBasis: "observed",
        resolvedAt: now,
        completedAt: now,
        source: "penalty",
        cost: 5,
        outcome: "failed",
        fence: seat.fence,
      });
      if (SCHEDULE_DOWNSTREAM) {
        await ctx.scheduler.runAfter(0, SLACK_ALERT, { eventId: event._id, kind: "penalty" });
      }
    }

    if (SCHEDULE_DOWNSTREAM) {
      if (args.outcome === "sent") {
        await ctx.scheduler.runAfter(0, ATTIO_MIRROR, { eventId: event._id });
      } else if (isIndeterminate) {
        await ctx.scheduler.runAfter(0, SLACK_ALERT, { eventId: event._id, kind: "indeterminate" });
      }
    }

    // halt_campaign (PRD §5.5/§5.6): a hard, campaign-scoped provider
    // rejection (bad copy, an oversized note, a malformed request) — the
    // fault is the campaign's own content or shape, not this seat and not
    // this one enrollment. Pause the campaign's OWN `live` flag in THIS
    // SAME mutation (gate condition 2) rather than a second call or a
    // control.ts route (that module owns only seat-scope halts): the very
    // next `beginSend` for ANY other enrollment on this campaign re-runs
    // `evaluateStopRules`' rule 9 ("campaign missing or not live") and
    // refuses `sequence:copy_invalid` before ever reaching Unipile again.
    // Deliberately NOT gated on `retired` — `campaigns.live` is not one of
    // the four writes round two F9 reserves for a "current" attempt
    // (`seats.activeAttemptId`, `enrollments.state`, `nextDueAt`, a
    // schedule); a zombie attempt's own provider evidence about the
    // campaign's content is exactly as real as a current one's, and
    // withholding the pause until some later "current" attempt happens to
    // hit the same broken campaign would keep sending broken content in
    // the meantime.
    if (args.outcome === "failed" && args.disposition === "halt_campaign" && campaign && campaign.live) {
      await ctx.db.patch("campaigns", campaign._id, { live: false, updatedAt: now, updatedBy: "send:halt_campaign" });
    }

    if (retired) {
      // A retired attempt may write the FACT above; it may NEVER clear the
      // lane, advance the enrollment, patch nextDueAt or schedule a
      // follow-up transition (round two F9). It still gets its own
      // record-stage ledger row — the fact WAS written down.
      await writeRecordRun(ctx, { eventId: event._id, seatId: event.seatId, attemptId: args.attemptId, now, stop: recordStop, applied: args.outcome === "sent" });
      return { applied: true, mode: "retired" as const, laneCleared: false, enrollmentAdvanced: false, stop: null };
    }

    // "current": the full effect.
    if (isIndeterminate) {
      // THE SEAT STAYS BLOCKED — no lane clear, no timeout releases it.
      await ctx.db.patch("seats", seat._id, { activeAttemptState: "uncertain" });
      if (enrollment && stepId) {
        const t = transition(enrollment.state, { kind: "indeterminate", stepId });
        if (t) {
          // review finding "dead enrollments keep their nextDueAt, silting
          // up the select scan": `t.to` here is always
          // "invite_indeterminate" or "needs_human" — neither is a state
          // `sequence.nextStepFor`'s switch computes anything for (its
          // `default` case), so a nextDueAt left over from the due step
          // that just failed would sit at the head of
          // `by_seat_and_nextDueAt` forever, always the oldest, silting up
          // every future tick's 50-row scan for no reason. Clear it here —
          // a human resolving this row (needs_human) or accept detection
          // resuming it (out of this unit's scope) is what gives it a due
          // date again.
          await ctx.db.patch("enrollments", enrollment._id, {
            state: t.to,
            indeterminateStep: stepId,
            indeterminateSince: now,
            stopReason: t.stopReason ?? undefined,
            updatedAt: now,
            nextStepId: undefined,
            nextDueAt: undefined,
          });
        }
      }
      await writeRecordRun(ctx, { eventId: event._id, seatId: event.seatId, attemptId: args.attemptId, now, stop: recordStop, applied: args.outcome === "sent" });
      return { applied: true, mode: "current" as const, laneCleared: false, enrollmentAdvanced: true, stop: null };
    }

    // sent, dry_run, or failed: clear the lane and patch lastWriteAt — the
    // COMPLETED write, never lastReserveAt.
    const cleared = await clearActiveAttemptIf(ctx, { seatId: seat._id, attemptId: args.attemptId, at: now });
    await ctx.db.patch("seats", seat._id, { lastWriteAt: now });

    let enrollmentAdvanced = false;
    if (enrollment && stepId) {
      if (args.outcome === "dry_run") {
        // Nothing was sent — revert to exactly the state this attempt
        // started from, the same target `beginSend`'s own `releaseClaim`
        // reverts to for every OTHER refusal, so a real attempt can still
        // happen once dry run is off (review finding "a dry run is
        // recorded as a real send"). `nextStepId`/`nextDueAt` are left
        // untouched: this row's due-queue place was never given up.
        //
        // GUARDED exactly the way `releaseClaim` guards this same revert
        // (send.ts's own comment there): only when the row is STILL in the
        // sending state THIS attempt itself put it in. A reply (or any
        // other terminal stop rule) can land between the reserve and this
        // dry-run record and has already moved the enrollment on —
        // reverting unconditionally would resurrect a sequence a reply
        // already ended, since the reverted state is non-terminal and
        // clears `isTerminal`'s own check on the next tick (review finding
        // "record()'s dry_run branch resurrects a stopped enrollment").
        if (enrollment.state === SENDING_STATE_FOR[stepId]) {
          await ctx.db.patch("enrollments", enrollment._id, {
            state: PRE_SEND_STATE[stepId],
            stateSince: now,
            updatedAt: now,
          });
          enrollmentAdvanced = true;
        }
      } else if (args.outcome === "sent") {
        const t = transition(enrollment.state, { kind: "sent", stepId });
        if (t) {
          const stepFields = successFieldsFor(stepId, args, now);
          const updated: Doc<"enrollments"> = { ...enrollment, ...stepFields, state: t.to };
          const patch: Record<string, unknown> = {
            ...stepFields,
            state: t.to,
            stateSince: now,
            updatedAt: now,
            stopReason: t.stopReason ?? undefined,
          };
          if (t.terminal) {
            patch.terminalOutcome = t.attioOutcome ?? undefined;
            patch.terminalReason = t.stopReason ?? undefined;
            patch.endedAt = now;
            patch.nextStepId = undefined;
            patch.nextDueAt = undefined;
          } else if (campaign) {
            const definition = definitionFromCampaign(campaign);
            const next = nextStepFor({
              enrollment: updated,
              definition,
              nowMs: now,
              seat: seatDescriptorFromDoc(seat),
              recipientZone: updated.recipientTimezone,
              campaignWindow,
              rng: Math.random,
            });
            if (next.stepId !== null) {
              patch.nextStepId = next.stepId;
              patch.nextDueAt = next.dueAt;
              if (next.stepId === "withdraw") patch.withdrawDueAt = next.dueAt;
            } else {
              patch.nextStepId = undefined;
              patch.nextDueAt = undefined;
            }
          } else {
            patch.nextStepId = undefined;
            patch.nextDueAt = undefined;
          }
          await ctx.db.patch("enrollments", enrollment._id, patch);
          enrollmentAdvanced = true;
        }
      } else {
        // failed. `halt_seat` and `needs_human` are not modelled inside
        // sequence.transition's own "definitely_not_sent" switch (its
        // generic fallback there is "revert to pre-send, keep the row's
        // place", which is the retry_once/defer/halt_campaign/terminate_step
        // behaviour, not these two) — handled explicitly here instead, per
        // PRD §5.5/§5.6. `run()` (the action) calls
        // internal.control.haltFromSend on a halt_seat disposition after
        // this mutation returns; this file only patches the enrollment.
        const disposition = (args.disposition ?? "needs_human") as Disposition;
        const errorCode = (args.errorType ?? "unknown_type") as UnipileErrorCode;

        // GUARDED, same as `releaseClaim` and the dry-run branch above:
        // `halt_seat`/`needs_human` bypass `sequence.transition`'s own
        // `from !== SENDING_STATE_FOR[stepId]` check entirely (they are
        // handled explicitly, not via `transition`), so this file must
        // apply that same guard itself. Without it, a reply landing
        // mid-flight (state already "replied", `endedAt`/`terminalOutcome`
        // already set) gets silently overwritten back to a RESUMABLE state
        // — `paused_seat_halted` is in `RESUMABLE_STATES`, so a later
        // `seat_resumed` would put the row back into the send queue and
        // the reply would be lost (review finding "record()'s halt_seat
        // and needs_human branches overwrite a stopped enrollment's state
        // unguarded").
        const stillSending = enrollment.state === SENDING_STATE_FOR[stepId];
        if (disposition === "halt_seat") {
          // review finding "dead enrollments keep their nextDueAt": neither
          // "paused_seat_halted" nor "needs_human" (below) is a state
          // `nextStepFor`'s switch computes anything for — clear the due
          // fields so this row drops out of `by_seat_and_nextDueAt`
          // entirely instead of sitting as the permanent, unresolvable
          // oldest-due row that silts up every future tick's 50-row scan.
          // Whatever resumes this row (a seat resume, a human resolution —
          // both out of this unit's scope) gives it a fresh due date.
          if (stillSending) {
            await ctx.db.patch("enrollments", enrollment._id, {
              state: "paused_seat_halted",
              lastErrorCode: errorCode,
              lastErrorAt: now,
              updatedAt: now,
              nextStepId: undefined,
              nextDueAt: undefined,
            });
            enrollmentAdvanced = true;
          }
        } else if (disposition === "needs_human") {
          if (stillSending) {
            await ctx.db.patch("enrollments", enrollment._id, {
              state: "needs_human",
              lastErrorCode: errorCode,
              lastErrorAt: now,
              updatedAt: now,
              nextStepId: undefined,
              nextDueAt: undefined,
            });
            enrollmentAdvanced = true;
          }
        } else {
          // transition | terminate_step | terminate | halt_campaign | defer
          // | retry_once — sequence.transition's own table decides the
          // state (revert-to-pre-send for the "nothing was sent" group,
          // "connected"/"invite_sent" for the two "transition" sub-cases,
          // "unreachable" for "terminate"). `nextStepId`/`nextDueAt` are
          // left untouched for a non-terminal result (the row keeps its
          // due-queue place); cleared for a terminal one.
          const t = transition(enrollment.state, { kind: "definitely_not_sent", stepId, disposition, errorCode });
          if (t) {
            const patch: Record<string, unknown> = {
              state: t.to,
              stopReason: t.stopReason ?? undefined,
              lastErrorCode: errorCode,
              lastErrorAt: now,
              updatedAt: now,
            };
            if (t.terminal) {
              patch.terminalOutcome = t.attioOutcome ?? undefined;
              patch.terminalReason = t.stopReason ?? undefined;
              patch.endedAt = now;
              patch.nextStepId = undefined;
              patch.nextDueAt = undefined;
            }
            await ctx.db.patch("enrollments", enrollment._id, patch);
            enrollmentAdvanced = true;
          }
        }
      }
    }

    await writeRecordRun(ctx, { eventId: event._id, seatId: event.seatId, attemptId: args.attemptId, now, stop: recordStop, applied: args.outcome === "sent" });
    return { applied: true, mode: "current" as const, laneCleared: cleared.cleared, enrollmentAdvanced, stop: null };
  },
});

function successFieldsFor(stepId: StepId, args: { externalId?: string; chatId?: string }, now: number): Record<string, unknown> {
  if (stepId === "invite") return { invitationId: args.externalId, inviteSentAt: now };
  if (stepId === "m1") return { m1MessageId: args.externalId, m1SentAt: now, chatId: args.chatId };
  if (stepId === "m2") return { m2MessageId: args.externalId, m2SentAt: now };
  if (stepId === "m3") return { m3MessageId: args.externalId, m3SentAt: now };
  return { withdrawnAt: now };
}

// ---------------------------------------------------------------------------
// sweepMaybeSent — the crash sweep. Changes what we believe about the
// attempt; NEVER frees the seat's lane (invariant I6).
// ---------------------------------------------------------------------------

export const sweepMaybeSent = internalMutation({
  args: { limit: v.optional(v.number()) },
  returns: v.object({ swept: v.number() }),
  handler: async (ctx, args) => {
    const now = Date.now();
    const cutoff = now - SENDING_SWEEP_AGE_MS;
    const rows = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "sending").lt("sendingAt", cutoff))
      .take(args.limit ?? 100);

    let swept = 0;
    for (const row of rows) {
      if (!isMaybeSent({ state: row.state, sendingAt: row.sendingAt }, now)) continue;
      await ctx.db.patch("outbox", row._id, { state: "needs_human" });
      const candidates = await ctx.db
        .query("actionEvents")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", row.actionKey))
        .take(20);
      const event = candidates.find((e) => e.attemptId === row.attemptId && e.resolvedAt === undefined);
      if (event) {
        // resolvedAt stays ABSENT so the charge stays pinned in every
        // rolling window until a human resolves it.
        await ctx.db.patch("actionEvents", event._id, { outcome: "indeterminate" });
      }
      swept++;
    }
    return { swept };
  },
});
