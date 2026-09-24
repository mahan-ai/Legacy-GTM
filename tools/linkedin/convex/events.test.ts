// U1 (WPU6): proves events.ts's receipt (dedupe sits in front of the side
// effect, not merely the insert), the deferral (receive schedules process,
// never the caller), the processing (seat resolution, the seven event
// branches, the four attribution rules, the F4 unresolved hold) and the
// ledger row (arrived == passed + stopped on every `runs` row this file
// writes, every stop a member of EVENTS_STOPS). Ground truth: PRD §3.5
// steps 5-6, §6.3, §6.5, §6.7 (F4), §3.8; note 05 §1.4, §2.2, §2.3, §5.3,
// §5.4, §6.5; note 08 §3.6, §9.3.
//
// Drives the mutations DIRECTLY (t.mutation / t.run) — this file imports
// neither http.ts nor any fixture file, so it is green on its own.
//
// WPU15: every seeded receipt's `raw` is now the FLAT v1 delivery (see
// `rawFor`), and 7b drives the documented v1 message_received body. The
// older tests below still pass v2-era fields (id, text, sender_id,
// is_sender, message_type) through that flat body: they pin the tolerant
// fallbacks handleMessageNew keeps, not a shape v1 sends.
/// <reference types="vite/client" />
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import {
  MESSAGE_TTL_MS,
  RECEIPT_OUTCOMES,
  RECEIPT_TTL_MS,
} from "./events";
import { EVENTS_STOPS } from "./reasons";

const modules = import.meta.glob("./**/*.*s");

const FIXED_NOW = 1_760_000_000_000;

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

// `_generated/api.d.ts` does not yet contain an `events` module (this unit
// ships in a directory shared with the parallel WPU7), so the wire name is
// addressed directly, exactly as events.ts itself does for the scheduled
// call to `process`.
const RECEIVE_REF = makeFunctionReference<
  "mutation",
  { eventId: string; type: string; accountId: string; raw: string; receivedAt: number },
  { fresh: boolean; receiptId: Id<"webhookReceipts"> | null }
>("events:receive");

const PROCESS_REF = makeFunctionReference<
  "mutation",
  { receiptId: Id<"webhookReceipts"> },
  { outcome: string; stop: string | null }
>("events:process");

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
});

afterEach(() => {
  vi.useRealTimers();
});

// ---------------------------------------------------------------------------
// Fixture builders — every field not under test is the smallest valid value
// the schema's validators accept (house style, sweep.test.ts / control.test.ts).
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

function enrollmentDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "m1_sent",
    stateSince: FIXED_NOW,
    updatedAt: FIXED_NOW,
    publicIdentifier: "person-1",
    profileUrl: "https://www.linkedin.com/in/person-1/",
    steps: [],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "hash-1",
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

function messageDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    chatId: "chat-1",
    messageId: "prior-msg",
    isSender: true,
    messageType: "INVITATION",
    text: "",
    sentAt: FIXED_NOW - 1000,
    source: "ours",
    expiresAt: FIXED_NOW - 1000 + MESSAGE_TTL_MS,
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

function outboxDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    actionKey: "camp-1#person-1#m1",
    seatId,
    actionType: "message",
    stepId: "m1",
    state: "sending",
    attemptId: "attempt-1",
    fence: 0,
    claimedAt: FIXED_NOW - 1000,
    retriesUsed: 0,
    noRetry: false,
    attemptHistory: [],
    bodyHash: "body-hash-1",
    ...overrides,
  } as any;
}

async function seedOutbox(
  t: T,
  seatId: Id<"seats">,
  overrides: Record<string, unknown> = {},
): Promise<Id<"outbox">> {
  return await t.run((ctx) => ctx.db.insert("outbox", outboxDoc(seatId, overrides)));
}

// Builds the receipt's `raw` field as the FLAT v1 delivery http.ts stores
// (WPU15): `event` carries the v1 wire name, and the payload's fields sit
// at the top level beside `event` and `account_id` — there is no `payload`
// wrapper on v1. `type` is the receipt's internal vocabulary; the two
// handled ones map back to their v1 wire names, anything else (the
// account.status.* branches, which no v1 delivery reaches today) is
// passed through as-is.
const V1_WIRE_NAME: Record<string, string> = {
  "message.new": "message_received",
  "relation.new": "new_relation",
};

function rawFor(type: string, accountId: string, payload: unknown): string {
  const fields = typeof payload === "object" && payload !== null ? (payload as Record<string, unknown>) : {};
  return JSON.stringify({ event: V1_WIRE_NAME[type] ?? type, account_id: accountId, ...fields });
}

async function seedReceipt(
  t: T,
  opts: {
    eventId: string;
    type: string;
    accountId?: string;
    payload?: unknown;
    receivedAt?: number;
  },
): Promise<Id<"webhookReceipts">> {
  const receivedAt = opts.receivedAt ?? FIXED_NOW;
  const accountId = opts.accountId ?? "acc-1";
  return await t.run((ctx) =>
    ctx.db.insert("webhookReceipts", {
      eventId: opts.eventId,
      type: opts.type,
      accountId,
      raw: rawFor(opts.type, accountId, opts.payload ?? {}),
      receivedAt,
      expiresAt: receivedAt + RECEIPT_TTL_MS,
    }),
  );
}

function messagePayload(overrides: Record<string, unknown> = {}) {
  return {
    id: "msg-1",
    chat_id: "chat-1",
    text: "hello",
    sender_id: "provider-999",
    is_sender: false,
    message_type: "MESSAGE",
    timestamp: "2026-09-17T12:00:00.000Z",
    ...overrides,
  };
}

async function scheduledCountByName(t: T, name: string): Promise<number> {
  const rows = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  return rows.filter((r) => r.name === name).length;
}

function balance(row: { stages: { arrived: number; passed: number; stops: unknown[] }[] }) {
  for (const stage of row.stages) {
    expect(stage.arrived).toBe(stage.passed + stage.stops.length);
  }
}

// ---------------------------------------------------------------------------
// 1. A fresh event inserts exactly one receipt with the 30-day expiry and
//    schedules exactly one events:process.
// ---------------------------------------------------------------------------

test("receive: a fresh event inserts one receipt with a 30-day expiry and schedules exactly one process", async () => {
  const t = newT();
  const result = await t.mutation(RECEIVE_REF, {
    eventId: "evt-fresh",
    type: "message.new",
    accountId: "acc-1",
    raw: rawFor("message.new", "acc-1", messagePayload()),
    receivedAt: FIXED_NOW,
  });

  expect(result.fresh).toBe(true);
  expect(result.receiptId).not.toBeNull();

  const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
  expect(receipts.length).toBe(1);
  expect(receipts[0].expiresAt).toBe(FIXED_NOW + RECEIPT_TTL_MS);
  expect(receipts[0].processedAt).toBeUndefined();
  // WPU15c: the receipt records what ingress actually answered. Since WPU15
  // every authenticated delivery is 200 (http.ts step 7), never 202.
  expect(receipts[0].httpStatus).toBe(200);

  expect(await scheduledCountByName(t, "events:process")).toBe(1);
});

// ---------------------------------------------------------------------------
// 2 & 3. The same eventId delivered three times: one receipt, one process
//    ever scheduled (a duplicate schedules NOTHING), two runs rows citing
//    events:duplicate, arrived == passed + stopped on every row.
// ---------------------------------------------------------------------------

test("receive: the same eventId three times dedupes to one receipt, one scheduled process, two duplicate runs rows", async () => {
  const t = newT();
  const args = {
    eventId: "evt-dup",
    type: "message.new",
    accountId: "acc-1",
    raw: rawFor("message.new", "acc-1", messagePayload()),
    receivedAt: FIXED_NOW,
  };

  const first = await t.mutation(RECEIVE_REF, args);
  expect(first.fresh).toBe(true);
  expect(await scheduledCountByName(t, "events:process")).toBe(1);

  const second = await t.mutation(RECEIVE_REF, args);
  expect(second.fresh).toBe(false);
  expect(second.receiptId).toEqual(first.receiptId);
  // Item 3: a duplicate schedules NOTHING — the count does not grow.
  expect(await scheduledCountByName(t, "events:process")).toBe(1);

  const third = await t.mutation(RECEIVE_REF, args);
  expect(third.fresh).toBe(false);
  expect(await scheduledCountByName(t, "events:process")).toBe(1);

  const receipts = await t.run((ctx) => ctx.db.query("webhookReceipts").collect());
  expect(receipts.length).toBe(1);

  const dupRuns = await t.run((ctx) =>
    ctx.db
      .query("runs")
      .filter((q) => q.eq(q.field("runId"), `webhook-${args.receivedAt}-${args.eventId}-dup`))
      .collect(),
  );
  expect(dupRuns.length).toBe(2);
  for (const row of dupRuns) {
    expect(row.stages[0].stops[0].reason).toBe("events:duplicate");
    balance(row);
  }
});

// ---------------------------------------------------------------------------
// 4. unknown_account: the receipt is kept, no message and no seat patch.
// ---------------------------------------------------------------------------

test("process: an accountId matching no seat stops events:unknown_account and keeps the receipt", async () => {
  const t = newT();
  // A seat exists, but for a DIFFERENT unipileAccountId — process() must
  // never touch it.
  const otherSeatId = await seedSeat(t, { unipileAccountId: "acc-other" });
  const before = await t.run((ctx) => ctx.db.get("seats", otherSeatId));
  const receiptId = await seedReceipt(t, {
    eventId: "evt-unknown",
    type: "message.new",
    accountId: "acc-1",
    payload: messagePayload(),
  });

  const result = await t.mutation(PROCESS_REF, { receiptId });
  expect(result).toEqual({ outcome: "unknown_account", stop: "events:unknown_account" });
  expect(RECEIPT_OUTCOMES).toContain(result.outcome);

  const receipt = await t.run((ctx) => ctx.db.get("webhookReceipts", receiptId));
  expect(receipt?.outcome).toBe("unknown_account");
  expect(receipt?.processedAt).toBeDefined(); // kept, so a redelivery still dedupes

  expect(await t.run((ctx) => ctx.db.query("messages").collect())).toHaveLength(0);
  const after = await t.run((ctx) => ctx.db.get("seats", otherSeatId));
  expect(after).toEqual(before); // no seat patch

  const runs = await t.run((ctx) => ctx.db.query("runs").collect());
  expect(runs.length).toBe(1);
  expect(runs[0].seatId).toBeUndefined();
  balance(runs[0]);
});

// ---------------------------------------------------------------------------
// 5. Each account.status branch patches only its named fields.
// ---------------------------------------------------------------------------

describe("process: account.status branches patch only their named fields", () => {
  test.each([
    ["account.status.running", "running"],
    ["account.status.degraded", "degraded"],
    ["account.status.partial", "partial"],
    ["account.status.paused", "paused"],
  ] as const)("%s patches unipileStatus and updatedAt only", async (type, expected) => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "errored", isLocked: false, paused: false });
    const receiptId = await seedReceipt(t, { eventId: `evt-${type}`, type });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe(expected);
    expect(seat?.isLocked).toBe(false);
    expect(seat?.paused).toBe(false); // never resumes, never clears a pause
    expect(seat?.updatedAt).toBe(FIXED_NOW);
  });

  test("account.locked patches isLocked and updatedAt only", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "running", isLocked: false });
    const receiptId = await seedReceipt(t, { eventId: "evt-locked", type: "account.locked" });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.isLocked).toBe(true);
    expect(seat?.unipileStatus).toBe("running"); // unchanged
    expect(seat?.updatedAt).toBe(FIXED_NOW);
  });

  test("account.unlocked patches isLocked and updatedAt only — a provider fact, not a kill-switch release", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "running", isLocked: true, paused: true });
    const receiptId = await seedReceipt(t, { eventId: "evt-unlocked", type: "account.unlocked" });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.isLocked).toBe(false);
    expect(seat?.paused).toBe(true); // isLocked is not a kill switch; paused is untouched
    expect(seat?.updatedAt).toBe(FIXED_NOW);
  });

  test("account.status.disconnected HALTS the seat (sticky) — never a reversible control.seatPause", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "running", governState: "active", paused: false });
    const receiptId = await seedReceipt(t, { eventId: "evt-disconnected", type: "account.status.disconnected" });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("disconnected");
    // The sticky halt, not the operator/kill-switch pause: governState
    // flips to "halted" with haltedReason/haltedAt written, and the
    // control-scope `paused` boolean this file must never touch stays
    // false.
    expect(seat?.governState).toBe("halted");
    expect(seat?.haltedReason).toBe("halt:unipile_status");
    expect(seat?.haltedAt).toBeDefined();
    expect(seat?.paused).toBe(false);

    // No control row: this file never calls control.seatPause.
    const controlRow = await t.run((ctx) =>
      ctx.db
        .query("control")
        .withIndex("by_scope", (q) => q.eq("scope", "seat-1"))
        .unique(),
    );
    expect(controlRow).toBeNull();
  });

  test("account.status.errored engine-pauses the seat with an auto-recoverable reason — never control.seatPause", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileStatus: "running", governState: "active", paused: false });
    const receiptId = await seedReceipt(t, { eventId: "evt-errored", type: "account.status.errored" });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("errored");
    // The engine axis, not the operator axis: governState "paused" with a
    // "unipile:"-prefixed reason (the ONLY reason shape a later "running"
    // event is allowed to auto-recover), and seats.paused (the kill
    // switch) left false.
    expect(seat?.governState).toBe("paused");
    expect(seat?.pauseReason).toBe("unipile:errored");
    expect(seat?.paused).toBe(false);

    const controlRow = await t.run((ctx) =>
      ctx.db
        .query("control")
        .withIndex("by_scope", (q) => q.eq("scope", "seat-1"))
        .unique(),
    );
    expect(controlRow).toBeNull();
  });

  test("running AUTO-RECOVERS an earlier engine pause set by account.status.errored", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      unipileStatus: "errored",
      governState: "paused",
      pauseReason: "unipile:errored",
      paused: false,
    });
    const receiptId = await seedReceipt(t, {
      eventId: "evt-running-recovers",
      type: "account.status.running",
    });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("running");
    expect(seat?.governState).toBe("ramping"); // recovered, not left "paused"
    expect(seat?.pauseReason).toBeUndefined();
  });

  test("running does NOT clear an operator/control kill-switch pause (seats.paused true)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      unipileStatus: "errored",
      governState: "active",
      paused: true,
      pauseReason: "human:kill_switch",
    });
    const receiptId = await seedReceipt(t, {
      eventId: "evt-running-vs-kill-switch",
      type: "account.status.running",
    });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("running");
    expect(seat?.paused).toBe(true); // untouched — never the engine's to clear
    expect(seat?.pauseReason).toBe("human:kill_switch");
  });

  test("a stale, out-of-order disconnected retry does not clobber a running status already recorded", async () => {
    const t = newT();
    // Seed the seat as if a "running" event already landed (healthCheckedAt
    // stamped ahead of the stale retry's own created_at) — the concrete
    // failure this guards: Unipile retries a failed "disconnected" delivery
    // at +12s, and it arrives after a "running" that already cleared it.
    const seatId = await seedSeat(t, {
      unipileStatus: "running",
      governState: "ramping",
      healthCheckedAt: FIXED_NOW,
      paused: false,
    });
    const receiptId = await t.run((ctx) =>
      ctx.db.insert("webhookReceipts", {
        eventId: "evt-stale-disconnected-retry",
        type: "account.status.disconnected",
        accountId: "acc-1",
        raw: JSON.stringify({
          type: "account.status.disconnected",
          account_id: "acc-1",
          created_at: Math.floor((FIXED_NOW - 15_000) / 1000), // older than healthCheckedAt
          payload: {},
        }),
        receivedAt: FIXED_NOW,
        expiresAt: FIXED_NOW + RECEIPT_TTL_MS,
      }),
    );

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "stale_status", stop: null });

    const receipt = await t.run((ctx) => ctx.db.get("webhookReceipts", receiptId));
    expect(receipt?.outcome).toBe("stale_status");
    expect(RECEIPT_OUTCOMES).toContain(receipt?.outcome);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("running"); // the stale retry never applied
    expect(seat?.governState).toBe("ramping");
  });
});

// ---------------------------------------------------------------------------
// 6. relation.new writes no enrollment and no observedInvitations row and
//    schedules exactly one poll.run; a second relation.new for the same
//    eventId (via receive) schedules none.
// ---------------------------------------------------------------------------

test("receive+process: relation.new writes no state and schedules exactly one poll.run; a redelivered eventId schedules none", async () => {
  const t = newT();
  await seedSeat(t);
  const args = {
    eventId: "new_relation:acc-1:ACoAA-rel-1",
    type: "relation.new",
    accountId: "acc-1",
    raw: rawFor("relation.new", "acc-1", { account_type: "LINKEDIN", user_provider_id: "ACoAA-rel-1" }),
    receivedAt: FIXED_NOW,
  };

  await t.mutation(RECEIVE_REF, args);
  await t.finishAllScheduledFunctions(vi.runAllTimers);

  expect(await scheduledCountByName(t, "poll:run")).toBe(1);
  expect(await t.run((ctx) => ctx.db.query("enrollments").collect())).toHaveLength(0);
  expect(await t.run((ctx) => ctx.db.query("observedInvitations").collect())).toHaveLength(0);

  const receipt = await t.run((ctx) =>
    ctx.db
      .query("webhookReceipts")
      .withIndex("by_eventId", (q) => q.eq("eventId", "new_relation:acc-1:ACoAA-rel-1"))
      .unique(),
  );
  expect(receipt?.outcome).toBe("processed");
  expect(receipt?.webhookSeenAt).toBe(FIXED_NOW);

  // Redelivery of the same eventId: receive dedupes, so process (and
  // therefore poll.run) is never scheduled a second time.
  const redelivery = await t.mutation(RECEIVE_REF, args);
  expect(redelivery.fresh).toBe(false);
  await t.finishAllScheduledFunctions(vi.runAllTimers);
  expect(await scheduledCountByName(t, "poll:run")).toBe(1);
});

// ---------------------------------------------------------------------------
// 7. The four attribution rules, including the INVITATION echo asserted as
//    "ours" and NOT a reply.
// ---------------------------------------------------------------------------

describe("process: the four message attribution rules", () => {
  test("rule 1 — is_sender false is inbound", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "evt-inbound",
      type: "message.new",
      payload: messagePayload({ id: "msg-inbound", chat_id: "chat-a", is_sender: false }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-inbound"))
        .unique(),
    );
    expect(msg?.source).toBe("inbound");
    expect(msg?.attributionResolvedAt).toBe(FIXED_NOW);
    // A genuinely inbound row's providerId IS the counterparty's id — the
    // join key WPU5's detection layer uses.
    expect(msg?.providerId).toBe("provider-999");
    void seatId;
  });

  // v1's own `is_sender` is an int `0 | 1`, not a boolean (unipile.ts's
  // `Message` type / `isFromUs`, tools/linkedin/CLAUDE.md's live-contract
  // note). A real v1 delivery carrying the int must resolve identically to
  // the v2 boolean spelling above — never fall through to "unresolved" via
  // a bare `typeof isSenderRaw === "boolean"` miss.
  test("rule 1 (v1 int spelling) — is_sender: 0 is inbound, same as boolean false", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "evt-inbound-int",
      type: "message.new",
      payload: messagePayload({ id: "msg-inbound-int", chat_id: "chat-a-int", is_sender: 0 }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-inbound-int"))
        .unique(),
    );
    expect(msg?.source).toBe("inbound");
    expect(msg?.isSender).toBe(false);
    expect(msg?.attributionResolvedAt).toBe(FIXED_NOW);
    expect(msg?.providerId).toBe("provider-999");
  });

  test("rule 1 (v1 int spelling) — is_sender: 1 resolves to sender true, not 'unresolved'", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "evt-outbound-int",
      type: "message.new",
      payload: messagePayload({
        id: "msg-outbound-int",
        chat_id: "chat-b-int",
        is_sender: 1,
        message_type: "INVITATION",
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-outbound-int"))
        .unique(),
    );
    expect(msg?.isSender).toBe(true);
    // Resolved (not undefined) is_sender plus an INVITATION echo is "ours",
    // the same branch the boolean-true rule 2 test below exercises.
    expect(msg?.source).toBe("ours");
  });

  test("rule 2 — an INVITATION echo of our own is 'ours', asserted as the negative: not a reply", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "evt-invitation-echo",
      type: "message.new",
      payload: messagePayload({
        id: "msg-invitation-echo",
        chat_id: "chat-b",
        is_sender: true,
        message_type: "INVITATION",
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-invitation-echo"))
        .unique(),
    );
    expect(msg?.source).toBe("ours");
    // The negative assertion: nothing about this write resembles a reply —
    // no stop was raised for it and the ONLY stop vocabulary this file ever
    // writes is EVENTS_STOPS, which contains no "reply" concept at all.
    expect(msg?.messageType).toBe("INVITATION");
  });

  test("rule 3 — a message id matching the joined enrollment's m1MessageId is 'ours'", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { m1MessageId: "msg-outbound-1" });
    // The chat join is index-only over prior `messages` rows carrying an
    // enrollmentId — seed one so the new message's chat resolves to it.
    await seedMessage(t, seatId, {
      chatId: "chat-c",
      messageId: "prior-in-chat-c",
      enrollmentId,
    });
    const receiptId = await seedReceipt(t, {
      eventId: "evt-ours-matched",
      type: "message.new",
      payload: messagePayload({
        id: "msg-outbound-1",
        chat_id: "chat-c",
        is_sender: true,
        message_type: "MESSAGE",
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-outbound-1"))
        .unique(),
    );
    expect(msg?.source).toBe("ours");
    expect(msg?.enrollmentId).toBeDefined();
    // An outbound row's providerId must be absent — sender_id here is the
    // SEAT's own provider id, not the prospect's, and storing it would
    // poison the one join key WPU5's detection layer uses across every
    // enrollment on this seat.
    expect(msg?.providerId).toBeUndefined();
  });

  test("rule 4 — everything else is unresolved, never human", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedEnrollment(t, seatId, { m1MessageId: "some-other-id" });
    const receiptId = await seedReceipt(t, {
      eventId: "evt-unresolved",
      type: "message.new",
      payload: messagePayload({
        id: "msg-unmatched",
        chat_id: "chat-d",
        is_sender: true,
        message_type: "MESSAGE",
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-unmatched"))
        .unique(),
    );
    expect(msg?.source).toBe("unresolved");
    expect(msg?.source).not.toBe("human"); // this unit NEVER writes source: "human" (F4)
    expect(msg?.attributionResolvedAt).toBeUndefined();
  });

  test("a thin payload with no resolvable sender identity is unresolved, never guessed as inbound", async () => {
    const t = newT();
    await seedSeat(t);
    // Neither is_sender nor a resolvable v1 pair (account_info.user_id is
    // absent): sender identity cannot be determined at all.
    const receiptId = await seedReceipt(t, {
      eventId: "evt-unknown-sender",
      type: "message.new",
      payload: {
        id: "msg-unknown-sender",
        chat_id: "chat-unknown",
        text: "hi",
        sender: { attendee_provider_id: "some-id" },
        message_type: "MESSAGE",
        // no is_sender, no account_info
      },
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-unknown-sender"))
        .unique(),
    );
    expect(msg?.source).toBe("unresolved");
    expect(msg?.source).not.toBe("inbound");
    expect(msg?.attributionResolvedAt).toBeUndefined();
    // Unknown ownership — never stored as the join key either.
    expect(msg?.providerId).toBeUndefined();
  });

  test("is_sender false with a non-reply message_type is unresolved, not inbound (PRD §6.7's narrower gate)", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "evt-invite-received",
      type: "message.new",
      payload: messagePayload({
        id: "msg-invite-received",
        chat_id: "chat-invite",
        is_sender: false,
        message_type: "INVITATION", // a connection invite, not a reply
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-invite-received"))
        .unique(),
    );
    expect(msg?.source).toBe("unresolved");
    expect(msg?.source).not.toBe("inbound");
    expect(msg?.attributionResolvedAt).toBeUndefined();
    // is_sender is confidently false here, so providerId IS still stored —
    // only the "inbound" classification is gated, not the join key.
    expect(msg?.providerId).toBe("provider-999");
  });

  test("is_sender false with no message_type at all (\"UNKNOWN\") is unresolved, not inbound", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "evt-no-message-type",
      type: "message.new",
      payload: {
        id: "msg-no-message-type",
        chat_id: "chat-no-type",
        text: "hi",
        sender_id: "provider-999",
        is_sender: false,
        // message_type omitted entirely
      },
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", "msg-no-message-type"))
        .unique(),
    );
    expect(msg?.messageType).toBe("UNKNOWN");
    expect(msg?.source).toBe("unresolved");
    expect(msg?.source).not.toBe("inbound");
  });
});

// ---------------------------------------------------------------------------
// 7b. WPU15 — the documented v1 message_received body, exactly as it
//    arrives (https://developer.unipile.com/docs/new-messages-webhook):
//    flat, no is_sender, no message_type, the text in `message`, the sender
//    in `sender.attendee_provider_id`, the seat in `account_info.user_id`.
// ---------------------------------------------------------------------------

describe("process: the v1 message_received body (WPU15)", () => {
  const SEAT_PROVIDER_ID = "ACoAAA-seat-1";

  function v1MessageReceived(overrides: Record<string, unknown> = {}) {
    return {
      account_type: "LINKEDIN",
      account_info: { type: "LINKEDIN", feature: "classic", user_id: SEAT_PROVIDER_ID },
      chat_id: "chat-v1",
      timestamp: "2026-09-17T14:05:00.000Z",
      webhook_name: "nairon-gtm-hub-dev-ingress",
      message_id: "msg-v1-1",
      message: "sure, happy to chat",
      sender: {
        attendee_id: "att-prospect-1",
        attendee_name: "Jane Prospect",
        attendee_provider_id: "ACoAAA-prospect-1",
        attendee_profile_url: "https://www.linkedin.com/in/ACoAAA-prospect-1/",
      },
      attendees: [],
      attachments: [],
      ...overrides,
    };
  }

  async function messageById(t: T, messageId: string) {
    return await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", messageId))
        .unique(),
    );
  }

  test("a prospect's message: is_sender resolves false from account_info vs sender, stored unresolved (no message_type on v1), providerId is the prospect", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "message_received:acc-1:msg-v1-1",
      type: "message.new",
      payload: v1MessageReceived(),
    });

    const result = await t.mutation(PROCESS_REF, { receiptId });
    expect(result).toEqual({ outcome: "processed", stop: null });

    const msg = await messageById(t, "msg-v1-1");
    expect(msg?.chatId).toBe("chat-v1");
    expect(msg?.text).toBe("sure, happy to chat");
    expect(msg?.sentAt).toBe(Date.parse("2026-09-17T14:05:00.000Z"));
    expect(msg?.isSender).toBe(false);
    expect(msg?.messageType).toBe("UNKNOWN");
    // PRD §6.7's reply predicate needs message_type, which v1 never sends:
    // the webhook cannot call this a reply. The poll classifies it (I16).
    expect(msg?.source).toBe("unresolved");
    expect(msg?.attributionResolvedAt).toBeUndefined();
    expect(msg?.providerId).toBe("ACoAAA-prospect-1");
  });

  test("our own message (sender === account_info.user_id) matching the enrollment's m1MessageId is 'ours', providerId absent", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { m1MessageId: "msg-v1-ours" });
    await seedMessage(t, seatId, { chatId: "chat-v1-ours", messageId: "prior-v1-ours", enrollmentId });
    const receiptId = await seedReceipt(t, {
      eventId: "message_received:acc-1:msg-v1-ours",
      type: "message.new",
      payload: v1MessageReceived({
        chat_id: "chat-v1-ours",
        message_id: "msg-v1-ours",
        message: "Thanks for connecting!",
        sender: { attendee_id: "att-seat-1", attendee_provider_id: SEAT_PROVIDER_ID },
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    const msg = await messageById(t, "msg-v1-ours");
    expect(msg?.isSender).toBe(true);
    expect(msg?.source).toBe("ours");
    expect(msg?.enrollmentId).toEqual(enrollmentId);
    expect(msg?.providerId).toBeUndefined(); // the seat's own id is never the join key
  });

  test("a v1 field outranks a v2 alias when both are present (message_id over id, message over text, sender.attendee_provider_id over sender_id)", async () => {
    const t = newT();
    await seedSeat(t);
    const receiptId = await seedReceipt(t, {
      eventId: "message_received:acc-1:msg-v1-precedence",
      type: "message.new",
      payload: v1MessageReceived({
        message_id: "msg-v1-precedence",
        id: "decoy-id",
        message: "the v1 text",
        text: "decoy text",
        sender_id: "decoy-sender",
      }),
    });

    await t.mutation(PROCESS_REF, { receiptId });

    expect(await messageById(t, "decoy-id")).toBeNull();
    const msg = await messageById(t, "msg-v1-precedence");
    expect(msg?.text).toBe("the v1 text");
    expect(msg?.providerId).toBe("ACoAAA-prospect-1");
  });

  test("the stored raw is flat: a body with no message_id (and no id alias) throws and leaves the receipt unfinished", async () => {
    const t = newT();
    await seedSeat(t);
    const body = v1MessageReceived();
    delete (body as Record<string, unknown>).message_id;
    const receiptId = await seedReceipt(t, { eventId: "message_received:acc-1:gone", type: "message.new", payload: body });

    await expect(t.mutation(PROCESS_REF, { receiptId })).rejects.toThrow(/missing message_id/);

    const receipt = await t.run((ctx) => ctx.db.get("webhookReceipts", receiptId));
    expect(receipt?.processedAt).toBeUndefined(); // the durable "unfinished" signal
    expect(await t.run((ctx) => ctx.db.query("runs").collect())).toHaveLength(0);
  });
});

// ---------------------------------------------------------------------------
// 8. An unmatched outbound message with an in-flight outbox row seeded →
//    source: "unresolved", attributionResolvedAt absent, and the seeded
//    enrollment document deep-equals its pre-delivery value.
// ---------------------------------------------------------------------------

test("process: an unmatched outbound message with an attempt in flight is unresolved and never touches the enrollment", async () => {
  const t = newT();
  const seatId = await seedSeat(t);
  const enrollmentId = await seedEnrollment(t, seatId, { m1MessageId: "the-real-outbox-id" });
  await seedOutbox(t, seatId, { state: "sending" });
  const before = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));

  const receiptId = await seedReceipt(t, {
    eventId: "evt-in-flight-unmatched",
    type: "message.new",
    payload: messagePayload({
      id: "msg-not-in-outbox",
      chat_id: "chat-e",
      is_sender: true,
      message_type: "MESSAGE",
    }),
  });

  const result = await t.mutation(PROCESS_REF, { receiptId });
  expect(result).toEqual({ outcome: "processed", stop: null });

  const msg = await t.run((ctx) =>
    ctx.db
      .query("messages")
      .withIndex("by_messageId", (q) => q.eq("messageId", "msg-not-in-outbox"))
      .unique(),
  );
  expect(msg?.source).toBe("unresolved");
  expect(msg?.attributionResolvedAt).toBeUndefined();

  const after = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
  expect(after).toEqual(before); // I16, structural: this file never writes to enrollments
});

// ---------------------------------------------------------------------------
// 9. The same message id delivered under two different event ids → one
//    messages row and an events:duplicate stop.
// ---------------------------------------------------------------------------

test("process: the same message id under two different event ids dedupes to one messages row", async () => {
  const t = newT();
  await seedSeat(t);
  const payload = messagePayload({ id: "msg-shared", chat_id: "chat-f" });

  const firstReceipt = await seedReceipt(t, { eventId: "evt-a", type: "message.new", payload });
  const first = await t.mutation(PROCESS_REF, { receiptId: firstReceipt });
  expect(first).toEqual({ outcome: "processed", stop: null });

  const secondReceipt = await seedReceipt(t, { eventId: "evt-b", type: "message.new", payload });
  const second = await t.mutation(PROCESS_REF, { receiptId: secondReceipt });
  expect(second).toEqual({ outcome: "duplicate_message", stop: "events:duplicate" });

  const messages = await t.run((ctx) =>
    ctx.db
      .query("messages")
      .withIndex("by_messageId", (q) => q.eq("messageId", "msg-shared"))
      .collect(),
  );
  expect(messages).toHaveLength(1);
});

// ---------------------------------------------------------------------------
// 10. Every `runs` row this file writes balances and every `stops[].reason`
//    is a member of EVENTS_STOPS imported from ./reasons.
// ---------------------------------------------------------------------------

test("ledger law: every runs row this file writes balances, and every stop reason is in EVENTS_STOPS", async () => {
  const t = newT();
  await seedSeat(t);

  // A mix: a fresh event, an immediate duplicate, an unknown-account event,
  // and a message-level duplicate — enough branches to exercise both the
  // stopped and the passed shape of the row.
  const freshArgs = {
    eventId: "evt-ledger-fresh",
    type: "relation.new",
    accountId: "acc-1",
    raw: rawFor("relation.new", "acc-1", { id: "rel-x" }),
    receivedAt: FIXED_NOW,
  };
  await t.mutation(RECEIVE_REF, freshArgs);
  await t.mutation(RECEIVE_REF, freshArgs); // duplicate at the receipt level

  const unknownReceipt = await seedReceipt(t, {
    eventId: "evt-ledger-unknown",
    type: "message.new",
    accountId: "acc-does-not-exist",
    payload: messagePayload({ id: "msg-ledger-1", chat_id: "chat-ledger" }),
  });
  await t.mutation(PROCESS_REF, { receiptId: unknownReceipt });

  const dupPayload = messagePayload({ id: "msg-ledger-dup", chat_id: "chat-ledger-2" });
  const r1 = await seedReceipt(t, { eventId: "evt-ledger-dup-1", type: "message.new", payload: dupPayload });
  await t.mutation(PROCESS_REF, { receiptId: r1 });
  const r2 = await seedReceipt(t, { eventId: "evt-ledger-dup-2", type: "message.new", payload: dupPayload });
  await t.mutation(PROCESS_REF, { receiptId: r2 });

  await t.finishAllScheduledFunctions(vi.runAllTimers);

  const runs = await t.run((ctx) => ctx.db.query("runs").collect());
  expect(runs.length).toBeGreaterThan(0);
  for (const row of runs) {
    balance(row);
    for (const stage of row.stages) {
      for (const stop of stage.stops) {
        expect(EVENTS_STOPS).toContain(stop.reason);
      }
    }
  }
});
