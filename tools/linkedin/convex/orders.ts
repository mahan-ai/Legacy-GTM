// convex/orders.ts — WPU9 unit "convex-facade": the whole server side of the
// LinkedIn engine's HTTP facade, campaigns included.
//
// CAMPAIGN CODE LIVES HERE ON PURPOSE, NOT BY ACCIDENT. This package (WPU9)
// owns exactly one new Convex module. Unipile has no campaign object, so the
// engine owns a minimal one (PRD §3.3, review F9), and every route that
// reads or writes it (`GET /campaigns`, `GET /campaigns/{id}`,
// `PUT /campaigns/{id}`, `POST /campaigns/{id}/activate`) is part of the
// same facade transaction boundary as orders — a later reader who finds
// `campaignList`/`campaignUpsert` below should not go looking for a
// `campaigns.ts` that does not exist; there isn't one, and there isn't
// meant to be one.
//
// Ground truth: context/process/12-linkedin-engine-prd.md §3.2 (the
// Python/Convex boundary and the method-to-endpoint contract table), §3.3
// (`enrollments`, `campaigns`, `orderTombstones` — this file writes all
// three), §10.2 WPU9; review F8, F9; round two F5, G6, G14.
//
// THE BOUNDARY THIS FILE HOLDS: the facade credential (`x-engine-key`, see
// http.ts) can read, create, look up, cancel and activate orders and
// campaigns. It can NEVER pause, resume, halt or release a seat, write the
// control document, or deploy anything (PRD §3.2, review F9). Every read
// this file makes of `control` goes through `readControl` (control.ts) —
// never a direct read of the `control` table — and this file never calls a
// verb in control.ts that mutates control, a seat's govern state, or a
// suppression's localHold. `orders.create`'s tombstone read is the one
// other control.ts import, `readOrderTombstone`, which only reads.
//
// THE FACADE MUST NOT KNOW CONVEX IDS. Every business-facing field on the
// order payload — `seatId`, `campaignId`, `personId` — is a string business
// id, never a `Id<"seats">`/`Id<"campaigns">`. This file resolves each one
// to its Convex document internally and stores the resolved `Id<"seats">`
// on the written row; nothing it returns to the facade ever carries a raw
// Convex id.
//
// GUIDELINES FOLLOWED THROUGHOUT (tools/linkedin/convex/_generated/ai/guidelines.md):
// object-form functions, an argument validator AND a returns validator on
// every export, internalQuery/internalMutation only (nothing public),
// `withIndex` never `.filter()`, bounded `.take()` never `.collect()`, no
// `Date.now()` inside a query (every query/mutation below takes `now` as an
// argument — http.ts's httpAction reads the clock once per request and
// passes it to every call it makes), and the two-argument
// `ctx.db.get(table, id)` / `ctx.db.delete(table, id)` forms.
//
// ORDER TRANSACTION, OWNED HERE. `create`'s six-step sequence (tombstone,
// existing-by-orderKey, order-time dedupe, seat resolution, campaign
// resolution, insert) runs as PLAIN `ctx.db` reads and writes inside one
// `internalMutation` — never a `ctx.runQuery`/`ctx.runMutation` sub-call —
// because a sub-call is its own sub-transaction and this whole sequence
// must commit or refuse atomically (review F8, round two F5). The same
// applies to `cancel`'s tombstone insert-if-absent.
import { v, type Infer } from "convex/values";
import { internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx, QueryCtx } from "./_generated/server";
import type { Doc } from "./_generated/dataModel";
import schema from "./schema";
import { readControl, readOrderTombstone } from "./control";
import { localDateKey } from "./timezones";
import { TERMINAL_STATES, type EnrollmentState } from "./sequence";
import { NOTE_NEEDS_PREMIUM, noteNeedsPremiumDetail, seatSendsNotes } from "./seats";

// ---------------------------------------------------------------------------
// Bounded read caps (guidelines: .take(), never .collect()).
// ---------------------------------------------------------------------------

const SEAT_LOOKUP_CAP = 2; // by_seatId is a business key expected unique; 2 lets a duplicate be noticed, never guessed past
const CAMPAIGN_LOOKUP_CAP = 2; // same reasoning, by_campaignId
const DEDUPE_STATE_ROW_CAP = 50; // per non-terminal state, per unit brief
const CAMPAIGN_LIST_CAP = 500; // comfortably above the ~35-campaign tab
const HOLDING_MAX_PERSON_IDS = 100; // refused above this, per unit brief
const SLOTS_PER_PLAN_CAP = 200; // a day plan is ~16 slots; this is generous headroom
const ENROLLMENT_ID_SEARCH_ROW_CAP = 20; // cancel(enrollmentId) fallback search, per state

// ---------------------------------------------------------------------------
// Every enrollment state, derived once. `enrollments.state`'s twenty
// literals have no dedicated non-terminal export in sequence.ts (only the
// unexported RESUMABLE_STATES, which excludes paused_seat_halted on
// purpose — see sequence.ts's own header). This file is not allowed to
// import an unexported name, so the non-terminal set is derived here from
// the one list this package DOES export, TERMINAL_STATES, against the full
// state union mirrored from schema.ts's enrollments.state validator. A
// state added to the schema without a line here is a bug this array makes
// visible at review time, not silently.
// ---------------------------------------------------------------------------

const ALL_ENROLLMENT_STATES: readonly EnrollmentState[] = [
  "planned",
  "invite_sending",
  "invite_sent",
  "invite_indeterminate",
  "accept_window_closed",
  "connected",
  "m1_sending",
  "m1_sent",
  "m2_sending",
  "m2_sent",
  "m3_sending",
  "m3_sent",
  "replied",
  "withdrawn",
  "completed_no_reply",
  "unsubscribed",
  "unreachable",
  "paused_seat_halted",
  "never_sent",
  "needs_human",
];

// The order-time dedupe set (unit brief step c) and cancel(enrollmentId)'s
// fallback search both walk this: every state that is NOT one of
// TERMINAL_STATES.
const NON_TERMINAL_STATES: readonly EnrollmentState[] = ALL_ENROLLMENT_STATES.filter(
  (s) => !(TERMINAL_STATES as readonly EnrollmentState[]).includes(s),
);

// ---------------------------------------------------------------------------
// orderValidator — defined once; `create`'s `order` arg IS this shape.
// ---------------------------------------------------------------------------

export const orderValidator = v.object({
  orderKey: v.string(),
  orderImmutableHash: v.string(),
  campaignId: v.string(),
  personId: v.string(),
  // The seats.seatId BUSINESS id (e.g. "mahan-throwaway"), never a Convex
  // Id — the facade must not know Convex ids.
  seatId: v.string(),
  attioRecordId: v.string(),
  publicIdentifier: v.string(),
  profileUrl: v.string(),
  steps: v.array(v.object({ stepId: v.string(), text: v.string(), bodyHash: v.string() })),
  noteRequiresHook: v.boolean(),
  variantIndex: v.number(),
  recipientTimezone: v.string(),
  recipientTzSource: v.union(v.literal("state"), v.literal("default")),
  recipientState: v.optional(v.string()),
  campaignWindow: v.object({
    startLocal: v.string(),
    endLocal: v.string(),
    days: v.array(v.number()),
    source: v.union(v.literal("tab"), v.literal("default")),
  }),
  orderedAt: v.number(),
});

export type OrderInput = Infer<typeof orderValidator>;

// ===========================================================================
// create — the order transaction (unit brief steps a-f, in that order).
// ===========================================================================

const createReturnsValidator = v.object({
  outcome: v.union(v.literal("created"), v.literal("existing"), v.literal("refused")),
  orderKey: v.string(),
  enrollmentId: v.union(v.string(), v.null()),
  created: v.boolean(),
  state: v.string(),
  code: v.union(v.string(), v.null()),
  detail: v.union(v.string(), v.null()),
});
export type CreateResult = Infer<typeof createReturnsValidator>;

function refused(orderKey: string, code: string, detail: string | null): CreateResult {
  return { outcome: "refused", orderKey, enrollmentId: null, created: false, state: "refused", code, detail };
}

export const create = internalMutation({
  args: { order: orderValidator, now: v.number() },
  returns: createReturnsValidator,
  handler: async (ctx, args): Promise<CreateResult> => {
    const { order, now } = args;

    // (a) Tombstone check FIRST — runs even when no enrollment exists yet,
    // which is what makes abandoning an uncertain submission safe while
    // the original POST may still be in flight (round two F5).
    const tombstone = await readOrderTombstone(ctx, order.orderKey);
    if (tombstone) {
      return refused(order.orderKey, "sequence:order_cancelled", null);
    }

    // (b) Idempotent upsert on orderKey. Present + same hash -> existing.
    // Present + different hash -> 409 upstream (order:key_conflict) and
    // NEVER patched (review F8).
    const existingByOrderKeyRows = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", order.orderKey))
      .take(1);
    const existingByOrderKey = existingByOrderKeyRows[0];
    if (existingByOrderKey) {
      if (existingByOrderKey.orderImmutableHash === order.orderImmutableHash) {
        return {
          outcome: "existing",
          orderKey: order.orderKey,
          enrollmentId: existingByOrderKey.enrollmentId,
          created: false,
          state: existingByOrderKey.state,
          code: null,
          detail: null,
        };
      }
      return refused(order.orderKey, "order:key_conflict", null);
    }

    // (c) Order-time dedupe (second pass G6): this personId on ANY seat,
    // in ANY non-terminal state. orderKey idempotency does not cover this
    // — two campaigns give one person two different keys.
    for (const state of NON_TERMINAL_STATES) {
      const hits = await ctx.db
        .query("enrollments")
        .withIndex("by_personId_and_state", (q) => q.eq("personId", order.personId).eq("state", state))
        .take(DEDUPE_STATE_ROW_CAP);
      if (hits.length > 0) {
        return refused(order.orderKey, "sequence:duplicate_profile", null);
      }
    }

    // (d) Resolve the seat by its BUSINESS id.
    const seatRows = await ctx.db
      .query("seats")
      .withIndex("by_seatId", (q) => q.eq("seatId", order.seatId))
      .take(SEAT_LOOKUP_CAP);
    const seat = seatRows[0];
    if (!seat) {
      return refused(order.orderKey, "order:malformed", "unknown seat");
    }

    // (e) Resolve the campaign.
    const campaignRows = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", order.campaignId))
      .take(CAMPAIGN_LOOKUP_CAP);
    if (campaignRows.length === 0) {
      return refused(order.orderKey, "order:malformed", "unknown campaign");
    }

    // (e2) The note gate (Luka 2026-10-08). A `note` campaign's invitation
    // carries a note, and a free LinkedIn account sends about 5 a month: on
    // a seat whose last account read shows no Premium the order is refused
    // and nothing is enrolled, so the same order can be sent again once
    // Premium shows up. The seat's no-note campaigns are not touched.
    if (campaignRows[0].variant === "note" && !seatSendsNotes(seat)) {
      return refused(order.orderKey, NOTE_NEEDS_PREMIUM, noteNeedsPremiumDetail(seat.seatId));
    }

    // (f) Insert. The invite is due from the moment the order is accepted
    // (2026-10-09): `nextDueAt: now` puts the row in the tick's
    // `by_seat_and_nextDueAt` queue at once. It used to be left undefined
    // "for the tick to set", which nothing did (the first live day sent zero
    // invites), and the tick's recovery scan, kept as a safety net, reads 25
    // rows across BOTH seats, so one seat's backlog could hide the other's.
    // The slot's own window and stop rules still decide when it goes.
    const enrollmentId = `${order.campaignId}#${order.personId}`;
    await ctx.db.insert("enrollments", {
      enrollmentId,
      orderKey: order.orderKey,
      seatId: seat._id,
      campaignId: order.campaignId,
      personId: order.personId,
      attioRecordId: order.attioRecordId,
      state: "planned",
      stateSince: now,
      updatedAt: now,
      nextStepId: "invite",
      nextDueAt: now,
      publicIdentifier: order.publicIdentifier,
      profileUrl: order.profileUrl,
      steps: order.steps,
      noteRequiresHook: order.noteRequiresHook,
      variantIndex: order.variantIndex,
      orderImmutableHash: order.orderImmutableHash,
      orderAcceptedAt: now,
      recipientTimezone: order.recipientTimezone,
      recipientTzSource: order.recipientTzSource,
      recipientState: order.recipientState,
      campaignWindowAtOrder: order.campaignWindow,
      attempts: {},
      verifyAttempts: 0,
    });

    return { outcome: "created", orderKey: order.orderKey, enrollmentId, created: true, state: "planned", code: null, detail: null };
  },
});

// ===========================================================================
// lookup — GET /orders/{orderKey}. null -> the http layer answers 404
// "not_present_yet" (a 404 here is never proof of never-accepted; round two F5).
// ===========================================================================

const orderStateValidator = v.object({
  orderKey: v.string(),
  enrollmentId: v.string(),
  state: v.string(),
  campaignId: v.string(),
  personId: v.string(),
  seatId: v.string(), // the business id, translated back — never a Convex Id
  orderAcceptedAt: v.number(),
});
export type OrderState = Infer<typeof orderStateValidator>;

export const lookup = internalQuery({
  args: { orderKey: v.string() },
  returns: v.union(v.null(), orderStateValidator),
  handler: async (ctx, args): Promise<OrderState | null> => {
    // Defensive per unit brief: GET /orders/holding is an exact path
    // registered ahead of this prefix route in http.ts, but this handler
    // refuses the literal orderKey "holding" too, in case the two ever
    // become reachable in the wrong order.
    if (args.orderKey === "holding") return null;

    const rows = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", args.orderKey))
      .take(1);
    const enrollment = rows[0];
    if (!enrollment) return null;

    const seat = await ctx.db.get("seats", enrollment.seatId);
    return {
      orderKey: enrollment.orderKey,
      enrollmentId: enrollment.enrollmentId,
      state: enrollment.state,
      campaignId: enrollment.campaignId,
      personId: enrollment.personId,
      seatId: seat ? seat.seatId : "unknown",
      orderAcceptedAt: enrollment.orderAcceptedAt,
    };
  },
});

// ===========================================================================
// holding — GET /orders/holding. Per person, the campaignIds of their
// non-terminal enrollments. Refuses more than 100 ids.
// ===========================================================================

export const holding = internalQuery({
  args: { personIds: v.array(v.string()) },
  returns: v.record(v.string(), v.array(v.string())),
  handler: async (ctx, args): Promise<Record<string, string[]>> => {
    if (args.personIds.length > HOLDING_MAX_PERSON_IDS) {
      throw new Error(`orders.holding: refuse more than ${HOLDING_MAX_PERSON_IDS} personIds (got ${args.personIds.length})`);
    }
    const out: Record<string, string[]> = {};
    for (const personId of args.personIds) {
      const campaignIds: string[] = [];
      for (const state of NON_TERMINAL_STATES) {
        const rows = await ctx.db
          .query("enrollments")
          .withIndex("by_personId_and_state", (q) => q.eq("personId", personId).eq("state", state))
          .take(DEDUPE_STATE_ROW_CAP);
        for (const row of rows) campaignIds.push(row.campaignId);
      }
      out[personId] = campaignIds;
    }
    return out;
  },
});

// ===========================================================================
// cancel — POST /orders/cancel. Idempotent on (orderKey, code). With an
// enrollment present, moves it to the terminal state the code implies; with
// none present, writes (or re-reads) a cancellation tombstone.
// ===========================================================================

// Review fix (WPU9): this used to be inferred and left an explicit OPEN
// ISSUE asking Luka to confirm it. The closed list is now PINNED against
// the real, landed source of truth — `engine_client.CANCEL_CODES`
// (tools/linkedin/engine_client.py) — which is the exact six codes below,
// nothing more: `sequence:replied`, `sequence:unsubscribed`,
// `sequence:do_not_contact`, `sequence:channel_window_open`,
// `sequence:abandoned_uncertain`, `sequence:order_cancelled`. The two keys
// this map used to carry instead — `sequence:invite_withdrawn` and
// `sequence:unreachable` — are NOT in that list and can never actually
// arrive on this route; `sequence:replied` (the single most common
// cancel — `UnipileProvider.pause_lead` sends nothing else) was missing
// entirely and fell through the `?? "unreachable"` default, so a REPLIED
// enrollment was being recorded `unreachable` — wrong for PRD §5.3's Attio
// outcome mirror and the accept/reply denominators of §6.6, and every
// `by state` report.
//
// Every code below maps to a state mirrored from sequence.ts's own
// `transition()` table so this file's choice of terminal state agrees
// with the rest of the engine's vocabulary rather than inventing a second
// one: `sequence:replied` -> "replied" (`transition()`'s own `replied`
// case); `sequence:unsubscribed` -> "unsubscribed" (`stop_word`'s own
// case). The remaining four are all "this channel is closed to them for a
// reason other than a reply, an unsubscribe, or an invite withdrawal" —
// the same general-purpose bucket `transition()` already uses for
// `do_not_contact` (the "touched" branch) and a definite `terminate`
// disposition, so `do_not_contact`/`channel_window_open` (cross-channel
// exclusion opened on the other channel)/`abandoned_uncertain` (a human
// gave up on an irreducibly uncertain attempt)/`order_cancelled` (a create
// refused by this row's own cancellation tombstone, in the rare case an
// enrollment already exists when this fires) all land on "unreachable"
// too — deliberately, not as a leftover default: every one of the six
// real codes now has its own explicit entry, so nothing here silently
// falls through the `?? "unreachable"` catch-all below, which exists only
// as a safety net for a genuinely unrecognised code (a future Python-side
// addition this file hasn't been told about yet), never as the answer for
// any of these six.
const CANCEL_CODE_TERMINAL_STATE: Readonly<Partial<Record<string, EnrollmentState>>> = {
  "sequence:replied": "replied",
  "sequence:unsubscribed": "unsubscribed",
  "sequence:do_not_contact": "unreachable",
  "sequence:channel_window_open": "unreachable",
  "sequence:abandoned_uncertain": "unreachable",
  "sequence:order_cancelled": "unreachable",
};

function terminalStateForCancelCode(code: string): EnrollmentState {
  return CANCEL_CODE_TERMINAL_STATE[code] ?? "unreachable";
}

/** cancel(enrollmentId) fallback: enrollments carries no index on its own
 * business `enrollmentId` field (schema.ts's four indexes are, by design,
 * seat/nextDueAt, state/nextDueAt, orderKey, and personId/state — adding a
 * fifth is a schema change outside this unit's allowed files). enrollmentId
 * is deterministically `${campaignId}#${personId}`, so personId — the part
 * after the LAST "#" — is enough to walk `by_personId_and_state` across
 * every state and match the exact row. Rare path: the orderKey path above
 * covers the common case and has a real index. */
async function findEnrollmentByBusinessId(ctx: MutationCtx, enrollmentId: string): Promise<Doc<"enrollments"> | null> {
  const cut = enrollmentId.lastIndexOf("#");
  if (cut <= 0 || cut === enrollmentId.length - 1) return null;
  const personId = enrollmentId.slice(cut + 1);
  for (const state of ALL_ENROLLMENT_STATES) {
    const rows = await ctx.db
      .query("enrollments")
      .withIndex("by_personId_and_state", (q) => q.eq("personId", personId).eq("state", state))
      .take(ENROLLMENT_ID_SEARCH_ROW_CAP);
    const hit = rows.find((row) => row.enrollmentId === enrollmentId);
    if (hit) return hit;
  }
  return null;
}

const cancelReturnsValidator = v.object({
  tombstoned: v.boolean(),
  enrollmentId: v.union(v.string(), v.null()),
  state: v.union(v.string(), v.null()),
  changed: v.boolean(),
});
export type CancelResult = Infer<typeof cancelReturnsValidator>;

export const cancel = internalMutation({
  args: {
    orderKey: v.optional(v.string()),
    enrollmentId: v.optional(v.string()),
    code: v.string(),
    by: v.string(),
    detail: v.optional(v.string()),
    now: v.number(),
  },
  returns: cancelReturnsValidator,
  handler: async (ctx, args): Promise<CancelResult> => {
    if (args.orderKey === undefined && args.enrollmentId === undefined) {
      throw new Error("orders.cancel: requires orderKey or enrollmentId");
    }

    let enrollment: Doc<"enrollments"> | null = null;
    if (args.orderKey !== undefined) {
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_orderKey", (q) => q.eq("orderKey", args.orderKey as string))
        .take(1);
      enrollment = rows[0] ?? null;
    }
    if (!enrollment && args.enrollmentId !== undefined) {
      enrollment = await findEnrollmentByBusinessId(ctx, args.enrollmentId);
    }

    if (enrollment) {
      if (enrollment.endedAt !== undefined) {
        // Already terminal. This mutation NEVER re-opens a terminal row
        // (F3: late positive delivery evidence is recorded as a fact
        // elsewhere and never restarts a cancelled sequence) — idempotent
        // regardless of whether this call's code matches the one that
        // ended it originally.
        return { tombstoned: false, enrollmentId: enrollment.enrollmentId, state: enrollment.state, changed: false };
      }
      // 2026-10-19 P7: an operator's own cancel read as "unreachable" (3 live
      // rows, all Luka's). It is recorded as outcome "cancelled", and an
      // order cancelled before anything went out ends "never_sent" (the
      // state transition() already uses for an untouched lead).
      const cancelled = args.code === "sequence:order_cancelled";
      const terminal = cancelled && enrollment.state === "planned" ? "never_sent" : terminalStateForCancelCode(args.code);
      await ctx.db.patch("enrollments", enrollment._id, {
        state: terminal,
        stateSince: args.now,
        updatedAt: args.now,
        terminalOutcome: cancelled ? "cancelled" : terminal,
        terminalReason: args.detail ?? args.code,
        stopReason: args.code,
        endedAt: args.now,
        nextStepId: undefined,
        nextDueAt: undefined,
      });
      return { tombstoned: false, enrollmentId: enrollment.enrollmentId, state: terminal, changed: true };
    }

    // No enrollment. A cancellation tombstone is keyed by orderKey only —
    // an enrollmentId-only cancel with nothing to find has nowhere to
    // record itself and is a caller error, not a silent no-op.
    if (args.orderKey === undefined) {
      throw new Error("orders.cancel: no enrollment found and no orderKey to tombstone");
    }
    const existingTombstone = await readOrderTombstone(ctx, args.orderKey);
    if (existingTombstone) {
      // Idempotent on (orderKey, code): a cancel delivered twice is one
      // cancellation.
      return { tombstoned: true, enrollmentId: null, state: null, changed: false };
    }
    await ctx.db.insert("orderTombstones", { orderKey: args.orderKey, by: args.by, reason: args.code, at: args.now });
    return { tombstoned: true, enrollmentId: null, state: null, changed: true };
  },
});

// ===========================================================================
// Campaigns: the minimal engine-owned representation (PRD §3.3, review F9).
// campaignList / campaignGet attach a seat-capacity peek per campaign — the
// pre-flight governor peek. campaignUpsert / campaignActivate are the only
// two writers of this table; activate() is the only writer of `status`.
// ===========================================================================

const seatCapacityValidator = v.object({
  seatId: v.string(), // business id
  governState: v.string(),
  unipileStatus: v.string(),
  canPace: v.boolean(),
  reason: v.union(v.string(), v.null()),
  drawnCapToday: v.number(),
  slotsOpenToday: v.number(),
  pendingInvites: v.number(),
  asOf: v.number(),
});
export type SeatCapacity = Infer<typeof seatCapacityValidator>;

// `.omit("seatId")` FIRST, then `.extend()` — `schema.doc("campaigns")`'s
// own `seatId` is `v.id("seats")`, the Convex-internal id, and the facade
// must never see one (module header: "the facade must not know Convex
// ids"). `.extend()` alone would still runtime-override the field
// (VObject.extend does `{...this.fields, ...fields}`), but its TYPE
// signature merges via intersection (`Fields & NewFields`), which would
// type `seatId` as `Id<"seats"> & string` and reject the plain business-id
// string `attachSeatCapacity` below actually returns — `.omit` removes the
// old field first so there is no intersection to fight, correct at both
// runtime and compile time. Fixes the review finding, WPU9: `GET
// /campaigns` was answering `seatId: "<convex id>"` — `orders.create`'s
// own `by_seatId` business-key index then found nothing for it, refusing
// every LinkedIn order `order:malformed`/"unknown seat".
const campaignWithCapacityValidator = schema.doc("campaigns").omit("seatId").extend({
  seatId: v.string(), // the seats.seatId BUSINESS id, never the Convex Id
  seatCapacity: seatCapacityValidator,
});
export type CampaignWithCapacity = Infer<typeof campaignWithCapacityValidator>;

const FALLBACK_SEAT_CAPACITY = (now: number, seatId: string): SeatCapacity => ({
  seatId,
  governState: "retired",
  unipileStatus: "disconnected",
  canPace: false,
  reason: "govern:seat_not_live",
  drawnCapToday: 0,
  slotsOpenToday: 0,
  pendingInvites: 0,
  asOf: now,
});

/**
 * The pre-flight governor peek (unit brief "SEAT CAPACITY"). canPace is
 * false ONLY for a structural block — the exact GOVERN_STOPS list named in
 * the unit brief, checked in the same order `readControl` and the seat's
 * own axes make available. A seat with zero open slots today is NOT a
 * refusal: dispatch loads the queue and the tick meters it out over days.
 *
 * Deliberately does NOT call tick.peek: its handler throws for a write
 * action (this is a read-only report, never a reservation), and does NOT
 * re-derive readControl's logic — it calls readControl (control.ts),
 * already exported and imported by tick.ts.
 */
async function computeSeatCapacity(ctx: QueryCtx, seat: Doc<"seats">, now: number): Promise<SeatCapacity> {
  const control = await readControl(ctx, seat._id);

  let reason: string | null = null;
  if (control.globalPaused) reason = "govern:kill_switch_global";
  else if (control.seatPaused) reason = "govern:kill_switch_seat";
  else if (seat.governState === "halted") reason = "govern:seat_halted";
  else if (seat.governState === "retired" || seat.governState === "provisioning") reason = "govern:seat_not_live";
  else if (seat.isLocked) reason = "govern:seat_locked";
  else if (seat.unipileStatus === "disconnected" || seat.unipileStatus === "errored") reason = "govern:seat_not_live";

  const todayKey = localDateKey(now, seat.timezone);
  const plans = await ctx.db
    .query("dayPlans")
    .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", seat._id).eq("localDate", todayKey))
    .order("desc")
    .take(1);
  const plan = plans[0];

  let drawnCapToday = 0;
  let slotsOpenToday = 0;
  if (plan) {
    drawnCapToday = plan.drawnCap;
    const slots = await ctx.db
      .query("slots")
      .withIndex("by_plan_and_index", (q) => q.eq("planId", plan._id))
      .take(SLOTS_PER_PLAN_CAP);
    slotsOpenToday = slots.filter((s) => s.state === "open").length;
  }

  return {
    seatId: seat.seatId,
    governState: seat.governState,
    unipileStatus: seat.unipileStatus,
    canPace: reason === null,
    reason,
    drawnCapToday,
    slotsOpenToday,
    pendingInvites: seat.pendingInvites,
    asOf: now,
  };
}

async function attachSeatCapacity(ctx: QueryCtx, campaign: Doc<"campaigns">, now: number): Promise<CampaignWithCapacity> {
  const seat = await ctx.db.get("seats", campaign.seatId);
  const seatCapacity = seat ? await computeSeatCapacity(ctx, seat, now) : FALLBACK_SEAT_CAPACITY(now, "unknown");
  // `seatId` on the wire is ALWAYS the business id, never `campaign.seatId`
  // (the Convex Id spread in from `...campaign`) — see the validator's own
  // comment above for why this matters. A seat that no longer resolves
  // (deleted, or `campaign.seatId` stale) answers "unknown" the same way
  // `FALLBACK_SEAT_CAPACITY` already does for its own `seatId` field.
  return { ...campaign, seatId: seat ? seat.seatId : "unknown", seatCapacity };
}

export const campaignList = internalQuery({
  args: { now: v.number() },
  returns: v.array(campaignWithCapacityValidator),
  handler: async (ctx, args): Promise<CampaignWithCapacity[]> => {
    const rows = await ctx.db.query("campaigns").take(CAMPAIGN_LIST_CAP);
    const out: CampaignWithCapacity[] = [];
    for (const row of rows) out.push(await attachSeatCapacity(ctx, row, args.now));
    return out;
  },
});

export const campaignGet = internalQuery({
  args: { campaignId: v.string(), now: v.number() },
  returns: v.union(v.null(), campaignWithCapacityValidator),
  handler: async (ctx, args): Promise<CampaignWithCapacity | null> => {
    const rows = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", args.campaignId))
      .take(CAMPAIGN_LOOKUP_CAP);
    const row = rows[0];
    if (!row) return null;
    return attachSeatCapacity(ctx, row, args.now);
  },
});

const campaignWindowInputValidator = v.object({
  startLocal: v.string(),
  endLocal: v.string(),
  days: v.array(v.number()),
});

const DEFAULT_CAMPAIGN_SEND_WINDOW = {
  startLocal: "09:00",
  endLocal: "17:00",
  days: [1, 2, 3, 4, 5],
  source: "default" as const,
};

/** Blank on the tab (missing, or empty startLocal/endLocal) is written out
 * explicitly as the default, so no reader ever has to know it (PRD §3.3).
 * `days: []` on a SUPPLIED window is not blank — it is a deliberately
 * always-closed window and is stored verbatim with source "tab", exactly
 * as sequence.ts's campaignWindowFromDoc reads it back. */
function resolveSendWindow(input: { startLocal: string; endLocal: string; days: number[] } | undefined) {
  if (!input || !input.startLocal || !input.endLocal) {
    return DEFAULT_CAMPAIGN_SEND_WINDOW;
  }
  return { startLocal: input.startLocal, endLocal: input.endLocal, days: input.days, source: "tab" as const };
}

function jsonEqual(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

const campaignStepInputValidator = v.object({ stepId: v.string(), delayAfterDays: v.number() });

export const campaignUpsert = internalMutation({
  args: {
    campaignId: v.string(),
    name: v.string(),
    channel: v.string(),
    seatId: v.string(), // business id — resolved to Id<"seats"> below
    live: v.boolean(),
    sendWindow: v.optional(campaignWindowInputValidator),
    steps: v.array(campaignStepInputValidator),
    variant: v.union(v.literal("note"), v.literal("no-note")),
    noteRequiresHook: v.boolean(),
    copyApprovedAt: v.optional(v.number()),
    updatedBy: v.string(),
    now: v.number(),
  },
  returns: v.object({ campaign: schema.doc("campaigns"), changed: v.boolean() }),
  handler: async (ctx, args): Promise<{ campaign: Doc<"campaigns">; changed: boolean }> => {
    const seatRows = await ctx.db
      .query("seats")
      .withIndex("by_seatId", (q) => q.eq("seatId", args.seatId))
      .take(SEAT_LOOKUP_CAP);
    const seat = seatRows[0];
    if (!seat) {
      throw new Error(`campaignUpsert: unknown seat "${args.seatId}"`);
    }

    const sendWindow = resolveSendWindow(args.sendWindow);

    const existingRows = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", args.campaignId))
      .take(CAMPAIGN_LOOKUP_CAP);
    const existing = existingRows[0] ?? null;

    // campaignUpsert NEVER writes `status` (that is activate()'s only job,
    // per the unit brief and PACKAGE SCOPE's "Never a 'status' key"
    // guardrail) — a new row starts "draft"; an existing row keeps
    // whatever activate() last set.
    const desired = {
      campaignId: args.campaignId,
      name: args.name,
      channel: args.channel,
      seatId: seat._id,
      live: args.live,
      status: existing?.status ?? "draft",
      sendWindow,
      steps: args.steps,
      variant: args.variant,
      noteRequiresHook: args.noteRequiresHook,
      copyApprovedAt: args.copyApprovedAt,
    };

    if (existing) {
      const unchanged =
        existing.name === desired.name &&
        existing.channel === desired.channel &&
        existing.seatId === desired.seatId &&
        existing.live === desired.live &&
        existing.status === desired.status &&
        jsonEqual(existing.sendWindow, desired.sendWindow) &&
        jsonEqual(existing.steps, desired.steps) &&
        existing.variant === desired.variant &&
        existing.noteRequiresHook === desired.noteRequiresHook &&
        (existing.copyApprovedAt ?? null) === (desired.copyApprovedAt ?? null);
      if (unchanged) {
        return { campaign: existing, changed: false };
      }
      await ctx.db.patch("campaigns", existing._id, { ...desired, updatedAt: args.now, updatedBy: args.updatedBy });
      const patched = await ctx.db.get("campaigns", existing._id);
      return { campaign: patched as Doc<"campaigns">, changed: true };
    }

    const id = await ctx.db.insert("campaigns", { ...desired, updatedAt: args.now, updatedBy: args.updatedBy });
    const inserted = await ctx.db.get("campaigns", id);
    return { campaign: inserted as Doc<"campaigns">, changed: true };
  },
});

export const campaignActivate = internalMutation({
  args: {
    campaignId: v.string(),
    live: v.boolean(),
    by: v.string(),
    reason: v.optional(v.string()),
    now: v.number(),
  },
  returns: v.object({ campaign: schema.doc("campaigns"), changed: v.boolean() }),
  handler: async (ctx, args): Promise<{ campaign: Doc<"campaigns">; changed: boolean }> => {
    const rows = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", args.campaignId))
      .take(CAMPAIGN_LOOKUP_CAP);
    const existing = rows[0];
    if (!existing) {
      throw new Error(`campaignActivate: unknown campaign "${args.campaignId}"`);
    }

    // Idempotent by content: a repeat with the same `live` value changes
    // nothing and reports changed:false, so an unknown activate() outcome
    // is safely resolved by re-reading rather than flipping again blindly
    // (PRD §3.2).
    if (existing.live === args.live) {
      return { campaign: existing, changed: false };
    }

    // A campaign that has never been live and is flipped to false keeps
    // status "draft" — only a campaign that WAS live at least once becomes
    // "paused" when turned off.
    const status = args.live ? "active" : existing.status === "draft" ? "draft" : "paused";

    await ctx.db.patch("campaigns", existing._id, {
      live: args.live,
      status,
      updatedAt: args.now,
      updatedBy: args.by,
    });
    const patched = await ctx.db.get("campaigns", existing._id);
    return { campaign: patched as Doc<"campaigns">, changed: true };
  },
});
