// U3 (WPU6): proves http.ts's `/unipile` route and its ten guarded facade
// routes against the lettered test list in the unit spec (A-H). Ground truth:
// PRD §3.2, §3.5, §6.3, §6.5, §6.7 (F4), §10.2 WPU6; research note 05 §3,
// §5.3, §5.4; note 08 §3, §9.3; review F9; re-cut to Unipile v1's
// shared-secret header by WPU3c U4 (decisions.md 2026-09-18 14:20).
//
// OWNS: this file and the whole tools/linkedin/fixtures/unipile/webhooks/
// directory. NEVER edits http.ts, events.ts or events.test.ts — those are
// U1's and U2's files. Every request goes through `t.fetch`, never a global
// fetch stub, and no test makes a network call.
//
// Every fixture's bytes are the wire body (see the directory's own README).
// They are imported with vite's `?raw` suffix — no JSON.parse, no
// re-serialisation — and posted as that exact string with the
// `x-nairon-webhook-secret` header set. v1 deliveries carry no signature to
// compute, so this file no longer reimplements a signing recipe: the header
// literal it posts (a plain string comparison target) is constructed
// independently of `http.ts`'s own `constantTimeEqual`, so the test remains
// a genuine check of production behavior rather than a tautology against
// its own implementation.
/// <reference types="vite/client" />
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import http, {
  ENGINE_KEY_HEADER,
  FACADE_ROUTES,
  MAX_RAW_BYTES,
  WEBHOOK_PATH,
  WEBHOOK_SECRET_HEADER,
} from "./http";
import { EVENTS_STOPS } from "./reasons";

import relationNew from "../fixtures/unipile/webhooks/relation_new.json?raw";
import messageNewOutboundUnmatched from "../fixtures/unipile/webhooks/message_new_outbound_unmatched.json?raw";
import messageNewInvitationEcho from "../fixtures/unipile/webhooks/message_new_invitation_echo.json?raw";
import envelopeAliasEventId from "../fixtures/unipile/webhooks/envelope_alias_event_id.json?raw";
import messageNewInboundReply from "../fixtures/unipile/webhooks/message_new_inbound_reply.json?raw";
import messageNewOutboundOurs from "../fixtures/unipile/webhooks/message_new_outbound_ours.json?raw";
import messageNewV1Aliases from "../fixtures/unipile/webhooks/message_new_v1_aliases.json?raw";
import messageNewNoMessageType from "../fixtures/unipile/webhooks/message_new_no_message_type.json?raw";
import accountStatusDisconnected from "../fixtures/unipile/webhooks/account_status_disconnected.json?raw";
import accountStatusErroredProxy from "../fixtures/unipile/webhooks/account_status_errored_proxy.json?raw";
import accountStatusRunning from "../fixtures/unipile/webhooks/account_status_running.json?raw";
import accountLocked from "../fixtures/unipile/webhooks/account_locked.json?raw";
import accountUnlocked from "../fixtures/unipile/webhooks/account_unlocked.json?raw";
import unknownAccount from "../fixtures/unipile/webhooks/unknown_account.json?raw";
import unhandledType from "../fixtures/unipile/webhooks/unhandled_type.json?raw";
import malformedEnvelope from "../fixtures/unipile/webhooks/malformed_envelope.json?raw";
import notJsonTxt from "../fixtures/unipile/webhooks/not_json.txt?raw";
import oversizeBody from "../fixtures/unipile/webhooks/oversize_body.json?raw";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

// Frozen for the whole file so every seeded `updatedAt`/`sentAt` lines up
// with "now" without a race against real wall-clock drift.
const FIXED_NOW = Date.UTC(2026, 8, 17, 12, 0, 0); // 2026-09-17T12:00:00.000Z
const DAY = 86_400_000;

const SECRET = "test-unipile-webhook-secret";
const ENGINE_KEY = "test-engine-facade-key-0123456789";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
  // `_generated/server.js`'s `env` is literally `process.env` (a live
  // object reference), so `vi.stubEnv` reaches it — no module mock needed.
  vi.stubEnv("UNIPILE_WEBHOOK_SECRET", SECRET);
  vi.stubEnv("ENGINE_FACADE_KEY", ENGINE_KEY);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

// ---------------------------------------------------------------------------
// Delivery helpers. No signing: v1 carries no HMAC, so authentication is a
// plain header comparison, not a computed value — there is nothing to
// "reimplement independently" here the way a signature recipe would need.
// ---------------------------------------------------------------------------

/** Posts `raw` to `/unipile` with `headerValue` as the literal
 * `x-nairon-webhook-secret` header, or under `headerName` when given (for
 * the wrong-header-name test). `undefined` omits the header entirely — the
 * "missing header" case is not the same as an empty string. */
async function deliverRaw(
  t: T,
  raw: string,
  headerValue: string | undefined,
  headerName: string = WEBHOOK_SECRET_HEADER,
): Promise<Response> {
  const headers: Record<string, string> = {};
  if (headerValue !== undefined) headers[headerName] = headerValue;
  return t.fetch(WEBHOOK_PATH, { method: "POST", headers, body: raw });
}

/** Posts `raw` with the correct shared-secret header (defaulting to the
 * stubbed secret — the "everything is fine" case). */
async function deliverAuthed(t: T, raw: string, secret: string = SECRET): Promise<Response> {
  return deliverRaw(t, raw, secret);
}

// ---------------------------------------------------------------------------
// Fixture doc builders — one minimal valid document per table this file
// touches, every field not under test set to the smallest valid value the
// schema's validators accept (control.test.ts / sweep.test.ts precedent).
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
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

function webhookReceiptDoc(overrides: Record<string, unknown> = {}) {
  return {
    eventId: "evt-placeholder",
    type: "relation.new",
    accountId: "acc-1",
    raw: relationNew,
    receivedAt: FIXED_NOW,
    expiresAt: FIXED_NOW + 30 * DAY,
    ...overrides,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

function enrollmentDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "m1_sending",
    stateSince: FIXED_NOW,
    updatedAt: FIXED_NOW,
    publicIdentifier: "person-1-li",
    profileUrl: "https://www.linkedin.com/in/person-1-li",
    steps: [{ stepId: "invite", text: "hi", bodyHash: "hash-invite" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "hash-immutable-1",
    orderAcceptedAt: FIXED_NOW,
    recipientTimezone: "America/Los_Angeles",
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
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

function outboxDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    actionKey: "camp-1#person-1#m1",
    seatId,
    actionType: "message",
    stepId: "m1",
    state: "sending",
    attemptId: "attempt-1",
    fence: 0,
    claimedAt: FIXED_NOW,
    retriesUsed: 0,
    noRetry: false,
    attemptHistory: [],
    bodyHash: "hash-m1",
    ...overrides,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

/** The prior `messages` row on the same `chatId`, carrying `enrollmentId` —
 * per the unit spec, the ONLY index-legal join path (`by_chatId_and_sentAt`;
 * `enrollments` has no `by_chatId` index and this unit may not add one). */
function priorMessageDoc(
  seatId: Id<"seats">,
  chatId: string,
  enrollmentId: Id<"enrollments">,
  overrides: Record<string, unknown> = {},
) {
  return {
    seatId,
    chatId,
    messageId: "msg-prior-0001",
    enrollmentId,
    isSender: true,
    messageType: "MESSAGE",
    text: "Thanks for connecting.",
    sentAt: FIXED_NOW - 60_000,
    source: "ours",
    attributionResolvedAt: FIXED_NOW - 60_000,
    expiresAt: FIXED_NOW + 365 * DAY,
    ...overrides,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

/** Asserts the three webhook-writable tables are empty and the seat is
 * byte-for-byte unchanged — the shared assertion behind every negative
 * transport test in section A. */
async function expectNoWebhookState(t: T, seatId: Id<"seats">, seatBefore: unknown) {
  await t.run(async (ctx) => {
    expect(await ctx.db.query("webhookReceipts").collect()).toHaveLength(0);
    expect(await ctx.db.query("messages").collect()).toHaveLength(0);
    expect(await ctx.db.query("runs").collect()).toHaveLength(0);
    expect(await ctx.db.get("seats", seatId)).toEqual(seatBefore);
  });
}

/** The ledger law (tools/CLAUDE.md, context/process/e2e-tests.md): every
 * stage's arrived count equals passed plus the number of stops, and every
 * stop cites a reason from the closed EVENTS_STOPS list. */
function assertLedgerLaw(
  runs: Array<{ stages: Array<{ arrived: number; passed: number; stops: Array<{ reason: string }> }> }>,
) {
  for (const run of runs) {
    for (const stage of run.stages) {
      expect(stage.arrived).toBe(stage.passed + stage.stops.length);
      for (const stop of stage.stops) {
        expect(EVENTS_STOPS as readonly string[]).toContain(stop.reason);
      }
    }
  }
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

// ===========================================================================
// A. Transport
// ===========================================================================

describe("A. transport", () => {
  test("a correctly authenticated relation_new.json fixture returns 202 and inserts exactly one receipt", async () => {
    const t = newT();
    await seedSeat(t);

    const res = await deliverAuthed(t, relationNew);
    expect(res.status).toBe(202);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].eventId).toBe((JSON.parse(relationNew) as { id: string }).id);
    expect(receipts[0].type).toBe("relation.new");
    expect(receipts[0].accountId).toBe("acc-1");
  });

  test("a duplicate delivery of the same fixture, correctly authenticated, is 200 not 202", async () => {
    const t = newT();
    await seedSeat(t);

    const res1 = await deliverAuthed(t, relationNew);
    const res2 = await deliverAuthed(t, relationNew);
    expect(res1.status).toBe(202);
    expect(res2.status).toBe(200);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
  });

  test("GET /unipile is 404", async () => {
    const t = newT();
    const res = await t.fetch(WEBHOOK_PATH, { method: "GET" });
    expect(res.status).toBe(404);
  });

  test("a MISSING x-nairon-webhook-secret header returns 401 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverRaw(t, relationNew, undefined);
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a WRONG x-nairon-webhook-secret header returns 401 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverAuthed(t, relationNew, "a-completely-different-secret");
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a header that is a PREFIX of the secret returns 401 (guards a length short-circuit)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    // If constantTimeEqual's length check ever became the WHOLE comparison
    // (rather than just an early-out before a real compare), a same-length
    // prefix-padded value could slip through. This proves it does not: a
    // strict prefix is a different length and still 401s.
    const res = await deliverAuthed(t, relationNew, SECRET.slice(0, SECRET.length - 1));
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a header differing from the secret by exactly one byte returns 401", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const flipped = SECRET.slice(0, -1) + (SECRET.at(-1) === "x" ? "y" : "x");
    expect(flipped.length).toBe(SECRET.length);
    expect(flipped).not.toBe(SECRET);

    const res = await deliverAuthed(t, relationNew, flipped);
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("an EMPTY-STRING header returns 401 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverRaw(t, relationNew, "");
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("the correct secret under the WRONG HEADER NAME returns 401 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverRaw(t, relationNew, SECRET, "x-not-the-right-header");
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a body over MAX_RAW_BYTES returns 400 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    // The size gate runs before the header check (http.ts step 3), so no
    // header is needed to isolate this path from the transport's other
    // checks — an oversized body is refused before anything else runs.
    const oversized = "x".repeat(MAX_RAW_BYTES + 1);
    const res = await t.fetch(WEBHOOK_PATH, { method: "POST", body: oversized });
    expect(res.status).toBe(400);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a non-JSON body, correctly authenticated, returns 400 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const raw = "not json at all {{{";
    const res = await deliverAuthed(t, raw);
    expect(res.status).toBe(400);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  describe.each(["id", "type", "account_id"] as const)("an envelope missing %s", (field) => {
    test("returns 400 and writes nothing", async () => {
      const t = newT();
      const seatId = await seedSeat(t);
      const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

      const mutated = JSON.parse(relationNew) as Record<string, unknown>;
      delete mutated[field];
      const raw = JSON.stringify(mutated);

      const res = await deliverAuthed(t, raw);
      expect(res.status).toBe(400);
      await expectNoWebhookState(t, seatId, seatBefore);
    });
  });
});

// ===========================================================================
// B. Dedupe and deferral
// ===========================================================================

describe("B. dedupe and deferral", () => {
  test("the same authenticated fixture delivered three times: 202, 200, 200; one receipt; one events:process; one state change; two events:duplicate runs", async () => {
    const t = newT();
    await seedSeat(t);

    const res1 = await deliverAuthed(t, relationNew);
    const res2 = await deliverAuthed(t, relationNew);
    const res3 = await deliverAuthed(t, relationNew);
    expect([res1.status, res2.status, res3.status]).toEqual([202, 200, 200]);

    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);

    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").take(50));
    expect(scheduled.filter((job) => job.name === "events:process")).toHaveLength(1);
    // "Exactly one state change": relation.new's single successful
    // events:process run schedules exactly one poll:run (today's stand-in
    // for the profile-fetch confirmation, PRD §6.3) — never re-scheduled by
    // either duplicate delivery, because the dedupe sits in front of the
    // schedule, not merely in front of the receipt insert.
    expect(scheduled.filter((job) => job.name === "poll:run")).toHaveLength(1);

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const duplicateRuns = runs.filter((run) => run.stages[0]?.stops[0]?.reason === "events:duplicate");
    expect(duplicateRuns).toHaveLength(2);
    assertLedgerLaw(runs);
  });
});

// ===========================================================================
// C. No re-trigger
// ===========================================================================

describe("C. no re-trigger", () => {
  test("relation_new.json delivered twice schedules poll:run exactly once and writes zero enrollments", async () => {
    const t = newT();
    await seedSeat(t);

    await deliverAuthed(t, relationNew);
    await deliverAuthed(t, relationNew);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").take(50));
    expect(scheduled.filter((job) => job.name === "poll:run")).toHaveLength(1);

    const enrollments = await t.run((ctx) => ctx.db.query("enrollments").collect());
    expect(enrollments).toHaveLength(0);
  });
});

// ===========================================================================
// D. Exception past the auth check still 2xx
// ===========================================================================

describe("D. exception past the auth check still 2xx", () => {
  test("two webhookReceipts rows sharing one eventId make .unique() throw; the response is still 2xx; no partial state", async () => {
    const t = newT();
    await seedSeat(t);

    const eventId = (JSON.parse(relationNew) as { id: string }).id;
    await t.run(async (ctx) => {
      await ctx.db.insert("webhookReceipts", webhookReceiptDoc({ eventId, receivedAt: FIXED_NOW - 1000 }));
      await ctx.db.insert("webhookReceipts", webhookReceiptDoc({ eventId, receivedAt: FIXED_NOW - 500 }));
    });

    const res = await deliverAuthed(t, relationNew);
    expect(res.status).toBe(202);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(2); // unchanged: the throwing mutation rolled back entirely

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(0);
    const messages = await t.run((ctx) => ctx.db.query("messages").collect());
    expect(messages).toHaveLength(0);

    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").take(50));
    expect(scheduled.filter((job) => job.name === "events:process")).toHaveLength(0);
  });
});

// ===========================================================================
// E. F4 ordering, both directions
// ===========================================================================

describe("E. F4 ordering, both directions, driven through t.fetch", () => {
  const CHAT_ID = "chat-webhook-race-0001";
  const MESSAGE_ID = "msg-out-unmatched-0001";

  test("webhook-before-record: outbox sending, step unrecorded -> ONE unresolved message row; enrollment untouched; sequence not cancelled", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", enrollmentDoc(seatId, { chatId: CHAT_ID, state: "m1_sending" })),
    );
    await t.run((ctx) => ctx.db.insert("outbox", outboxDoc(seatId, { state: "sending", sendingAt: FIXED_NOW })));
    await t.run((ctx) => ctx.db.insert("messages", priorMessageDoc(seatId, CHAT_ID, enrollmentId)));
    const enrollmentBefore = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));

    const res = await deliverAuthed(t, messageNewOutboundUnmatched);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", MESSAGE_ID))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    expect(messages[0].source).toBe("unresolved");
    expect(messages[0].attributionResolvedAt).toBeUndefined();

    // The sequence is not cancelled: the seeded enrollment deep-equals its
    // pre-delivery value (this unit never writes to `enrollments`, and a
    // premature human takeover is exactly the F4 bug this proves absent).
    const enrollmentAfter = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollmentAfter).toEqual(enrollmentBefore);
    expect(enrollmentAfter?.terminalOutcome).toBeUndefined();
    expect(enrollmentAfter?.stopReason).toBeUndefined();
  });

  test("record-before-webhook: enrollment.m1MessageId matches the fixture's message id -> ONE message row, source ours; sequence not cancelled", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { chatId: CHAT_ID, state: "m1_sent", m1MessageId: MESSAGE_ID }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "outbox",
        outboxDoc(seatId, { state: "sent", sendingAt: FIXED_NOW - 30_000, sentAt: FIXED_NOW - 20_000, providerId: MESSAGE_ID }),
      ),
    );
    await t.run((ctx) => ctx.db.insert("messages", priorMessageDoc(seatId, CHAT_ID, enrollmentId)));

    const res = await deliverAuthed(t, messageNewOutboundUnmatched);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", MESSAGE_ID))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    expect(messages[0].source).toBe("ours");

    const enrollmentAfter = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollmentAfter?.state).toBe("m1_sent"); // unchanged: this unit never writes enrollments
    expect(enrollmentAfter?.terminalOutcome).toBeUndefined();
    expect(enrollmentAfter?.stopReason).toBeUndefined();
  });
});

// ===========================================================================
// F. The invitation echo
// ===========================================================================

describe("F. the invitation echo", () => {
  test("message_new_invitation_echo.json (is_sender true, INVITATION) -> source ours, explicitly not a reply", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const chatId = "chat-invitation-echo-0001";
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", enrollmentDoc(seatId, { chatId, state: "invite_sent" })),
    );
    await t.run((ctx) =>
      ctx.db.insert("messages", priorMessageDoc(seatId, chatId, enrollmentId, { messageId: "msg-prior-invite-0001" })),
    );

    const res = await deliverAuthed(t, messageNewInvitationEcho);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-invitation-echo-0001"))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    const message = messages[0];
    expect(message.source).toBe("ours");
    expect(message.isSender).toBe(true);
    expect(message.messageType).toBe("INVITATION");

    // PRD §6.7's mandatory negative, asserted explicitly: an is_sender:true,
    // message_type:INVITATION message must NEVER satisfy the reply
    // predicate (is_sender:false and message_type in {MESSAGE, INMAIL_REPLY}).
    const looksLikeAReply = message.isSender === false && ["MESSAGE", "INMAIL_REPLY"].includes(message.messageType);
    expect(looksLikeAReply).toBe(false);

    const enrollmentAfter = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollmentAfter?.state).toBe("invite_sent"); // no reply-triggered transition
    expect(enrollmentAfter?.replyDetectedAt).toBeUndefined();
  });
});

// ===========================================================================
// G. The router shape and the F9 guard
// ===========================================================================

describe("G. the router shape and the F9 guard", () => {
  test("FACADE_ROUTES has exactly ten entries", () => {
    expect(FACADE_ROUTES).toHaveLength(10);
  });

  function expectedFacadePath(route: (typeof FACADE_ROUTES)[number]): string {
    // Convex's httpRouter has no path-parameter syntax: a route with a
    // variable segment is registered as a pathPrefix and getRoutes()
    // renders it as `${pathPrefix}*` (verified against
    // convex/dist/esm/server/router.js's own getRoutes implementation).
    return route.path ?? `${route.pathPrefix}*`;
  }

  test("http.getRoutes() returns exactly eleven [path, method] pairs: the ten facade routes plus the webhook", () => {
    const actual = http
      .getRoutes()
      .map(([path, method]) => `${method} ${path}`)
      .sort();
    const expected = [...FACADE_ROUTES.map((route) => `${route.method} ${expectedFacadePath(route)}`), "POST /unipile"].sort();
    expect(actual).toEqual(expected);
    expect(actual).toHaveLength(11);
  });

  test("no registered path matches a control/pause/resume/halt/release/deploy/seat verb", () => {
    const forbidden = /control|pause|resume|halt|release|deploy|seat/i;
    for (const [path] of http.getRoutes()) {
      expect(forbidden.test(path)).toBe(false);
    }
  });

  const FACADE_REQUESTS = FACADE_ROUTES.map((route) => {
    if (route.path !== undefined) {
      return { name: route.name, method: route.method, url: route.path };
    }
    // A concrete suffix per prefix route. "activate" is suffix-scoped by
    // http.ts's own guard and must end in literally "/activate"; the other
    // prefix routes accept any suffix — WPU9's handlers resolve it against
    // the database (or 404 when it does not resolve), never a stub.
    const suffix = route.name === "activate" ? "c1/activate" : "c1";
    return { name: route.name, method: route.method, url: `${route.pathPrefix}${suffix}` };
  });

  // ---------------------------------------------------------------------------
  // The real behaviour of each route on an EMPTY database, given a
  // well-formed request. This is WPU9's territory (orders.ts) — this section
  // only proves the router/guard/status-mapping shell around it, so each
  // body below is the smallest one that passes http.ts's own narrowing
  // (mirroring orders.test.ts's own fixtures) and every assertion is the
  // real, non-guessed outcome orders.ts produces when nothing has been
  // seeded: an unknown seat/campaign/orderKey, or a genuinely empty
  // collection. One test per route, not a duplicate of orders.test.ts's
  // deeper route proofs.
  // ---------------------------------------------------------------------------

  const EMPTY_ORDER_BODY = {
    orderKey: "order-empty-db",
    orderImmutableHash: "hash-empty-db",
    campaignId: "camp-does-not-exist",
    personId: "person-empty-db",
    seatId: "seat-does-not-exist",
    attioRecordId: "attio-empty-db",
    publicIdentifier: "person-empty-db-public",
    profileUrl: "https://linkedin.com/in/person-empty-db",
    steps: [{ stepId: "invite", text: "hi", bodyHash: "body-hash-1" }],
    noteRequiresHook: false,
    variantIndex: 0,
    recipientTimezone: "America/New_York",
    recipientTzSource: "default",
    campaignWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    orderedAt: FIXED_NOW,
  };

  const FACADE_EMPTY_DB_CASES: Readonly<
    Record<string, { body?: unknown; expectedStatus: number; assertBody: (body: any) => void }>
  > = {
    campaigns: {
      expectedStatus: 200,
      assertBody: (body) => {
        expect(Array.isArray(body.campaigns)).toBe(true);
        expect(body.campaigns).toHaveLength(0);
        expect(typeof body.asOf).toBe("number");
      },
    },
    campaign: {
      // Unknown campaign id "c1".
      expectedStatus: 404,
      assertBody: (body) => expect(body).toEqual({ error: "not_found" }),
    },
    campaign_upsert: {
      // A body that passes parseCampaignUpsertBody's narrowing but names a
      // seat that does not exist in the (empty) database — campaignUpsert
      // refuses "unknown seat", which http.ts maps to 400 order:malformed.
      body: {
        name: "Test campaign",
        channel: "linkedin",
        seatId: "seat-does-not-exist",
        live: false,
        steps: [{ stepId: "invite", delayAfterDays: 0 }],
        variant: "no-note",
        noteRequiresHook: false,
        updatedBy: "test",
      },
      expectedStatus: 400,
      assertBody: (body) => expect(body).toMatchObject({ error: "order:malformed", detail: "unknown seat" }),
    },
    activate: {
      // Unknown campaign id "c1" — campaignActivate refuses "unknown
      // campaign", which http.ts maps to 404.
      body: { live: true, by: "test" },
      expectedStatus: 404,
      assertBody: (body) => expect(body).toEqual({ error: "not_found" }),
    },
    orders_create: {
      // A well-formed order naming a seat that does not exist — orders.create
      // refuses order:malformed "unknown seat", which statusForCreateResult
      // maps to 400.
      body: EMPTY_ORDER_BODY,
      expectedStatus: 400,
      assertBody: (body) => expect(body).toMatchObject({ outcome: "refused", code: "order:malformed" }),
    },
    orders_holding: {
      // No personId query params on this URL -> an empty request -> the
      // real "no ids" answer, {}.
      expectedStatus: 200,
      assertBody: (body) => expect(body).toEqual({}),
    },
    order_lookup: {
      // Unknown orderKey "c1".
      expectedStatus: 404,
      assertBody: (body) => expect(body).toEqual({ error: "not_present_yet" }),
    },
    orders_cancel: {
      // No enrollment for this orderKey exists -> orders.cancel writes (and
      // reports) a fresh cancellation tombstone.
      body: { orderKey: "order-empty-db-cancel", code: "sequence:order_cancelled", by: "test" },
      expectedStatus: 200,
      assertBody: (body) => expect(body).toMatchObject({ tombstoned: true, changed: true, enrollmentId: null }),
    },
    suppression_push: {
      // A single fresh verdict for a person with no prior suppressions row
      // -> applied, nothing stale.
      body: {
        verdicts: [
          { personId: "person-empty-db", state: "clear", reasons: [], emailWindowOpenUntil: null, observedAt: FIXED_NOW },
        ],
      },
      expectedStatus: 200,
      assertBody: (body) => expect(body).toMatchObject({ accepted: 1, applied: 1, rejectedAsStale: 0 }),
    },
    report_daily: {
      // report.daily (WPU10's stub) always answers this shape, even over an
      // empty runs table.
      expectedStatus: 200,
      assertBody: (body) => expect(body).toMatchObject({ tool: "linkedin", applied: false, balanced: true }),
    },
  };

  describe.each(FACADE_REQUESTS)("guard: $method $url ($name)", ({ method, url, name }) => {
    test("no x-engine-key -> 401", async () => {
      const t = newT();
      const res = await t.fetch(url, { method });
      expect(res.status).toBe(401);
    });

    test("a wrong x-engine-key -> 401", async () => {
      const t = newT();
      const res = await t.fetch(url, { method, headers: { [ENGINE_KEY_HEADER]: "definitely-not-the-key" } });
      expect(res.status).toBe(401);
    });

    test("the correct x-engine-key -> the route's real status and shape on an empty database", async () => {
      const t = newT();
      const testCase = FACADE_EMPTY_DB_CASES[name];
      const headers: Record<string, string> = { [ENGINE_KEY_HEADER]: ENGINE_KEY };
      const init: { method: string; headers: Record<string, string>; body?: string } = { method, headers };
      if (testCase.body !== undefined) {
        headers["content-type"] = "application/json";
        init.body = JSON.stringify(testCase.body);
      }
      const res = await t.fetch(url, init);
      expect(res.status).toBe(testCase.expectedStatus);
      expect(res.headers.get("content-type")).toContain("application/json");
      const body = await res.json();
      testCase.assertBody(body);
    });
  });

  test("POST /campaigns/c1/anything with a correct key -> 404 (activate's suffix guard)", async () => {
    const t = newT();
    const res = await t.fetch("/campaigns/c1/anything", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY },
    });
    expect(res.status).toBe(404);
  });

  test("POST /unipile with a valid shared secret and NO x-engine-key -> 202 (the webhook holds no facade secret)", async () => {
    const t = newT();
    await seedSeat(t);
    const res = await deliverAuthed(t, relationNew); // no x-engine-key header set at all
    expect(res.status).toBe(202);
  });
});

// ===========================================================================
// H. Envelope-alias pin
// ===========================================================================

describe("H. envelope-alias pin", () => {
  test("envelope_alias_event_id.json (event_id/event instead of id/type), correctly authenticated, returns 400", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverAuthed(t, envelopeAliasEventId);
    expect(res.status).toBe(400);
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});

// ===========================================================================
// I. message_new_inbound_reply.json — source inbound, and the three-delivery
//    dedupe test on a message.new event (B covers relation.new; this proves
//    the same dedupe law holds on the other subscribed family).
// ===========================================================================

describe("I. inbound reply: source inbound, and the three-delivery dedupe", () => {
  test("a single delivery writes one messages row with source inbound", async () => {
    const t = newT();
    await seedSeat(t);

    const res = await deliverAuthed(t, messageNewInboundReply);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-inbound-1"))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    expect(messages[0].source).toBe("inbound");
    expect(messages[0].isSender).toBe(false);
    expect(messages[0].text).toBe("sure, happy to chat");
    expect(messages[0].providerId).toBe("ACoAAA-provider-1"); // the join key
  });

  test("the same authenticated message.new fixture delivered three times: 202, 200, 200; one messages row; two events:duplicate runs", async () => {
    const t = newT();
    await seedSeat(t);

    const res1 = await deliverAuthed(t, messageNewInboundReply);
    const res2 = await deliverAuthed(t, messageNewInboundReply);
    const res3 = await deliverAuthed(t, messageNewInboundReply);
    expect([res1.status, res2.status, res3.status]).toEqual([202, 200, 200]);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-inbound-1"))
        .collect(),
    );
    expect(messages).toHaveLength(1); // one state change, not three

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const duplicateRuns = runs.filter((run) => run.stages[0]?.stops[0]?.reason === "events:duplicate");
    expect(duplicateRuns).toHaveLength(2);
    assertLedgerLaw(runs);
  });
});

// ===========================================================================
// J. message_new_outbound_ours.json — record-before-webhook resolves "ours"
//    against a dedicated fixture (E already proves the same law by reseeding
//    message_new_outbound_unmatched's state; this is the fixture the unit
//    spec names for it, with the enrollment's m1MessageId matching by
//    construction rather than by reuse).
// ===========================================================================

describe("J. record-before-webhook against a dedicated 'ours' fixture", () => {
  test("enrollment seeded with m1MessageId === 'msg-m1-ours' -> source ours", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const chatId = "chat-1";
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { chatId, state: "m1_sent", m1MessageId: "msg-m1-ours" }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "outbox",
        outboxDoc(seatId, { state: "sent", sendingAt: FIXED_NOW - 30_000, sentAt: FIXED_NOW - 20_000, providerId: "msg-m1-ours" }),
      ),
    );
    await t.run((ctx) => ctx.db.insert("messages", priorMessageDoc(seatId, chatId, enrollmentId)));

    const res = await deliverAuthed(t, messageNewOutboundOurs);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-m1-ours"))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    expect(messages[0].source).toBe("ours");

    const enrollmentAfter = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollmentAfter?.state).toBe("m1_sent");
    expect(enrollmentAfter?.terminalOutcome).toBeUndefined();
    expect(enrollmentAfter?.stopReason).toBeUndefined();
  });
});

// ===========================================================================
// K. message_new_v1_aliases.json — the v1 spelling and the is_sender
//    fallback (account_info.user_id vs sender.attendee_provider_id).
// ===========================================================================

describe("K. v1 alias narrowing and the is_sender fallback", () => {
  test("message_id/chat_id/message/sender.attendee_provider_id/account_info.user_id all narrow correctly", async () => {
    const t = newT();
    await seedSeat(t);

    const res = await deliverAuthed(t, messageNewV1Aliases);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-v1-alias-0001"))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    const message = messages[0];
    expect(message.chatId).toBe("chat-v1-alias-0001");
    expect(message.text).toBe("v1-spelling body text");
    // account_info.user_id === sender.attendee_provider_id in this fixture:
    // the documented v1 fallback must compute is_sender true from that
    // comparison alone, since the payload carries no boolean is_sender.
    expect(message.isSender).toBe(true);
    // No message_type in the v1 payload -> "UNKNOWN", which is why this
    // does not fall into the INVITATION-echo branch despite is_sender true.
    expect(message.messageType).toBe("UNKNOWN");
    expect(message.source).toBe("unresolved");
    // This IS the concrete failure case from the providerId finding:
    // account_info.user_id === sender.attendee_provider_id === the SEAT's
    // own id, so isSender resolves true — providerId must be absent, never
    // the seat's own id (which would join to, and poison detection for,
    // every enrollment on this seat).
    expect(message.providerId).toBeUndefined();
  });
});

// ===========================================================================
// L. message_new_no_message_type.json — messageType stored as "UNKNOWN" and
//    NOT treated as an invitation echo.
// ===========================================================================

describe("L. a v2 Message with no message_type field", () => {
  test("messageType stored as UNKNOWN; is_sender true does not make it an invitation echo", async () => {
    const t = newT();
    await seedSeat(t);

    const res = await deliverAuthed(t, messageNewNoMessageType);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-no-message-type-0001"))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    expect(messages[0].messageType).toBe("UNKNOWN");
    // Not the INVITATION-echo branch: "ours" here would only be earned by
    // matching an enrollment's m1/m2/m3 message id, which none does.
    expect(messages[0].source).not.toBe("ours");
    expect(messages[0].source).toBe("unresolved");
    expect(messages[0].providerId).toBeUndefined(); // is_sender true — never the join key
  });
});

// ===========================================================================
// M. account_status_disconnected.json — the STICKY halt (never a
//    reversible control.seatPause; the seat's own governState/haltedAt/
//    haltedReason are the durable record, not a control-table pause).
// ===========================================================================

describe("M. account.status.disconnected halts the seat", () => {
  test("unipileStatus -> disconnected, governState -> halted, no control row, seats.paused untouched", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "running", governState: "active", paused: false });

    const res = await deliverAuthed(t, accountStatusDisconnected);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("disconnected");
    expect(seat?.governState).toBe("halted");
    expect(seat?.haltedReason).toBe("halt:unipile_status");
    expect(seat?.haltedAt).toBeDefined();
    // The operator/kill-switch axis is a different mechanism this webhook
    // must never touch.
    expect(seat?.paused).toBe(false);

    const controlRow = await t.run((ctx) =>
      ctx.db
        .query("control")
        .withIndex("by_scope", (q) => q.eq("scope", "seat-1"))
        .unique(),
    );
    expect(controlRow).toBeNull(); // this file never calls control.seatPause
  });
});

// ===========================================================================
// N. account_status_errored_proxy.json — an ENGINE pause (governState
//    "paused", pauseReason "unipile:errored") — auto-recoverable, and the
//    errored reason preserved in the receipt's raw.
// ===========================================================================

describe("N. account.status.errored (proxy) engine-pauses the seat and preserves the reason", () => {
  test("unipileStatus -> errored, governState -> paused with an auto-recoverable reason, no control row", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "running", governState: "active", paused: false });

    const res = await deliverAuthed(t, accountStatusErroredProxy);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("errored");
    expect(seat?.governState).toBe("paused");
    expect(seat?.pauseReason).toBe("unipile:errored");
    expect(seat?.paused).toBe(false); // the kill switch, untouched

    const controlRow = await t.run((ctx) =>
      ctx.db
        .query("control")
        .withIndex("by_scope", (q) => q.eq("scope", "seat-1"))
        .unique(),
    );
    expect(controlRow).toBeNull(); // this file never calls control.seatPause

    const receipt = await t.run((ctx) =>
      ctx.db
        .query("webhookReceipts")
        .withIndex("by_eventId", (q) => q.eq("eventId", "evt-account-status-errored-0001"))
        .unique(),
    );
    const storedPayload = (JSON.parse(receipt!.raw) as { payload: { reason: string } }).payload;
    expect(storedPayload.reason).toBe("proxy");
  });
});

// ===========================================================================
// O. account_status_running.json — auto-recovers an ENGINE pause, but
//    never an operator/control kill-switch pause (seats.paused).
// ===========================================================================

describe("O. account.status.running auto-recovers an engine pause but never a kill switch", () => {
  test("a prior ENGINE pause (unipile:errored, seats.paused false) is auto-recovered", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      unipileStatus: "errored",
      governState: "paused",
      pauseReason: "unipile:errored",
      paused: false,
    });

    const res = await deliverAuthed(t, accountStatusRunning);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("running");
    expect(seat?.governState).toBe("ramping"); // recovered
    expect(seat?.pauseReason).toBeUndefined();
  });

  test("a prior OPERATOR kill-switch pause (control.seatPause) survives untouched", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      unipileStatus: "errored",
      governState: "active",
      paused: true,
      pauseReason: "webhook:account.status.errored",
    });
    await t.run((ctx) =>
      ctx.db.insert("control", {
        scope: "seat-1",
        paused: true,
        dryRun: false,
        maxActionsPerTick: 1,
        engagedBy: "webhook",
        engagedAt: FIXED_NOW - 60_000,
        reason: "webhook:account.status.errored",
        updatedAt: FIXED_NOW - 60_000,
      }),
    );

    const res = await deliverAuthed(t, accountStatusRunning);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("running");
    expect(seat?.paused).toBe(true); // still paused — never the engine's to clear
    expect(seat?.pauseReason).toBe("webhook:account.status.errored");

    const controlRow = await t.run((ctx) =>
      ctx.db
        .query("control")
        .withIndex("by_scope", (q) => q.eq("scope", "seat-1"))
        .unique(),
    );
    expect(controlRow?.paused).toBe(true); // untouched by this webhook
  });
});

// ===========================================================================
// O2. Out-of-order delivery through the real HTTP path (finding: the
//    envelope's own created_at, discarded by parseEnvelope, must gate a
//    stale account.status.* write). A delayed "disconnected" retry
//    (Unipile retries a failed delivery at +2s/+12s) arriving AFTER a
//    "running" that already cleared it must not resurrect the halt.
// ===========================================================================

describe("O2. a stale out-of-order account.status delivery does not clobber a fresher one", () => {
  test("disconnected (created_at earlier) delivered after running is a no-op", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "errored", governState: "active", paused: false });

    // "running" lands first (its own created_at is LATER than
    // disconnected's, matching what the fixtures encode).
    const runningRes = await deliverAuthed(t, accountStatusRunning);
    expect(runningRes.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const afterRunning = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(afterRunning?.unipileStatus).toBe("running");
    expect(afterRunning?.healthCheckedAt).toBeDefined();

    // The delayed retry of an EARLIER "disconnected" now arrives.
    const disconnectedRes = await deliverAuthed(t, accountStatusDisconnected);
    expect(disconnectedRes.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipt = await t.run((ctx) =>
      ctx.db
        .query("webhookReceipts")
        .withIndex("by_eventId", (q) => q.eq("eventId", "evt-account-status-disconnected-0001"))
        .unique(),
    );
    expect(receipt?.outcome).toBe("stale_status");

    const finalSeat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(finalSeat?.unipileStatus).toBe("running"); // the stale retry never applied
    expect(finalSeat?.governState).toBe("active"); // never halted by the stale retry
  });
});

// ===========================================================================
// P. account_locked.json — isLocked = true with no pause (the governor's
//    govern:seat_locked is the stop, not a webhook-driven pause).
// ===========================================================================

describe("P. account.locked sets isLocked with no pause", () => {
  test("isLocked -> true; no control row written; paused untouched", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { isLocked: false, paused: false });

    const res = await deliverAuthed(t, accountLocked);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.isLocked).toBe(true);
    expect(seat?.paused).toBe(false);

    const controlRows = await t.run((ctx) => ctx.db.query("control").collect());
    expect(controlRows).toHaveLength(0);
  });
});

// ===========================================================================
// Q. account_unlocked.json — isLocked = false, asserted NOT to be a
//    kill-switch clear (a prior seatPause survives).
// ===========================================================================

describe("Q. account.unlocked is not a kill-switch clear", () => {
  test("isLocked -> false, but a prior pause (a human kill switch) survives", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { isLocked: true, paused: true, pauseReason: "human:kill_switch" });

    const res = await deliverAuthed(t, accountUnlocked);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.isLocked).toBe(false);
    expect(seat?.paused).toBe(true); // NOT cleared by this event
    expect(seat?.pauseReason).toBe("human:kill_switch");
  });
});

// ===========================================================================
// R. unknown_account.json — events:unknown_account, receipt kept, nothing
//    else written.
// ===========================================================================

describe("R. an account_id matching no seat", () => {
  test("stops events:unknown_account; the receipt is kept; no seat, no message is written", async () => {
    const t = newT();
    const seatId = await seedSeat(t); // seeded seat is "acc-1", the fixture is "acc-nobody"
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverAuthed(t, unknownAccount);
    expect(res.status).toBe(202); // still 2xx: a redelivery must still dedupe
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].outcome).toBe("unknown_account");
    expect(receipts[0].processedAt).toBeDefined(); // kept, so a redelivery still dedupes

    const seatAfter = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seatAfter).toEqual(seatBefore); // untouched

    const messages = await t.run((ctx) => ctx.db.query("messages").collect());
    expect(messages).toHaveLength(0);

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    assertLedgerLaw(runs);
    expect(runs[0].stages[0]?.stops[0]?.reason).toBe("events:unknown_account");
  });
});

// ===========================================================================
// S. unhandled_type.json — a real member of the 39-value v2 enum we do not
//    subscribe to. outcome "ignored_unhandled_type", counted as PASSED, no
//    stop, no write.
// ===========================================================================

describe("S. an unhandled but valid v2 event type", () => {
  test("message.reaction.new: outcome ignored_unhandled_type, PASSED (no stop), nothing written", async () => {
    const t = newT();
    await seedSeat(t);

    const res = await deliverAuthed(t, unhandledType);
    expect(res.status).toBe(202);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].outcome).toBe("ignored_unhandled_type");

    const messages = await t.run((ctx) => ctx.db.query("messages").collect());
    expect(messages).toHaveLength(0);

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].stages[0]?.passed).toBe(1);
    expect(runs[0].stages[0]?.stops).toHaveLength(0); // PASSED, not stopped
    assertLedgerLaw(runs);
  });
});

// ===========================================================================
// T. malformed_envelope.json — valid JSON, an object, but no `id`. 400 and
//    nothing written.
// ===========================================================================

describe("T. a valid-JSON envelope missing id", () => {
  test("returns 400 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverAuthed(t, malformedEnvelope);
    expect(res.status).toBe(400);
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});

// ===========================================================================
// U. not_json.txt — plain text, not JSON. The 400 from the JSON.parse catch.
// ===========================================================================

describe("U. a plain-text, non-JSON body", () => {
  test("correctly authenticated, returns 400 and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    const res = await deliverAuthed(t, notJsonTxt);
    expect(res.status).toBe(400);
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});

// ===========================================================================
// V. oversize_body.json — a body over MAX_RAW_BYTES. The pre-crypto 400: no
// header is needed to reach it, because the size gate runs first.
// ===========================================================================

describe("V. a body over MAX_RAW_BYTES", () => {
  test("returns 400 before any crypto runs, and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));

    expect(new TextEncoder().encode(oversizeBody).byteLength).toBeGreaterThan(MAX_RAW_BYTES);
    const res = await t.fetch(WEBHOOK_PATH, { method: "POST", body: oversizeBody });
    expect(res.status).toBe(400);
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});
