// convex/poll.ts — WPU5-U3, "one paging action, three governed polls, the
// high-water-mark fold, the run report" (PRD §6.1-§6.5, §6.7, §3.6, §2.3's
// poll cadence row; note 05 §5.2; note 02 §(c.2), §(c.3), §(d); note 08
// §2.3, §4.1, §8.3). REPLACES WPU2's stub. Default Convex runtime — no
// "use node" anywhere in this file: fetch and Web Crypto are already in it.
//
// THE THREE POLLS ARE READS, GOVERNED LIKE EVERYTHING ELSE. Each poll type
// (poll_invites, poll_messages, poll_relations) is its own budgeted action
// type with its own cooldown (`pollCooldownUntil`, drawn fresh per
// seat-local day so the offset is never a fixed hour — Unipile's own
// account-lifecycle page names non-randomised relation polling as a
// documented disconnection cause). governor.ts's `isReadAction` branch lets
// a poll run under a pause and under a halt (PRD §2.4): the poll is the
// source of truth (invariant I16), and a halted seat still needs its
// pending pile measured.
//
// ONE ACTION, NEVER ONE PER SEAT. `run` walks a `${seatIndex}|${typeIndex}`
// cursor across every seat and every poll type, re-scheduling itself with
// that cursor if it approaches ACTION_BUDGET_MS (well under the platform's
// 10-minute action cap, note 08 §4.1/§8.3) — only 8 scheduled jobs run at
// once on this deployment class (note 08 §2.3), so this package's entire
// per-invocation scheduled-job budget is two: its own continuation, and the
// reconciler's one mirror-repair job. When the cursor is exhausted — and
// only then — `run` calls `reconcilePass` (./reconcile, U2) as a plain
// inline async call, never `ctx.runAction` and never a schedule, which is
// what makes "the reconciler runs on the same pass, after the polls" true
// with zero extra scheduled-job cost (second-pass G9: this package adds no
// cron of its own).
//
// THE FOLD (applyInvitations/applyRelations/applyMessages below) is the
// high-water-mark table's only writer. Every fold writes the rows a page
// produced, that page's cursor and coverage, and the governing actionEvent's
// resolution IN ONE TRANSACTION (F6): a cursor is never persisted before the
// fetching action returns, and a crash mid-page just re-reads that page,
// which is free because every write on this path is an upsert or a
// no-op-on-dup insert, never a delete. An INCOMPLETE snapshot — a page that
// failed, timed out, or came back at its own row cap — is `coverage:
// "partial"`: the rows we did not see keep their previous state, the cursor
// does not advance, and disappearance is never inferred from a partial page
// (§6.1's weakest source only ever triggers a confirmation read, and it
// does not even do that under partial coverage).
//
// CROSS-UNIT CONTRACT. This unit (U3) owns only poll.ts and poll.test.ts.
//
// ./detect (U1) HAS LANDED (verified against its real source, not guessed):
// `classifyObservedInvitation` and `classifyOutbound` are PURE functions,
// imported directly below. `resolveAccept` and `attributeMessage` are
// themselves `internalMutation`s with their own `ctx.db` access (they own
// the actual writes to `enrollments.acceptDetectedAt`/`acceptSource` and
// `observedInvitations.acceptConfirmedAt`, and to `messages.source` /
// `enrollments.attributionHold`) — a mutation cannot call another mutation
// via `ctx.runMutation` (only `ActionCtx` has that), so `run`'s action-level
// helpers below call them directly from the action, once per item, the same
// way `ops.ts`/`http.ts`/`events.ts`/`reconcile.ts` reference a sibling
// module's registered function they cannot import as a value: through
// `makeFunctionReference("<module>:<name>")` by wire name, never through
// `internal.detect.*` — `_generated/api.d.ts` was last generated before
// `detect.ts` existed and regenerating it needs a real deployment, which is
// outside this package's `files_allowed` and not this unit's to run.
// `applyInvitations`/`applyRelations`/`applyMessages` below therefore do
// NOT write acceptance or attribution state themselves; they fold the rows
// a page produced, persist the cursor/coverage, resolve the governing
// actionEvent, and hand back what the action needs to decide whether to
// call `detect`'s two mutations and whether to keep paging.
//
// ./reconcile (U2) HAS NOT LANDED as of this writing. `reconcilePass` is a
// plain async function (not a registered Convex function — `run` calls it
// inline, never through `ctx.runMutation`/`ctx.runAction`), so a normal
// `import { reconcilePass } from "./reconcile"` is the right shape and will
// resolve the moment the file exists; until then this one import line is
// the sole reason `tsc`/`vitest` cannot run on this package — an
// integration-sequencing fact for the orchestrator, not a defect in this
// unit's own logic. The shape this file calls it with:
//
//   reconcile.reconcilePass(ctx: ActionCtx, input: {
//     now: number; horizonMs: number; unipile: typeof import("./unipile"); scheduleMirrors: boolean;
//   }): Promise<{
//     record: { arrived: number; passed: number; stops: Array<{ id: string; reason: string; detail?: string }> };
//     sequence: { arrived: number; passed: number; stops: Array<{ id: string; reason: string; detail?: string }> };
//   }>
//     The two ledger stages the reconciler owns (reasons.ts's `record` and
//     `sequence` stages) — `run` folds these straight into the one `runs`
//     row it writes for the whole invocation, alongside its own `govern`
//     stage.
//
// COVERAGE HAS NO LEDGER HOME. reasons.py/reasons.ts are not in this
// package's allowed files, so a partial page is recorded ONLY on
// seats.pollState[type].coverage (a declared schema field) — never as a
// `poll:*` string in a `stops[]` or `flags[]` array anywhere.

import { v } from "convex/values";
import { internalAction, internalMutation, internalQuery } from "./_generated/server";
import type { ActionCtx, MutationCtx } from "./_generated/server";
import { internal } from "./_generated/api";
import { makeFunctionReference } from "convex/server";
import type { Doc, Id } from "./_generated/dataModel";

import { decide } from "./governor";
import { makeRng, uniformInt, SEAT_SANITY, localDateKey } from "./pacing";
import type { SeatDescriptor } from "./pacing";
import { readControl, SEAT_SCAN_CAP, RECONCILE_HORIZON_MS } from "./control";
import { recordPendingInvites } from "./seats";
import * as unipile from "./unipile";
import {
  classifyObservedInvitation,
  classifyOutbound,
  enrollmentIdFromActionKey,
  personIdFromActionKey,
} from "./detect";
import type { OurAttempt } from "./detect";
// eslint-disable-next-line import/no-unresolved -- U2, building in the same
// wave; see the header's "CROSS-UNIT CONTRACT" note.
import { reconcilePass } from "./reconcile";
// WPU10 review fix: same plain-import, zero-scheduled-job-cost shape as
// reconcilePass above — see alerts.ts's own `runStandingAlertsSweep` header
// comment (OPEN ISSUE 2's resolution) for why this is called directly here
// instead of through a fifth cron or a `ctx.scheduler` call.
import { runStandingAlertsSweep } from "./alerts";

// Manual function references into ./detect's two writer mutations — see the
// header's "CROSS-UNIT CONTRACT" note. Kept in exact sync with
// detect.test.ts's own JOIN_REF/RESOLVE_ACCEPT_REF/ATTRIBUTE_MESSAGE_REF
// arg/return shapes, which are that file's own record of detect.ts's
// contract.
type ResolveAcceptArgs = {
  seatId: Id<"seats">;
  providerId: string;
  source: string;
  observedAt: number;
  relationCreatedAt?: number;
  now: number;
};
type ResolveAcceptResult = {
  wrote: boolean;
  upgradedSource: boolean;
  needsConfirmation: boolean;
  acceptDetectedAt: number | null;
  acceptSource: string | null;
  enrollmentId: Id<"enrollments"> | null;
  observedInvitationId: Id<"observedInvitations"> | null;
};
const RESOLVE_ACCEPT_REF = makeFunctionReference<"mutation", ResolveAcceptArgs, ResolveAcceptResult>(
  "detect:resolveAccept",
);

type AttributeMessageArgs = {
  messageId: string;
  verdict: "ours" | "human" | "unresolved";
  matchedStepId?: string;
  now: number;
  detail?: string;
};
type AttributeMessageResult = {
  patched: boolean;
  enrollmentId: Id<"enrollments"> | null;
  holdSet: boolean;
  holdCleared: boolean;
  stop: string | null;
};
const ATTRIBUTE_MESSAGE_REF = makeFunctionReference<
  "mutation",
  AttributeMessageArgs,
  AttributeMessageResult
>("detect:attributeMessage");

type ResolveReplyArgs = {
  enrollmentId: Id<"enrollments">;
  messageId: string;
  chatId: string;
  observedAt: number;
  now: number;
};
type ResolveReplyResult = {
  wrote: boolean;
  stop: string | null;
};
const RESOLVE_REPLY_REF = makeFunctionReference<"mutation", ResolveReplyArgs, ResolveReplyResult>(
  "detect:resolveReply",
);

// WPU10 U4 (2026-09-19), closing the WPU4f open issue recorded in attio.ts's
// own header ("NOTHING CALLS mirrorEvent YET"): the disappearance pass below
// schedules the detection-path Attio mirror directly, by wire name — never
// `internal.attio.*` (`_generated/api.d.ts` lists neither `attio` nor
// `reconcile`), the same idiom send.ts, attio.ts and this file's own
// RESOLVE_ACCEPT_REF/ATTRIBUTE_MESSAGE_REF/RESOLVE_REPLY_REF above already
// use.
type AttioMirrorEventArgs = {
  providerEventId: string;
  enrollmentId: Id<"enrollments">;
  transition: string;
  occurredAt: number;
  content?: string;
};
const ATTIO_MIRROR_EVENT_REF = makeFunctionReference<"action", AttioMirrorEventArgs, null>(
  "attio:mirrorEvent",
);

// ---------------------------------------------------------------------------
// Constants (ground truth: the unit brief's own table, restating PRD §2.3's
// poll cadence row and note 08's action-time-limit numbers).
// ---------------------------------------------------------------------------

export const POLL_TYPES = ["poll_invites", "poll_messages", "poll_relations"] as const;
export type PollType = (typeof POLL_TYPES)[number];

export const POLL_INTERVAL_MS: Readonly<Record<PollType, number>> = {
  poll_invites: 3_600_000,
  poll_messages: 3_600_000,
  poll_relations: 4 * 3_600_000,
};

export const POLL_OFFSET_MAX_MS: Readonly<Record<PollType, number>> = {
  poll_invites: 20 * 60_000,
  poll_messages: 20 * 60_000,
  poll_relations: 90 * 60_000,
};

export const DEEP_WALK_INTERVAL_MS = 24 * 3_600_000;

export const RELATIONS_PAGE_LIMIT = 100;
export const INVITES_PAGE_LIMIT = 100;
export const MESSAGES_CHAT_CAP = 20;
export const MESSAGES_PAGE_LIMIT = 50;
export const DEEP_WALK_PAGE_CAP = 20;

// Re-schedule well under note 08 §4.1's 10-minute action cap.
export const ACTION_BUDGET_MS = 7 * 60_000;

export const POLL_SEAT_SCAN_CAP = 100;

// control.ts's own SEAT_SCAN_CAP bounds the same "how many seats can this
// deployment reasonably hold" fact that every other seat-scanning batch
// operation (cancelOpenSlotsBatch, status, seatReport) assumes. Polling more
// seats than that in one pass would silently outrun what the rest of the
// package is built to handle, so this is a module-load-time assertion, not
// a runtime check on a hot path.
if (POLL_SEAT_SCAN_CAP > SEAT_SCAN_CAP) {
  throw new Error(
    `POLL_SEAT_SCAN_CAP (${POLL_SEAT_SCAN_CAP}) must not exceed control.ts's SEAT_SCAN_CAP (${SEAT_SCAN_CAP})`,
  );
}

// Internal safety bounds, not part of the brief's own constants table: how
// many pages this file will walk in a single governed invitations cycle
// (PENDING_STOP's 350-invitation ceiling / INVITES_PAGE_LIMIT's 100 is under
// 4; this gives headroom) and how many rows of a seat's own observed
// invitations / outbox / enrollments it will scan when it needs the whole
// set rather than one indexed lookup. Bounded reads, never `.collect()`.
const INVITE_WALK_PAGE_CAP = 10;
const MESSAGES_CHAT_WALK_PAGE_CAP = 10;
const PENDING_SCAN_CAP = 1000;
const OUTBOX_JOIN_SCAN_CAP = 500;
const ENROLLMENT_SCAN_CAP = 500;

// The house prefix-query idiom for "find the enrollment behind an
// actionKey" (reconcile.ts::findEnrollmentByActionKey, copied in shape
// below): a person holds at most a handful of active slices at once, so 8
// is generous headroom for the `by_personId_and_state` prefix scan. Matches
// detect.ts's own private `ENROLLMENT_BY_PERSON_SCAN_CAP` (not exported, so
// redeclared here rather than imported — same reasoning as attio.ts's own
// `ENROLLMENT_SCAN_CAP` comment).
const ENROLLMENT_BY_PERSON_SCAN_CAP = 8;

// WPU10 U4 (review fix, 2026-09-19): how many machine-withdrawn mirrors one
// disappearance pass schedules AT THE SAME INSTANT. The pass itself walks up
// to PENDING_SCAN_CAP observedInvitations rows; without staggering, a seat
// with an unusually large batch of same-cycle withdrawals could schedule far
// more concurrent actions than note 08 §7.6's 8-concurrent-scheduled-job
// ceiling on this deployment class was ever meant to absorb in one instant.
// PREVIOUSLY this cap dropped every row past the 10th — the mirror was never
// scheduled, and because the row above already patched `resolution` to a
// defined value, the pass's own `if (row.resolution !== undefined) continue`
// guard made that row invisible to every future pass too: a permanent loss,
// not a delay (confirmed by review: a 25-invitation batch mirrored 10 and
// lost 15 forever). FIXED by staggering instead of dropping: every row still
// gets its mirror scheduled, just `Math.floor(index / MIRROR_SCHEDULE_CAP)`
// batches later, `MIRROR_SCHEDULE_STAGGER_MS` apart, so no more than
// MIRROR_SCHEDULE_CAP ever fire in the same instant and nothing is lost.
// `mirrorEvent` -> `runMirror`'s own receipt check (attio.ts step (e),
// `activityExists` on `providerEventId`) makes a mirror idempotent, so
// staggering rather than deduplicating costs nothing extra on a retry.
const MIRROR_SCHEDULE_CAP = 10;

// Gap between stagger batches. 30 minutes is this file's own poll cadence
// (crons.ts: "poll unipile" every 30 minutes) — 2 minutes keeps every batch
// of a same-cycle overflow, however large, comfortably inside the window
// before the NEXT poll invocation starts its own disappearance pass, so
// batches from consecutive cycles are never running at the same instant.
const MIRROR_SCHEDULE_STAGGER_MS = 2 * 60_000;

const NINETY_DAYS_MS = 90 * 24 * 60 * 60 * 1000;
const TWELVE_MONTHS_MS = 365 * 24 * 60 * 60 * 1000;

// PRD §2.3's numbers table, "Total actions per day, all types": 100, hard
// stop 150. Not a per-seat schema field — `seats.caps` carries only
// invite/message/profile_view/withdraw/poll_* keys (schema.ts's own
// comment) — and a read action never reaches governor.ts's group 3 budget
// check that would consume this number anyway (isReadAction returns before
// group 3). It exists here only so `buildSeatDescriptor` can satisfy
// `validateSeat`'s unconditional `totalHardStopDay >= totalDayMax` check at
// decide()'s entry.
const TOTAL_ACTIONS_DAY_MAX = 100;
const TOTAL_ACTIONS_HARD_STOP = 150;

type StopRow = { id: string; reason: string; detail?: string };

const stopRowValidator = v.object({
  id: v.string(),
  reason: v.string(),
  detail: v.optional(v.string()),
});

const pollTypeValidator = v.union(
  v.literal("poll_invites"),
  v.literal("poll_messages"),
  v.literal("poll_relations"),
);

// ---------------------------------------------------------------------------
// The cadence, and why it is not a cron.
// ---------------------------------------------------------------------------

/**
 * Returns null when `lastPolledAt` is null (never polled — eligible now).
 * Otherwise `lastPolledAt + POLL_INTERVAL_MS[type] + uniformInt(seeded, 0,
 * POLL_OFFSET_MAX_MS[type])`. The seat-local DATE is folded into the seed,
 * so the offset is redrawn every day and the poll never lands at a fixed
 * hour (Unipile's own account-lifecycle page names non-randomised relation
 * polling as a documented disconnection cause; `crons.interval({hours:4})`
 * would be a fixed hour by another name).
 *
 * Reads `lastPolledAt` (cadence), NEVER `lastCompletedAt` (freshness). A
 * failed poll still advances `lastPolledAt` (via `failPoll`) so the cadence
 * stays honest, while `lastCompletedAt` stays stale so every freshness
 * check keeps refusing until a poll actually completes.
 */
export function pollCooldownUntil(input: {
  seatId: string;
  type: PollType;
  lastPolledAt: number | null;
  localDate: string;
}): number | null {
  if (input.lastPolledAt === null) return null;
  const rng = makeRng(`${input.seatId}|${input.type}|${input.localDate}`);
  const offset = uniformInt(rng, 0, POLL_OFFSET_MAX_MS[input.type]);
  return input.lastPolledAt + POLL_INTERVAL_MS[input.type] + offset;
}

// ---------------------------------------------------------------------------
// The `${seatIndex}|${typeIndex}` cursor. Pure, tested directly.
// ---------------------------------------------------------------------------

export function formatCursor(seatIndex: number, typeIndex: number): string {
  return `${seatIndex}|${typeIndex}`;
}

export function parseCursor(cursor: string | undefined): { seatIndex: number; typeIndex: number } {
  if (cursor === undefined) return { seatIndex: 0, typeIndex: 0 };
  const parts = cursor.split("|");
  if (parts.length !== 2) {
    throw new Error(`parseCursor: malformed cursor "${cursor}"`);
  }
  const seatIndex = Number(parts[0]);
  const typeIndex = Number(parts[1]);
  if (!Number.isInteger(seatIndex) || seatIndex < 0 || !Number.isInteger(typeIndex) || typeIndex < 0) {
    throw new Error(`parseCursor: malformed cursor "${cursor}"`);
  }
  return { seatIndex, typeIndex };
}

// ---------------------------------------------------------------------------
// pollState helpers.
// ---------------------------------------------------------------------------

type PollStateEntry = {
  cursor?: string;
  lastPolledAt?: number;
  lastCompletedAt?: number;
  coverage: "full" | "partial" | "unknown";
  lastDeepWalkAt?: number;
};

function pollStateOf(seat: Doc<"seats">, type: PollType): PollStateEntry {
  return (seat.pollState[type] as PollStateEntry | undefined) ?? { coverage: "unknown" };
}

/**
 * Builds a valid `pacing.SeatDescriptor` from a live seat document.
 * `validateSeat` runs at `decide()`'s entry for every call, so
 * `caps.invite/message/profile_view` must already be well formed on the
 * seat doc — a seat missing one of them is a provisioning bug this throws
 * on rather than silently working around.
 */
function buildSeatDescriptor(seat: Doc<"seats">): SeatDescriptor {
  const invite = seat.caps.invite;
  const message = seat.caps.message;
  const profileView = seat.caps.profile_view;
  if (!invite || !message || !profileView) {
    throw new Error(
      `buildSeatDescriptor: seat ${seat.seatId} is missing caps.invite/message/profile_view`,
    );
  }
  return {
    seatId: seat.seatId,
    timezone: seat.timezone,
    state: seat.governState,
    rampStage: seat.rampStage as 1 | 2 | 3 | 4,
    caps: {
      invite: {
        dayMax: invite.dayMax,
        hardStopDay: invite.hardStopDay,
        weekMax: invite.weekMax ?? 0,
        hardStopWeek: invite.hardStopWeek ?? 0,
      },
      message: { dayMax: message.dayMax, hardStopDay: message.hardStopDay },
      profile_view: { dayMax: profileView.dayMax, hardStopDay: profileView.hardStopDay },
    },
    totalDayMax: TOTAL_ACTIONS_DAY_MAX,
    totalHardStopDay: TOTAL_ACTIONS_HARD_STOP,
    humanReserve: seat.humanReserve,
    activeDays: seat.activeDays,
    holidays: [],
    sanity: SEAT_SANITY,
  };
}

// ---------------------------------------------------------------------------
// The governed gate.
// ---------------------------------------------------------------------------

export const decidePoll = internalMutation({
  args: {
    seatId: v.id("seats"),
    type: pollTypeValidator,
    now: v.number(),
    localDate: v.string(),
  },
  returns: v.object({
    allow: v.boolean(),
    reason: v.union(v.string(), v.null()),
    nextEligibleAt: v.union(v.number(), v.null()),
    eventId: v.union(v.id("actionEvents"), v.null()),
    cursor: v.union(v.string(), v.null()),
    deepWalkDue: v.boolean(),
    lastSeenAt: v.union(v.number(), v.null()),
  }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`decidePoll: no seat ${args.seatId}`);

    const priorState = pollStateOf(seat, args.type);
    const descriptor = buildSeatDescriptor(seat);
    const control = await readControl(ctx, seat._id);

    const cooldown = pollCooldownUntil({
      seatId: seat.seatId,
      type: args.type,
      lastPolledAt: priorState.lastPolledAt ?? null,
      localDate: args.localDate,
    });

    const decision = decide({
      seat: descriptor,
      actionType: args.type,
      now: args.now,
      control: { globalPaused: control.globalPaused, seatPaused: control.seatPaused, dryRun: control.dryRun },
      mode: "reserve",
      plan: null,
      recipient: null,
      windows: { rows: [], atCap: false, asOf: args.now },
      totals: { rows: [], atCap: false, asOf: args.now },
      health: {
        pendingInvites: seat.pendingInvites,
        invitations: [],
        checkpointCooldownUntil: null,
        pollCooldownUntil: cooldown,
      },
      seatAttemptInFlight: false,
    });

    // Invariant I2: a `decisions` row is inserted every time, allowed or
    // not, snapshot field-for-field with governor.ts's own Decision shape.
    await ctx.db.insert("decisions", {
      seatId: seat._id,
      at: args.now,
      actionType: args.type,
      actionKey: undefined,
      eventId: undefined,
      verdict: decision.verdict,
      reason: decision.reason ?? undefined,
      nextEligibleAt: decision.nextEligibleAt ?? undefined,
      snapshot: decision.snapshot,
      expiresAt: args.now + NINETY_DAYS_MS,
    });

    if (decision.verdict !== "allow") {
      return {
        allow: false,
        reason: decision.reason,
        nextEligibleAt: decision.nextEligibleAt,
        eventId: null,
        cursor: priorState.cursor ?? null,
        deepWalkDue: false,
        lastSeenAt: priorState.lastCompletedAt ?? null,
      };
    }

    const eventId = await ctx.db.insert("actionEvents", {
      seatId: seat._id,
      actionType: args.type,
      reservedAt: args.now,
      chargeAt: args.now,
      chargeBasis: "reserved",
      resolvedAt: undefined,
      completedAt: undefined,
      attemptId: undefined,
      source: "machine",
      cost: 1,
      outcome: "reserved",
      actionKey: undefined,
      fence: seat.fence,
      externalId: undefined,
      targetProviderId: undefined,
      errorType: undefined,
      usagePct: undefined,
    });

    const deepWalkDue =
      args.type === "poll_relations" &&
      (priorState.lastDeepWalkAt === undefined || args.now - priorState.lastDeepWalkAt >= DEEP_WALK_INTERVAL_MS);

    await ctx.db.patch("seats", seat._id, {
      pollState: { ...seat.pollState, [args.type]: { ...priorState, lastPolledAt: args.now } },
    });

    return {
      allow: true,
      reason: null,
      nextEligibleAt: null,
      eventId,
      cursor: priorState.cursor ?? null,
      deepWalkDue,
      lastSeenAt: priorState.lastCompletedAt ?? null,
    };
  },
});

type DecidePollResult = {
  allow: boolean;
  reason: string | null;
  nextEligibleAt: number | null;
  eventId: Id<"actionEvents"> | null;
  cursor: string | null;
  deepWalkDue: boolean;
  lastSeenAt: number | null;
};

// WPU10 U4: resolve a machine-withdrawn observedInvitations row's
// enrollment, so its Attio mirror can be scheduled. `enrollments` has NO
// index on its own string `enrollmentId` field, so this is the house
// prefix-query idiom — exactly reconcile.ts::findEnrollmentByActionKey,
// copied in shape: split the actionKey with detect.ts's own
// `personIdFromActionKey`/`enrollmentIdFromActionKey`, query
// `by_personId_and_state` on personId alone (a legal prefix of that
// two-field index), then match the enrollment's own `enrollmentId` string
// field in JS over the small bounded result. Bounded read, never
// `.collect()`, never `.filter()`.
async function findEnrollmentByActionKeyForMirror(
  ctx: MutationCtx,
  actionKey: string,
): Promise<Doc<"enrollments"> | null> {
  const personId = personIdFromActionKey(actionKey);
  const enrollmentKey = enrollmentIdFromActionKey(actionKey);
  if (personId === null || enrollmentKey === null) return null;
  const rows = await ctx.db
    .query("enrollments")
    .withIndex("by_personId_and_state", (q) => q.eq("personId", personId))
    .take(ENROLLMENT_BY_PERSON_SCAN_CAP);
  return rows.find((row) => row.enrollmentId === enrollmentKey) ?? null;
}

function logMirrorSkip(fields: Record<string, unknown>): void {
  console.log(JSON.stringify({ at: "poll.withdrawn_mirror", outcome: "skipped", ...fields }));
}

// ---------------------------------------------------------------------------
// applyInvitations — the high-water-mark fold (note 02 §(c.2), invariant I11).
// ---------------------------------------------------------------------------

export const applyInvitations = internalMutation({
  args: {
    seatId: v.id("seats"),
    eventId: v.id("actionEvents"),
    items: v.array(v.object({ id: v.string(), invitedUserId: v.string(), sentAt: v.number() })),
    cursor: v.union(v.string(), v.null()),
    coverage: v.union(v.literal("full"), v.literal("partial")),
    now: v.number(),
  },
  returns: v.object({
    inserted: v.number(),
    updated: v.number(),
    resolvedUnknown: v.number(),
    pending: v.number(),
    stops: v.array(stopRowValidator),
  }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`applyInvitations: no seat ${args.seatId}`);

    // The join against our own send log (PRD §6.4's provider_id join,
    // applied to the field this file can actually look up without a new
    // schema index): Unipile's own invitation id, captured on our outbox
    // row's `providerId` once the send returns, for stepId "invite".
    const outboxRows = await ctx.db
      .query("outbox")
      .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", args.seatId))
      .order("desc")
      .take(OUTBOX_JOIN_SCAN_CAP);

    const outboxByInvitationId = new Map<string, { actionKey: string }>();
    // Keyed by ENROLLMENT (`<campaignId>#<personId>`, via detect.ts's own
    // `enrollmentIdFromActionKey`), never by the literal actionKey string:
    // the invite step and the withdraw step for the SAME enrollment carry
    // different actionKeys (`…#invite` vs `…#withdraw`), so comparing raw
    // strings would never match a withdrawal to the invitation it withdrew.
    const withdrawnEnrollmentKeys = new Set<string>();
    // The one-write-in-flight rule (seats.activeAttemptId) means at most one
    // invite-step outbox row is `claimed`/`sending`/`needs_human` at once,
    // system-wide, per seat — detect.ts's own `UNRESOLVED_OUTBOX_STATES`
    // vocabulary decides which. classifyObservedInvitation only reads this
    // when no exact `matchedActionKey` was found.
    let inFlightInviteAttempt: Doc<"outbox"> | null = null;
    for (const row of outboxRows) {
      if (row.stepId === "invite") {
        if (row.providerId) outboxByInvitationId.set(row.providerId, { actionKey: row.actionKey });
        if (row.state === "claimed" || row.state === "sending" || row.state === "needs_human") {
          inFlightInviteAttempt = row;
        }
      }
      if (row.stepId === "withdraw" && row.state === "sent") {
        const key = enrollmentIdFromActionKey(row.actionKey);
        if (key) withdrawnEnrollmentKeys.add(key);
      }
    }
    const ourInviteAttempts: OurAttempt[] = inFlightInviteAttempt
      ? [
          {
            attemptId: inFlightInviteAttempt.attemptId,
            stepId: inFlightInviteAttempt.stepId,
            outboxState: inFlightInviteAttempt.state,
            claimedAt: inFlightInviteAttempt.claimedAt,
            endedAt: null,
            // poll.ts never has the step's own stored body text to compare —
            // only the reconciler does the real normalised-text match
            // (detect.ts's own header: "poll/webhook callers pass attempts
            // with body \"\"", which makes the body_and_window branch
            // structurally unreachable from here).
            body: "",
          },
        ]
      : [];

    let inserted = 0;
    let updated = 0;

    for (const item of args.items) {
      const match = outboxByInvitationId.get(item.id) ?? null;
      const classification = classifyObservedInvitation({
        invitedUserId: item.invitedUserId,
        matchedActionKey: match ? match.actionKey : null,
        ourInviteAttempts: match ? [] : ourInviteAttempts,
      });

      const existing = await ctx.db
        .query("observedInvitations")
        .withIndex("by_seat_and_invitedUserId", (q) =>
          q.eq("seatId", args.seatId).eq("invitedUserId", item.invitedUserId),
        )
        .unique();

      if (!existing) {
        await ctx.db.insert("observedInvitations", {
          seatId: args.seatId,
          invitedUserId: item.invitedUserId,
          firstSeenAt: args.now,
          sentAt: item.sentAt,
          lastSeenPendingAt: args.now,
          actionKey: classification.source === "ours" && match ? match.actionKey : undefined,
          resolvedAt: undefined,
          resolution: undefined,
          resolutionSource: undefined,
          withdrawnBy: undefined,
          acceptConfirmedAt: undefined,
          coverageAtLastSeen: args.coverage,
        });
        inserted += 1;

        // PRD §6.7: "An observed_invitation row with our_action_id null …
        // Counts against the seat's weekly budget as a source='human'
        // action row." Charged exactly once, on first sighting of a
        // genuinely human-sent invitation (never on "ours" — decidePoll's
        // own reservation already charged those — and never on
        // "unresolved", which is still ambiguous with an in-flight
        // attempt of ours). `actionKey` absent is schema.ts's own
        // documented meaning for this row: "Absent means a human sent
        // it". `chargeAt` is the OBSERVED send time, not this poll's
        // processing time, so the row ages out of the rolling window at
        // the same instant a machine-sent invite from that moment would.
        if (classification.source === "human") {
          await ctx.db.insert("actionEvents", {
            seatId: args.seatId,
            actionType: "invite",
            reservedAt: args.now,
            chargeAt: item.sentAt,
            chargeBasis: "observed",
            resolvedAt: args.now,
            completedAt: args.now,
            attemptId: undefined,
            source: "human",
            cost: 1,
            outcome: "sent",
            actionKey: undefined,
            fence: seat.fence,
            externalId: item.id,
            targetProviderId: item.invitedUserId,
            errorType: undefined,
            usagePct: undefined,
          });
        }
      } else {
        // firstSeenAt is NEVER patched after insert (invariant I11); a row
        // is NEVER deleted. Only these two fields move on an ordinary sighting.
        await ctx.db.patch("observedInvitations", existing._id, {
          lastSeenPendingAt: args.now,
          coverageAtLastSeen: args.coverage,
        });
        updated += 1;
      }
    }

    // DISAPPEARANCE, and only under full coverage (F6): a row still pending
    // (no resolution) whose lastSeenPendingAt was not moved to `args.now` by
    // the loop above — on this page or any earlier page of the SAME
    // governed cycle, since every page of one cycle shares the one fixed
    // `now` — was absent from the complete current pending set.
    let resolvedUnknown = 0;
    if (args.coverage === "full") {
      // `.order("desc")`: observedInvitations only grows (invariant I11 —
      // never deleted), so an ascending (oldest-first) take on a seat with
      // more than PENDING_SCAN_CAP rows ever accumulated would permanently
      // wall off every row sent since — old, almost-certainly-already-
      // resolved history would occupy the whole page forever and a newly
      // sent invitation would never be examined again. Newest-first keeps
      // the page were the actually-still-pending rows and the
      // just-resolved rows actually live.
      const priorRows = await ctx.db
        .query("observedInvitations")
        .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", args.seatId))
        .order("desc")
        .take(PENDING_SCAN_CAP);
      // WPU10 U4 (review fix): counts every machine-withdrawn mirror this
      // pass schedules, so far — see MIRROR_SCHEDULE_CAP's own comment.
      // Every one gets scheduled; this index only decides how many
      // MIRROR_SCHEDULE_STAGGER_MS batches out it lands.
      let mirrorsScheduled = 0;
      for (const row of priorRows) {
        if (row.resolution !== undefined) continue;
        if (row.lastSeenPendingAt >= args.now) continue; // touched this cycle
        const enrollmentKey = row.actionKey !== undefined ? enrollmentIdFromActionKey(row.actionKey) : null;
        const withdrawnByMachine = enrollmentKey !== null && withdrawnEnrollmentKeys.has(enrollmentKey);
        await ctx.db.patch("observedInvitations", row._id, {
          resolvedAt: args.now,
          // NEVER "accepted" on disappearance alone (§6.1's weakest source):
          // disappearance does not distinguish accept from reject from
          // expiry from withdrawal.
          resolution: withdrawnByMachine ? "withdrawn" : "unknown",
          resolutionSource: "invitations_diff",
          withdrawnBy: withdrawnByMachine ? "machine" : undefined,
        });
        resolvedUnknown += 1;

        // Schedule the Attio mirror for a MACHINE withdrawal only — a human
        // withdrawal (`withdrawnBy` left undefined above) has no enrollment
        // behind it to prove it, and nothing to mirror (see this file's own
        // header note on WPU10 U4). `providerEventId` is the invitation's
        // own `invitedUserId` (review F11: dedupe is on provider_event_id,
        // not content) — the stable natural key this table is already keyed
        // by (schema.ts's `by_seat_and_invitedUserId` index), never a
        // synthesized id.
        if (withdrawnByMachine) {
          const enrollment =
            row.actionKey !== undefined ? await findEnrollmentByActionKeyForMirror(ctx, row.actionKey) : null;
          if (!enrollment) {
            // A withdrawal with no enrollment behind it: never fabricate an
            // id, just log and move on — the patch above already recorded
            // the resolution.
            logMirrorSkip({ seatId: args.seatId, invitedUserId: row.invitedUserId, reason: "no_enrollment" });
            continue;
          }
          // Stagger, never drop (review fix, see MIRROR_SCHEDULE_CAP's own
          // comment): the first MIRROR_SCHEDULE_CAP mirrors of this pass go
          // out immediately, the next MIRROR_SCHEDULE_CAP one stagger step
          // later, and so on — every row still gets its mirror scheduled.
          const delayMs = Math.floor(mirrorsScheduled / MIRROR_SCHEDULE_CAP) * MIRROR_SCHEDULE_STAGGER_MS;
          await ctx.scheduler.runAfter(delayMs, ATTIO_MIRROR_EVENT_REF, {
            providerEventId: row.invitedUserId,
            enrollmentId: enrollment._id,
            transition: "withdrawn",
            occurredAt: args.now,
          });
          mirrorsScheduled += 1;
        }
      }
    }

    // Same newest-first reasoning as the disappearance pass above: pending
    // rows cluster in recently-sent invitations, so this stays accurate
    // (and PENDING_STOP's 350 is well inside a 1000-row page of the most
    // recent invitations) however large the seat's all-time table grows.
    const allRows = await ctx.db
      .query("observedInvitations")
      .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", args.seatId))
      .order("desc")
      .take(PENDING_SCAN_CAP);
    const pendingCount = allRows.filter((r) => r.resolution === undefined).length;

    const prior = pollStateOf(seat, "poll_invites");
    if (args.coverage === "full") {
      await ctx.db.patch("seats", args.seatId, {
        pollState: {
          ...seat.pollState,
          poll_invites: {
            cursor: args.cursor ?? undefined,
            lastPolledAt: args.now,
            lastCompletedAt: args.now,
            coverage: "full",
          },
        },
        observedInvitesAsOf: args.now,
      });
      await recordPendingInvites(ctx, { seatId: args.seatId, pendingInvites: pendingCount, asOf: args.now });
    } else {
      // Partial: unseen rows keep their previous state (handled above by
      // simply not touching them), the cursor does NOT advance, and
      // lastCompletedAt stays stale.
      await ctx.db.patch("seats", args.seatId, {
        pollState: { ...seat.pollState, poll_invites: { ...prior, coverage: "partial" } },
      });
    }

    await ctx.db.patch("actionEvents", args.eventId, {
      outcome: "sent",
      completedAt: args.now,
      resolvedAt: args.now,
    });

    return { inserted, updated, resolvedUnknown, pending: pendingCount, stops: [] as StopRow[] };
  },
});

// ---------------------------------------------------------------------------
// applyRelations — the confirming read (PRD §6.1 source 2).
// ---------------------------------------------------------------------------

// `detect.resolveAccept` (a sibling mutation, called from the action per
// item — see the header) is this package's ONLY writer of
// `enrollments.acceptDetectedAt`/`acceptSource` and of
// `observedInvitations.acceptConfirmedAt`/`resolution`/`resolutionSource`
// for a relations-poll confirmation. `applyRelations` therefore takes each
// item's ALREADY-COMPUTED resolveAccept result and owns only the cursor,
// coverage and actionEvent bookkeeping for this page — never the accept
// write itself, and never a second write to the same fields.
const relationResolveValidator = v.object({
  memberId: v.string(),
  wrote: v.boolean(),
  hasJoin: v.boolean(), // resolveAccept found EITHER an enrollment or an
  //  observedInvitations row to join to, whatever it did with them
});

export const applyRelations = internalMutation({
  args: {
    seatId: v.id("seats"),
    eventId: v.id("actionEvents"),
    resolved: v.array(relationResolveValidator),
    cursor: v.union(v.string(), v.null()),
    coverage: v.union(v.literal("full"), v.literal("partial")),
    now: v.number(),
    isDeepWalk: v.boolean(),
  },
  returns: v.object({
    newRelations: v.number(),
    confirmed: v.number(),
    stopPaging: v.boolean(),
    stops: v.array(stopRowValidator),
  }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`applyRelations: no seat ${args.seatId}`);

    let confirmed = 0;
    let newRelations = 0;
    for (const r of args.resolved) {
      if (r.wrote) confirmed += 1;
      // "New since the last poll": either resolveAccept actually wrote a
      // fresh acceptDetectedAt this cycle, or the member is entirely
      // unjoinable to anything we already track (no enrollment, no
      // observedInvitations row) — an inbound or otherwise untracked
      // connection we have never recorded before is exactly the kind of
      // change a stable-looking first page must not hide (PRD §6.2's
      // first-page-only rule is "a cost decision, not a proof": an
      // already-known, already-resolved member never counts as new, but an
      // unrecognised one always does, confirmed or not).
      if (r.wrote || !r.hasJoin) newRelations += 1;
    }

    // FIRST PAGE ONLY unless the cursor moved: if this page (not a deep
    // walk) showed nothing new, tell the caller to stop paging deeper. That
    // is a cost decision, not a proof (Unipile documents no ordering or
    // coverage guarantee here) — the deep walk exists precisely to catch
    // what a stable first page can hide.
    const stopPaging = !args.isDeepWalk && newRelations === 0;

    const prior = pollStateOf(seat, "poll_relations");
    if (args.coverage === "full") {
      await ctx.db.patch("seats", args.seatId, {
        pollState: {
          ...seat.pollState,
          poll_relations: {
            cursor: stopPaging ? prior.cursor : args.cursor ?? undefined,
            lastPolledAt: args.now,
            lastCompletedAt: args.now,
            coverage: "full",
            lastDeepWalkAt: args.isDeepWalk ? args.now : prior.lastDeepWalkAt,
          },
        },
      });
    } else {
      await ctx.db.patch("seats", args.seatId, {
        pollState: { ...seat.pollState, poll_relations: { ...prior, coverage: "partial" } },
      });
    }

    await ctx.db.patch("actionEvents", args.eventId, {
      outcome: "sent",
      completedAt: args.now,
      resolvedAt: args.now,
    });

    return { newRelations, confirmed, stopPaging, stops: [] as StopRow[] };
  },
});

// ---------------------------------------------------------------------------
// applyMessages — one document per message, keyed on messageId.
// ---------------------------------------------------------------------------

// One element per outbound (isSender=true) message the fold classified,
// carrying just enough for the action to call `detect.attributeMessage`
// (ATTRIBUTE_MESSAGE_REF) afterward — `applyMessages` never calls it
// directly (a mutation cannot call another mutation; see the header).
const outboundResultValidator = v.object({
  messageId: v.string(),
  verdict: v.union(v.literal("ours"), v.literal("human"), v.literal("unresolved")),
  matchedStepId: v.union(v.string(), v.null()),
});

// One element per inbound (isSender=false) message matched to an
// enrollment, carrying just enough for the action to call
// `detect.resolveReply` (RESOLVE_REPLY_REF) afterward — stop rule 1 (PRD
// §5.6, §6.7 case 1). `applyMessages` never calls it directly (a mutation
// cannot call another mutation; see the header).
const replyResultValidator = v.object({
  enrollmentId: v.id("enrollments"),
  messageId: v.string(),
  chatId: v.string(),
  sentAt: v.number(),
});

export const applyMessages = internalMutation({
  args: {
    seatId: v.id("seats"),
    eventId: v.id("actionEvents"),
    chatId: v.string(),
    items: v.array(
      v.object({
        id: v.string(),
        isSender: v.boolean(),
        messageType: v.string(),
        text: v.string(),
        sentAt: v.number(),
      }),
    ),
    now: v.number(),
    // WPU15c: the chat's enrollment when the caller already holds it
    // (send.ts's pre-send refresh). Trusted only if it really owns this
    // chat on this seat; otherwise the scan below joins exactly as before.
    enrollmentId: v.optional(v.id("enrollments")),
  },
  returns: v.object({
    inserted: v.number(),
    skipped: v.number(),
    // Already stored (by the webhook, or by a pass that died before its
    // detect call) but not yet settled by detection: handed to the action
    // in `outbound`/`replies` exactly like a fresh insert (WPU15b).
    redriven: v.number(),
    outbound: v.array(outboundResultValidator),
    replies: v.array(replyResultValidator),
  }),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`applyMessages: no seat ${args.seatId}`);

    let enrollment: Doc<"enrollments"> | null = null;
    if (args.enrollmentId !== undefined) {
      const known = await ctx.db.get("enrollments", args.enrollmentId);
      if (known !== null && known.seatId === args.seatId && known.chatId === args.chatId) enrollment = known;
    }
    if (enrollment === null) {
      const candidateEnrollments = await ctx.db
        .query("enrollments")
        .withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", args.seatId))
        .take(ENROLLMENT_SCAN_CAP);
      enrollment = candidateEnrollments.find((e) => e.chatId === args.chatId) ?? null;
    }

    // The one-write-in-flight rule (seats.activeAttemptId) means there is at
    // most one outbox row `claimed`/`sending`/`needs_human` for this seat at
    // any instant, system-wide — reading that one slot is cheaper and just
    // as correct as scanning outbox state for it, and is what makes "an
    // unmatched outbound message with one of our own attempts in flight"
    // checkable at all without a new index. `classifyOutbound` decides
    // in-flight-ness itself from `outboxState` against its own
    // `UNRESOLVED_OUTBOX_STATES` list, so this only needs to hand it a
    // zero-or-one-element attempt array, body always "" (see the header:
    // only the reconciler passes a real stored body).
    const activeAttempt =
      seat.activeAttemptId && seat.activeAttemptOutboxId
        ? await ctx.db.get("outbox", seat.activeAttemptOutboxId)
        : null;
    const isMessageAttempt =
      activeAttempt !== null &&
      (activeAttempt.stepId === "m1" || activeAttempt.stepId === "m2" || activeAttempt.stepId === "m3");
    const attempts: OurAttempt[] =
      isMessageAttempt && activeAttempt !== null
        ? [
            {
              attemptId: activeAttempt.attemptId,
              stepId: activeAttempt.stepId,
              outboxState: activeAttempt.state,
              claimedAt: activeAttempt.claimedAt,
              endedAt: null,
              body: "",
            },
          ]
        : [];

    const outboxRows = await ctx.db
      .query("outbox")
      .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", args.seatId))
      .order("desc")
      .take(OUTBOX_JOIN_SCAN_CAP);
    const ourMessageIds: string[] = [];
    for (const row of outboxRows) {
      if (row.providerId && (row.stepId === "m1" || row.stepId === "m2" || row.stepId === "m3")) {
        ourMessageIds.push(row.providerId);
      }
    }

    let inserted = 0;
    let skipped = 0;
    let redriven = 0;
    const outbound: Array<{ messageId: string; verdict: "ours" | "human" | "unresolved"; matchedStepId: string | null }> = [];
    const replies: Array<{ enrollmentId: Id<"enrollments">; messageId: string; chatId: string; sentAt: number }> = [];

    for (const item of args.items) {
      const existing = await ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", item.id))
        .unique();
      if (existing) {
        // WPU15b. A stored row is NOT proof the message went through
        // detection. The webhook stores v1 message_received first with no
        // message_type, so a prospect's reply lands "unresolved" and
        // events.ts never writes enrollments; an earlier pass of this poll
        // can also die between this mutation and its detect call. The poll
        // is the source of truth (invariant I16), so a row detection has
        // not settled goes through the SAME path a poll-first message takes
        // below, whoever stored it. Settled rows stay skipped, and both
        // detect mutations are idempotent (resolveReply writes the stop and
        // schedules the Attio mirror only on a first reply), so this never
        // double-stops or double-mirrors.
        //
        // The poll's own chat join first, exactly as a fresh insert uses it;
        // the webhook's join (from earlier rows in the chat) otherwise.
        const rowEnrollmentId = enrollment?._id ?? existing.enrollmentId;
        if (!item.isSender) {
          // Settled = stored exactly as a poll-first insert would store it.
          const rowSettled =
            existing.isSender === false && existing.source === "inbound" && existing.attributionResolvedAt !== undefined;
          // Settled = the enrollment already carries a reply or an end,
          // resolveReply's own two no-op guards.
          const replyTarget = enrollment ?? (existing.enrollmentId ? await ctx.db.get("enrollments", existing.enrollmentId) : null);
          const replyPending =
            replyTarget !== null && replyTarget.replyDetectedAt === undefined && replyTarget.endedAt === undefined;
          if (rowSettled && !replyPending) {
            skipped += 1;
            continue;
          }
          if (!rowSettled) {
            await ctx.db.patch("messages", existing._id, {
              isSender: false,
              messageType: item.messageType,
              enrollmentId: rowEnrollmentId,
              source: "inbound",
              attributionResolvedAt: args.now,
            });
          }
          if (replyPending) {
            replies.push({ enrollmentId: replyTarget._id, messageId: item.id, chatId: args.chatId, sentAt: item.sentAt });
          }
        } else {
          // attributionResolvedAt on an outbound row is a final verdict:
          // attributeMessage ran, or the webhook proved it ours (an
          // INVITATION echo or an m1/m2/m3 id match). An "unresolved" hold
          // attributeMessage set is the reconciler's to clear, not ours.
          if (existing.isSender === true && existing.attributionResolvedAt !== undefined) {
            skipped += 1;
            continue;
          }
          const classification = classifyOutbound({
            isSender: true,
            messageType: item.messageType,
            messageId: item.id,
            sentAt: item.sentAt,
            text: item.text,
            ourMessageIds,
            attempts,
          });
          // attributeMessage reads enrollmentId off this row, so the join
          // must be on the row before the action calls it.
          await ctx.db.patch("messages", existing._id, {
            isSender: true,
            messageType: item.messageType,
            enrollmentId: rowEnrollmentId,
          });
          outbound.push({
            messageId: item.id,
            verdict: classification.verdict,
            matchedStepId: classification.matchedStepId,
          });
        }
        redriven += 1;
        continue;
      }

      let source: "ours" | "human" | "inbound" | "unresolved";

      if (!item.isSender) {
        // Their side of the wire. classifyOutbound refuses an inbound
        // message outright (it is outbound-only). "Their reply ends the
        // sequence" (§6.7 case 1) is detect.ts's resolveReply, called by
        // the action below from `replies` — never a write this mutation
        // makes directly (a mutation cannot call another mutation).
        source = "inbound";
        if (enrollment) {
          replies.push({ enrollmentId: enrollment._id, messageId: item.id, chatId: args.chatId, sentAt: item.sentAt });
        }
      } else {
        const classification = classifyOutbound({
          isSender: true,
          messageType: item.messageType,
          messageId: item.id,
          sentAt: item.sentAt,
          text: item.text,
          ourMessageIds,
          attempts,
        });
        source = classification.verdict;
        outbound.push({
          messageId: item.id,
          verdict: classification.verdict,
          matchedStepId: classification.matchedStepId,
        });
      }

      await ctx.db.insert("messages", {
        seatId: args.seatId,
        chatId: args.chatId,
        messageId: item.id,
        enrollmentId: enrollment?._id,
        providerId: undefined,
        isSender: item.isSender,
        messageType: item.messageType,
        text: item.text,
        sentAt: item.sentAt,
        seenAt: undefined,
        source,
        // Outbound rows still need `detect.attributeMessage` (the action's
        // job) before attribution is truly settled; only the "inbound"
        // rows this file itself never revisits are stamped resolved here.
        attributionResolvedAt: item.isSender ? undefined : args.now,
        expiresAt: item.sentAt + TWELVE_MONTHS_MS,
      });
      inserted += 1;
    }

    return { inserted, skipped, redriven, outbound, replies };
  },
});

/** Marks the messages poll's per-chat sweep complete for this governed
 * cycle: advances the `after` high-water mark and resolves the governing
 * actionEvent. Kept separate from `applyMessages` because a cycle calls
 * `applyMessages` zero or more times (once per changed chat with new
 * messages), but the seat-level cursor and the actionEvent resolve exactly
 * once regardless. */
export const completeMessagesPoll = internalMutation({
  args: {
    seatId: v.id("seats"),
    eventId: v.id("actionEvents"),
    now: v.number(),
    coverage: v.union(v.literal("full"), v.literal("partial")),
  },
  returns: v.null(),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`completeMessagesPoll: no seat ${args.seatId}`);
    const prior = pollStateOf(seat, "poll_messages");
    await ctx.db.patch("seats", args.seatId, {
      pollState: {
        ...seat.pollState,
        // Partial (a chat-list page, or one chat's own messages, was not
        // read this cycle): `lastCompletedAt` — the `after` high-water
        // mark the next cycle reads — does NOT advance, same rule
        // applyInvitations already applies to its own cursor. Advancing it
        // anyway would silently skip exactly the messages this cycle
        // never actually saw.
        poll_messages:
          args.coverage === "full"
            ? { ...prior, lastPolledAt: args.now, lastCompletedAt: args.now, coverage: "full" }
            : { ...prior, lastPolledAt: args.now, coverage: "partial" },
      },
    });
    await ctx.db.patch("actionEvents", args.eventId, {
      outcome: "sent",
      completedAt: args.now,
      resolvedAt: args.now,
    });
    return null;
  },
});

// ---------------------------------------------------------------------------
// failPoll — resolves the reservation as failed, records partial coverage,
// advances lastPolledAt (cadence stays honest) and leaves cursor and
// lastCompletedAt untouched (freshness checks keep refusing).
// ---------------------------------------------------------------------------

export const failPoll = internalMutation({
  args: {
    seatId: v.id("seats"),
    type: pollTypeValidator,
    eventId: v.id("actionEvents"),
    now: v.number(),
    errorType: v.string(),
  },
  returns: v.null(),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    if (!seat) throw new Error(`failPoll: no seat ${args.seatId}`);
    const prior = pollStateOf(seat, args.type);

    await ctx.db.patch("actionEvents", args.eventId, {
      outcome: "failed",
      resolvedAt: args.now,
      errorType: args.errorType,
    });

    await ctx.db.patch("seats", args.seatId, {
      pollState: {
        ...seat.pollState,
        [args.type]: { ...prior, coverage: "partial", lastPolledAt: args.now },
      },
    });

    return null;
  },
});

// ---------------------------------------------------------------------------
// The one action that pages.
// ---------------------------------------------------------------------------

const seatForPollValidator = v.object({
  _id: v.id("seats"),
  seatId: v.string(),
  unipileAccountId: v.string(),
  timezone: v.string(),
});

type SeatForPoll = { _id: Id<"seats">; seatId: string; unipileAccountId: string; timezone: string };

/** Ordered by `_id`, bounded — the poll never fans out per seat, but it
 * still needs the list of seats to walk. Every heavier field a governed
 * decision or a fold needs comes from that mutation's own `ctx.db.get`, so
 * this projection stays minimal on purpose. */
export const listSeatsForPoll = internalQuery({
  args: {},
  returns: v.array(seatForPollValidator),
  handler: async (ctx) => {
    const seats = await ctx.db.query("seats").withIndex("by_seatId").take(POLL_SEAT_SCAN_CAP);
    return seats.map((s) => ({
      _id: s._id,
      seatId: s.seatId,
      unipileAccountId: s.unipileAccountId,
      timezone: s.timezone,
    }));
  },
});

export const recordPollRun = internalMutation({
  args: {
    startedAt: v.number(),
    endedAt: v.number(),
    govern: v.object({ arrived: v.number(), passed: v.number(), stops: v.array(stopRowValidator) }),
    record: v.object({ arrived: v.number(), passed: v.number(), stops: v.array(stopRowValidator) }),
    sequence: v.object({ arrived: v.number(), passed: v.number(), stops: v.array(stopRowValidator) }),
  },
  returns: v.id("runs"),
  handler: async (ctx, args) => {
    const control = await readControl(ctx, null);
    const seconds = (args.endedAt - args.startedAt) / 1000;
    const stages = [
      { name: "govern", arrived: args.govern.arrived, passed: args.govern.passed, stops: args.govern.stops, flags: [], seconds },
      { name: "record", arrived: args.record.arrived, passed: args.record.passed, stops: args.record.stops, flags: [], seconds: 0 },
      { name: "sequence", arrived: args.sequence.arrived, passed: args.sequence.passed, stops: args.sequence.stops, flags: [], seconds: 0 },
    ];
    // Ledger law (tools/CLAUDE.md): arrived = passed + stopped.
    const balanced = stages.every((s) => s.passed + s.stops.length === s.arrived);

    return await ctx.db.insert("runs", {
      runId: `poll-${args.startedAt}`,
      kind: "poll",
      startedAt: args.startedAt,
      endedAt: args.endedAt,
      stages,
      applied: !control.dryRun,
      balanced,
      expiresAt: args.startedAt + NINETY_DAYS_MS,
    });
  },
});

function toIso(ms: number): string {
  return new Date(ms).toISOString();
}

async function runInvitesPoll(
  ctx: ActionCtx,
  cfg: ReturnType<typeof unipile.loadConfigFromEnv>,
  decision: DecidePollResult,
  seatId: Id<"seats">,
  now: number,
): Promise<void> {
  let cursor: string | undefined = decision.cursor ?? undefined;
  const items: Array<{ id: string; invitedUserId: string; sentAt: number }> = [];
  let coverage: "full" | "partial" = "full";
  let pageCount = 0;

  while (pageCount < INVITE_WALK_PAGE_CAP) {
    pageCount += 1;
    const page = await unipile.listSentInvitations(cfg, { limit: INVITES_PAGE_LIMIT, cursor });
    if (!page.ok) {
      coverage = "partial";
      break;
    }
    for (const raw of page.data.items) {
      items.push({ id: raw.id, invitedUserId: raw.invited_user_id, sentAt: Date.parse(raw.parsed_datetime) });
    }
    cursor = page.data.cursor ?? undefined;
    if (!cursor) break;
  }
  if (cursor && pageCount >= INVITE_WALK_PAGE_CAP) coverage = "partial";

  await ctx.runMutation(internal.poll.applyInvitations, {
    seatId,
    eventId: decision.eventId as Id<"actionEvents">,
    items,
    cursor: cursor ?? null,
    coverage,
    now,
  });
}

async function runRelationsPoll(
  ctx: ActionCtx,
  cfg: ReturnType<typeof unipile.loadConfigFromEnv>,
  decision: DecidePollResult,
  seatId: Id<"seats">,
  now: number,
): Promise<void> {
  const isDeepWalk = decision.deepWalkDue;
  // First page only unless this is the scheduled deep walk resuming its own
  // cursor (note 05 §5.2, PRD §6.2): an ordinary cycle always starts fresh
  // at the first page.
  let cursor: string | undefined = isDeepWalk ? decision.cursor ?? undefined : undefined;
  const pageCap = isDeepWalk ? DEEP_WALK_PAGE_CAP : 1;
  let pageCount = 0;
  let stopPaging = false;

  while (pageCount < pageCap && !stopPaging) {
    pageCount += 1;
    const page = await unipile.listRelations(cfg, { limit: RELATIONS_PAGE_LIMIT, cursor });
    if (!page.ok) {
      await ctx.runMutation(internal.poll.applyRelations, {
        seatId,
        eventId: decision.eventId as Id<"actionEvents">,
        resolved: [],
        cursor: cursor ?? null,
        coverage: "partial",
        now,
        isDeepWalk,
      });
      return;
    }

    cursor = page.data.cursor ?? undefined;
    const reachedLastPage = !cursor || pageCount >= pageCap;

    // detect.ts's resolveAccept (THE ONLY writer of an accept confirmation,
    // PRD §6.5) is a sibling mutation, not a pure function — called here,
    // per item, from the action, exactly once per relations-poll sighting.
    // It is its own idempotent transaction: re-running it on an
    // already-accepted member writes nothing new (`wrote: false`).
    const resolved: Array<{ memberId: string; wrote: boolean; hasJoin: boolean }> = [];
    for (const r of page.data.items) {
      const result = await ctx.runMutation(RESOLVE_ACCEPT_REF, {
        seatId,
        providerId: r.member_id,
        source: "relations_poll",
        observedAt: now,
        relationCreatedAt: r.created_at,
        now,
      });
      resolved.push({
        memberId: r.member_id,
        wrote: result.wrote,
        hasJoin: result.enrollmentId !== null || result.observedInvitationId !== null,
      });
    }

    const result = await ctx.runMutation(internal.poll.applyRelations, {
      seatId,
      eventId: decision.eventId as Id<"actionEvents">,
      resolved,
      cursor: cursor ?? null,
      coverage: "full",
      now,
      isDeepWalk,
    });

    stopPaging = reachedLastPage || result.stopPaging;
  }
}

async function runMessagesPoll(
  ctx: ActionCtx,
  cfg: ReturnType<typeof unipile.loadConfigFromEnv>,
  decision: DecidePollResult,
  seatId: Id<"seats">,
  now: number,
): Promise<void> {
  const eventId = decision.eventId as Id<"actionEvents">;
  const after = decision.lastSeenAt !== null ? toIso(decision.lastSeenAt) : undefined;
  const cutoff = decision.lastSeenAt ?? 0;

  // Walk the chats cursor chain, bounded, instead of reading only the
  // first MESSAGES_CHAT_CAP-sized page and silently dropping the rest — a
  // seat with more than 20 chats touched since the last cycle used to have
  // every chat past the first page permanently unseen, while this poll
  // still reported `coverage: "full"` regardless (review finding).
  const chats: unipile.Chat[] = [];
  let cursor: string | undefined;
  let coverage: "full" | "partial" = "full";
  let pageCount = 0;

  while (pageCount < MESSAGES_CHAT_WALK_PAGE_CAP) {
    pageCount += 1;
    const chatsPage = await unipile.listChats(cfg, { limit: MESSAGES_CHAT_CAP, after, cursor });
    if (!chatsPage.ok) {
      if (pageCount === 1) {
        // Nothing at all read this cycle — the pre-existing hard failure.
        await ctx.runMutation(internal.poll.failPoll, {
          seatId,
          type: "poll_messages",
          eventId,
          now,
          errorType: "poll:messages_list_chats_failed",
        });
        return;
      }
      // A later page failed: what was already read is real and gets
      // processed below, but this cycle did not see every changed chat.
      coverage = "partial";
      break;
    }
    chats.push(...chatsPage.data.items);
    cursor = chatsPage.data.cursor ?? undefined;
    if (!cursor) break;
  }
  if (cursor && pageCount >= MESSAGES_CHAT_WALK_PAGE_CAP) coverage = "partial"; // more chats remain past the cap

  for (const chat of chats) {
    const msgPage = await unipile.listChatMessages(cfg, { chatId: chat.id, limit: MESSAGES_PAGE_LIMIT });
    if (!msgPage.ok) {
      // Retried on the next hourly cycle; not a hard failure of the whole
      // poll — but this chat's messages genuinely were not seen this
      // cycle, so this run is not "full" coverage either.
      coverage = "partial";
      continue;
    }
    await foldChatMessages(ctx, { seatId, eventId, chatId: chat.id, messages: msgPage.data.items, cutoff, now });
  }

  await ctx.runMutation(internal.poll.completeMessagesPoll, { seatId, eventId, now, coverage });
}

/**
 * One chat's messages through detection, action side (WPU15c). Shared by
 * the hourly messages poll above and send.ts's pre-follow-up reply refresh,
 * so a message is resolved by ONE code path whoever read it. Every message
 * newer than `cutoff` goes through `applyMessages` (stored once per
 * messageId; a stored row detection has not settled is re-driven, WPU15b),
 * then detect.ts's `attributeMessage` per outbound message and
 * `resolveReply` per inbound one (stop rule 1, §6.7 case 1). Both are
 * sibling mutations a mutation cannot call, and both re-read the rows
 * `applyMessages` just wrote, so the order (store, then detect) is
 * load-bearing. Both are idempotent, so a message folded twice never stops
 * or mirrors twice. `enrollmentId` is the join when the caller already holds
 * it (send.ts); the poll omits it and `applyMessages` joins on the chat.
 */
export async function foldChatMessages(
  ctx: ActionCtx,
  input: {
    seatId: Id<"seats">;
    eventId: Id<"actionEvents">;
    chatId: string;
    messages: readonly unipile.Message[];
    cutoff: number;
    now: number;
    enrollmentId?: Id<"enrollments">;
  },
): Promise<void> {
  const { now } = input;
  const items = input.messages
    .filter((m) => m.timestamp !== undefined && Date.parse(m.timestamp) > input.cutoff)
    .map((m) => ({
      id: m.id,
      isSender: unipile.isFromUs(m),
      messageType: m.message_type ?? "MESSAGE",
      text: m.text ?? "",
      sentAt: m.timestamp ? Date.parse(m.timestamp) : now,
    }));
  if (items.length === 0) return;

  const applied = await ctx.runMutation(internal.poll.applyMessages, {
    seatId: input.seatId,
    eventId: input.eventId,
    chatId: input.chatId,
    items,
    now,
    ...(input.enrollmentId !== undefined ? { enrollmentId: input.enrollmentId } : {}),
  });

  for (const item of applied.outbound) {
    await ctx.runMutation(ATTRIBUTE_MESSAGE_REF, {
      messageId: item.messageId,
      verdict: item.verdict,
      matchedStepId: item.matchedStepId ?? undefined,
      now,
    });
  }

  for (const item of applied.replies) {
    await ctx.runMutation(RESOLVE_REPLY_REF, {
      enrollmentId: item.enrollmentId,
      messageId: item.messageId,
      chatId: item.chatId,
      observedAt: item.sentAt,
      now,
    });
  }
}

export const run = internalAction({
  args: {
    cursor: v.optional(v.string()),
    now: v.optional(v.number()),
    skipReconcile: v.optional(v.boolean()),
    scheduleMirrors: v.optional(v.boolean()),
  },
  returns: v.null(),
  handler: async (ctx, args) => {
    const invocationStartedAt = Date.now();
    const now = args.now ?? invocationStartedAt;

    const seats: SeatForPoll[] = await ctx.runQuery(internal.poll.listSeatsForPoll, {});
    let { seatIndex, typeIndex } = parseCursor(args.cursor);

    const governStops: StopRow[] = [];
    let governArrived = 0;
    let governPassed = 0;

    while (seatIndex < seats.length) {
      if (Date.now() - invocationStartedAt > ACTION_BUDGET_MS) {
        // AT MOST ONE continuation in flight: this returns immediately
        // after scheduling, so nothing below runs twice.
        await ctx.scheduler.runAfter(0, internal.poll.run, {
          cursor: formatCursor(seatIndex, typeIndex),
          now: args.now,
          skipReconcile: args.skipReconcile,
          scheduleMirrors: args.scheduleMirrors,
        });
        return null;
      }

      if (typeIndex >= POLL_TYPES.length) {
        seatIndex += 1;
        typeIndex = 0;
        continue;
      }

      const seat = seats[seatIndex];
      const type = POLL_TYPES[typeIndex];
      typeIndex += 1;
      governArrived += 1;

      const localDate = localDateKey(now, seat.timezone);
      const decision: DecidePollResult = await ctx.runMutation(internal.poll.decidePoll, {
        seatId: seat._id,
        type,
        now,
        localDate,
      });

      if (!decision.allow) {
        governStops.push({ id: `${seat.seatId}|${type}`, reason: decision.reason ?? "govern:seat_not_live" });
        continue;
      }
      governPassed += 1;

      const cfg = unipile.loadConfigFromEnv(seat.unipileAccountId);
      try {
        if (type === "poll_invites") {
          await runInvitesPoll(ctx, cfg, decision, seat._id, now);
        } else if (type === "poll_relations") {
          await runRelationsPoll(ctx, cfg, decision, seat._id, now);
        } else {
          await runMessagesPoll(ctx, cfg, decision, seat._id, now);
        }
      } catch (err) {
        await ctx.runMutation(internal.poll.failPoll, {
          seatId: seat._id,
          type,
          eventId: decision.eventId as Id<"actionEvents">,
          now: Date.now(),
          errorType: err instanceof Error ? err.message : "poll:unknown_error",
        });
      }
    }

    // Cursor exhausted: this is the invocation that reports, and — unless
    // told to skip — the one that runs the reconciler, inline, on the same
    // pass (second-pass G9). A plain async call, never ctx.runAction and
    // never a schedule, so it consumes zero scheduled-job slots of its own;
    // whatever mirror-repair job it schedules is the reconciler's one job,
    // for a total per-invocation budget of two (its own continuation slot,
    // never taken on this branch, plus that one mirror job).
    let record = { arrived: 0, passed: 0, stops: [] as StopRow[] };
    let sequence = { arrived: 0, passed: 0, stops: [] as StopRow[] };
    if (!(args.skipReconcile ?? false)) {
      // reconcile.ts builds its own per-seat UnipileConfig (it adds
      // `accountId` itself, row by row) — it only needs the shared
      // baseUrl/apiKey, not a per-account config, so this reads the same
      // env `loadConfigFromEnv` already knows how to find (accountId is
      // irrelevant here and never used).
      const shared = unipile.loadConfigFromEnv("");
      const result = await reconcilePass(ctx, {
        now,
        horizonMs: RECONCILE_HORIZON_MS,
        unipile: { baseUrl: shared.baseUrl, apiKey: shared.apiKey },
        scheduleMirrors: args.scheduleMirrors ?? false,
      });
      // reasons.ts's LINKEDIN_STAGES has no "attempts"/"freshness"/
      // "quarantine"/"mirrors" stage of its own — only "record" and
      // "sequence" (the two this package's runs row may carry, per the
      // unit brief). reconcile.ts's `attempts` stage IS this file's
      // "record" stage (its own stops are exactly `record:maybe_sent`);
      // `freshness` and `quarantine` together ARE "sequence" (their stops
      // are exactly the `sequence:*` codes the brief names). `mirrors` and
      // `instrumentation` carry no ledger-stage home at all and are not
      // folded in here, matching "coverage has no ledger home" reasoning
      // for the same closed-vocabulary rule.
      record = result.attempts;
      sequence = {
        arrived: result.freshness.arrived + result.quarantine.arrived,
        passed: result.freshness.passed + result.quarantine.passed,
        stops: [...result.freshness.stops, ...result.quarantine.stops],
      };
    }

    // WPU10 review fix (alerts.ts OPEN ISSUE 2): the standing-conditions
    // sweep (seat disconnected/errored, day cap hit before mid-afternoon, a
    // row stuck sending, a needs_human row) folded into this already-cron-
    // scheduled pass rather than a fifth cron — see `runStandingAlertsSweep`'s
    // own header comment. Same plain-call, zero-scheduled-job-slot shape as
    // `reconcilePass` above; carries no ledger stage of its own (an alert is
    // not a ledger stage — alerts.ts's own file header) and is never allowed
    // to fail this run's own ledger write, so best-effort only.
    try {
      await runStandingAlertsSweep(ctx, now);
    } catch (err) {
      console.log(
        JSON.stringify({
          at: "poll.standing_alerts_sweep",
          outcome: "failed",
          error: err instanceof Error ? err.message : "unknown",
        }),
      );
    }

    await ctx.runMutation(internal.poll.recordPollRun, {
      startedAt: invocationStartedAt,
      endedAt: Date.now(),
      govern: { arrived: governArrived, passed: governPassed, stops: governStops },
      record,
      sequence,
    });

    return null;
  },
});
