// detect.test.ts — WPU5 unit U1. Proves the accept-source ranking, the
// join by providerId, and the F4 attribution conclusion. Ground truth: PRD
// §6.1, §6.4, §6.5, §6.7; review F4; research note 05 §5.1, §5.4, §5.6.
//
// Drives the mutations/query DIRECTLY via manually built function
// references (events.test.ts's own precedent: `_generated/api.d.ts` does
// not yet contain a `detect` module, since this file ships before the
// orchestrator regenerates it). No network, no fixture files — this unit
// makes no provider calls at all.
/// <reference types="vite/client" />
import { convexTest } from "convex-test";
import { beforeEach, afterEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
// Raw source text, for the "registered internal, not public" assertion
// below — convex-test resolves a function reference purely by module path
// and export name (dist/index.js's `exportName`/`udfType` check), with no
// runtime distinction between `api.x` and `internal.x` (both come from the
// same `anyApi` proxy in `_generated/api.js` pre-codegen), so the only
// place "is this internal" is actually checkable is the source's own
// registration call.
import DETECT_SOURCE from "./detect.ts?raw";
import {
  ACCEPT_AWAITING_STATES,
  ACCEPT_SOURCE_RANK,
  ATTEMPT_WINDOW_SLACK_MS,
  UNRESOLVED_OUTBOX_STATES,
  classifyObservedInvitation,
  classifyOutbound,
  enrollmentIdFromActionKey,
  insideAttemptWindow,
  isConfirmingAcceptSource,
  matchesOurBody,
  normaliseBody,
  personIdFromActionKey,
  stepIdFromActionKey,
  strongerAcceptSource,
  type OurAttempt,
} from "./detect";

const modules = import.meta.glob("./**/*.*s");

const FIXED_NOW = 1_760_000_000_000;

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
});

afterEach(() => {
  vi.useRealTimers();
});

// ---------------------------------------------------------------------------
// Manual function references — see the file header.
// ---------------------------------------------------------------------------

type JoinArgs = { seatId: Id<"seats">; providerId: string };
type JoinResult = {
  enrollmentId: Id<"enrollments"> | null;
  enrollmentKey: string | null;
  observedInvitationId: Id<"observedInvitations"> | null;
  via: "observed_invitation" | "enrollment_scan" | "none";
};
const JOIN_REF = makeFunctionReference<"query", JoinArgs, JoinResult>("detect:joinByProviderId");

type ResolveAcceptArgs = {
  seatId: Id<"seats">;
  providerId: string;
  source: string;
  observedAt: number;
  relationCreatedAt?: number;
  now: number;
  providerEventId?: string;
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
// WPU4f — resolveReply, and the new mirrorWithdrawn seam.
type ResolveReplyArgs = {
  enrollmentId: Id<"enrollments">;
  messageId: string;
  chatId: string;
  observedAt: number;
  now: number;
  providerEventId?: string;
};
type ResolveReplyResult = {
  wrote: boolean;
  stop: string | null;
};
const RESOLVE_REPLY_REF = makeFunctionReference<"mutation", ResolveReplyArgs, ResolveReplyResult>(
  "detect:resolveReply",
);

type MirrorWithdrawnArgs = {
  enrollmentId: Id<"enrollments">;
  invitationId: string;
  occurredAt: number;
  providerEventId?: string;
};
type MirrorWithdrawnResult = { scheduled: boolean };
const MIRROR_WITHDRAWN_REF = makeFunctionReference<"mutation", MirrorWithdrawnArgs, MirrorWithdrawnResult>(
  "detect:mirrorWithdrawn",
);

const ATTRIBUTE_MESSAGE_REF = makeFunctionReference<
  "mutation",
  AttributeMessageArgs,
  AttributeMessageResult
>("detect:attributeMessage");

// ---------------------------------------------------------------------------
// Fixture builders — smallest valid value for every field not under test
// (house style, events.test.ts).
// ---------------------------------------------------------------------------

function seatDoc(overrides: Record<string, unknown> = {}) {
  return {
    seatId: "seat-1",
    unipileAccountId: "acc-1",
    owner: "test",
    label: "Test seat",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {},
    humanReserve: 8,
    proxyCountry: "ae",
    fence: 0,
    attemptsStarted: 0,
    attemptsResolved: 0,
    pollState: {},
    acceptRate30d: 0,
    acceptDenominator30d: 0,
    pendingInvites: 0,
    paused: false,
    updatedAt: FIXED_NOW,
    ...overrides,
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

let enrollmentCounter = 0;

function enrollmentDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  enrollmentCounter += 1;
  const personId = (overrides.personId as string) ?? `person-${enrollmentCounter}`;
  const campaignId = (overrides.campaignId as string) ?? "camp-1";
  return {
    enrollmentId: `${campaignId}#${personId}`,
    orderKey: `order-${enrollmentCounter}`,
    seatId,
    campaignId,
    personId,
    attioRecordId: `attio-${enrollmentCounter}`,
    state: "invite_sent",
    stateSince: FIXED_NOW,
    updatedAt: FIXED_NOW,
    publicIdentifier: personId,
    profileUrl: `https://www.linkedin.com/in/${personId}/`,
    steps: [],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: `hash-${enrollmentCounter}`,
    orderAcceptedAt: FIXED_NOW,
    recipientTimezone: "America/New_York",
    recipientTzSource: "default",
    campaignWindowAtOrder: {
      startLocal: "09:00",
      endLocal: "17:00",
      days: [1, 2, 3, 4, 5],
      source: "default",
    },
    attempts: {},
    verifyAttempts: 0,
    ...overrides,
  } as any;
}

async function seedEnrollment(
  t: T,
  seatId: Id<"seats">,
  overrides: Record<string, unknown> = {},
): Promise<Id<"enrollments">> {
  return await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, overrides)));
}

function observedInvitationDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    invitedUserId: "provider-1",
    firstSeenAt: FIXED_NOW - 10_000,
    sentAt: FIXED_NOW - 10_000,
    lastSeenPendingAt: FIXED_NOW - 5_000,
    coverageAtLastSeen: "full",
    ...overrides,
  } as any;
}

async function seedObservedInvitation(
  t: T,
  seatId: Id<"seats">,
  overrides: Record<string, unknown> = {},
): Promise<Id<"observedInvitations">> {
  return await t.run((ctx) => ctx.db.insert("observedInvitations", observedInvitationDoc(seatId, overrides)));
}

function messageDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    chatId: "chat-1",
    messageId: "msg-1",
    isSender: true,
    messageType: "MESSAGE",
    text: "hello",
    sentAt: FIXED_NOW - 1000,
    source: "unresolved",
    expiresAt: FIXED_NOW + 365 * 24 * 60 * 60 * 1000,
    ...overrides,
  } as any;
}

async function seedMessage(
  t: T,
  seatId: Id<"seats">,
  overrides: Record<string, unknown> = {},
): Promise<Id<"messages">> {
  return await t.run((ctx) => ctx.db.insert("messages", messageDoc(seatId, overrides)));
}

function attempt(overrides: Partial<OurAttempt> = {}): OurAttempt {
  return {
    attemptId: "attempt-1",
    stepId: "m1",
    outboxState: "sending",
    claimedAt: FIXED_NOW - 1000,
    endedAt: null,
    body: "",
    ...overrides,
  };
}

// ===========================================================================
// PURE — the accept-source ranking
// ===========================================================================

describe("ACCEPT_SOURCE_RANK / isConfirmingAcceptSource / strongerAcceptSource", () => {
  test("PRD §6.1's table, verbatim: already_connected 1, relations_poll 2, webhook 3, invitations_diff 4, chat_inferred 5", () => {
    expect(ACCEPT_SOURCE_RANK).toEqual({
      already_connected: 1,
      relations_poll: 2,
      webhook: 3,
      invitations_diff: 4,
      chat_inferred: 5,
    });
  });

  test("only already_connected and relations_poll are confirming sources", () => {
    expect(isConfirmingAcceptSource("already_connected")).toBe(true);
    expect(isConfirmingAcceptSource("relations_poll")).toBe(true);
    expect(isConfirmingAcceptSource("webhook")).toBe(false);
    expect(isConfirmingAcceptSource("invitations_diff")).toBe(false);
    expect(isConfirmingAcceptSource("chat_inferred")).toBe(false);
  });

  test("strongerAcceptSource returns the lower-rank source, and null current returns incoming", () => {
    expect(strongerAcceptSource(null, "webhook")).toBe("webhook");
    expect(strongerAcceptSource("webhook", "already_connected")).toBe("already_connected");
    expect(strongerAcceptSource("already_connected", "webhook")).toBe("already_connected");
  });

  test("strongerAcceptSource ties return current", () => {
    expect(strongerAcceptSource("relations_poll", "relations_poll")).toBe("relations_poll");
  });
});

// ===========================================================================
// PURE — normaliseBody / matchesOurBody
// ===========================================================================

describe("normaliseBody / matchesOurBody", () => {
  test("folds NFKC, strips zero-width characters, collapses whitespace runs, trims, lowercases", () => {
    const withZeroWidth = "Hello​‌‍﻿   World\n\n";
    expect(normaliseBody(withZeroWidth)).toBe("hello world");

    // NFKC: fullwidth Latin letters fold to their ASCII form.
    const fullwidth = "Ｈｅｌｌｏ"; // "Hello" in fullwidth forms
    expect(normaliseBody(fullwidth)).toBe("hello");

    expect(normaliseBody(undefined)).toBe("");
    expect(normaliseBody(null)).toBe("");
    expect(normaliseBody("  ALREADY fine  ")).toBe("already fine");
  });

  test("matchesOurBody is normaliseBody equality, and false when the observed text is empty", () => {
    expect(matchesOurBody("  Hello   There  ", "hello there")).toBe(true);
    expect(matchesOurBody(undefined, "hello there")).toBe(false);
    expect(matchesOurBody("", "")).toBe(false); // both normalise to "" — still false
    expect(matchesOurBody("hello there", "goodbye")).toBe(false);
  });
});

// ===========================================================================
// PURE — insideAttemptWindow
// ===========================================================================

describe("insideAttemptWindow", () => {
  const claimedAt = FIXED_NOW;
  const endedAt = FIXED_NOW + 10_000;

  test("inside the [claimedAt - slack, endedAt + slack] window", () => {
    expect(insideAttemptWindow(claimedAt, claimedAt, endedAt)).toBe(true);
    expect(insideAttemptWindow(endedAt, claimedAt, endedAt)).toBe(true);
    expect(insideAttemptWindow(claimedAt - ATTEMPT_WINDOW_SLACK_MS, claimedAt, endedAt)).toBe(true);
    expect(insideAttemptWindow(endedAt + ATTEMPT_WINDOW_SLACK_MS, claimedAt, endedAt)).toBe(true);
  });

  test("outside the window on either edge", () => {
    expect(insideAttemptWindow(claimedAt - ATTEMPT_WINDOW_SLACK_MS - 1, claimedAt, endedAt)).toBe(false);
    expect(insideAttemptWindow(endedAt + ATTEMPT_WINDOW_SLACK_MS + 1, claimedAt, endedAt)).toBe(false);
  });

  test("a null endedAt (still open) has no upper bound", () => {
    expect(insideAttemptWindow(claimedAt + 1_000_000, claimedAt, null)).toBe(true);
  });
});

// ===========================================================================
// PURE — actionKey decomposition
// ===========================================================================

describe("actionKey decomposition", () => {
  test("exactly three non-empty segments splits cleanly", () => {
    expect(enrollmentIdFromActionKey("camp-1#person-1#m1")).toBe("camp-1#person-1");
    expect(personIdFromActionKey("camp-1#person-1#m1")).toBe("person-1");
    expect(stepIdFromActionKey("camp-1#person-1#m1")).toBe("m1");
  });

  test("anything other than exactly three non-empty segments is null", () => {
    for (const bad of ["camp-1#person-1", "camp-1#person-1#m1#extra", "camp-1##m1", "", "no-hashes"]) {
      expect(enrollmentIdFromActionKey(bad)).toBeNull();
      expect(personIdFromActionKey(bad)).toBeNull();
      expect(stepIdFromActionKey(bad)).toBeNull();
    }
  });
});

// ===========================================================================
// PURE — classifyOutbound (mandatory proof 4) and classifyObservedInvitation
// ===========================================================================

describe("classifyOutbound — the F4 rule, order load-bearing", () => {
  test("throws when isSender is false: the caller must not route inbound messages here", () => {
    expect(() =>
      classifyOutbound({
        isSender: false,
        messageType: "MESSAGE",
        messageId: "m-1",
        sentAt: FIXED_NOW,
        text: "hi",
        ourMessageIds: [],
        attempts: [],
      }),
    ).toThrow();
  });

  test("MANDATORY NEGATIVE: our own note echoed into the new chat is 'ours', never a reply", () => {
    const result = classifyOutbound({
      isSender: true,
      messageType: "INVITATION",
      messageId: "unrelated-id-not-in-our-log",
      sentAt: FIXED_NOW,
      text: "some invitation note",
      ourMessageIds: [], // deliberately NOT containing messageId
      attempts: [], // deliberately no attempt in flight either
    });
    expect(result).toEqual({ verdict: "ours", matchedStepId: null, basis: "invitation_echo" });
  });

  test("a known messageId in our outbox log is 'ours' by exact join", () => {
    const result = classifyOutbound({
      isSender: true,
      messageType: "MESSAGE",
      messageId: "m-known",
      sentAt: FIXED_NOW,
      text: "hi",
      ourMessageIds: ["m-known"],
      attempts: [],
    });
    expect(result).toEqual({ verdict: "ours", matchedStepId: null, basis: "outbox_id" });
  });

  for (const outboxState of UNRESOLVED_OUTBOX_STATES) {
    test(`an unmatched message with a '${outboxState}' attempt in flight is unresolved, not human`, () => {
      const result = classifyOutbound({
        isSender: true,
        messageType: "MESSAGE",
        messageId: "m-unknown",
        sentAt: FIXED_NOW,
        text: "a human just typed this",
        ourMessageIds: [],
        attempts: [attempt({ outboxState, body: "" })], // poll/webhook callers pass body ""
      });
      expect(result).toEqual({ verdict: "unresolved", matchedStepId: null, basis: "attempt_in_flight" });
    });
  }

  test("an unmatched message with NO attempt in flight is human", () => {
    const result = classifyOutbound({
      isSender: true,
      messageType: "MESSAGE",
      messageId: "m-unknown",
      sentAt: FIXED_NOW,
      text: "a human just typed this",
      ourMessageIds: [],
      attempts: [attempt({ outboxState: "sent" }), attempt({ outboxState: "released" })],
    });
    expect(result).toEqual({ verdict: "human", matchedStepId: null, basis: "no_attempt_in_flight" });
  });

  test("DELIVERY-THEN-CRASH: normalised text matches inside the window resolves to 'ours', never human", () => {
    const claimedAt = FIXED_NOW - 60_000;
    const result = classifyOutbound({
      isSender: true,
      messageType: "MESSAGE",
      messageId: "m-not-yet-recorded", // the record() write never completed
      sentAt: FIXED_NOW,
      text: "Hi   Jordan,​  great to connect!",
      ourMessageIds: [], // outbox row was never patched with the id
      attempts: [
        attempt({
          stepId: "m1",
          outboxState: "sending",
          claimedAt,
          endedAt: null,
          body: "hi jordan, great to connect!",
        }),
      ],
    });
    expect(result).toEqual({ verdict: "ours", matchedStepId: "m1", basis: "body_and_window" });
  });

  test("two in-flight attempts both matching body+window is still unresolved (no unique winner)", () => {
    const claimedAt = FIXED_NOW - 1000;
    const result = classifyOutbound({
      isSender: true,
      messageType: "MESSAGE",
      messageId: "m-ambiguous",
      sentAt: FIXED_NOW,
      text: "same text",
      ourMessageIds: [],
      attempts: [
        attempt({ attemptId: "a1", stepId: "m1", claimedAt, body: "same text" }),
        attempt({ attemptId: "a2", stepId: "m2", claimedAt, body: "same text" }),
      ],
    });
    expect(result.verdict).toBe("unresolved");
  });

  test("an in-flight attempt whose body does not match, and no window match, stays unresolved (no time-based escape)", () => {
    const claimedAt = FIXED_NOW - 10 * 24 * 60 * 60 * 1000; // 10 days ago — no clock lets this resolve
    const result = classifyOutbound({
      isSender: true,
      messageType: "MESSAGE",
      messageId: "m-stale",
      sentAt: FIXED_NOW,
      text: "unrelated text",
      ourMessageIds: [],
      attempts: [attempt({ claimedAt, endedAt: null, body: "totally different body" })],
    });
    expect(result).toEqual({ verdict: "unresolved", matchedStepId: null, basis: "attempt_in_flight" });
  });
});

describe("classifyObservedInvitation — the mirror image, an exact join never a timing heuristic", () => {
  test("a matched actionKey is always ours", () => {
    expect(
      classifyObservedInvitation({
        invitedUserId: "provider-1",
        matchedActionKey: "camp-1#person-1#invite",
        ourInviteAttempts: [attempt({ outboxState: "sent" })],
      }),
    ).toEqual({ source: "ours" });
  });

  test("no matched actionKey with an unresolved-state attempt of ours is unresolved", () => {
    expect(
      classifyObservedInvitation({
        invitedUserId: "provider-1",
        matchedActionKey: null,
        ourInviteAttempts: [attempt({ outboxState: "claimed" })],
      }),
    ).toEqual({ source: "unresolved" });
  });

  test("no matched actionKey and no unresolved attempt is human", () => {
    expect(
      classifyObservedInvitation({
        invitedUserId: "provider-1",
        matchedActionKey: null,
        ourInviteAttempts: [],
      }),
    ).toEqual({ source: "human" });
  });
});

// ===========================================================================
// CONVEX — joinByProviderId (mandatory proof 3)
// ===========================================================================

describe("joinByProviderId — the join by provider_id (PRD §6.4)", () => {
  test("resolves via observed_invitation: the actionKey joins to the enrollment on this seat", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const personId = "person-obs";
    const enrollmentId = await seedEnrollment(t, seatId, { personId, campaignId: "camp-1" });
    const observedInvitationId = await seedObservedInvitation(t, seatId, {
      invitedUserId: "provider-obs",
      actionKey: `camp-1#${personId}#invite`,
    });

    const result = await t.query(JOIN_REF, { seatId, providerId: "provider-obs" });
    expect(result).toEqual({
      enrollmentId,
      enrollmentKey: `camp-1#${personId}`,
      observedInvitationId,
      via: "observed_invitation",
    });
  });

  test("falls back to enrollment_scan when step 1 finds nothing joinable (no observedInvitations row at all)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-scan",
      state: "invite_indeterminate",
    });

    const result = await t.query(JOIN_REF, { seatId, providerId: "provider-scan" });
    expect(result.via).toBe("enrollment_scan");
    expect(result.enrollmentId).toEqual(enrollmentId);
    expect(result.observedInvitationId).toBeNull();
  });

  test("falls back to enrollment_scan when the observedInvitations row exists but carries no actionKey", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-human",
      state: "invite_sent",
    });
    const observedInvitationId = await seedObservedInvitation(t, seatId, {
      invitedUserId: "provider-human",
      // no actionKey — a human's own hand-sent invitation
    });

    const result = await t.query(JOIN_REF, { seatId, providerId: "provider-human" });
    expect(result.via).toBe("enrollment_scan");
    expect(result.enrollmentId).toEqual(enrollmentId);
    // The observed invitation is still surfaced even though it did not
    // supply the join — resolveAccept needs it either way.
    expect(result.observedInvitationId).toEqual(observedInvitationId);
  });

  test("returns via:'none' with no throw when nothing joins at all", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const result = await t.query(JOIN_REF, { seatId, providerId: "provider-nowhere" });
    expect(result).toEqual({
      enrollmentId: null,
      enrollmentKey: null,
      observedInvitationId: null,
      via: "none",
    });
  });
});

// ===========================================================================
// CONVEX — resolveAccept (mandatory proofs 1, 2, 7)
// ===========================================================================

describe("2026-10-19 D4: the accept join is per seat, by provider id", () => {
  test("an accept is joined even when 201 older invite_sent rows of another seat fill the old cross-seat scan", async () => {
    const t = newT();
    const other = await seedSeat(t, { seatId: "seat-other" });
    const seatId = await seedSeat(t);
    await t.run(async (ctx) => {
      for (let i = 0; i < 201; i++) {
        await ctx.db.insert("enrollments", enrollmentDoc(other, { providerId: `provider-other-${i}`, state: "invite_sent" }));
      }
    });
    const target = await seedEnrollment(t, seatId, { providerId: "provider-late-d4", personId: "person-d4", state: "invite_sent" });
    await t.run((ctx) =>
      ctx.db.insert("actionEvents", {
        seatId,
        actionType: "invite",
        reservedAt: FIXED_NOW - 86_400_000,
        chargeAt: FIXED_NOW - 86_400_000,
        chargeBasis: "begin_send",
        source: "machine",
        cost: 1,
        outcome: "sent",
        actionKey: "camp-1#person-d4#invite",
        fence: 1,
        targetProviderId: "provider-late-d4",
      } as any),
    );

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-late-d4",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.enrollmentId).toBe(target);
    expect((await t.run((ctx) => ctx.db.get("enrollments", target)))!.state).toBe("connected");
  });
});

describe("resolveAccept — one write, ranked sources, never resurrecting an ended enrollment", () => {
  test("MANDATORY: webhook, then relations_poll, then already_connected — exactly one acceptDetectedAt at the relations_poll's observedAt, source upgraded, timestamp unmoved", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    // Seeded WITH an observedInvitations actionKey row (the real shape:
    // our own dispatch always upserts one), so the join keeps resolving
    // via observed_invitation across all three calls even after the
    // enrollment's own state moves past invite_sent (the enrollment_scan
    // fallback only ever scans ACCEPT_AWAITING_STATES).
    await seedEnrollment(t, seatId, {
      providerId: "provider-rank",
      personId: "person-rank",
      campaignId: "camp-rank",
      state: "invite_sent",
    });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "provider-rank",
      actionKey: "camp-rank#person-rank#invite",
    });

    // 1. webhook alone: not confirming, writes nothing.
    const r1 = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-rank",
      source: "webhook",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(r1.wrote).toBe(false);
    expect(r1.needsConfirmation).toBe(true);
    expect(r1.acceptDetectedAt).toBeNull();

    // 2. relations_poll: confirming, sets acceptDetectedAt for the first time.
    const relationsObservedAt = FIXED_NOW + 1000;
    const r2 = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-rank",
      source: "relations_poll",
      observedAt: relationsObservedAt,
      now: FIXED_NOW + 1000,
    });
    expect(r2.wrote).toBe(true);
    expect(r2.acceptDetectedAt).toBe(relationsObservedAt);
    expect(r2.acceptSource).toBe("relations_poll");

    // 3. already_connected: stronger source, later observedAt — upgrades
    //    acceptSource, but acceptDetectedAt must NOT move.
    const r3 = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-rank",
      source: "already_connected",
      observedAt: FIXED_NOW + 999_999, // deliberately much later
      now: FIXED_NOW + 2000,
    });
    expect(r3.wrote).toBe(false);
    expect(r3.upgradedSource).toBe(true);
    expect(r3.acceptSource).toBe("already_connected");
    expect(r3.acceptDetectedAt).toBe(relationsObservedAt); // UNMOVED

    const enrollments = await t.run((ctx) => ctx.db.query("enrollments").collect());
    const row = enrollments.find((e) => (e as any).providerId === "provider-rank")!;
    expect((row as any).acceptDetectedAt).toBe(relationsObservedAt);
    expect((row as any).acceptSource).toBe("already_connected");
    expect((row as any).state).toBe("connected");
  });

  test("MANDATORY: webhook alone writes no accept state and returns needsConfirmation:true", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-webhook-only", state: "invite_sent" });

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-webhook-only",
      source: "webhook",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(false);
    expect(result.needsConfirmation).toBe(true);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.acceptDetectedAt).toBeUndefined();
    expect(enrollment!.state).toBe("invite_sent");
  });

  test("MANDATORY: invitations_diff alone writes no accept state and returns needsConfirmation:true", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-diff-only", state: "invite_sent" });

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-diff-only",
      source: "invitations_diff",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(false);
    expect(result.needsConfirmation).toBe(true);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.acceptDetectedAt).toBeUndefined();
  });

  test("MANDATORY: an ended enrollment is never resurrected by a late confirming accept", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-ended",
      state: "unsubscribed",
      endedAt: FIXED_NOW - 5000,
      stopReason: "sequence:unsubscribed",
      terminalOutcome: "unsubscribed",
    });
    const observedInvitationId = await seedObservedInvitation(t, seatId, {
      invitedUserId: "provider-ended",
    });

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-ended",
      source: "already_connected",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(false);
    expect(result.upgradedSource).toBe(false);
    expect(result.acceptDetectedAt).toBeNull();

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.acceptDetectedAt).toBeUndefined();
    expect(enrollment!.state).toBe("unsubscribed"); // untouched

    // The observedInvitations write still happens — positive evidence is
    // positive whatever happened to the enrollment.
    const observedInvitation = await t.run((ctx) => ctx.db.get("observedInvitations", observedInvitationId));
    expect(observedInvitation!.acceptConfirmedAt).toBe(FIXED_NOW);
    expect(observedInvitation!.resolution).toBe("accepted");
  });

  test("observedInvitations.acceptConfirmedAt is set once and never moved on a later confirming call", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, { providerId: "provider-obs-fix", state: "invite_sent" });
    const observedInvitationId = await seedObservedInvitation(t, seatId, {
      invitedUserId: "provider-obs-fix",
    });

    await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-obs-fix",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    let row = await t.run((ctx) => ctx.db.get("observedInvitations", observedInvitationId));
    expect(row!.acceptConfirmedAt).toBe(FIXED_NOW);
    expect(row!.firstSeenAt).toBe(FIXED_NOW - 10_000); // untouched (I11)

    await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-obs-fix",
      source: "already_connected",
      observedAt: FIXED_NOW + 50_000,
      now: FIXED_NOW + 50_000,
    });
    row = await t.run((ctx) => ctx.db.get("observedInvitations", observedInvitationId));
    expect(row!.acceptConfirmedAt).toBe(FIXED_NOW); // unmoved
    expect(row!.resolutionSource).toBe("already_connected"); // resolution metadata still updates
    expect(row!.firstSeenAt).toBe(FIXED_NOW - 10_000);
  });

  test("promotes only the two accept-awaiting states to connected; a non-awaiting state's own state is left alone", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    // Joined via observed_invitation (the enrollment_scan fallback only
    // ever scans ACCEPT_AWAITING_STATES, so an enrollment already past
    // invite_* must be found through its actionKey, exactly as it would
    // be in the real system).
    await seedEnrollment(t, seatId, {
      providerId: "provider-non-awaiting",
      personId: "person-non-awaiting",
      campaignId: "camp-non-awaiting",
      state: "m1_sent",
    });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "provider-non-awaiting",
      actionKey: "camp-non-awaiting#person-non-awaiting#invite",
    });

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-non-awaiting",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(true);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", result.enrollmentId!));
    expect(enrollment!.state).toBe("m1_sent"); // untouched — was already past invite_*
    expect(enrollment!.acceptDetectedAt).toBe(FIXED_NOW);
  });

  test("2026-10-19 S2: a late accept on accept_window_closed resumes to connected and drops the withdraw schedule", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const id = await seedEnrollment(t, seatId, {
      providerId: "provider-late",
      state: "accept_window_closed",
      nextStepId: "withdraw",
      nextDueAt: FIXED_NOW + 20 * 86_400_000,
      withdrawDueAt: FIXED_NOW + 20 * 86_400_000,
    });
    await t.mutation(RESOLVE_ACCEPT_REF, { seatId, providerId: "provider-late", source: "relations_poll", observedAt: FIXED_NOW, now: FIXED_NOW });
    const row = await t.run((ctx) => ctx.db.get("enrollments", id));
    expect(row!.state).toBe("connected");
    expect(row!.nextDueAt).toBeUndefined();
    expect(row!.withdrawDueAt).toBeUndefined();
  });

  test("2026-10-19 S2: an accept while that row's withdraw is in flight records the accept but leaves the row to the attempt", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const id = await seedEnrollment(t, seatId, { providerId: "provider-wd", state: "accept_window_closed" });
    const row0 = await t.run((ctx) => ctx.db.get("enrollments", id));
    await t.run((ctx) =>
      ctx.db.patch("seats", seatId, { activeAttemptActionKey: `${row0!.campaignId}#${row0!.personId}#withdraw` } as any),
    );
    await t.mutation(RESOLVE_ACCEPT_REF, { seatId, providerId: "provider-wd", source: "relations_poll", observedAt: FIXED_NOW, now: FIXED_NOW });
    const row = await t.run((ctx) => ctx.db.get("enrollments", id));
    expect(row!.state).toBe("accept_window_closed");
    expect(row!.acceptDetectedAt).toBe(FIXED_NOW);
  });

  for (const state of ACCEPT_AWAITING_STATES) {
    test(`promotes '${state}' to 'connected' with stateSince = now on first confirmation`, async () => {
      const t = newT();
      const seatId = await seedSeat(t);
      await seedEnrollment(t, seatId, { providerId: `provider-${state}`, state });

      const now = FIXED_NOW + 12_345;
      const result = await t.mutation(RESOLVE_ACCEPT_REF, {
        seatId,
        providerId: `provider-${state}`,
        source: "already_connected",
        observedAt: FIXED_NOW,
        now,
      });
      const enrollment = await t.run((ctx) => ctx.db.get("enrollments", result.enrollmentId!));
      expect(enrollment!.state).toBe("connected");
      expect(enrollment!.stateSince).toBe(now);
    });
  }

  test("relationCreatedAt is written only when given, alongside the first acceptDetectedAt write", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, { providerId: "provider-relation", state: "invite_sent" });

    const relationCreatedAt = FIXED_NOW - 3_600_000;
    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-relation",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      relationCreatedAt,
      now: FIXED_NOW,
    });
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", result.enrollmentId!));
    expect(enrollment!.relationCreatedAt).toBe(relationCreatedAt);
  });

  test("no enrollment and no observedInvitations row: via 'none', nothing thrown, nothing written", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-ghost",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(false);
    expect(result.enrollmentId).toBeNull();
    expect(result.observedInvitationId).toBeNull();
  });
});

// ===========================================================================
// CONVEX — WPU4f: resolveAccept/resolveReply schedule attio:mirrorEvent;
// the new mirrorWithdrawn seam. No network in this suite — every assertion
// reads `_scheduled_functions` directly, and every test cancels what it
// finds so nothing leaks into a later test (sendpath.test.ts's
// `driveAttioMirror` documents exactly this hazard for the integration
// suite; this file has no fake clock advance and no `finishAllScheduled
// Functions` call anywhere, so an uncancelled job would otherwise sit
// pending across tests within the same file).
// ===========================================================================

async function scheduledMirrorEventJobs(t: T) {
  const rows = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  // Cancelling a job (below) marks it "canceled" but the row still exists,
  // so a "how many are still scheduled" check must filter to pending/
  // inProgress — poll.test.ts's own precedent for this exact check.
  return rows.filter(
    (r) => r.name === "attio:mirrorEvent" && (r.state.kind === "pending" || r.state.kind === "inProgress"),
  );
}

async function cancelAll(t: T, jobs: Awaited<ReturnType<typeof scheduledMirrorEventJobs>>) {
  for (const job of jobs) {
    await t.run((ctx) => ctx.scheduler.cancel(job._id));
  }
}

describe("resolveAccept schedules attio:mirrorEvent — at-most-once, idempotent key (WPU4f)", () => {
  test("a confirming source on invite_sent schedules exactly ONE attio:mirrorEvent job, args match, providerEventId non-empty", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-mirror-1",
      state: "invite_sent",
    });

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-mirror-1",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(true);

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    const args = jobs[0].args[0] as Record<string, unknown>;
    expect(args.enrollmentId).toBe(enrollmentId);
    expect(args.transition).toBe("accepted");
    expect(args.occurredAt).toBe(FIXED_NOW);
    expect(typeof args.providerEventId).toBe("string");
    expect((args.providerEventId as string).length).toBeGreaterThan(0);

    await cancelAll(t, jobs); // no background job leaks into a later test
  });

  test("calling resolveAccept twice with the same confirming source still schedules only ONE job total", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, { providerId: "provider-mirror-2", state: "invite_sent" });

    await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-mirror-2",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    // Second call: same confirming source, later timestamps — resolves to
    // the "already set, no upgrade" path (relations_poll can't strengthen
    // itself), so `wrote` is false and nothing new is scheduled.
    const result2 = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-mirror-2",
      source: "relations_poll",
      observedAt: FIXED_NOW + 1000,
      now: FIXED_NOW + 1000,
    });
    expect(result2.wrote).toBe(false);

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    await cancelAll(t, jobs);
  });

  test("an enrollment with endedAt set schedules ZERO jobs", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, {
      providerId: "provider-mirror-ended",
      state: "unsubscribed",
      endedAt: FIXED_NOW - 5000,
      stopReason: "sequence:unsubscribed",
      terminalOutcome: "unsubscribed",
    });

    const result = await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-mirror-ended",
      source: "already_connected",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(false);

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(0);
  });

  test("an explicit providerEventId is carried onto the scheduled job verbatim", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, { providerId: "provider-mirror-explicit", state: "invite_sent" });

    await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-mirror-explicit",
      source: "already_connected",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
      providerEventId: "unipile:explicit-event-id-1",
    });

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    const args = jobs[0].args[0] as Record<string, unknown>;
    expect(args.providerEventId).toBe("unipile:explicit-event-id-1");
    await cancelAll(t, jobs);
  });
});

describe("resolveReply schedules attio:mirrorEvent — first call only, providerEventId defaults to messageId (WPU4f)", () => {
  test("first call schedules ONE job, transition 'replied', providerEventId === messageId; second call schedules no more", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-reply-1", state: "m1_sent" });

    const r1 = await t.mutation(RESOLVE_REPLY_REF, {
      enrollmentId,
      messageId: "msg-reply-1",
      chatId: "chat-reply-1",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(r1.wrote).toBe(true);

    let jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    const args = jobs[0].args[0] as Record<string, unknown>;
    expect(args.enrollmentId).toBe(enrollmentId);
    expect(args.transition).toBe("replied");
    expect(args.occurredAt).toBe(FIXED_NOW);
    expect(args.providerEventId).toBe("msg-reply-1");

    // Second call: replyDetectedAt already set -> early no-write return.
    // Total scheduled jobs stays at ONE — the second call adds none.
    const r2 = await t.mutation(RESOLVE_REPLY_REF, {
      enrollmentId,
      messageId: "msg-reply-2",
      chatId: "chat-reply-1",
      observedAt: FIXED_NOW + 1000,
      now: FIXED_NOW + 1000,
    });
    expect(r2.wrote).toBe(false);

    jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    await cancelAll(t, jobs);
  });

  test("an explicit providerEventId overrides the messageId fallback", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-reply-2", state: "m1_sent" });

    await t.mutation(RESOLVE_REPLY_REF, {
      enrollmentId,
      messageId: "msg-reply-3",
      chatId: "chat-reply-2",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
      providerEventId: "unipile:explicit-reply-event",
    });

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    expect((jobs[0].args[0] as Record<string, unknown>).providerEventId).toBe("unipile:explicit-reply-event");
    await cancelAll(t, jobs);
  });

  test("an already-ended enrollment schedules zero jobs (the early endedAt return)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-reply-ended",
      state: "unsubscribed",
      endedAt: FIXED_NOW - 5000,
      stopReason: "sequence:unsubscribed",
      terminalOutcome: "unsubscribed",
    });

    const result = await t.mutation(RESOLVE_REPLY_REF, {
      enrollmentId,
      messageId: "msg-reply-ended",
      chatId: "chat-reply-ended",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    expect(result.wrote).toBe(false);

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(0);
  });
});

describe("mirrorWithdrawn — the declared seam poll.ts's withdrawn branch will call (WPU4f)", () => {
  test("schedules ONE job, transition 'withdrawn', deterministic fallback key", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-withdraw-1", state: "invite_sent" });

    const result = await t.mutation(MIRROR_WITHDRAWN_REF, {
      enrollmentId,
      invitationId: "invite-withdraw-1",
      occurredAt: FIXED_NOW,
    });
    expect(result.scheduled).toBe(true);

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(1);
    const args = jobs[0].args[0] as Record<string, unknown>;
    expect(args.enrollmentId).toBe(enrollmentId);
    expect(args.transition).toBe("withdrawn");
    expect(args.occurredAt).toBe(FIXED_NOW);
    expect(args.providerEventId).toBe(`withdraw:${enrollmentId}:invite-withdraw-1`);
    await cancelAll(t, jobs);
  });

  test("an unknown enrollment returns scheduled:false and schedules zero jobs", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const ghostEnrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-ghost-withdraw" });
    await t.run((ctx) => ctx.db.delete("enrollments", ghostEnrollmentId));

    const result = await t.mutation(MIRROR_WITHDRAWN_REF, {
      enrollmentId: ghostEnrollmentId,
      invitationId: "invite-ghost",
      occurredAt: FIXED_NOW,
    });
    expect(result.scheduled).toBe(false);

    const jobs = await scheduledMirrorEventJobs(t);
    expect(jobs).toHaveLength(0);
  });
});

// ===========================================================================
// CONVEX — attributeMessage (mandatory proofs 4 (partial), 6, 7 (partial))
// ===========================================================================

describe("2026-10-19 D2: resolveReply ignores a message older than the order", () => {
  test("an inbound message dated before orderAcceptedAt writes nothing; one after it stops the sequence", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { state: "invite_sent", orderAcceptedAt: FIXED_NOW });
    const old = await t.mutation(RESOLVE_REPLY_REF, {
      enrollmentId,
      messageId: "msg-history",
      chatId: "chat-h",
      observedAt: FIXED_NOW - 200 * 86_400_000,
      now: FIXED_NOW + 1000,
    });
    expect(old.wrote).toBe(false);
    expect((await t.run((ctx) => ctx.db.get("enrollments", enrollmentId)))!.state).toBe("invite_sent");
    const fresh = await t.mutation(RESOLVE_REPLY_REF, {
      enrollmentId,
      messageId: "msg-new",
      chatId: "chat-h",
      observedAt: FIXED_NOW + 500,
      now: FIXED_NOW + 1000,
    });
    expect(fresh.wrote).toBe(true);
    await cancelAll(t, await scheduledMirrorEventJobs(t));
  });
});

describe("attributeMessage — the F4 conclusion, and the mirror of a reply", () => {
  test("MANDATORY: a 'human' verdict ends the enrollment as replied and clears nextDueAt", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-human-takeover",
      state: "m1_sent",
      nextStepId: "m2",
      nextDueAt: FIXED_NOW + 100_000,
    });
    const messageId = "msg-human";
    await seedMessage(t, seatId, { messageId, enrollmentId, isSender: true, messageType: "MESSAGE", sentAt: FIXED_NOW + 100 });

    const now = FIXED_NOW + 500;
    const result = await t.mutation(ATTRIBUTE_MESSAGE_REF, {
      messageId,
      verdict: "human",
      now,
    });
    expect(result.patched).toBe(true);
    expect(result.enrollmentId).toEqual(enrollmentId);
    expect(result.stop).toBe("sequence:replied");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.state).toBe("replied");
    expect(enrollment!.nextDueAt).toBeUndefined();
    expect(enrollment!.nextStepId).toBeUndefined();
    expect(enrollment!.endedAt).toBe(now);
    expect(enrollment!.stopReason).toBe("sequence:replied");
    expect(enrollment!.terminalOutcome).toBe("replied");

    const message = await t.run((ctx) =>
      ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", messageId)).unique(),
    );
    expect(message!.source).toBe("human");
    expect(message!.attributionResolvedAt).toBe(now);
  });

  test("2026-10-19 D2: a human outbound message from before the order never ends the enrollment", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { state: "invite_sent" });
    await seedMessage(t, seatId, { messageId: "msg-old-human", enrollmentId, isSender: true, sentAt: FIXED_NOW - 90 * 86_400_000 });
    const result = await t.mutation(ATTRIBUTE_MESSAGE_REF, { messageId: "msg-old-human", verdict: "human", now: FIXED_NOW + 500 });
    expect(result.stop).toBeNull();
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.state).toBe("invite_sent");
    expect(enrollment!.endedAt).toBeUndefined();
  });

  test("MANDATORY: an ended enrollment is never resurrected — 'human' patches the message only", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-already-ended",
      state: "completed_no_reply",
      endedAt: FIXED_NOW - 1000,
      stopReason: "sequence:accept_window_expired",
      terminalOutcome: "completed_no_reply",
    });
    const messageId = "msg-late";
    await seedMessage(t, seatId, { messageId, enrollmentId });

    const result = await t.mutation(ATTRIBUTE_MESSAGE_REF, {
      messageId,
      verdict: "human",
      now: FIXED_NOW,
    });
    expect(result.patched).toBe(true);
    expect(result.holdSet).toBe(false);
    expect(result.holdCleared).toBe(false);
    expect(result.stop).toBeNull();

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.state).toBe("completed_no_reply"); // untouched
    expect(enrollment!.stopReason).toBe("sequence:accept_window_expired"); // untouched
  });

  test("verdict 'unresolved' sets attributionHold naming this messageId", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-hold", state: "m1_sent" });
    const messageId = "msg-unresolved";
    await seedMessage(t, seatId, { messageId, enrollmentId });

    const now = FIXED_NOW + 1;
    const result = await t.mutation(ATTRIBUTE_MESSAGE_REF, { messageId, verdict: "unresolved", now });
    expect(result.holdSet).toBe(true);
    expect(result.stop).toBe("sequence:indeterminate");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.attributionHold).toEqual({
      since: now,
      reason: "sequence:indeterminate",
      messageId,
    });
    expect(enrollment!.state).toBe("m1_sent"); // sequence not advanced or ended
  });

  test("verdict 'ours' clears attributionHold only when it names this messageId", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      providerId: "provider-ours-clear",
      state: "m1_sent",
      attributionHold: { since: FIXED_NOW - 100, reason: "sequence:indeterminate", messageId: "other-msg" },
    });
    const messageId = "msg-ours";
    await seedMessage(t, seatId, { messageId, enrollmentId });

    // Different messageId named in the hold: nothing is cleared.
    const r1 = await t.mutation(ATTRIBUTE_MESSAGE_REF, { messageId, verdict: "ours", now: FIXED_NOW });
    expect(r1.holdCleared).toBe(false);
    expect(r1.stop).toBeNull();
    let enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.attributionHold).toBeDefined();

    // Now name that same messageId in the hold and resolve it as ours.
    await t.run((ctx) =>
      ctx.db.patch("enrollments", enrollmentId, {
        attributionHold: { since: FIXED_NOW - 100, reason: "sequence:indeterminate", messageId },
      }),
    );
    const r2 = await t.mutation(ATTRIBUTE_MESSAGE_REF, { messageId, verdict: "ours", now: FIXED_NOW });
    expect(r2.holdCleared).toBe(true);
    enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.attributionHold).toBeUndefined();
  });

  test("throws when the message row does not exist", async () => {
    const t = newT();
    await expect(
      t.mutation(ATTRIBUTE_MESSAGE_REF, { messageId: "no-such-message", verdict: "ours", now: FIXED_NOW }),
    ).rejects.toThrow();
  });

  test("a message with no enrollmentId is patched but touches no enrollment", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const messageId = "msg-no-enrollment";
    await seedMessage(t, seatId, { messageId }); // no enrollmentId field

    const result = await t.mutation(ATTRIBUTE_MESSAGE_REF, { messageId, verdict: "human", now: FIXED_NOW });
    expect(result.patched).toBe(true);
    expect(result.enrollmentId).toBeNull();
    expect(result.stop).toBeNull();
  });
});

// ===========================================================================
// WPU15d — reattributeHeld, the reconciliation behind attributionHold
// ===========================================================================

const REATTRIBUTE_HELD_REF = makeFunctionReference<
  "mutation",
  { enrollmentId: Id<"enrollments">; now: number },
  { verdict: "ours" | "human" | "unresolved" | null; holdCleared: boolean; stop: string | null }
>("detect:reattributeHeld");

describe("reattributeHeld — WPU15d, the hold is classified only after reconciliation (F4)", () => {
  const OURS_ID = "msg-m1-ours";
  const HAND_ID = "msg-typed-by-hand";

  /** m1 sent (its outbox row carries OURS_ID), m2's own outbox row in
   * `m2State`, and the enrollment held on `holdOn`. */
  async function seedHeld(t: T, opts: { m2State: string; holdOn: string; stored: string[] }) {
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      personId: "person-held",
      state: "m1_sent",
      chatId: "chat-1",
      nextStepId: "m2",
      nextDueAt: FIXED_NOW - 1000,
      attributionHold: { since: FIXED_NOW - 5000, reason: "sequence:indeterminate", messageId: opts.holdOn },
    });
    const outbox = (stepId: string, state: string, providerId?: string) =>
      t.run((ctx) =>
        ctx.db.insert("outbox", {
          actionKey: `camp-1#person-held#${stepId}`,
          seatId,
          actionType: "message",
          stepId,
          state,
          attemptId: `attempt-${stepId}`,
          fence: 0,
          claimedAt: FIXED_NOW - 10_000,
          ...(providerId ? { providerId, sentAt: FIXED_NOW - 10_000 } : {}),
          retriesUsed: 0,
          noRetry: false,
          attemptHistory: [],
          bodyHash: `hash-${stepId}`,
        } as any),
      );
    await outbox("m1", "sent", OURS_ID);
    await outbox("m2", opts.m2State);
    for (const messageId of opts.stored) {
      await seedMessage(t, seatId, { messageId, enrollmentId, attributionResolvedAt: FIXED_NOW - 5000 });
    }
    return { enrollmentId };
  }

  test("an attempt of ours on this enrollment still in flight keeps the hold and classifies nothing", async () => {
    for (const m2State of ["claimed", "sending", "needs_human"]) {
      const t = newT();
      const { enrollmentId } = await seedHeld(t, { m2State, holdOn: HAND_ID, stored: [HAND_ID] });

      const result = await t.mutation(REATTRIBUTE_HELD_REF, { enrollmentId, now: FIXED_NOW });
      expect(result).toEqual({ verdict: "unresolved", holdCleared: false, stop: "sequence:attribution_hold" });

      const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
      expect(enrollment!.attributionHold?.messageId).toBe(HAND_ID);
      expect(enrollment!.endedAt).toBeUndefined();
    }
  });

  test("a held message now in our outbox log is ours: the hold clears and the sequence carries on", async () => {
    const t = newT();
    const { enrollmentId } = await seedHeld(t, { m2State: "released", holdOn: OURS_ID, stored: [OURS_ID] });

    const result = await t.mutation(REATTRIBUTE_HELD_REF, { enrollmentId, now: FIXED_NOW });
    expect(result).toEqual({ verdict: "ours", holdCleared: true, stop: null });

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.attributionHold).toBeUndefined();
    expect(enrollment!.state).toBe("m1_sent");
    expect(enrollment!.nextDueAt).toBe(FIXED_NOW - 1000);
  });

  test("clearing the hold on our own message never buries a human's beside it: one unmatched sibling is a human takeover", async () => {
    const t = newT();
    const { enrollmentId } = await seedHeld(t, { m2State: "released", holdOn: OURS_ID, stored: [OURS_ID, HAND_ID] });

    const result = await t.mutation(REATTRIBUTE_HELD_REF, { enrollmentId, now: FIXED_NOW });
    expect(result).toEqual({ verdict: "human", holdCleared: true, stop: "sequence:replied" });

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment!.state).toBe("replied");
    expect(enrollment!.endedAt).toBe(FIXED_NOW);
    expect(enrollment!.nextDueAt).toBeUndefined();
    expect(enrollment!.attributionHold).toBeUndefined();
    const sources = await t.run(async (ctx) =>
      Promise.all([OURS_ID, HAND_ID].map(async (id) => (await ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", id)).unique())?.source)),
    );
    expect(sources).toEqual(["ours", "human"]);
  });
});

// ===========================================================================
// Mandatory proof 8 — every exported Convex function is internal
// ===========================================================================

test("MANDATORY: joinByProviderId, resolveAccept, attributeMessage and reattributeHeld are internal — none is registered public, so none appears on `api`", () => {
  for (const name of ["joinByProviderId", "resolveAccept", "attributeMessage", "reattributeHeld"]) {
    const registeredInternal = new RegExp(
      `export const ${name} = (internalQuery|internalMutation)\\(`,
    );
    expect(DETECT_SOURCE).toMatch(registeredInternal);
  }
  // Never registered as a bare public `query`/`mutation` — that
  // registration is exactly what would put a name on `api` rather than
  // `internal` on a real deploy (convex-test itself resolves a reference
  // by module path and export name only, with no public/internal check —
  // dist/index.js's `exportName`/`udfType` handling — so the source
  // registration call is the only place this is actually verifiable).
  expect(DETECT_SOURCE).not.toMatch(/export const \w+ = query\(/);
  expect(DETECT_SOURCE).not.toMatch(/export const \w+ = mutation\(/);
});

// ===========================================================================
// 2026-10-08 — the prospect ping (alerts:prospectEvent) rides the same
// first-write branches as the Attio mirror: one per enrollment per event,
// nothing on a repeat, an upgrade, an ended enrollment or a non-confirming
// source. Jobs are read off `_scheduled_functions` and cancelled, the same
// no-leak discipline as the mirror tests above.
// ===========================================================================

async function scheduledProspectJobs(t: T) {
  const rows = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  return rows.filter(
    (r) => r.name === "alerts:prospectEvent" && (r.state.kind === "pending" || r.state.kind === "inProgress"),
  );
}

async function cancelEverything(t: T) {
  const rows = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  for (const job of rows) {
    if (job.state.kind === "pending") await t.run((ctx) => ctx.scheduler.cancel(job._id));
  }
}

describe("prospect pings — scheduled once, on the first accept and the first reply only (2026-10-08)", () => {
  test("the first confirmed accept schedules ONE alerts:prospectEvent with event 'accepted' and its source; an upgrade adds none", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-ping-1", state: "invite_sent" });

    await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-ping-1",
      source: "relations_poll",
      observedAt: FIXED_NOW,
      now: FIXED_NOW,
    });
    await t.mutation(RESOLVE_ACCEPT_REF, {
      seatId,
      providerId: "provider-ping-1",
      source: "already_connected", // a source upgrade: never a second ping
      observedAt: FIXED_NOW + 1000,
      now: FIXED_NOW + 1000,
    });

    const jobs = await scheduledProspectJobs(t);
    expect(jobs).toHaveLength(1);
    expect(jobs[0].args[0]).toEqual({
      enrollmentId,
      event: "accepted",
      occurredAt: FIXED_NOW,
      acceptSource: "relations_poll",
    });
    await cancelEverything(t);
  });

  test("a non-confirming source (webhook) and an ended enrollment schedule no ping", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, { providerId: "provider-ping-2", state: "invite_sent" });
    await seedEnrollment(t, seatId, {
      providerId: "provider-ping-3",
      state: "unsubscribed",
      endedAt: FIXED_NOW - 5000,
      stopReason: "sequence:unsubscribed",
      terminalOutcome: "unsubscribed",
    });

    await t.mutation(RESOLVE_ACCEPT_REF, { seatId, providerId: "provider-ping-2", source: "webhook", observedAt: FIXED_NOW, now: FIXED_NOW });
    await t.mutation(RESOLVE_ACCEPT_REF, { seatId, providerId: "provider-ping-3", source: "relations_poll", observedAt: FIXED_NOW, now: FIXED_NOW });

    expect(await scheduledProspectJobs(t)).toHaveLength(0);
    await cancelEverything(t);
  });

  test("the first reply schedules ONE ping carrying its messageId; a second inbound message adds none", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { providerId: "provider-ping-4", state: "m1_sent" });

    await t.mutation(RESOLVE_REPLY_REF, { enrollmentId, messageId: "msg-ping-1", chatId: "chat-ping", observedAt: FIXED_NOW, now: FIXED_NOW });
    await t.mutation(RESOLVE_REPLY_REF, { enrollmentId, messageId: "msg-ping-2", chatId: "chat-ping", observedAt: FIXED_NOW + 1, now: FIXED_NOW + 1 });

    const jobs = await scheduledProspectJobs(t);
    expect(jobs).toHaveLength(1);
    expect(jobs[0].args[0]).toEqual({ enrollmentId, event: "replied", occurredAt: FIXED_NOW, messageId: "msg-ping-1" });
    await cancelEverything(t);
  });
});

describe("2026-11-03: the accepted note echoed as a plain MESSAGE is ours", () => {
  test("text equal to this enrollment's invite note -> ours, not a human takeover", async () => {
    const { classifyOutbound, inviteNoteOf } = await import("./detect");
    const note = "Hi Rafiq, I just moved to Dubai from Miami, open to a coffee?";
    const enrollment = { steps: [{ stepId: "invite", text: note }, { stepId: "m1", text: "Thanks" }] };
    const base = { isSender: true, messageType: "MESSAGE", messageId: "x", sentAt: 1, ourMessageIds: [], attempts: [] };
    expect(classifyOutbound({ ...base, text: note, inviteNote: inviteNoteOf(enrollment) })).toMatchObject({
      verdict: "ours",
      basis: "invitation_echo",
    });
    expect(classifyOutbound({ ...base, text: "something Luka typed", inviteNote: inviteNoteOf(enrollment) }).verdict).toBe("human");
    expect(inviteNoteOf({ steps: [{ stepId: "invite", text: "" }] })).toBeNull();
    expect(classifyOutbound({ ...base, text: note, inviteNote: null }).verdict).toBe("human");
  });
});
