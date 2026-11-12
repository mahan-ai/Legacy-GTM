// convex/attio.ts — WPU8 unit U3: the §8.1 transition table as an
// idempotent, repairable Attio mirror.
//
// OWNS: this file and attio.test.ts only. Never send.ts, reconcile.ts,
// poll.ts, detect.ts, schema.ts, reasons.ts — this unit imports pure
// helpers and Convex helpers from those files, it never edits them.
//
// GROUND TRUTH: PRD §8.1 (the transition table, verbatim), §3.2 (the
// `attio.ts` row: "the section 8.1 transition table, written from the
// `record` mutation through a scheduled action" / "Never the system of
// record"), §3.8 (the mirror repair, F11, G4, G9), decisions.md D6/D7/D10.
//
// ===========================================================================
// ATTIO STAYS THE SYSTEM OF RECORD. This file never reads Attio back into
// engine state (`enrollments`, `seats`, ...) and never invents an outcome
// value that PRD §8.1 did not name for that row.
// ===========================================================================
//
// THE REPAIR MECHANISM — read this before touching a line below.
//
// Review finding F11 asks for a `mirroredAt` stamp per event id, so a
// sweep can tell "already mirrored" from "needs a retry" without guessing.
// `schema.ts` declares no such field on `actionEvents`, and schema.ts is
// not this unit's file to add it to (reconcile.ts's own header already
// records the same gap as an open issue: "`schema.ts` has no `mirroredAt`
// field on `actionEvents` and it is not this unit's file to add it to").
// `reconcile.ts`'s `repairMirrors` (already built, WPU5) therefore
// substitutes a SLIDING WINDOW over `by_outcome_and_chargeAt`:
// `[now - 2*RECONCILE_HORIZON_MS, now - RECONCILE_HORIZON_MS)`, oldest
// first, capped at `RECONCILE_MIRROR_CAP = 1` per pass, with
// `RECONCILE_HORIZON_MS = 30 min` (`control.ts`). Run on a steady
// 30-minute poll cadence, that window visits every `outcome: "sent"` row
// almost exactly once.
//
// THE SUBSTITUTE RECEIPT. A sliding window that visits a row "once" is not
// the same guarantee a `mirroredAt` flag would give — a missed poll pass,
// or two passes closer together than 30 minutes, can let a row drift
// across the window's edge without ever being scheduled, or (more to the
// point for this file) can schedule the SAME row a second time. So the
// receipt cannot live in the selection query; it has to live in the write
// itself. **The `linkedin_activities` row this mirror creates in Attio IS
// the mirror's receipt, keyed on `provider_event_id` (decision D7,
// 2026-09-17).** Step one of `mirror` (and of `mirrorEvent`) is therefore
// ALWAYS: resolve the event's `provider_event_id`, query the person's
// recent activities, and if a row already carries it (or, for a row
// written before D7, the pre-D7 content key matches — see below), write
// NOTHING and return. That makes a mirror idempotent in the system of
// record itself rather than in a local flag this file would have to keep
// in sync with Attio by hand; makes the sweep's single re-run produce the
// same Attio result as a clean first run; and makes a FAILED mirror (no
// activity row landed) exactly the thing the sweep's next pass retries.
//
// A FUTURE READER MUST NOT "FIX" THIS BY ADDING A LOCAL FLAG. A local
// "mirroredAt" cache on this side would go stale exactly when it matters
// most — after a crash between the Attio write and the local write — and
// would then either double-write or silently skip a real gap. The receipt
// lives where the fact lives: in Attio, on the row that only exists when
// the write actually happened.
//
// THE COROLLARY, and it must be honoured everywhere below: every §8.1 row
// that writes NO activity row (`Completed`, and — not handled by this
// file at all — `Stopped`, the one write a human makes by hand) has NO
// RECEIPT to check. Such a row may therefore write ONLY ABSOLUTE VALUES —
// never an increment, never a read-modify-write on a counter — because a
// re-run of an absolute-value write converges to the same state, while a
// re-run of an increment double-counts with no receipt to have stopped it.
// The one counter in §8.1, `replies`, belongs to the `Replied` transition,
// which DOES write an activity row (`every_message_reply_received`), so it
// is guarded by that row's own receipt: `replies` is bumped only on the
// branch that actually creates the activity row, never speculatively.
//
// `provider_event_id` VALUES (D7). For a send-side transition (`mirror`):
// `String(args.eventId)`, the `actionEvents._id`. For a detection-side
// transition (`mirrorEvent`): Unipile's own event id, passed in by the
// caller. Never a content hash — content is not stable across a retried
// render and was never a real identity for the event.
//
// THE PRE-D7 FALLBACK survives only for activity rows written before D7
// added `provider_event_id`. It is `tools/ingest/events.py::_activity_
// exists` ported exactly: content equality (truncated to 2000 chars) for
// a message-bearing event, else `event_type` + `occurred_at` equality —
// and it never produces a false positive: with no content and no
// occurred_at to compare, it reports "not a duplicate", never the reverse
// (see `activityExists` below).
//
// THE DETECTION ENTRY POINT. `detect.ts` and `poll.ts` are outside this
// unit's files and today schedule no mirror at all. This file declares the
// seam the way `send.ts` declared `attio:mirror` itself — `mirrorEvent`,
// below — and leaves the wiring to its owner.
//
// OPEN ISSUES (named, not guessed):
//
//   1. WPU10 U4 (2026-09-19) wired poll.ts's machine-withdrawn disappearance
//      branch to schedule `mirrorEvent` with `transition: "withdrawn"`
//      directly (poll.ts's own `applyInvitations`, by wire name — see
//      poll.ts's header). `transitionFor`/`mirrorEvent` here now recognise
//      that transition. Still nothing schedules it for a confirmed
//      accept/reply or for `completed` — WPU5's owner (`detect.ts`'s
//      `resolveAccept`/`resolveReply`) and a future completion-writer
//      (wherever `endedAt`/`terminalOutcome = "completed_no_reply"` gets
//      set) still owe that wiring. Note also: `detect.ts` independently
//      grew its own `mirrorWithdrawn` mutation (WPU4f) that schedules this
//      same action on the same transition — poll.ts's U4 unit brief called
//      for scheduling `attio:mirrorEvent` directly rather than through that
//      mutation, so `detect.ts::mirrorWithdrawn` is now unused. Not this
//      unit's file to fix; flagged for whoever reconciles the two.
//
//   2. THE SHARED `alerts:slack` FORWARD REFERENCE IS TYPED
//      `{ eventId: Id<"actionEvents">; kind: string }` — the same shape
//      `send.ts` already declared for its own `SLACK_ALERT`. A `mirror`
//      failure always has a real `actionEvents._id` to attach, so it
//      schedules the alert exactly as instructed. A `mirrorEvent` failure
//      (the detection path) has NO `actionEvents` row at all — there is
//      no id of that type to pass. Rather than fabricate one (a Convex id
//      cannot be synthesized, only ever returned by an insert) this file
//      logs the detection-path failure and does not schedule an alert for
//      it. `repairMirrors` cannot retry a `mirrorEvent` failure either,
//      for the same structural reason (it selects from `actionEvents`).
//      Whoever wires up open issue 1 should also decide whether
//      `alerts.ts` (WPU10, not built yet) needs a second, more general
//      key, or whether the detection path needs its own small repair
//      table — a real gap, not papered over here.
//
//   3. `campaign_enrollments`' `campaign_name` attribute is matched
//      against the engine's own `campaignId` (the Campaigns tab's column A
//      value, per `schema.ts`'s comment on `campaigns.campaignId`) exactly
//      as instructed. If a LinkedIn campaign's `campaign_name` in Attio is
//      ever authored differently from the tab's column A value, this
//      match silently falls through to the "most recent Active" fallback
//      (`events.py::open_enrollment`'s own behaviour, ported) rather than
//      failing loudly — this is inherited behaviour, not a new risk.
//
// ===========================================================================
// THE HTTP CLIENT (module shape item 4). Modelled on `convex/suppression.ts`
// (`ATTIO_BASE` imported from there rather than redeclared; the
// `Authorization: Bearer ${apiKey}` header and `AbortSignal.timeout(...)`
// shape copied verbatim). `apiKey` comes from `env.ATTIO_API_KEY` — the
// TYPED env import from `./_generated/server`, declared non-optional in
// `convex.config.ts` — never `process.env`, and never logged.
//
// Exactly three verbs, each taking an injectable `fetchImpl` defaulting to
// `globalThis.fetch`:
//
//   queryRecords(object, filter, limit) -> POST  /objects/{object}/records/query
//   putRecord(object, recordId, values) -> PUT   /objects/{object}/records/{id}
//   createRecord(object, values)        -> POST  /objects/{object}/records
//
// `putRecord` is THE DEFAULT for every field write — it is
// `tools/ingest/attio.py::merge`: it touches only the fields sent and
// REPLACES a multiselect WHOLESALE. PATCH is never implemented here: it
// APPENDS to a multiselect, and an appended wrong value cannot be removed
// by another PATCH, only by a PUT that rewrites the whole list —
// `attio.py`'s own module docstring says we have lost data to this twice.
// No §8.1 row needs an append. `PUT /records?matching_attribute=` (upserts
// and CLEARS every omitted field) and any `/attributes` or `/options`
// write (schema mutation — an Attio option title can only be archived by a
// human in the UI) are likewise never implemented here.
// ===========================================================================

import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalAction, internalQuery, env } from "./_generated/server";
import type { ActionCtx, QueryCtx } from "./_generated/server";
import type { Id } from "./_generated/dataModel";
import {
  enrollmentIdFromActionKey,
  personIdFromActionKey,
  stepIdFromActionKey,
} from "./detect";
import { ATTIO_BASE } from "./suppression";

// ---------------------------------------------------------------------------
// FORWARD / SELF REFERENCES, exactly like send.ts's own ATTIO_MIRROR/
// SLACK_ALERT and reconcile.ts's ATTIO_MIRROR_REF: `_generated/api.d.ts` is
// committed and lists neither `attio` (this file, brand new) nor `alerts`
// (WPU10, not built yet). Every call by wire name below becomes
// `internal.attio.*` / `internal.alerts.*` the moment a real regeneration
// happens; the wire name is identical either way.
// ---------------------------------------------------------------------------

export const SCHEDULE_DOWNSTREAM = true;

const SLACK_ALERT = makeFunctionReference<
  "action",
  { eventId: Id<"actionEvents">; kind: string },
  null
>("alerts:slack");

// 2026-10-19 A4: the detection path (accept, reply, withdrawn) has no
// actionEvents row for alerts:slack, so its failures alerted nobody. It
// raises through alerts:raise keyed by the enrollment instead.
const ALERT_RAISE = makeFunctionReference<
  "action",
  { kind: string; at: number; enrollmentId?: Id<"enrollments"> },
  null
>("alerts:raise");

const LOAD_TRANSITION_REF = makeFunctionReference<
  "query",
  { eventId: Id<"actionEvents"> },
  TransitionFacts
>("attio:loadTransition");

const LOAD_ENROLLMENT_FACTS_REF = makeFunctionReference<
  "query",
  { enrollmentId: Id<"enrollments"> },
  TransitionFacts
>("attio:loadEnrollmentFacts");

// The `campaign_enrollments` object holds no field for it, so the sweep
// re-anchors purely off `chargeAt` — see the file header. 14 days matches
// `tools/ingest/account_state.py`'s `COOLDOWN_DAYS` (Python, not importable
// from a `.ts` file — redeclared here as the same literal, same reasoning
// as `reasons.ts`/`timezones.ts` mirroring their Python source, except
// this single number has never yet been the source of a drift bug, so it
// is inlined with a comment rather than given a full mirror-test pair).
const COOLDOWN_DAYS = 14;

const ATTIO_TIMEOUT_MS = 8_000;

// Matches detect.ts's own PRIVATE `ENROLLMENT_BY_PERSON_SCAN_CAP` (not
// exported, so redeclared rather than imported — see detect.ts's comment
// on that constant: a person holds at most 4 active slices at once, so 8
// is already generous headroom for the `by_personId_and_state` prefix
// scan this file runs the same way `detect.ts`'s own join does).
const ENROLLMENT_SCAN_CAP = 8;

// ===========================================================================
// 1 · loadTransition / loadEnrollmentFacts — the one DB hop an action gets
// (module shape item 1).
// ===========================================================================

const transitionFactsValidator = v.union(
  v.object({ found: v.literal(false) }),
  v.object({
    found: v.literal(true),
    attioRecordId: v.string(),
    personId: v.string(),
    campaignId: v.string(),
    campaignName: v.union(v.string(), v.null()),
    stepId: v.union(v.string(), v.null()),
    // Not in the unit's literal field list, but load-bearing: attioWrites'
    // `message_sent` row needs the actual rendered text for the
    // activity's `content`, and the enrollment's own `steps` array
    // (`{stepId, text, bodyHash}`) is the ONLY place that text lives on
    // this file's read path — inventing it from nothing would be worse
    // than adding one plain field to a query return.
    stepText: v.union(v.string(), v.null()),
    outcome: v.union(v.string(), v.null()),
    actionType: v.union(v.string(), v.null()),
    chargeAt: v.number(),
    terminalOutcome: v.union(v.string(), v.null()),
    endedAt: v.union(v.number(), v.null()),
    state: v.string(),
    replyDetectedAt: v.union(v.number(), v.null()),
    acceptDetectedAt: v.union(v.number(), v.null()),
    withdrawnAt: v.union(v.number(), v.null()),
  }),
);

export type TransitionFacts =
  | { found: false }
  | {
      found: true;
      attioRecordId: string;
      personId: string;
      campaignId: string;
      campaignName: string | null;
      stepId: string | null;
      stepText: string | null;
      outcome: string | null;
      actionType: string | null;
      chargeAt: number;
      terminalOutcome: string | null;
      endedAt: number | null;
      state: string;
      replyDetectedAt: number | null;
      acceptDetectedAt: number | null;
      withdrawnAt: number | null;
    };

const NOT_FOUND: TransitionFacts = { found: false };

async function campaignNameFor(ctx: QueryCtx, campaignId: string): Promise<string | null> {
  const campaign = await ctx.db
    .query("campaigns")
    .withIndex("by_campaignId", (q) => q.eq("campaignId", campaignId))
    .unique();
  return campaign?.name ?? null;
}

/**
 * THE send-path loader (module shape item 1). Reads the `actionEvents`
 * row, derives `enrollmentKey`/`personId`/`stepId` from `detect.ts`'s own
 * `actionKey` parsers, finds the enrollment with the house
 * `by_personId_and_state` prefix-query idiom (there is no
 * `by_enrollmentId` index), and reads the campaign via `by_campaignId`.
 * An `actionEvents` row with no `actionKey` (a human send, per PRD §3.3's
 * own comment on that field) mirrors nothing: `found: false`, zero
 * downstream fetches.
 */
export const loadTransition = internalQuery({
  args: { eventId: v.id("actionEvents") },
  returns: transitionFactsValidator,
  handler: async (ctx, args): Promise<TransitionFacts> => {
    const event = await ctx.db.get("actionEvents", args.eventId);
    if (!event || !event.actionKey) return NOT_FOUND;

    const personId = personIdFromActionKey(event.actionKey);
    const enrollmentKey = enrollmentIdFromActionKey(event.actionKey);
    const stepId = stepIdFromActionKey(event.actionKey);
    if (!personId || !enrollmentKey || !stepId) return NOT_FOUND;

    const candidates = await ctx.db
      .query("enrollments")
      .withIndex("by_personId_and_state", (q) => q.eq("personId", personId))
      .take(ENROLLMENT_SCAN_CAP);
    const enrollment = candidates.find((row) => row.enrollmentId === enrollmentKey) ?? null;
    if (!enrollment) return NOT_FOUND;

    const campaignName = await campaignNameFor(ctx, enrollment.campaignId);
    const stepText = enrollment.steps.find((s) => s.stepId === stepId)?.text ?? null;

    return {
      found: true,
      attioRecordId: enrollment.attioRecordId,
      personId: enrollment.personId,
      campaignId: enrollment.campaignId,
      campaignName,
      stepId,
      stepText,
      outcome: event.outcome,
      actionType: event.actionType,
      chargeAt: event.chargeAt,
      terminalOutcome: enrollment.terminalOutcome ?? null,
      endedAt: enrollment.endedAt ?? null,
      state: enrollment.state,
      replyDetectedAt: enrollment.replyDetectedAt ?? null,
      acceptDetectedAt: enrollment.acceptDetectedAt ?? null,
      withdrawnAt: enrollment.withdrawnAt ?? null,
    };
  },
});

/**
 * THE detection-path loader. `mirrorEvent` is given `enrollmentId`
 * directly (its caller already resolved the join `detect.ts` owns), so
 * this reads the enrollment by id rather than parsing an `actionKey` —
 * there is no actionEvents row to read on this path at all. Same shape as
 * `loadTransition`'s return; the send-only fields (`stepId`, `stepText`,
 * `outcome`, `actionType`, `chargeAt`) are not applicable here.
 */
export const loadEnrollmentFacts = internalQuery({
  args: { enrollmentId: v.id("enrollments") },
  returns: transitionFactsValidator,
  handler: async (ctx, args): Promise<TransitionFacts> => {
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) return NOT_FOUND;
    const campaignName = await campaignNameFor(ctx, enrollment.campaignId);
    return {
      found: true,
      attioRecordId: enrollment.attioRecordId,
      personId: enrollment.personId,
      campaignId: enrollment.campaignId,
      campaignName,
      stepId: null,
      stepText: null,
      outcome: null,
      actionType: null,
      chargeAt: 0,
      terminalOutcome: enrollment.terminalOutcome ?? null,
      endedAt: enrollment.endedAt ?? null,
      state: enrollment.state,
      replyDetectedAt: enrollment.replyDetectedAt ?? null,
      acceptDetectedAt: enrollment.acceptDetectedAt ?? null,
      withdrawnAt: enrollment.withdrawnAt ?? null,
    };
  },
});

// ===========================================================================
// 2 · transitionFor — PURE, exported for tests (module shape item 2).
// ===========================================================================

/** The §8.1 rows this file mirrors. `"enrolled"` is NOT here (Python's
 * dispatcher writes that row at order time) and `"stopped"` is NOT here
 * (§8.1: the one write a human makes by hand). */
export type Transition =
  | "invited"
  | "accepted"
  | "message_sent"
  | "replied"
  | "withdrawn"
  | "completed";

export type TransitionInput = {
  /** actionEvents.actionType: "invite" | "message" | "withdraw"
   * (sequence.ts's own `actionTypeForStep` — the coarse category; the fine
   * step id "m1"/"m2"/"m3" lives on `TransitionFacts.stepId` instead, for
   * `step_reached`, not for this decision). */
  actionType?: string | null;
  /** actionEvents.outcome. Only "sent" ever maps to a transition. */
  outcome?: string | null;
  /** Set by the detection path (`mirrorEvent`) only. */
  detected?: "accepted" | "replied" | "withdrawn" | null;
  terminalOutcome?: string | null;
  endedAt?: number | null;
};

/**
 * Map, verbatim from the unit spec: `actionType "invite"` + outcome
 * `"sent"` -> `invited`; `"message"` + `"sent"` -> `message_sent`;
 * `"withdraw"` + `"sent"` -> `withdrawn`; detection-side `"accepted"` /
 * `"replied"` / `"withdrawn"` (the poll.ts machine-withdrawal branch); an
 * enrollment with `endedAt` set and
 * `terminalOutcome === "completed_no_reply"` -> `completed`. Anything
 * else -> `null` (an `"enrolled"`-shaped input, a `"stopped"`-shaped
 * input, or genuinely nothing recognisable): write nothing, return, log
 * one line — the caller's job, not this pure function's.
 */
export function transitionFor(input: TransitionInput): Transition | null {
  if (input.detected === "withdrawn") return "withdrawn";
  if (input.detected === "accepted") return "accepted";
  if (input.detected === "replied") return "replied";
  if (input.outcome === "sent") {
    if (input.actionType === "invite") return "invited";
    if (input.actionType === "message") return "message_sent";
    if (input.actionType === "withdraw") return "withdrawn";
  }
  if (input.endedAt != null && input.terminalOutcome === "completed_no_reply") {
    return "completed";
  }
  return null;
}

// ===========================================================================
// 3 · attioWrites — PURE, exported, THE §8.1 TABLE AS DATA (module shape
// item 3).
// ===========================================================================

export type MirrorPlan = {
  person: Record<string, unknown>;
  company: Record<string, unknown>;
  enrollment: Record<string, unknown>;
  activity: {
    event_type: string;
    direction: "Outbound" | "Inbound";
    content: string;
    occurred_at: string;
    provider_event_id: string;
  } | null;
};

export type AttioWriteFacts = {
  /** UTC date, "YYYY-MM-DD" — `_today()`, ported: the CURRENT day the
   * mirror runs, never the event's own `occurred_at` day. */
  today: string;
  /** Full ISO instant for the activity's `occurred_at` — this IS the
   * event's own time (chargeAt for a send, the caller's `occurredAt` for
   * a detection). */
  occurredAtIso: string;
  providerEventId: string;
  /** The person's `contact_status` right now, for the never-downgrade
   * rule on `invited`. `null` means absent. */
  currentContactStatus: string | null;
  /** Whether the Attio enrollment's `first_sent` is currently blank. */
  firstSentBlank: boolean;
  /** The Attio enrollment's CURRENT `replies` count, read fresh — never
   * this engine's own guess — so the +1 lands on the true current value. */
  currentReplies: number;
  /** The company's CURRENT `sweep_state`, read fresh, relevant to
   * `completed` only. `null` means absent/unknown, never treated as
   * `"Blocked"`. */
  currentSweepState: string | null;
  /** "m1" | "m2" | "m3", for `message_sent`'s `step_reached`. */
  stepId: string | null;
  /** The message text, for `message_sent` and `replied`'s activity
   * content. `null`/absent renders as `""`. */
  content: string | null;
  cooldownDays: number;
  /** The enrollment's actual completion date (YYYY-MM-DD), derived from
   * `endedAt` — relevant to `completed` only. NEVER `today`: a duplicate-
   * scheduled `completed` mirror that happens to run on a later day must
   * still anchor `ended_date`/`next_sweep` to the day the enrollment
   * actually ended, not the day this particular run fired, or a re-run
   * pushes `next_sweep` past the decided cooldown every time it fires. */
  completedDateIso: string;
};

// Attio select values are written by OPTION TITLE. The slugs that stood here
// ("connection_request_sent", …) are not options, so every activity create
// 400'd and each first live invite raised attio_mirror_failed (2026-10-10).
// linkedin_activities.event_type has no withdrawn option: no activity row.
const ACTIVITY_EVENT_TYPE: Record<Transition, string | null> = {
  invited: "Connection request sent",
  accepted: "Connection accepted",
  message_sent: "Message sent",
  replied: "Reply received",
  withdrawn: null,
  completed: null,
};

const ACTIVITY_DIRECTION: Record<Transition, "Outbound" | "Inbound" | null> = {
  invited: "Outbound",
  accepted: "Inbound",
  message_sent: "Outbound",
  replied: "Inbound",
  withdrawn: "Outbound",
  completed: null,
};

/** Never write these from the LinkedIn lane — see the header. Executable
 * guardrails, not comments: `assertNoBannedFields` throws on a violation,
 * and `attioWrites` calls it on its own output before returning. */
export const BANNED_ENROLLMENT_FIELDS = ["emails_sent", "opens", "clicks"] as const;
export const BANNED_OUTCOMES = ["Bounced"] as const;

export function assertNoBannedFields(plan: MirrorPlan): void {
  for (const bucket of [plan.person, plan.company, plan.enrollment]) {
    for (const field of BANNED_ENROLLMENT_FIELDS) {
      if (Object.prototype.hasOwnProperty.call(bucket, field)) {
        throw new Error(`attio mirror: banned field "${field}" in a write plan`);
      }
    }
    const outcome = bucket.outcome;
    if (typeof outcome === "string" && (BANNED_OUTCOMES as readonly string[]).includes(outcome)) {
      throw new Error(`attio mirror: banned outcome "${outcome}" in a write plan`);
    }
  }
}

function addDaysIso(dateIso: string, days: number): string {
  const d = new Date(`${dateIso}T00:00:00.000Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/**
 * THE §8.1 TRANSITION TABLE, verbatim. The single place a reviewer checks
 * the table against the PRD — every row below is one row of §8.1's
 * markdown table, field for field.
 */
export function attioWrites(t: Transition, facts: AttioWriteFacts): MirrorPlan {
  const person: Record<string, unknown> = {};
  const company: Record<string, unknown> = {};
  const enrollment: Record<string, unknown> = {};

  switch (t) {
    case "invited": {
      person.last_contacted = facts.today;
      // Never downgrade a further-along status — only write "In sequence"
      // when the current value is absent or "Not contacted".
      if (facts.currentContactStatus === null || facts.currentContactStatus === "Not contacted") {
        person.contact_status = "In sequence";
      }
      // company: {} BY DESIGN. account_state.account_view() derives "In
      // sequence" from enrollment recency; a write here would race the
      // computed state and could stomp a human's "Blocked" marker.
      enrollment.last_contacted = facts.today;
      if (facts.firstSentBlank) enrollment.first_sent = facts.today;
      enrollment.step_reached = "invite";
      break;
    }
    case "accepted": {
      // person: {} — an accept is a touch, not a reply. company: {}.
      enrollment.last_contacted = facts.today;
      break;
    }
    case "message_sent": {
      person.last_contacted = facts.today;
      enrollment.last_contacted = facts.today;
      enrollment.step_reached = facts.stepId ?? "";
      break;
    }
    case "replied": {
      person.last_replied = facts.today;
      enrollment.replied_date = facts.today;
      // Guarded by the receipt: this branch runs only when this call is
      // about to create the reply's OWN activity row (see runMirror) —
      // never a speculative bump.
      enrollment.replies = facts.currentReplies + 1;
      break;
    }
    case "withdrawn": {
      // D6, closed: withdrawal rides in step_reached. There is no sixth
      // outcome value — "Completed - no reply" never "Withdrawn".
      enrollment.outcome = "Completed - no reply";
      enrollment.step_reached = "invite_withdrawn";
      break;
    }
    case "completed": {
      enrollment.outcome = "Completed - no reply";
      // `completedDateIso`, not `today` — see the field's own comment.
      enrollment.ended_date = facts.completedDateIso;
      // "Blocked" is the highest-precedence human marker (account_state.
      // account_view's rule 1) and nothing in this codebase may overwrite
      // it — events.py::company_sweep_state's own reasoning, ported.
      if (facts.currentSweepState !== "Blocked") {
        company.sweep_state = "Cooling";
        company.next_sweep = addDaysIso(facts.completedDateIso, facts.cooldownDays);
      }
      break;
    }
  }

  const eventType = ACTIVITY_EVENT_TYPE[t];
  const direction = ACTIVITY_DIRECTION[t];
  const activity: MirrorPlan["activity"] =
    eventType && direction
      ? {
          event_type: eventType,
          direction,
          content: facts.content ?? "",
          occurred_at: facts.occurredAtIso,
          provider_event_id: facts.providerEventId,
        }
      : null;

  const plan: MirrorPlan = { person, company, enrollment, activity };
  assertNoBannedFields(plan);
  return plan;
}

// ===========================================================================
// activityExists — pre-D7 fallback, ported EXACTLY from
// tools/ingest/events.py::_activity_exists (module shape item 5, the
// receipt check).
// ===========================================================================

function rowValue(row: unknown, slug: string): unknown {
  if (typeof row !== "object" || row === null) return undefined;
  const values = (row as Record<string, unknown>).values;
  if (typeof values !== "object" || values === null) return undefined;
  const entries = (values as Record<string, unknown>)[slug];
  if (!Array.isArray(entries) || entries.length === 0) return undefined;
  const first = entries[0];
  if (typeof first !== "object" || first === null) return undefined;
  const firstObj = first as Record<string, unknown>;
  if (firstObj.value !== undefined && firstObj.value !== null) return firstObj.value;
  const option = firstObj.option;
  if (typeof option === "object" && option !== null) {
    return (option as Record<string, unknown>).title;
  }
  return undefined;
}

function rowRecordId(row: unknown): string | null {
  if (typeof row !== "object" || row === null) return null;
  const id = (row as Record<string, unknown>).id;
  if (typeof id !== "object" || id === null) return null;
  const recordId = (id as Record<string, unknown>).record_id;
  return typeof recordId === "string" ? recordId : null;
}

function rowRefIds(row: unknown, slug: string): string[] {
  if (typeof row !== "object" || row === null) return [];
  const values = (row as Record<string, unknown>).values;
  if (typeof values !== "object" || values === null) return [];
  const entries = (values as Record<string, unknown>)[slug];
  if (!Array.isArray(entries)) return [];
  const out: string[] = [];
  for (const entry of entries) {
    if (typeof entry === "object" && entry !== null) {
      const id = (entry as Record<string, unknown>).target_record_id;
      if (typeof id === "string") out.push(id);
    }
  }
  return out;
}

/**
 * `provider_event_id` is the key from here on (D7). This fallback exists
 * ONLY for activity rows written before D7, which carry no
 * `provider_event_id` at all: `tools/ingest/events.py::_activity_exists`,
 * ported exactly — content equality (truncated to 2000 chars) for a
 * message-bearing event, else `event_type` + `occurred_at` equality — and
 * it bails to `false` (never a false positive) when neither key is
 * available at all.
 */
export function activityExists(
  rows: readonly unknown[],
  input: { providerEventId: string; eventType: string; occurredAtIso: string; content: string | null },
): boolean {
  const anyRowCarriesProviderEventId = rows.some(
    (row) => rowValue(row, "provider_event_id") !== undefined,
  );
  if (anyRowCarriesProviderEventId) {
    return rows.some((row) => rowValue(row, "provider_event_id") === input.providerEventId);
  }

  const message = input.content ?? "";
  const occurredAt = input.occurredAtIso ?? "";
  if (!message && !occurredAt) return false;
  if (message) {
    return rows.some((row) => rowValue(row, "content") === message.slice(0, 2000));
  }
  return rows.some(
    (row) => rowValue(row, "event_type") === input.eventType && rowValue(row, "occurred_at") === occurredAt,
  );
}

// ===========================================================================
// 4 · THE HTTP CLIENT — exactly three verbs. See the file header.
// ===========================================================================

export type AttioResult<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number | null; error: string };

async function attioFetch(
  fetchImpl: typeof fetch,
  method: "POST" | "PUT",
  path: string,
  apiKey: string,
  body: unknown,
): Promise<AttioResult<unknown>> {
  let res: Response;
  try {
    res = await fetchImpl(`${ATTIO_BASE}${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(ATTIO_TIMEOUT_MS),
    });
  } catch (err) {
    const timedOut = err instanceof Error && err.name === "TimeoutError";
    return { ok: false, status: null, error: timedOut ? "timeout" : "network" };
  }
  if (!res.ok) {
    return { ok: false, status: res.status, error: `http_${res.status}` };
  }
  try {
    const json = await res.json();
    return { ok: true, status: res.status, data: json };
  } catch {
    return { ok: false, status: res.status, error: "invalid_json" };
  }
}

/** POST /objects/{object}/records/query. Never PATCH, never
 * `matching_attribute`, never `/attributes` or `/options` — see the file
 * header. */
export async function queryRecords(
  object: string,
  filter: Record<string, unknown> | undefined,
  limit: number,
  fetchImpl?: typeof fetch,
  apiKey?: string,
): Promise<AttioResult<unknown[]>> {
  const impl = fetchImpl ?? globalThis.fetch;
  const key = apiKey ?? env.ATTIO_API_KEY;
  const body: Record<string, unknown> = { limit };
  if (filter) body.filter = filter;
  const res = await attioFetch(impl, "POST", `/objects/${object}/records/query`, key, body);
  if (!res.ok) return res;
  const data = (res.data as { data?: unknown[] } | null)?.data;
  return { ok: true, status: res.status, data: Array.isArray(data) ? data : [] };
}

/** PUT /objects/{object}/records/{id} — THE DEFAULT for every field write
 * (`tools/ingest/attio.py::merge`): touches only the fields sent, REPLACES
 * a multiselect wholesale, never appends. */
export async function putRecord(
  object: string,
  recordId: string,
  values: Record<string, unknown>,
  fetchImpl?: typeof fetch,
  apiKey?: string,
): Promise<AttioResult<unknown>> {
  const impl = fetchImpl ?? globalThis.fetch;
  const key = apiKey ?? env.ATTIO_API_KEY;
  return attioFetch(impl, "PUT", `/objects/${object}/records/${encodeURIComponent(recordId)}`, key, {
    data: { values },
  });
}

/** POST /objects/{object}/records. The one call this file makes that
 * creates rather than updates — used only for `linkedin_activities`, the
 * receipt itself. */
export async function createRecord(
  object: string,
  values: Record<string, unknown>,
  fetchImpl?: typeof fetch,
  apiKey?: string,
): Promise<AttioResult<unknown>> {
  const impl = fetchImpl ?? globalThis.fetch;
  const key = apiKey ?? env.ATTIO_API_KEY;
  return attioFetch(impl, "POST", `/objects/${object}/records`, key, { data: { values } });
}

// ===========================================================================
// 5 · runMirror — the shared helper both entry points funnel into (module
// shape item 5).
// ===========================================================================

type FoundTransitionFacts = Extract<TransitionFacts, { found: true }>;

type MirrorRequest = {
  facts: FoundTransitionFacts;
  transition: Transition;
  providerEventId: string;
  /** The event's OWN instant — chargeAt for a send, the caller's
   * `occurredAt` for a detection. Used for the activity's `occurred_at`
   * ONLY, never for `today` (see AttioWriteFacts.today's own comment). */
  occurredAtMs: number;
  content: string | null;
  /** Present for the send path only — see open issue 2 above. */
  failureEventId: Id<"actionEvents"> | null;
  /** The detection path's alert key when there is no actionEvents id. */
  failureEnrollmentId?: Id<"enrollments">;
};

function logLine(fields: Record<string, unknown>): void {
  console.log(JSON.stringify({ at: "attio.mirror", ...fields }));
}

async function runMirror(ctx: ActionCtx, req: MirrorRequest): Promise<void> {
  const { facts, transition, providerEventId, occurredAtMs, content, failureEventId } = req;
  const apiKey = env.ATTIO_API_KEY;

  // Orders placed with no Attio record by design (Riverwell, named Northwell then; Luka
  // 2026-11-10: "no attio for this work"; its tracking lives in a Google
  // Sheet). Nothing to mirror, so no Attio call and no failure alert.
  if (!facts.attioRecordId) {
    logLine({ eventId: failureEventId, providerEventId, transition, outcome: "skipped", reason: "no_attio_record" });
    return;
  }

  async function fail(code: string): Promise<void> {
    logLine({ eventId: failureEventId, providerEventId, transition, outcome: "failed", code });
    // See open issue 2: only the send path has a real actionEvents id to
    // attach an alert to.
    if (SCHEDULE_DOWNSTREAM && failureEventId) {
      await ctx.scheduler.runAfter(0, SLACK_ALERT, { eventId: failureEventId, kind: "attio_mirror_failed" });
    } else if (SCHEDULE_DOWNSTREAM && req.failureEnrollmentId) {
      await ctx.scheduler.runAfter(0, ALERT_RAISE, {
        kind: "attio_mirror_failed",
        at: Date.now(),
        enrollmentId: req.failureEnrollmentId,
      });
    }
  }

  // (c) Resolve the Attio enrollment record — events.py::open_enrollment's
  // rule, ported: match by campaign_name, else the most recent Active
  // row, else the first row at all. A record-reference filter names the
  // field.
  const enrollmentQuery = await queryRecords(
    "campaign_enrollments",
    { person: { target_record_id: facts.personId } },
    50,
    undefined,
    apiKey,
  );
  if (!enrollmentQuery.ok) return fail(`enrollment_query_${enrollmentQuery.status ?? "network"}`);
  const enrollmentRows = enrollmentQuery.data;
  const enrollmentRecord =
    enrollmentRows.find((row) => rowValue(row, "campaign_name") === facts.campaignId) ??
    enrollmentRows.find((row) => rowValue(row, "outcome") === "Active") ??
    enrollmentRows[0] ??
    null;
  if (!enrollmentRecord) return fail("no_enrollment_record");
  const enrollmentRecordId = rowRecordId(enrollmentRecord);
  if (!enrollmentRecordId) return fail("no_enrollment_record_id");

  // (d) Resolve the company: the enrollment's `company` reference first,
  // the person's second, else none — events.py::company_id, ported.
  let companyId: string | null = rowRefIds(enrollmentRecord, "company")[0] ?? null;

  // Read the person record once — needed for the never-downgrade check
  // AND (when the enrollment carries no company ref) the company
  // fallback, so one read covers both rather than two. Addressed by
  // `attioRecordId` — the same id `putRecord("people", ...)` below writes
  // to — never `personId` (the reference-filter join key used everywhere
  // else): a read and a write that could target different records would
  // make the never-downgrade check meaningless.
  const personQuery = await queryRecords("people", { record_id: facts.attioRecordId }, 1, undefined, apiKey);
  if (!personQuery.ok) return fail(`person_query_${personQuery.status ?? "network"}`);
  const personFound = personQuery.data.length > 0;
  const personRecord = personQuery.data[0] ?? null;
  if (!companyId && personRecord) {
    companyId = rowRefIds(personRecord, "company")[0] ?? null;
  }
  // `null` here must mean "the attribute is genuinely absent on a record
  // we DID read" — never "we don't actually know because the read came
  // back empty" (stale/merged/deleted Attio person id, or a filter Attio
  // silently matches nothing on). The `invited` never-downgrade check
  // below is the only reader of this value, so it is the only place that
  // needs to tell the two apart — same distinction events.py's
  // `SweepStateUnknown` makes for the company read: stop guessing "not
  // further along" for a read that never actually happened.
  const currentContactStatus =
    personRecord !== null ? ((rowValue(personRecord, "contact_status") as string | undefined) ?? null) : null;
  if (transition === "invited" && !personFound) return fail("person_record_not_found");

  // (e) THE RECEIPT CHECK.
  const activityQuery = await queryRecords(
    "linkedin_activities",
    { lead: { target_record_id: facts.personId } },
    25,
    undefined,
    apiKey,
  );
  if (!activityQuery.ok) return fail(`activity_query_${activityQuery.status ?? "network"}`);
  const occurredAtIso = new Date(occurredAtMs).toISOString();
  const eventType = ACTIVITY_EVENT_TYPE[transition];
  if (
    eventType &&
    activityExists(activityQuery.data, { providerEventId, eventType, occurredAtIso, content })
  ) {
    // Already mirrored. Write NOTHING further — this IS the idempotency
    // the file header describes.
    return;
  }

  // (f) On "completed" only: read the company's CURRENT sweep_state, so
  // attioWrites can skip the write when a human has set "Blocked".
  let currentSweepState: string | null = null;
  if (transition === "completed" && companyId) {
    const companyQuery = await queryRecords("companies", { record_id: companyId }, 1, undefined, apiKey);
    if (!companyQuery.ok) return fail(`company_query_${companyQuery.status ?? "network"}`);
    const companyRecord = companyQuery.data[0] ?? null;
    // Same distinction as the person read above: a query that 200s with
    // no rows for a `companyId` we resolved moments ago means the read is
    // unresolved, not that "Blocked" is absent — never let that silently
    // become "not Blocked".
    if (companyRecord === null) return fail("company_record_not_found");
    currentSweepState = (rowValue(companyRecord, "sweep_state") as string | undefined) ?? null;
  }

  const firstSentBlank = !rowValue(enrollmentRecord, "first_sent");
  const currentRepliesRaw = rowValue(enrollmentRecord, "replies");
  const currentReplies = typeof currentRepliesRaw === "number" ? currentRepliesRaw : 0;

  const nowMs = Date.now();
  const todayIso = new Date(nowMs).toISOString().slice(0, 10);
  // `completed`'s own date, from the enrollment's actual `endedAt` — never
  // `today` (the day THIS run happens to fire). `transitionFor` only ever
  // yields "completed" when `endedAt` is set, so the `todayIso` fallback
  // below is defensive, not an expected path.
  const completedDateIso =
    facts.endedAt != null ? new Date(facts.endedAt).toISOString().slice(0, 10) : todayIso;

  // (g) attioWrites — THE §8.1 TABLE AS DATA.
  const plan = attioWrites(transition, {
    today: todayIso,
    occurredAtIso,
    providerEventId,
    currentContactStatus,
    firstSentBlank,
    currentReplies,
    currentSweepState,
    stepId: facts.stepId,
    content,
    cooldownDays: COOLDOWN_DAYS,
    completedDateIso,
  });

  // (h) Write. Field writes FIRST, activity LAST. Every field write here
  // is an absolute value (never a read-modify-write the corollary above
  // wouldn't already cover) EXCEPT `replied`'s `enrollment.replies`,
  // which is guarded by the receipt query (step e) having already run —
  // a genuine double-schedule of the SAME event is caught there before
  // any write happens at all. Putting the activity row (the receipt)
  // last means a field-write failure (network blip, a 500 on one of
  // three PUTs) leaves NO receipt behind, so `repairMirrors`' retry sees
  // an unmirrored row and redoes the whole plan — every field write
  // above converges to the same state on a repeat, so that redo is safe.
  // The one residual gap: if an enrollment PUT for `replied` succeeds and
  // ONLY the activity create then fails, a retry re-reads `currentReplies`
  // already incremented and adds 1 again. Narrower and rarer than the
  // previous defect (any of the three field writes failing lost its data
  // forever, unretryable) but not eliminated — a real gap, not papered
  // over. Closing it fully needs `replies` derived from a per-enrollment
  // count of reply activities rather than a read-modify-write counter,
  // which is out of this unit's scope.
  if (Object.keys(plan.person).length > 0) {
    const res = await putRecord("people", facts.attioRecordId, plan.person, undefined, apiKey);
    if (!res.ok) return fail(`person_put_${res.status ?? "network"}`);
  }
  if (Object.keys(plan.company).length > 0 && companyId) {
    const res = await putRecord("companies", companyId, plan.company, undefined, apiKey);
    if (!res.ok) return fail(`company_put_${res.status ?? "network"}`);
  }
  if (Object.keys(plan.enrollment).length > 0) {
    const res = await putRecord("campaign_enrollments", enrollmentRecordId, plan.enrollment, undefined, apiKey);
    if (!res.ok) return fail(`enrollment_put_${res.status ?? "network"}`);
  }

  if (plan.activity) {
    const created = await createRecord(
      "linkedin_activities",
      {
        event_type: plan.activity.event_type,
        direction: plan.activity.direction,
        content: plan.activity.content,
        occurred_at: plan.activity.occurred_at,
        provider_event_id: plan.activity.provider_event_id,
        lead: [{ target_object: "people", target_record_id: facts.personId }],
      },
      undefined,
      apiKey,
    );
    if (!created.ok) return fail(`activity_create_${created.status ?? "network"}`);
  }
}

// ===========================================================================
// 6 · THE TWO ENTRY POINTS.
// ===========================================================================

/**
 * THE SEND-PATH ENTRY POINT. Callers already exist and are matched
 * exactly, not changed: `send.ts` line ~98 and `reconcile.ts` line ~133
 * both already hold
 * `makeFunctionReference<"action", { eventId: Id<"actionEvents"> }, null>
 * ("attio:mirror")` and already schedule it — `send.record` on an
 * `outcome: "sent"` row, and `reconcile.repairMirrors` from the
 * reconciler pass.
 */
export const mirror = internalAction({
  args: { eventId: v.id("actionEvents") },
  returns: v.null(),
  handler: async (ctx, args): Promise<null> => {
    const facts = await ctx.runQuery(LOAD_TRANSITION_REF, { eventId: args.eventId });
    if (!facts.found) {
      logLine({ eventId: args.eventId, outcome: "skipped", reason: "not_found" });
      return null;
    }

    const transition = transitionFor({
      actionType: facts.actionType,
      outcome: facts.outcome,
      terminalOutcome: facts.terminalOutcome,
      endedAt: facts.endedAt,
    });
    if (!transition) {
      logLine({ eventId: args.eventId, outcome: "skipped", reason: "no_transition" });
      return null;
    }

    await runMirror(ctx, {
      facts,
      transition,
      providerEventId: String(args.eventId),
      occurredAtMs: facts.chargeAt,
      content: facts.stepText,
      failureEventId: args.eventId,
    });
    return null;
  },
});

/**
 * THE DETECTION-PATH ENTRY POINT (module shape item 6). `detect.ts` and
 * `poll.ts` schedule no mirror today (see open issue 1) — this declares
 * the seam the way `send.ts` declared `attio:mirror` itself, and leaves
 * the wiring to WPU5's owner. `transition` is a plain string so a future
 * caller needs no dependency on this file's own `Transition` union at the
 * call site; this handler is the one place that validates it.
 */
export const mirrorEvent = internalAction({
  args: {
    providerEventId: v.string(),
    enrollmentId: v.id("enrollments"),
    transition: v.string(),
    occurredAt: v.number(),
    content: v.optional(v.string()),
  },
  returns: v.null(),
  handler: async (ctx, args): Promise<null> => {
    const facts = await ctx.runQuery(LOAD_ENROLLMENT_FACTS_REF, { enrollmentId: args.enrollmentId });
    if (!facts.found) {
      logLine({ providerEventId: args.providerEventId, outcome: "skipped", reason: "not_found" });
      return null;
    }

    const input: TransitionInput = {};
    if (args.transition === "accepted") input.detected = "accepted";
    else if (args.transition === "replied") input.detected = "replied";
    else if (args.transition === "withdrawn") input.detected = "withdrawn";
    else if (args.transition === "completed") {
      input.endedAt = args.occurredAt;
      input.terminalOutcome = "completed_no_reply";
    }
    const transition = transitionFor(input);
    if (!transition) {
      logLine({ providerEventId: args.providerEventId, outcome: "skipped", reason: "no_transition" });
      return null;
    }

    await runMirror(ctx, {
      facts,
      transition,
      providerEventId: args.providerEventId,
      occurredAtMs: args.occurredAt,
      content: args.content ?? null,
      failureEventId: null,
      failureEnrollmentId: args.enrollmentId,
    });
    return null;
  },
});
