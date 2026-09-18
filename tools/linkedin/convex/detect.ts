// detect.ts — WPU5 unit U1: the join by providerId, the accept-source
// ranking, and the F4 attribution conclusion (PRD §6.1, §6.4, §6.5, §6.7;
// review F4; research note 05 §5.1, §5.4, §5.6).
//
// OWNS: this file and detect.test.ts only. Never poll.ts, reconcile.ts,
// schema.ts, reasons.ts or _generated/.
//
// THIS FILE IS THE ROOT OF WPU5's DEPENDENCY DAG. It imports nothing from
// poll.ts or reconcile.ts; both of those import the pure helpers below.
// Its exported names and signatures are the shared contract those two
// units typecheck against — do not rename anything below without checking
// them.
//
// FILE LAYOUT, and why it matters. A PURE top half (no Convex imports, no
// `ctx`, no `Date.now()`) — house style set by governor.ts/pacing.ts — so
// the accept-source ranking, the normalised-text compare and the F4
// classification rule are all testable as ordinary functions and reusable
// by poll.ts/reconcile.ts without dragging a Convex context along. Then a
// CONVEX bottom half: the join query and the two writer mutations, every
// one `internal*`, object-form args and returns, `withIndex` only.
//
// THE THREE THINGS THIS FILE OWNS, one sentence each:
//
// 1. THE JOIN (`joinByProviderId`). One `provider_id` threads invitation,
//    relation, chat and message together (PRD §6.4) — no Unipile object
//    pre-joins them, so this query is the entire join. It tries the exact
//    `observedInvitations` row first (cheap, one index hit), and only
//    falls back to a bounded scan of the two accept-awaiting enrollment
//    states when that row is missing, unjoinable, or joins to a different
//    seat. Never `.collect()`, never a new index (schema.ts is not this
//    unit's to touch — the four indexes `enrollments` already carries are
//    the only ones this join may use).
//
// 2. THE ACCEPT-SOURCE RANKING (`resolveAccept`). PRD §6.5's dedupe rule
//    made concrete: a webhook, a relations diff and a profile-fetch
//    confirmation for the same person resolve to EXACTLY ONE
//    `acceptDetectedAt` write, never three. `acceptDetectedAt` never
//    moves once set; `acceptSource` may only strengthen (lower rank
//    number), never weaken; a non-confirming source (webhook,
//    invitations_diff, chat_inferred — PRD §6.2's freshness table: "a
//    relation.new alone never starts a sequence") writes nothing about
//    accept state at all and hands the caller `needsConfirmation: true`
//    so the 4-hour relations poll can close the loop. An enrollment a
//    human or a stop rule already ended is never resurrected by late
//    accept evidence (note 05 §5.6, "neither arrives within a person's
//    expected window... a person still pending... is either genuinely not
//    yet accepted" — the mirror fact holds for evidence that arrives
//    AFTER the enrollment closed too).
//
// 3. THE F4 ATTRIBUTION CONCLUSION (`classifyOutbound`,
//    `classifyObservedInvitation`, `attributeMessage`). "Not in our
//    outbox" is a CONCLUSION, never a first reading (review F4). An
//    unmatched outbound message on a conversation carrying a pending,
//    sending, indeterminate or needs_human attempt of ours is
//    UNRESOLVED, not a human takeover — nothing in `classifyOutbound`
//    reads a duration other than the attempt window; there is no
//    time-based escape from that branch. `attributeMessage` is this
//    file's only writer of `messages.source`/`attributionResolvedAt` and
//    of `enrollments.attributionHold`, and it is the mirror of a reply:
//    a "human" verdict ends the enrollment exactly as §6.7 says a reply
//    does.
//
// WPU4f (decisions.md 2026-09-18 19:53) ADDS a fourth thing this file
// owns: SCHEDULING attio.ts's `attio:mirrorEvent` action (WPU8's declared
// signature, attio.ts:1027 — `makeFunctionReference` by wire name, the
// same precedent as `reconcile.ts`'s `ATTIO_MIRROR_REF` and `send.ts`'s
// `ATTIO_MIRROR`, never `internal.attio.*`, since `_generated/api.d.ts`
// predates attio.ts). `resolveAccept` and `resolveReply` each schedule
// the mirror ONLY on the branch that actually writes a first accept /
// first reply — never on a source-upgrade, never on an ended enrollment,
// never on a non-confirming source, never on a repeat call — which is
// what makes scheduling at-most-once per enrollment. The idempotency key
// is `providerEventId` when the caller supplies one, else a deterministic
// fallback built from fields that never move once the write happens
// (`acceptDetectedAt`/`replyDetectedAt` are each written exactly once),
// so a re-run of the same write produces the same key and attio.ts's own
// receipt check absorbs the duplicate.
//
// THE WITHDRAWN SEAM. This file has no withdrawn writer today — the
// provider-side withdrawal fact is `poll.ts`'s (`resolution: "withdrawn"`
// at poll.ts:680), and poll.ts is outside this unit's allowed files, so
// this file does not add a second writer of that fact. `mirrorWithdrawn`
// below is a declared seam in exactly the sense attio.ts itself documents
// `mirrorEvent` as a seam: it does the scheduling, but its caller (the
// withdrawn branch of poll.ts) belongs to another package and does not
// exist yet. See the two open issues at the bottom of this file.

// ===========================================================================
// PURE — no Convex imports, no `ctx`, no `Date.now()`. poll.ts and
// reconcile.ts import every export in this section directly.
// ===========================================================================

// ---------------------------------------------------------------------------
// 1 · The accept-source ranking (PRD §6.1's own table, §6.5, §6.7 rule 3)
// ---------------------------------------------------------------------------

export type AcceptSource =
  | "webhook"
  | "relations_poll"
  | "invitations_diff"
  | "chat_inferred"
  | "already_connected";

// LOWER IS STRONGER. PRD §6.1's ranked sources table, verbatim: rank 1 is a
// direct profile fetch reading FIRST_DEGREE (or a 422 already_connected on
// an invite attempt — the same live confirmation either way), rank 2 the
// relations-list diff, rank 3 the `relation.new` webhook (Unipile's own
// poll re-surfaced, never a live LinkedIn event — §6.1), rank 4 an
// invitation's disappearance from the sent list (weakest: does not
// distinguish accept from reject from expiry from withdrawal), rank 5 a
// chat inferred from a note-carrying invitation (a reply to the note is
// not proof of acceptance).
export const ACCEPT_SOURCE_RANK: Readonly<Record<AcceptSource, number>> = {
  already_connected: 1,
  relations_poll: 2,
  webhook: 3,
  invitations_diff: 4,
  chat_inferred: 5,
};

// PRD §6.7 rule 3: the accept-rate NUMERATOR is an `acceptConfirmedAt`
// written from source 1 or 2 only. A disappearance (invitations_diff) is
// never an accept, and neither is a webhook or a note-chat inference alone
// (PRD §6.2: "a relation.new alone never starts a sequence").
export const CONFIRMING_ACCEPT_SOURCES: readonly AcceptSource[] = [
  "already_connected",
  "relations_poll",
];

export function isConfirmingAcceptSource(s: AcceptSource): boolean {
  return CONFIRMING_ACCEPT_SOURCES.includes(s);
}

// Returns the STRONGER (lower-rank) of the two. Ties return `current` —
// the only way ranks can tie is `current === incoming`, and `<` already
// answers false in that case, so no special-case is needed.
export function strongerAcceptSource(
  current: AcceptSource | null,
  incoming: AcceptSource,
): AcceptSource {
  if (current === null) return incoming;
  return ACCEPT_SOURCE_RANK[incoming] < ACCEPT_SOURCE_RANK[current] ? incoming : current;
}

// ---------------------------------------------------------------------------
// 2 · Normalised-text compare (PRD §5.5's verifier and §6.7 rule 3 both use
//     this EXACT algorithm — nothing here may drift between the two call
//     sites, which is the whole reason it lives in one place)
// ---------------------------------------------------------------------------

const ZERO_WIDTH_RE = /[​‌‍﻿]/g;
const WHITESPACE_RUN_RE = /\s+/gu;

// String(text ?? "").normalize("NFKC"), strip U+200B/U+200C/U+200D/U+FEFF,
// collapse whitespace runs to one space, trim, lowercase. Nothing else — no
// punctuation stripping, no emoji handling.
export function normaliseBody(text: string | undefined | null): string {
  return String(text ?? "")
    .normalize("NFKC")
    .replace(ZERO_WIDTH_RE, "")
    .replace(WHITESPACE_RUN_RE, " ")
    .trim()
    .toLowerCase();
}

// normaliseBody equality, EXCEPT an empty observed text never matches
// anything (an empty string is not "the same message" as a non-empty
// stored body, however both normalise).
export function matchesOurBody(observed: string | undefined | null, stored: string): boolean {
  const normalisedObserved = normaliseBody(observed);
  if (normalisedObserved === "") return false;
  return normalisedObserved === normaliseBody(stored);
}

// ---------------------------------------------------------------------------
// 3 · The attempt window, and the closed outbox-state vocabulary that means
//     "an attempt of ours is still in flight or unproven" (schema.ts's
//     `outbox.state` members — NOT released/abandoned/failed/sent)
// ---------------------------------------------------------------------------

export const ATTEMPT_WINDOW_SLACK_MS = 5 * 60_000;

// claimedAt - slack <= sentAt <= (endedAt ?? +Infinity) + slack. An attempt
// with no `endedAt` yet (still open) has no upper bound but the lower one.
export function insideAttemptWindow(
  sentAt: number,
  claimedAt: number,
  endedAt: number | null,
  slackMs: number = ATTEMPT_WINDOW_SLACK_MS,
): boolean {
  const upperBound = (endedAt ?? Number.POSITIVE_INFINITY) + slackMs;
  return claimedAt - slackMs <= sentAt && sentAt <= upperBound;
}

export const UNRESOLVED_OUTBOX_STATES: readonly string[] = [
  "claimed",
  "sending",
  "needs_human",
  "quarantined",
];

// ---------------------------------------------------------------------------
// 4 · classifyOutbound — the F4 rule. Order is load-bearing; see the header.
// ---------------------------------------------------------------------------

export type OurAttempt = {
  attemptId: string;
  stepId: string;
  outboxState: string;
  claimedAt: number;
  endedAt: number | null;
  body: string;
};

export type OutboundVerdict = "ours" | "human" | "unresolved";

export type OutboundBasis =
  | "invitation_echo"
  | "outbox_id"
  | "body_and_window"
  | "no_attempt_in_flight"
  | "attempt_in_flight";

export function classifyOutbound(input: {
  isSender: boolean;
  messageType: string;
  messageId: string;
  sentAt: number;
  text: string | undefined;
  ourMessageIds: readonly string[];
  attempts: readonly OurAttempt[];
}): { verdict: OutboundVerdict; matchedStepId: string | null; basis: OutboundBasis } {
  // 0. The caller must not route an inbound message here — that is
  //    events.ts's/poll's own branch.
  if (!input.isSender) {
    throw new Error("detect:classifyOutbound — isSender is false; route inbound messages elsewhere");
  }

  // 1. Our own note echoed into the new chat is NEVER a reply (PRD §6.7).
  if (input.messageType === "INVITATION") {
    return { verdict: "ours", matchedStepId: null, basis: "invitation_echo" };
  }

  // 2. Exact join against our own outbox log.
  if (input.ourMessageIds.includes(input.messageId)) {
    return { verdict: "ours", matchedStepId: null, basis: "outbox_id" };
  }

  // 3. "Not in our outbox" is a CONCLUSION, never a first reading. Check
  //    whether an attempt of ours on this conversation is still unproven.
  const inFlight = input.attempts.filter((attempt) =>
    UNRESOLVED_OUTBOX_STATES.includes(attempt.outboxState),
  );

  if (inFlight.length > 0) {
    // 3a. THE DELIVERY-THEN-CRASH RESOLUTION — this is the reconciler's
    //     step, so only the reconciler passes non-empty `body` strings;
    //     poll/webhook callers pass attempts with body "" so
    //     `matchesOurBody` (empty observed never matches) makes this
    //     branch structurally unreachable for them.
    const matching = inFlight.filter(
      (attempt) =>
        matchesOurBody(input.text, attempt.body) &&
        insideAttemptWindow(input.sentAt, attempt.claimedAt, attempt.endedAt),
    );
    if (matching.length === 1) {
      return { verdict: "ours", matchedStepId: matching[0].stepId, basis: "body_and_window" };
    }
    // 3b. Zero or more than one match is still unresolved — there is no
    //     time-based escape from this branch.
    return { verdict: "unresolved", matchedStepId: null, basis: "attempt_in_flight" };
  }

  // 4. No attempt of ours is in flight on this conversation: human.
  return { verdict: "human", matchedStepId: null, basis: "no_attempt_in_flight" };
}

// The mirror image for invitations (PRD §6.7 closing paragraph): an exact
// join on invited_user_id against our own send log, never a timing
// heuristic.
export function classifyObservedInvitation(input: {
  invitedUserId: string;
  matchedActionKey: string | null;
  ourInviteAttempts: readonly OurAttempt[];
}): { source: "ours" | "human" | "unresolved" } {
  if (input.matchedActionKey !== null) {
    return { source: "ours" };
  }
  const inFlight = input.ourInviteAttempts.some((attempt) =>
    UNRESOLVED_OUTBOX_STATES.includes(attempt.outboxState),
  );
  if (inFlight) {
    return { source: "unresolved" };
  }
  return { source: "human" };
}

// ---------------------------------------------------------------------------
// 5 · actionKey decomposition — "<campaignId>#<personId>#<stepId>"
// ---------------------------------------------------------------------------

function splitActionKey(k: string): [string, string, string] | null {
  const parts = k.split("#");
  if (parts.length !== 3) return null;
  if (parts.some((part) => part.length === 0)) return null;
  return [parts[0], parts[1], parts[2]];
}

export function enrollmentIdFromActionKey(k: string): string | null {
  const parts = splitActionKey(k);
  return parts ? `${parts[0]}#${parts[1]}` : null;
}

export function personIdFromActionKey(k: string): string | null {
  const parts = splitActionKey(k);
  return parts ? parts[1] : null;
}

export function stepIdFromActionKey(k: string): string | null {
  const parts = splitActionKey(k);
  return parts ? parts[2] : null;
}

// ===========================================================================
// CONVEX — the join query and the two writer mutations. Object-form args,
// validators on every arg and every return, `withIndex` only, no
// `.collect()`, no `Date.now()` inside the query.
// ===========================================================================

import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalMutation, internalQuery } from "./_generated/server";
import type { MutationCtx, QueryCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";

// WPU8's declared signature, copied verbatim from attio.ts:1027. Wire name,
// not `internal.attio.*` — see the header comment above for why.
const ATTIO_MIRROR_EVENT_REF = makeFunctionReference<
  "action",
  { providerEventId: string; enrollmentId: Id<"enrollments">; transition: string; occurredAt: number; content?: string },
  null
>("attio:mirrorEvent");

export const acceptSourceValidator = v.union(
  v.literal("webhook"),
  v.literal("relations_poll"),
  v.literal("invitations_diff"),
  v.literal("chat_inferred"),
  v.literal("already_connected"),
);

// The two enrollment states in which an accept is still awaited (schema.ts's
// `enrollments.state` union) — the fallback scan's own state list, and the
// only states `resolveAccept` may promote to "connected".
export const ACCEPT_AWAITING_STATES = ["invite_sent", "invite_indeterminate"] as const;

// Bounded read cap for the fallback per-state scan in `joinByProviderId`.
// Never `.collect()`.
export const ACCEPT_JOIN_SCAN_CAP = 200;

// The `by_personId_and_state` prefix-query cap when a person is joined
// through `observedInvitations.actionKey` — a person carries at most a
// handful of enrollments (PRD rule: 4 active slices at once), so 8 is
// already generous headroom.
const ENROLLMENT_BY_PERSON_SCAN_CAP = 8;

type JoinResult = {
  enrollmentId: Id<"enrollments"> | null;
  enrollmentKey: string | null;
  observedInvitationId: Id<"observedInvitations"> | null;
  via: "observed_invitation" | "enrollment_scan" | "none";
};

async function findObservedInvitation(
  ctx: QueryCtx | MutationCtx,
  seatId: Id<"seats">,
  providerId: string,
): Promise<Doc<"observedInvitations"> | null> {
  return await ctx.db
    .query("observedInvitations")
    .withIndex("by_seat_and_invitedUserId", (q) =>
      q.eq("seatId", seatId).eq("invitedUserId", providerId),
    )
    .unique();
}

async function findEnrollmentByPersonAndSeat(
  ctx: QueryCtx | MutationCtx,
  personId: string,
  seatId: Id<"seats">,
): Promise<Doc<"enrollments"> | null> {
  // A PREFIX query on a two-field index (personId only, no state
  // constraint) — legal, and the whole reason `by_personId_and_state`
  // exists (schema.ts's own comment on that index).
  const rows = await ctx.db
    .query("enrollments")
    .withIndex("by_personId_and_state", (q) => q.eq("personId", personId))
    .take(ENROLLMENT_BY_PERSON_SCAN_CAP);
  return rows.find((row) => row.seatId === seatId) ?? null;
}

async function scanAwaitingEnrollments(
  ctx: QueryCtx | MutationCtx,
  seatId: Id<"seats">,
  providerId: string,
): Promise<Doc<"enrollments"> | null> {
  for (const state of ACCEPT_AWAITING_STATES) {
    const rows = await ctx.db
      .query("enrollments")
      .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", state))
      .take(ACCEPT_JOIN_SCAN_CAP);
    const hit = rows.find((row) => row.providerId === providerId && row.seatId === seatId);
    if (hit) return hit;
  }
  return null;
}

// THE JOIN (PRD §6.4). `observedInvitationId` is surfaced whenever a
// matching `observedInvitations` row exists, independent of which path (or
// neither) found the enrollment — `resolveAccept` needs that row's id to
// write the accept confirmation onto it regardless of how the enrollment
// side resolved.
async function runJoinByProviderId(
  ctx: QueryCtx | MutationCtx,
  seatId: Id<"seats">,
  providerId: string,
): Promise<JoinResult> {
  const observedInvitation = await findObservedInvitation(ctx, seatId, providerId);

  if (observedInvitation && observedInvitation.actionKey) {
    const personId = personIdFromActionKey(observedInvitation.actionKey);
    if (personId) {
      const enrollment = await findEnrollmentByPersonAndSeat(ctx, personId, seatId);
      if (enrollment) {
        return {
          enrollmentId: enrollment._id,
          enrollmentKey: enrollment.enrollmentId,
          observedInvitationId: observedInvitation._id,
          via: "observed_invitation",
        };
      }
    }
  }

  // Fallback: step 1 found nothing joinable.
  const scanned = await scanAwaitingEnrollments(ctx, seatId, providerId);
  if (scanned) {
    return {
      enrollmentId: scanned._id,
      enrollmentKey: scanned.enrollmentId,
      observedInvitationId: observedInvitation?._id ?? null,
      via: "enrollment_scan",
    };
  }

  return {
    enrollmentId: null,
    enrollmentKey: null,
    observedInvitationId: observedInvitation?._id ?? null,
    via: "none",
  };
}

export const joinByProviderId = internalQuery({
  args: { seatId: v.id("seats"), providerId: v.string() },
  returns: v.object({
    enrollmentId: v.union(v.id("enrollments"), v.null()),
    enrollmentKey: v.union(v.string(), v.null()),
    observedInvitationId: v.union(v.id("observedInvitations"), v.null()),
    via: v.union(
      v.literal("observed_invitation"),
      v.literal("enrollment_scan"),
      v.literal("none"),
    ),
  }),
  handler: async (ctx, args) => {
    return await runJoinByProviderId(ctx, args.seatId, args.providerId);
  },
});

// resolveAccept — the ONLY writer of enrollments.acceptDetectedAt/
// acceptSource/relationCreatedAt and of observedInvitations.
// acceptConfirmedAt (PRD §6.5: one write, not three).
export const resolveAccept = internalMutation({
  args: {
    seatId: v.id("seats"),
    providerId: v.string(),
    source: acceptSourceValidator,
    observedAt: v.number(),
    relationCreatedAt: v.optional(v.number()),
    now: v.number(),
    // OPTIONAL (WPU4f) so poll.ts's existing call site keeps compiling
    // untouched. When supplied, it is the Attio mirror's idempotency key;
    // when absent, a deterministic fallback is built from the enrollment
    // id and this call's own `observedAt` (see the schedule below).
    providerEventId: v.optional(v.string()),
  },
  returns: v.object({
    wrote: v.boolean(),
    upgradedSource: v.boolean(),
    needsConfirmation: v.boolean(),
    acceptDetectedAt: v.union(v.number(), v.null()),
    acceptSource: v.union(v.string(), v.null()),
    enrollmentId: v.union(v.id("enrollments"), v.null()),
    observedInvitationId: v.union(v.id("observedInvitations"), v.null()),
  }),
  handler: async (ctx, args) => {
    // A non-confirming source (webhook, invitations_diff, chat_inferred)
    // writes NOTHING about accept state — PRD §6.2: "a relation.new alone
    // never starts a sequence"; §6.7 rule 3: "a disappearance is never an
    // accept". The caller (poll.ts) reads `needsConfirmation` to let the
    // 4-hour relations poll confirm instead.
    if (!isConfirmingAcceptSource(args.source)) {
      return {
        wrote: false,
        upgradedSource: false,
        needsConfirmation: true,
        acceptDetectedAt: null,
        acceptSource: null,
        enrollmentId: null,
        observedInvitationId: null,
      };
    }

    const join = await runJoinByProviderId(ctx, args.seatId, args.providerId);
    const enrollment = join.enrollmentId ? await ctx.db.get("enrollments", join.enrollmentId) : null;
    const observedInvitation = join.observedInvitationId
      ? await ctx.db.get("observedInvitations", join.observedInvitationId)
      : null;

    let wrote = false;
    let upgradedSource = false;
    let acceptDetectedAt: number | null = enrollment?.acceptDetectedAt ?? null;
    let acceptSource: AcceptSource | null =
      (enrollment?.acceptSource as AcceptSource | undefined) ?? null;

    if (enrollment && enrollment.endedAt === undefined) {
      if (enrollment.acceptDetectedAt === undefined) {
        const isAwaiting = (ACCEPT_AWAITING_STATES as readonly string[]).includes(enrollment.state);
        await ctx.db.patch("enrollments", enrollment._id, {
          acceptDetectedAt: args.observedAt,
          acceptSource: args.source,
          ...(args.relationCreatedAt !== undefined
            ? { relationCreatedAt: args.relationCreatedAt }
            : {}),
          ...(isAwaiting ? { state: "connected" as const, stateSince: args.now } : {}),
          updatedAt: args.now,
        });
        wrote = true;
        acceptDetectedAt = args.observedAt;
        acceptSource = args.source;

        // WPU4f: at-most-once scheduling of the Attio mirror — only on
        // the branch that actually writes a FIRST accept, only on an
        // enrollment that was open (the outer `endedAt === undefined`
        // guard above already ensures that), never on the upgrade branch
        // below. `acceptDetectedAt` never moves once set, so the
        // deterministic fallback key is stable across any re-run.
        await ctx.scheduler.runAfter(0, ATTIO_MIRROR_EVENT_REF, {
          providerEventId: args.providerEventId ?? `accept:${enrollment._id}:${args.observedAt}`,
          enrollmentId: enrollment._id,
          transition: "accepted",
          occurredAt: args.observedAt,
        });
      } else {
        // acceptDetectedAt NEVER moves. acceptSource may only strengthen.
        const existing = enrollment.acceptSource as AcceptSource;
        const stronger = strongerAcceptSource(existing, args.source);
        if (stronger !== existing) {
          await ctx.db.patch("enrollments", enrollment._id, {
            acceptSource: stronger,
            updatedAt: args.now,
          });
          upgradedSource = true;
        }
        acceptDetectedAt = enrollment.acceptDetectedAt;
        acceptSource = stronger;
      }
    }
    // enrollment.endedAt !== undefined -> record NOTHING on the enrollment
    // (a human or a stop rule already ended it; late evidence never
    // resurrects it). acceptDetectedAt/acceptSource above already reflect
    // whatever the enrollment already carried, unchanged.

    if (observedInvitation) {
      // Positive evidence is positive whatever the page coverage was, and
      // is recorded here regardless of what happened on the enrollment
      // side above. Never touch firstSeenAt (invariant I11); never delete.
      await ctx.db.patch("observedInvitations", observedInvitation._id, {
        acceptConfirmedAt: observedInvitation.acceptConfirmedAt ?? args.observedAt,
        resolution: "accepted",
        resolvedAt: args.now,
        resolutionSource: args.source,
      });
    }

    return {
      wrote,
      upgradedSource,
      needsConfirmation: false,
      acceptDetectedAt,
      acceptSource,
      enrollmentId: join.enrollmentId,
      observedInvitationId: join.observedInvitationId,
    };
  },
});

// resolveReply — this file's only writer of enrollments.replyDetectedAt /
// replyMessageId / replyChatId. Stop rule 1 (PRD §5.6, §6.7 case 1): a
// prospect's own reply (isSender=false, messages.source "inbound" —
// poll.ts's applyMessages classifies these as "inbound" and hands the
// enrollment straight here, never through attributeMessage, since
// "inbound" is not one of attributeMessage's ours/human/unresolved
// verdicts and must never be overwritten by them) ends a non-terminal
// enrollment outright, exactly like attributeMessage's "human" verdict
// ends one for an unmatched OUTBOUND message. It never touches
// seats.activeAttemptId (only the reconciler clears a lane — an in-flight
// send attempt resolves on its own, independently, through the
// reconciler's attempts step). replyDetectedAt never moves once set (same
// idiom as acceptDetectedAt): rule 1 fires once per enrollment, and a
// second inbound message is not a second stop. An enrollment a human or
// an earlier stop rule already ended is never resurrected by late
// evidence (mirrors resolveAccept's own rule).
export const resolveReply = internalMutation({
  args: {
    enrollmentId: v.id("enrollments"),
    messageId: v.string(),
    chatId: v.string(),
    observedAt: v.number(),
    now: v.number(),
    // OPTIONAL (WPU4f), same reasoning as resolveAccept's own arg above.
    providerEventId: v.optional(v.string()),
  },
  returns: v.object({
    wrote: v.boolean(),
    stop: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args) => {
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) return { wrote: false, stop: null };

    if (enrollment.replyDetectedAt !== undefined) {
      return { wrote: false, stop: null };
    }

    if (enrollment.endedAt !== undefined) {
      return { wrote: false, stop: null };
    }

    await ctx.db.patch("enrollments", enrollment._id, {
      replyDetectedAt: args.observedAt,
      replyMessageId: args.messageId,
      replyChatId: args.chatId,
      attributionHold: undefined,
      state: "replied",
      stateSince: args.now,
      updatedAt: args.now,
      endedAt: args.now,
      nextStepId: undefined,
      nextDueAt: undefined,
      stopReason: "sequence:replied",
      terminalOutcome: "replied",
    });

    // WPU4f: at-most-once scheduling — this branch is the only one that
    // writes a first `replyDetectedAt` (the two early returns above both
    // hand back `wrote: false` without reaching here). The fallback key
    // is the provider's own `messageId`, which is unique and never
    // reused, so a re-run is idempotent without a fallback formula.
    await ctx.scheduler.runAfter(0, ATTIO_MIRROR_EVENT_REF, {
      providerEventId: args.providerEventId ?? args.messageId,
      enrollmentId: args.enrollmentId,
      transition: "replied",
      occurredAt: args.observedAt,
    });

    return { wrote: true, stop: "sequence:replied" };
  },
});

// attributeMessage — this file's only writer of messages.source/
// attributionResolvedAt and of enrollments.attributionHold. A "human"
// verdict ends the enrollment exactly as §6.7 says a reply does; it never
// touches seats.activeAttemptId (only the reconciler clears a lane).
export const attributeMessage = internalMutation({
  args: {
    messageId: v.string(),
    verdict: v.union(v.literal("ours"), v.literal("human"), v.literal("unresolved")),
    matchedStepId: v.optional(v.string()),
    now: v.number(),
    detail: v.optional(v.string()),
  },
  returns: v.object({
    patched: v.boolean(),
    enrollmentId: v.union(v.id("enrollments"), v.null()),
    holdSet: v.boolean(),
    holdCleared: v.boolean(),
    stop: v.union(v.string(), v.null()),
  }),
  handler: async (ctx, args) => {
    const message = await ctx.db
      .query("messages")
      .withIndex("by_messageId", (q) => q.eq("messageId", args.messageId))
      .unique();
    if (!message) {
      throw new Error(`detect:attributeMessage — no message row for messageId ${args.messageId}`);
    }

    await ctx.db.patch("messages", message._id, {
      source: args.verdict,
      attributionResolvedAt: args.now,
    });

    const enrollment = message.enrollmentId
      ? await ctx.db.get("enrollments", message.enrollmentId)
      : null;

    if (!enrollment) {
      return { patched: true, enrollmentId: null, holdSet: false, holdCleared: false, stop: null };
    }

    // An enrollment already ended -> patch the message only; nothing on
    // the enrollment advances (a human or a stop rule already closed it).
    if (enrollment.endedAt !== undefined) {
      return {
        patched: true,
        enrollmentId: enrollment._id,
        holdSet: false,
        holdCleared: false,
        stop: null,
      };
    }

    if (args.verdict === "unresolved") {
      await ctx.db.patch("enrollments", enrollment._id, {
        attributionHold: { since: args.now, reason: "sequence:indeterminate", messageId: args.messageId },
        updatedAt: args.now,
      });
      return {
        patched: true,
        enrollmentId: enrollment._id,
        holdSet: true,
        holdCleared: false,
        stop: "sequence:indeterminate",
      };
    }

    if (args.verdict === "ours") {
      const clears = enrollment.attributionHold?.messageId === args.messageId;
      if (clears) {
        await ctx.db.patch("enrollments", enrollment._id, {
          attributionHold: undefined,
          updatedAt: args.now,
        });
      }
      return {
        patched: true,
        enrollmentId: enrollment._id,
        holdSet: false,
        holdCleared: clears,
        stop: null,
      };
    }

    // args.verdict === "human" -> treat exactly like a reply (PRD §6.7).
    const hadHold = enrollment.attributionHold !== undefined;
    await ctx.db.patch("enrollments", enrollment._id, {
      attributionHold: undefined,
      state: "replied",
      stateSince: args.now,
      updatedAt: args.now,
      endedAt: args.now,
      nextStepId: undefined,
      nextDueAt: undefined,
      stopReason: "sequence:replied",
      terminalOutcome: "replied",
    });
    return {
      patched: true,
      enrollmentId: enrollment._id,
      holdSet: false,
      holdCleared: hadHold,
      stop: "sequence:replied",
    };
  },
});

// mirrorWithdrawn — WPU4f's declared seam (see the header comment's
// "THE WITHDRAWN SEAM" section). This file writes NO withdrawn fact of its
// own; poll.ts's withdrawn branch (poll.ts:680, `resolution: "withdrawn"`)
// is this mutation's only intended caller, and poll.ts belongs to another
// unit. `mirrorWithdrawn` exists so that caller has something to call once
// it is wired: it reads the enrollment, does nothing when it is missing,
// and otherwise schedules the same `attio:mirrorEvent` action the accept
// and reply paths above use, on a deterministic fallback key when the
// caller supplies none. At-most-once is the caller's job here (unlike
// resolveAccept/resolveReply, this mutation has no "did we already write
// this fact" state of its own to gate on — poll.ts's withdrawn branch is
// itself gated by `observedInvitations.resolution` already being
// `"unknown"`, per poll.ts:674-682, so it already calls this at most once
// per invitation).
export const mirrorWithdrawn = internalMutation({
  args: {
    enrollmentId: v.id("enrollments"),
    invitationId: v.string(),
    occurredAt: v.number(),
    providerEventId: v.optional(v.string()),
  },
  returns: v.object({ scheduled: v.boolean() }),
  handler: async (ctx, args) => {
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) {
      return { scheduled: false };
    }

    await ctx.scheduler.runAfter(0, ATTIO_MIRROR_EVENT_REF, {
      providerEventId: args.providerEventId ?? `withdraw:${args.enrollmentId}:${args.invitationId}`,
      enrollmentId: args.enrollmentId,
      transition: "withdrawn",
      occurredAt: args.occurredAt,
    });

    return { scheduled: true };
  },
});

// ===========================================================================
// OPEN ISSUES (WPU4f) — for Luka, or for whoever owns poll.ts/attio.ts next.
// Neither is fixed here: both are outside this unit's allowed files.
//
// (a) poll.ts does not call `mirrorWithdrawn` yet. Its withdrawn branch
//     (poll.ts:680) writes `observedInvitations.resolution: "withdrawn"`
//     but has no `enrollmentId` wired through to this mutation today. That
//     wiring is poll.ts's own unit's work, not this file's.
//
// (b) Even once (a) is wired, attio.ts's `mirrorEvent` handler
//     (attio.ts ~1027) maps only "accepted" / "replied" / "completed"
//     (`transitionFor` has no `input.detected === "withdrawn"` branch,
//     and "withdrawn" never satisfies its `outcome === "sent"` branch
//     either) — so a `transition: "withdrawn"` job lands, runs, and logs
//     a `no_transition` skip today. Do NOT fix that here: attio.ts is not
//     this unit's file. `mirrorWithdrawn` schedules the job it was told
//     to schedule; whether attio.ts's handler recognises the transition is
//     that file's own contract to extend.
// ===========================================================================
