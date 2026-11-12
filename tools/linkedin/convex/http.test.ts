// U3 (WPU6): proves http.ts's `/unipile` route and its ten guarded facade
// routes. Ground truth: PRD §3.2, §3.5, §6.3, §6.5, §6.7 (F4), §10.2 WPU6;
// research note 05 §3, §5.3, §5.4; note 08 §3, §9.3; review F9; re-cut to
// Unipile v1's shared-secret header by WPU3c U4 (decisions.md 2026-09-18
// 14:20); re-cut to the documented v1 DELIVERY by WPU15 (decisions.md
// 2026-09-24 "Resume after the pause").
//
// OWNS: this file and the whole tools/linkedin/fixtures/unipile/webhooks/
// directory. Every request goes through `t.fetch`, never a global fetch
// stub, and no test makes a network call.
//
// WHAT WPU15 CHANGED HERE. A v1 delivery is one flat object keyed on
// `event` and `account_id`, with no event id; http.ts derives the dedupe key
// `<event>:<account_id>:<natural id>` and stores the receipt under the
// engine's internal type ("message.new" / "relation.new"). Every
// AUTHENTICATED delivery is answered 200 — Unipile's v1 retry ladder
// retries anything "not equal to 200"
// (https://developer.unipile.com/docs/webhooks-2) — with the body `fresh`,
// `duplicate`, or `ignored:<reason>` from http.ts's closed IGNORED_REASONS.
// A missing or wrong secret is still 401 and writes nothing. The old
// v2-shaped fixtures (`{id, type, account_id, payload}`) are kept as a
// regression corpus: each must now be ignored, never 400, never written.
// The account.status.* branches they used to drive are unreachable from
// the wire (v1 account_status sends `{"AccountStatus": {...}}`, which we do
// not register) and stay proven directly in events.test.ts.
//
// Every fixture's bytes are the wire body (see the directory's own README).
// They are imported with vite's `?raw` suffix — no JSON.parse, no
// re-serialisation — and posted as that exact string with the
// `x-nairon-webhook-secret` header set. The header literal is constructed
// independently of `http.ts`'s own `constantTimeEqual`, so the test remains
// a genuine check of production behavior rather than a tautology.
/// <reference types="vite/client" />
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import http, {
  ENGINE_KEY_HEADER,
  FACADE_ROUTES,
  IGNORED_REASONS,
  MAX_RAW_BYTES,
  V1_HANDLED_EVENTS,
  WEBHOOK_PATH,
  WEBHOOK_SECRET_HEADER,
  dedupeKey,
  parseEnvelope,
} from "./http";
import type { IgnoredReason } from "./http";
import { EVENTS_STOPS } from "./reasons";

// v1 deliveries (WPU15) — inferred from Unipile's v1 pages; each file names
// its reference URL in `_inferred_from`.
import v1MessageReceivedInbound from "../fixtures/unipile/webhooks/v1_message_received_inbound.json?raw";
import v1MessageReceivedOutbound from "../fixtures/unipile/webhooks/v1_message_received_outbound.json?raw";
import v1MessageReaction from "../fixtures/unipile/webhooks/v1_message_reaction.json?raw";
import v1NewRelation from "../fixtures/unipile/webhooks/v1_new_relation.json?raw";
import v1NewRelationUnknownAccount from "../fixtures/unipile/webhooks/v1_new_relation_unknown_account.json?raw";
import v1AccountStatusCredentials from "../fixtures/unipile/webhooks/v1_account_status_credentials.json?raw";

// Legacy v2-shaped Event Objects (WPU6) — now a regression corpus: each is
// ignored at the ingress.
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

// The derived keys of the v1 fixtures, spelled out literally (not through
// `dedupeKey`) so the rule is checked, not echoed.
const NEW_RELATION_KEY = "new_relation:acc-1:ACoAAtestRelation0001";
const INBOUND_KEY = "message_received:acc-1:msg-v1-inbound-0001";
const OUTBOUND_KEY = "message_received:acc-1:msg-v1-outbound-0001";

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
// plain header comparison, not a computed value.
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

/** The ack every authenticated delivery gets: 200, with the outcome in the
 * body. */
async function expectAck(res: Response, body: "fresh" | "duplicate" | "handler_error" | `ignored:${IgnoredReason}`) {
  expect(res.status).toBe(200);
  expect(await res.text()).toBe(body);
}

/** A copy of a fixture with one top-level field replaced or (value
 * `undefined`) deleted. Re-serialised on purpose — only for boundary probes,
 * never saved as a fixture (see the directory README). */
function mutate(raw: string, field: string, value: unknown): string {
  const body = JSON.parse(raw) as Record<string, unknown>;
  if (value === undefined) delete body[field];
  else body[field] = value;
  return JSON.stringify(body);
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
    raw: v1NewRelation,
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

/** Asserts the three webhook-writable tables are empty, nothing was
 * scheduled, and the seat is byte-for-byte unchanged — the shared assertion
 * behind every 401 and every `ignored:*` test. */
async function expectNoWebhookState(t: T, seatId: Id<"seats">, seatBefore: unknown) {
  await t.run(async (ctx) => {
    expect(await ctx.db.query("webhookReceipts").collect()).toHaveLength(0);
    expect(await ctx.db.query("messages").collect()).toHaveLength(0);
    expect(await ctx.db.query("runs").collect()).toHaveLength(0);
    expect(await ctx.db.system.query("_scheduled_functions").take(10)).toHaveLength(0);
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

async function seedSeatWithSnapshot(t: T) {
  const seatId = await seedSeat(t);
  const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));
  return { seatId, seatBefore };
}

// ===========================================================================
// A. Transport
// ===========================================================================

describe("A. transport", () => {
  test("a correctly authenticated v1 new_relation is 200 fresh and inserts exactly one receipt under the derived key", async () => {
    const t = newT();
    await seedSeat(t);

    const res = await deliverAuthed(t, v1NewRelation);
    await expectAck(res, "fresh");

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].eventId).toBe(NEW_RELATION_KEY);
    expect(receipts[0].type).toBe("relation.new"); // the internal vocabulary, not the wire name
    expect(receipts[0].accountId).toBe("acc-1");
    expect(receipts[0].raw).toBe(v1NewRelation); // the exact bytes Unipile sent
    expect(receipts[0].webhookSeenAt).toBe(FIXED_NOW); // the accept-lag stamp still lands
  });

  test("a duplicate delivery of the same fixture is 200 duplicate, still one receipt", async () => {
    const t = newT();
    await seedSeat(t);

    await expectAck(await deliverAuthed(t, v1NewRelation), "fresh");
    await expectAck(await deliverAuthed(t, v1NewRelation), "duplicate");

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
  });

  test("GET /unipile is 404", async () => {
    const t = newT();
    const res = await t.fetch(WEBHOOK_PATH, { method: "GET" });
    expect(res.status).toBe(404);
  });

  describe.each([
    ["v1 new_relation", v1NewRelation],
    ["v1 message_received", v1MessageReceivedInbound],
  ])("bad secret on a %s delivery", (_label, fixture) => {
    test("a MISSING x-nairon-webhook-secret header returns 401 and writes nothing", async () => {
      const t = newT();
      const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
      const res = await deliverRaw(t, fixture, undefined);
      expect(res.status).toBe(401);
      await expectNoWebhookState(t, seatId, seatBefore);
    });

    test("a WRONG x-nairon-webhook-secret header returns 401 and writes nothing", async () => {
      const t = newT();
      const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
      const res = await deliverAuthed(t, fixture, "a-completely-different-secret");
      expect(res.status).toBe(401);
      await expectNoWebhookState(t, seatId, seatBefore);
    });
  });

  test("a header that is a PREFIX of the secret returns 401 (guards a length short-circuit)", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);

    // If constantTimeEqual's length check ever became the WHOLE comparison
    // (rather than just an early-out before a real compare), a same-length
    // prefix-padded value could slip through. This proves it does not: a
    // strict prefix is a different length and still 401s.
    const res = await deliverAuthed(t, v1NewRelation, SECRET.slice(0, SECRET.length - 1));
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a header differing from the secret by exactly one byte returns 401", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);

    const flipped = SECRET.slice(0, -1) + (SECRET.at(-1) === "x" ? "y" : "x");
    expect(flipped.length).toBe(SECRET.length);
    expect(flipped).not.toBe(SECRET);

    const res = await deliverAuthed(t, v1NewRelation, flipped);
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("an EMPTY-STRING header returns 401 and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    const res = await deliverRaw(t, v1NewRelation, "");
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("the correct secret under the WRONG HEADER NAME returns 401 and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    const res = await deliverRaw(t, v1NewRelation, SECRET, "x-not-the-right-header");
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a body over MAX_RAW_BYTES with NO secret is 401 — the secret check now runs before the size gate", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    const oversized = "x".repeat(MAX_RAW_BYTES + 1);
    const res = await t.fetch(WEBHOOK_PATH, { method: "POST", body: oversized });
    expect(res.status).toBe(401);
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a body over MAX_RAW_BYTES WITH the secret is 200 ignored:too_large and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    const res = await deliverAuthed(t, "x".repeat(MAX_RAW_BYTES + 1));
    await expectAck(res, "ignored:too_large");
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a non-JSON body, correctly authenticated, is 200 ignored:unparseable and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    await expectAck(await deliverAuthed(t, "not json at all {{{"), "ignored:unparseable");
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a JSON array, correctly authenticated, is 200 ignored:unparseable and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    await expectAck(await deliverAuthed(t, `[${v1NewRelation}]`), "ignored:unparseable");
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  describe.each([
    ["new_relation without event", v1NewRelation, "event", undefined, "unrecognised_envelope"],
    ["new_relation with a non-string event", v1NewRelation, "event", 7, "unrecognised_envelope"],
    ["new_relation without account_id", v1NewRelation, "account_id", undefined, "missing_fields"],
    ["new_relation without user_provider_id", v1NewRelation, "user_provider_id", undefined, "missing_fields"],
    ["new_relation with an empty user_provider_id", v1NewRelation, "user_provider_id", "", "missing_fields"],
    ["message_received without account_id", v1MessageReceivedInbound, "account_id", undefined, "missing_fields"],
    ["message_received without message_id", v1MessageReceivedInbound, "message_id", undefined, "missing_fields"],
    ["message_received with a numeric message_id", v1MessageReceivedInbound, "message_id", 12345, "missing_fields"],
    ["message_received with an over-long message_id", v1MessageReceivedInbound, "message_id", "m".repeat(257), "missing_fields"],
  ] as const)("%s", (_label, fixture, field, value, reason) => {
    test(`is 200 ignored:${reason} and writes nothing (never a 400 Unipile would retry)`, async () => {
      const t = newT();
      const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
      await expectAck(await deliverAuthed(t, mutate(fixture, field, value)), `ignored:${reason}` as const);
      await expectNoWebhookState(t, seatId, seatBefore);
    });
  });
});

// ===========================================================================
// B. Dedupe and deferral
// ===========================================================================

describe("B. dedupe and deferral", () => {
  test("the same v1 new_relation delivered three times: fresh, duplicate, duplicate; one receipt; one events:process; one poll:run; two events:duplicate runs", async () => {
    const t = newT();
    await seedSeat(t);

    await expectAck(await deliverAuthed(t, v1NewRelation), "fresh");
    await expectAck(await deliverAuthed(t, v1NewRelation), "duplicate");
    await expectAck(await deliverAuthed(t, v1NewRelation), "duplicate");

    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].outcome).toBe("processed");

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
  test("v1 new_relation delivered twice schedules poll:run exactly once and writes zero enrollments", async () => {
    const t = newT();
    await seedSeat(t);

    await deliverAuthed(t, v1NewRelation);
    await deliverAuthed(t, v1NewRelation);
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").take(50));
    expect(scheduled.filter((job) => job.name === "poll:run")).toHaveLength(1);

    const enrollments = await t.run((ctx) => ctx.db.query("enrollments").collect());
    expect(enrollments).toHaveLength(0);
  });
});

// ===========================================================================
// D. Exception past the auth check still 200
// ===========================================================================

describe("D. exception past the auth check still 200", () => {
  test("two webhookReceipts rows sharing the derived key make .unique() throw; the response is 200 handler_error; no partial state", async () => {
    const t = newT();
    await seedSeat(t);

    await t.run(async (ctx) => {
      await ctx.db.insert("webhookReceipts", webhookReceiptDoc({ eventId: NEW_RELATION_KEY, receivedAt: FIXED_NOW - 1000 }));
      await ctx.db.insert("webhookReceipts", webhookReceiptDoc({ eventId: NEW_RELATION_KEY, receivedAt: FIXED_NOW - 500 }));
    });

    await expectAck(await deliverAuthed(t, v1NewRelation), "handler_error");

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
// E. F4 ordering, both directions, on the v1 message_received body. v1
//    carries no is_sender: "ours" is resolved from account_info.user_id ===
//    sender.attendee_provider_id, Unipile's own documented comparison.
// ===========================================================================

describe("E. F4 ordering, both directions, driven through t.fetch", () => {
  const CHAT_ID = "chat-webhook-race-0001";
  const MESSAGE_ID = "msg-v1-outbound-0001";

  test("webhook-before-record: outbox sending, step unrecorded -> ONE unresolved message row; enrollment untouched; sequence not cancelled", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", enrollmentDoc(seatId, { chatId: CHAT_ID, state: "m1_sending" })),
    );
    await t.run((ctx) => ctx.db.insert("outbox", outboxDoc(seatId, { state: "sending", sendingAt: FIXED_NOW })));
    await t.run((ctx) => ctx.db.insert("messages", priorMessageDoc(seatId, CHAT_ID, enrollmentId)));
    const enrollmentBefore = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));

    await expectAck(await deliverAuthed(t, v1MessageReceivedOutbound), "fresh");
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", MESSAGE_ID))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    expect(messages[0].isSender).toBe(true); // from account_info.user_id === sender.attendee_provider_id
    expect(messages[0].source).toBe("unresolved");
    expect(messages[0].attributionResolvedAt).toBeUndefined();
    expect(messages[0].providerId).toBeUndefined(); // the seat's own id is never the join key

    // The sequence is not cancelled: the seeded enrollment deep-equals its
    // pre-delivery value (this unit never writes to `enrollments`, and a
    // premature human takeover is exactly the F4 bug this proves absent).
    const enrollmentAfter = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollmentAfter).toEqual(enrollmentBefore);
    expect(enrollmentAfter?.terminalOutcome).toBeUndefined();
    expect(enrollmentAfter?.stopReason).toBeUndefined();
  });

  test("record-before-webhook: enrollment.m1MessageId matches the delivery's message_id -> ONE message row, source ours; sequence not cancelled", async () => {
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

    await expectAck(await deliverAuthed(t, v1MessageReceivedOutbound), "fresh");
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
// F. A prospect's v1 message_received — stored, attributed honestly, and
//    deduped on the derived key across three deliveries.
// ===========================================================================

describe("F. a prospect's v1 message_received", () => {
  test("one delivery writes one messages row: is_sender false, the prospect's providerId, unresolved (v1 sends no message_type)", async () => {
    const t = newT();
    await seedSeat(t);

    await expectAck(await deliverAuthed(t, v1MessageReceivedInbound), "fresh");
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].eventId).toBe(INBOUND_KEY);
    expect(receipts[0].type).toBe("message.new");
    expect(receipts[0].webhookSeenAt).toBeUndefined(); // the accept-lag stamp is relation.new's only

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-v1-inbound-0001"))
        .collect(),
    );
    expect(messages).toHaveLength(1);
    const message = messages[0];
    expect(message.chatId).toBe("chat-1");
    expect(message.text).toBe("sure, happy to chat");
    expect(message.sentAt).toBe(Date.parse("2026-09-17T14:05:00.000Z"));
    expect(message.isSender).toBe(false);
    expect(message.providerId).toBe("ACoAAA-provider-1"); // the join key: the prospect, never the seat
    // PRD §6.7's reply predicate needs message_type; v1 never sends one, so
    // the webhook cannot call this a reply. The poll classifies it (I16).
    expect(message.messageType).toBe("UNKNOWN");
    expect(message.source).toBe("unresolved");
  });

  test("the same delivery three times: fresh, duplicate, duplicate; one receipt; one messages row; two events:duplicate runs", async () => {
    const t = newT();
    await seedSeat(t);

    await expectAck(await deliverAuthed(t, v1MessageReceivedInbound), "fresh");
    await expectAck(await deliverAuthed(t, v1MessageReceivedInbound), "duplicate");
    await expectAck(await deliverAuthed(t, v1MessageReceivedInbound), "duplicate");
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);

    const messages = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-v1-inbound-0001"))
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
// G. The router shape and the F9 guard
// ===========================================================================

describe("G. the router shape and the F9 guard", () => {
  test("FACADE_ROUTES has exactly eleven entries", () => {
    expect(FACADE_ROUTES).toHaveLength(11);
  });

  function expectedFacadePath(route: (typeof FACADE_ROUTES)[number]): string {
    // Convex's httpRouter has no path-parameter syntax: a route with a
    // variable segment is registered as a pathPrefix and getRoutes()
    // renders it as `${pathPrefix}*` (verified against
    // convex/dist/esm/server/router.js's own getRoutes implementation).
    return route.path ?? `${route.pathPrefix}*`;
  }

  test("http.getRoutes() returns exactly twelve [path, method] pairs: the eleven facade routes plus the webhook", () => {
    const actual = http
      .getRoutes()
      .map(([path, method]) => `${method} ${path}`)
      .sort();
    const expected = [...FACADE_ROUTES.map((route) => `${route.method} ${expectedFacadePath(route)}`), "POST /unipile"].sort();
    expect(actual).toEqual(expected);
    expect(actual).toHaveLength(12);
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
    network_lookup: {
      // A well-formed lookup naming a seat that does not exist -> refused
      // before any LinkedIn call (network.ts reserve).
      body: { seat: "seat-does-not-exist", kind: "person", target: "someone", by: "test" },
      expectedStatus: 200,
      assertBody: (body) => expect(body).toMatchObject({ status: "refused", reason: "unknown_seat", people: [] }),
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

  test("POST /unipile with a valid shared secret and NO x-engine-key -> 200 fresh (the webhook holds no facade secret)", async () => {
    const t = newT();
    await seedSeat(t);
    const res = await deliverAuthed(t, v1NewRelation); // no x-engine-key header set at all
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("fresh");
  });
});

// ===========================================================================
// H. The shape WPU11 measured 400 on live — `{event_id, event, account_id}`
//    with a v2 event name — is now acknowledged and ignored (WPU15).
// ===========================================================================

describe("H. the WPU11 live-probe envelope", () => {
  test("envelope_alias_event_id.json (event: relation.new, a v2 name) is 200 ignored:unhandled_event, never 400, nothing written", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    await expectAck(await deliverAuthed(t, envelopeAliasEventId), "ignored:unhandled_event");
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});

// ===========================================================================
// R. v1_new_relation_unknown_account.json — events:unknown_account, receipt
//    kept, nothing else written.
// ===========================================================================

describe("R. an account_id matching no seat", () => {
  test("stops events:unknown_account; the receipt is kept; no seat, no message is written", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t); // seeded seat is "acc-1", the fixture is "acc-nobody"

    await expectAck(await deliverAuthed(t, v1NewRelationUnknownAccount), "fresh"); // a redelivery must still dedupe
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].eventId).toBe("new_relation:acc-nobody:ACoAAtestUnknownAccount01");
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
// W. WPU15 — the v1 envelope: the parser, the derived dedupe key, and the
//    closed "ignored" outcomes.
// ===========================================================================

describe("W. the v1 envelope (WPU15)", () => {
  // -------------------------------------------------------------------------
  // The rule, pinned as a pure function (no database).
  // -------------------------------------------------------------------------

  test("the handled events and the closed ignored reasons are exactly these", () => {
    expect(Object.keys(V1_HANDLED_EVENTS).sort()).toEqual(["message_received", "new_relation"]);
    expect(V1_HANDLED_EVENTS.message_received).toEqual({ type: "message.new", naturalIdField: "message_id" });
    expect(V1_HANDLED_EVENTS.new_relation).toEqual({ type: "relation.new", naturalIdField: "user_provider_id" });
    expect([...IGNORED_REASONS]).toEqual([
      "too_large",
      "unparseable",
      "unrecognised_envelope",
      "unhandled_event",
      "missing_fields",
    ]);
  });

  test("dedupeKey is <event>:<account_id>:<natural id>, and deterministic", () => {
    expect(dedupeKey("new_relation", "acc-1", "ACoAAtestRelation0001")).toBe(NEW_RELATION_KEY);
    expect(dedupeKey("message_received", "acc-1", "msg-v1-inbound-0001")).toBe(INBOUND_KEY);
    expect(dedupeKey("message_received", "acc-1", "x")).toBe(dedupeKey("message_received", "acc-1", "x"));
    // The account is part of the key: one person, two seats, two keys.
    expect(dedupeKey("new_relation", "acc-1", "p")).not.toBe(dedupeKey("new_relation", "acc-2", "p"));
    // The event name is part of the key: one message id, two events, two keys.
    expect(dedupeKey("message_received", "acc-1", "m")).not.toBe(dedupeKey("message_reaction", "acc-1", "m"));
  });

  test.each([
    ["v1_message_received_inbound", v1MessageReceivedInbound, INBOUND_KEY, "message.new"],
    ["v1_message_received_outbound", v1MessageReceivedOutbound, OUTBOUND_KEY, "message.new"],
    ["v1_new_relation", v1NewRelation, NEW_RELATION_KEY, "relation.new"],
  ])("parseEnvelope(%s) -> the derived key and the internal type", (_label, fixture, key, type) => {
    const result = parseEnvelope(JSON.parse(fixture));
    expect(result).toEqual({
      ok: true,
      envelope: { eventId: key, event: key.split(":")[0], type, accountId: "acc-1" },
    });
  });

  test.each([
    ["null", null, "unparseable", null],
    ["an array", [1, 2], "unparseable", null],
    ["a string", "message_received", "unparseable", null],
    ["an empty object", {}, "unrecognised_envelope", null],
    ["a v1 AccountStatus body", { AccountStatus: { account_id: "acc-1", message: "OK" } }, "unrecognised_envelope", null],
    ["an empty event", { event: "", account_id: "acc-1" }, "unrecognised_envelope", null],
    ["a documented but unhandled v1 event", { event: "message_read", account_id: "acc-1", message_id: "m" }, "unhandled_event", "message_read"],
    ["an undocumented event", { event: "some_future_event", account_id: "acc-1" }, "unhandled_event", "some_future_event"],
    ["an inherited property name as event", { event: "toString", account_id: "acc-1" }, "unhandled_event", "toString"],
    ["new_relation with a numeric account_id", { event: "new_relation", account_id: 1, user_provider_id: "p" }, "missing_fields", "new_relation"],
    ["message_received with no message_id", { event: "message_received", account_id: "acc-1" }, "missing_fields", "message_received"],
  ] as const)("parseEnvelope(%s) -> ignored:%s", (_label, input, reason, event) => {
    expect(parseEnvelope(input)).toEqual({ ok: false, reason, event });
  });

  test("every v1 fixture names the Unipile v1 page it was inferred from", () => {
    const v1Fixtures = [
      v1MessageReceivedInbound,
      v1MessageReceivedOutbound,
      v1MessageReaction,
      v1NewRelation,
      v1NewRelationUnknownAccount,
      v1AccountStatusCredentials,
    ];
    for (const fixture of v1Fixtures) {
      const body = JSON.parse(fixture) as { _inferred_from?: unknown };
      expect(typeof body._inferred_from).toBe("string");
      expect(body._inferred_from as string).toMatch(/^https:\/\/developer\.unipile\.com\/docs\//);
    }
  });

  // -------------------------------------------------------------------------
  // The dedupe key holds across a real redelivery.
  // -------------------------------------------------------------------------

  test.each([
    ["new_relation", v1NewRelation, NEW_RELATION_KEY],
    ["message_received", v1MessageReceivedInbound, INBOUND_KEY],
  ])("a %s redelivered with different bytes (re-serialised, keys reordered) still dedupes on the derived key", async (_label, fixture, key) => {
    const t = newT();
    await seedSeat(t);

    await expectAck(await deliverAuthed(t, fixture), "fresh");

    // Same event, different bytes: compact, keys in reverse order. A key
    // derived from a hash of the raw bytes would mint a second receipt here.
    const body = JSON.parse(fixture) as Record<string, unknown>;
    const reordered = JSON.stringify(Object.fromEntries(Object.entries(body).reverse()));
    expect(reordered).not.toBe(fixture);
    await expectAck(await deliverAuthed(t, reordered), "duplicate");

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts).toHaveLength(1);
    expect(receipts[0].eventId).toBe(key);
    expect(receipts[0].raw).toBe(fixture); // the first delivery's bytes, never overwritten
  });

  test("the same person accepting two seats is two receipts, not a false duplicate", async () => {
    const t = newT();
    await seedSeat(t);
    await seedSeat(t, { seatId: "seat-2", unipileAccountId: "acc-2" });

    await expectAck(await deliverAuthed(t, v1NewRelation), "fresh");
    await expectAck(await deliverAuthed(t, mutate(v1NewRelation, "account_id", "acc-2")), "fresh");

    const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
    expect(receipts.map((r) => r.eventId).sort()).toEqual([
      NEW_RELATION_KEY,
      "new_relation:acc-2:ACoAAtestRelation0001",
    ]);
  });

  // -------------------------------------------------------------------------
  // Authenticated, but not ours to process: 200 with a closed reason, never
  // 400, nothing written.
  // -------------------------------------------------------------------------

  test("an undocumented event name is 200 ignored:unhandled_event and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    const raw = mutate(v1MessageReceivedInbound, "event", "some_future_event");
    await expectAck(await deliverAuthed(t, raw), "ignored:unhandled_event");
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a documented v1 messaging event we do not process (message_reaction) is 200 ignored:unhandled_event and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    await expectAck(await deliverAuthed(t, v1MessageReaction), "ignored:unhandled_event");
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  test("a v1 account_status body ({AccountStatus: ...}, a source we do not register) is 200 ignored:unrecognised_envelope and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    await expectAck(await deliverAuthed(t, v1AccountStatusCredentials), "ignored:unrecognised_envelope");
    await expectNoWebhookState(t, seatId, seatBefore);
  });

  // The pre-WPU15 corpus: every v2-shaped Event Object the old parser
  // accepted. None carries `event`, so each is now ignored — the proof that
  // the v2 shape no longer reaches events:process at all.
  describe.each([
    ["relation_new.json", relationNew],
    ["message_new_outbound_unmatched.json", messageNewOutboundUnmatched],
    ["message_new_invitation_echo.json", messageNewInvitationEcho],
    ["message_new_inbound_reply.json", messageNewInboundReply],
    ["message_new_outbound_ours.json", messageNewOutboundOurs],
    ["message_new_v1_aliases.json", messageNewV1Aliases],
    ["message_new_no_message_type.json", messageNewNoMessageType],
    ["account_status_disconnected.json", accountStatusDisconnected],
    ["account_status_errored_proxy.json", accountStatusErroredProxy],
    ["account_status_running.json", accountStatusRunning],
    ["account_locked.json", accountLocked],
    ["account_unlocked.json", accountUnlocked],
    ["unknown_account.json", unknownAccount],
    ["unhandled_type.json", unhandledType],
    ["malformed_envelope.json", malformedEnvelope],
  ])("legacy v2 Event Object %s", (_label, fixture) => {
    test("is 200 ignored:unrecognised_envelope and writes nothing", async () => {
      const t = newT();
      const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
      await expectAck(await deliverAuthed(t, fixture), "ignored:unrecognised_envelope");
      await expectNoWebhookState(t, seatId, seatBefore);
    });
  });
});

// ===========================================================================
// U. not_json.txt — plain text, not JSON.
// ===========================================================================

describe("U. a plain-text, non-JSON body", () => {
  test("correctly authenticated, is 200 ignored:unparseable and writes nothing", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);
    await expectAck(await deliverAuthed(t, notJsonTxt), "ignored:unparseable");
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});

// ===========================================================================
// V. oversize_body.json — a body over MAX_RAW_BYTES.
// ===========================================================================

describe("V. a body over MAX_RAW_BYTES", () => {
  test("without the secret it is 401; with it, 200 ignored:too_large; nothing written either way", async () => {
    const t = newT();
    const { seatId, seatBefore } = await seedSeatWithSnapshot(t);

    expect(new TextEncoder().encode(oversizeBody).byteLength).toBeGreaterThan(MAX_RAW_BYTES);
    const unauthenticated = await t.fetch(WEBHOOK_PATH, { method: "POST", body: oversizeBody });
    expect(unauthenticated.status).toBe(401);
    await expectAck(await deliverAuthed(t, oversizeBody), "ignored:too_large");
    await expectNoWebhookState(t, seatId, seatBefore);
  });
});
