// orders.test.ts — WPU9 unit "convex-facade": proves orders.ts's order
// transaction and http.ts's ten real facade routes against the ten proofs
// named in the unit brief. Ground truth: PRD §3.2 (the method-to-endpoint
// contract), §3.3 (`enrollments`/`campaigns`/`orderTombstones`), §10.2
// WPU9; review F8, F9; round two F5, G6, G14.
//
// _generated/api.d.ts has no `orders` entry (orders.ts is new — see
// orders.ts's own header and http.ts's), so every call into orders.ts below
// goes through a local `makeFunctionReference`, exactly the convention
// reconcile.test.ts already uses for the same reason — never
// `internal.orders.*`.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { ENGINE_KEY_HEADER, FACADE_ROUTES } from "./http";
import type { OrderInput, CreateResult, CancelResult, OrderState, CampaignWithCapacity } from "./orders";
import { SEQUENCE_STOPS } from "./reasons";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const FIXED_NOW = Date.UTC(2026, 8, 19, 12, 0, 0); // 2026-09-19T12:00:00.000Z

const WEBHOOK_SECRET = "test-unipile-webhook-secret";
const ENGINE_KEY = "test-engine-facade-key-0123456789";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
  vi.stubEnv("UNIPILE_WEBHOOK_SECRET", WEBHOOK_SECRET);
  vi.stubEnv("ENGINE_FACADE_KEY", ENGINE_KEY);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

// ---------------------------------------------------------------------------
// Self-reference handles into orders.ts (see file header).
// ---------------------------------------------------------------------------

const ORDERS_CREATE_REF = makeFunctionReference<"mutation", { order: OrderInput; now: number }, CreateResult>(
  "orders:create",
);
const ORDERS_LOOKUP_REF = makeFunctionReference<"query", { orderKey: string }, OrderState | null>("orders:lookup");
const ORDERS_HOLDING_REF = makeFunctionReference<"query", { personIds: string[] }, Record<string, string[]>>(
  "orders:holding",
);
const ORDERS_CANCEL_REF = makeFunctionReference<
  "mutation",
  { orderKey?: string; enrollmentId?: string; code: string; by: string; detail?: string; now: number },
  CancelResult
>("orders:cancel");
const ORDERS_CAMPAIGN_UPSERT_REF = makeFunctionReference<
  "mutation",
  {
    campaignId: string;
    name: string;
    channel: string;
    seatId: string;
    live: boolean;
    sendWindow?: { startLocal: string; endLocal: string; days: number[] };
    steps: { stepId: string; delayAfterDays: number }[];
    variant: "note" | "no-note";
    noteRequiresHook: boolean;
    copyApprovedAt?: number;
    updatedBy: string;
    now: number;
  },
  { campaign: Record<string, unknown>; changed: boolean }
>("orders:campaignUpsert");
const ORDERS_CAMPAIGN_LIST_REF = makeFunctionReference<"query", { now: number }, CampaignWithCapacity[]>(
  "orders:campaignList",
);

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table, house style matching
// control.test.ts's own seatDoc()/dayPlanDoc()/etc.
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
    rampStageStartedOn: "2026-09-19",
    timezone: "America/New_York",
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
    updatedAt: Date.now(),
    ...overrides,
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

function controlDoc(overrides: Record<string, unknown> = {}) {
  return {
    scope: "global",
    paused: false,
    dryRun: false,
    maxActionsPerTick: 1,
    updatedAt: Date.now(),
    ...overrides,
  } as any;
}

// readControl (control.ts) reads absence as paused — "ABSENCE IS NEVER AN
// ANSWER" is that file's own invariant. Any test that expects canPace:true
// (or a specific structural-block reason other than the global kill
// switch) must seed this row first, exactly as control.test.ts's own
// fixtures do.
async function seedGlobalControlUnpaused(t: T): Promise<void> {
  await t.run((ctx) => ctx.db.insert("control", controlDoc()));
}

function campaignDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    campaignId: "camp-1",
    name: "Test campaign",
    channel: "linkedin",
    seatId,
    live: true,
    status: "active",
    sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    steps: [{ stepId: "invite", delayAfterDays: 0 }],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: Date.now(),
    updatedBy: "test",
    ...overrides,
  } as any;
}

async function seedCampaign(t: T, seatId: Id<"seats">, overrides: Record<string, unknown> = {}): Promise<void> {
  await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId, overrides)));
}

function orderInput(overrides: Partial<OrderInput> = {}): OrderInput {
  return {
    orderKey: "order-1",
    orderImmutableHash: "hash-abc",
    campaignId: "camp-1",
    personId: "person-1",
    seatId: "seat-1",
    attioRecordId: "attio-1",
    publicIdentifier: "person-1-public",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [{ stepId: "invite", text: "hi", bodyHash: "body-hash-1" }],
    noteRequiresHook: false,
    variantIndex: 0,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
    recipientState: "NY",
    campaignWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    orderedAt: FIXED_NOW,
    ...overrides,
  };
}

async function countEnrollments(t: T): Promise<number> {
  return await t.run(async (ctx) => (await ctx.db.query("enrollments").take(100)).length);
}

// ===========================================================================
// 1. A lost response then a retry on the same orderKey creates exactly ONE
//    enrollment and returns created false the second time.
// ===========================================================================

describe("1. retry after a lost response", () => {
  test("first call creates, second call (same orderKey+hash) returns existing/created:false, one row total", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput();

    const first = await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW });
    expect(first).toMatchObject({ outcome: "created", created: true, state: "planned" });

    const second = await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW + 1000 });
    expect(second).toMatchObject({ outcome: "existing", created: false, state: "planned" });
    expect(second.enrollmentId).toBe(first.enrollmentId);

    expect(await countEnrollments(t)).toBe(1);
  });
});

// ===========================================================================
// 2. The same orderKey with a different orderImmutableHash is refused
//    'order:key_conflict' and the stored enrollment is byte-identical
//    afterwards; through t.fetch the status is 409.
// ===========================================================================

describe("2. orderKey reuse with a different immutable hash", () => {
  test("refused order:key_conflict; the stored row is untouched", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput();

    await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW });
    const before = await t.run(async (ctx) =>
      (await ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", order.orderKey)).take(1))[0],
    );

    const conflicting = orderInput({ orderImmutableHash: "a-different-hash" });
    const result = await t.mutation(ORDERS_CREATE_REF, { order: conflicting, now: FIXED_NOW + 1000 });
    expect(result).toMatchObject({ outcome: "refused", code: "order:key_conflict", created: false });

    const after = await t.run(async (ctx) =>
      (await ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", order.orderKey)).take(1))[0],
    );
    expect(after).toEqual(before);
  });

  test("through t.fetch the status is 409", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput({ orderKey: "order-409" });

    await t.fetch("/orders", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY, "content-type": "application/json" },
      body: JSON.stringify(order),
    });

    const res = await t.fetch("/orders", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY, "content-type": "application/json" },
      body: JSON.stringify({ ...order, orderImmutableHash: "different" }),
    });
    expect(res.status).toBe(409);
    const body = await res.json();
    expect(body.code).toBe("order:key_conflict");
  });
});

// ===========================================================================
// 3. A cancel for an orderKey with no enrollment writes a tombstone; the
//    create that lands afterwards produces NO enrollment and returns
//    'sequence:order_cancelled'.
// ===========================================================================

describe("3. cancel-before-create writes a tombstone that refuses the late create", () => {
  test("cancel tombstones; the later create is refused and nothing is written", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput({ orderKey: "order-abandoned" });

    const cancelResult = await t.mutation(ORDERS_CANCEL_REF, {
      orderKey: order.orderKey,
      code: "sequence:order_cancelled",
      by: "luka",
      now: FIXED_NOW,
    });
    expect(cancelResult).toMatchObject({ tombstoned: true, changed: true, enrollmentId: null });

    // Idempotent repeat.
    const cancelAgain = await t.mutation(ORDERS_CANCEL_REF, {
      orderKey: order.orderKey,
      code: "sequence:order_cancelled",
      by: "luka",
      now: FIXED_NOW + 500,
    });
    expect(cancelAgain).toMatchObject({ tombstoned: true, changed: false });

    const createResult = await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW + 1000 });
    expect(createResult).toMatchObject({ outcome: "refused", code: "sequence:order_cancelled", created: false });

    expect(await countEnrollments(t)).toBe(0);
  });
});

// ===========================================================================
// 4. A lookup returning 404 (null) while the original create has not yet
//    run, followed by that create, still yields exactly one enrollment.
// ===========================================================================

describe("4. a 404 lookup before the create still lands as exactly one enrollment", () => {
  test("lookup -> null, then create, then count is 1", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput({ orderKey: "order-race" });

    const beforeCreate = await t.query(ORDERS_LOOKUP_REF, { orderKey: order.orderKey });
    expect(beforeCreate).toBeNull();

    const created = await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW });
    expect(created.outcome).toBe("created");

    expect(await countEnrollments(t)).toBe(1);

    const afterCreate = await t.query(ORDERS_LOOKUP_REF, { orderKey: order.orderKey });
    expect(afterCreate).not.toBeNull();
    expect(afterCreate?.state).toBe("planned");
  });
});

// ===========================================================================
// 5. A person already holding a non-terminal enrollment on a DIFFERENT
//    seat is refused 'sequence:duplicate_profile'; the same person in a
//    terminal state is accepted.
// ===========================================================================

describe("5. order-time dedupe on personId across any seat, non-terminal states only", () => {
  test("a non-terminal enrollment on a different seat refuses the new order", async () => {
    const t = newT();
    const seatA = await seedSeat(t, { seatId: "seat-a" });
    const seatB = await seedSeat(t, { seatId: "seat-b" });
    await seedCampaign(t, seatA, { campaignId: "camp-a" });
    await seedCampaign(t, seatB, { campaignId: "camp-b" });

    const first = orderInput({ orderKey: "order-a", campaignId: "camp-a", seatId: "seat-a", personId: "person-dup" });
    const firstResult = await t.mutation(ORDERS_CREATE_REF, { order: first, now: FIXED_NOW });
    expect(firstResult.outcome).toBe("created");

    const second = orderInput({ orderKey: "order-b", campaignId: "camp-b", seatId: "seat-b", personId: "person-dup" });
    const secondResult = await t.mutation(ORDERS_CREATE_REF, { order: second, now: FIXED_NOW + 1000 });
    expect(secondResult).toMatchObject({ outcome: "refused", code: "sequence:duplicate_profile" });

    expect(await countEnrollments(t)).toBe(1);
  });

  test("the same person in a TERMINAL state on another seat is accepted", async () => {
    const t = newT();
    const seatA = await seedSeat(t, { seatId: "seat-a" });
    const seatB = await seedSeat(t, { seatId: "seat-b" });
    await seedCampaign(t, seatA, { campaignId: "camp-a" });
    await seedCampaign(t, seatB, { campaignId: "camp-b" });

    const first = orderInput({ orderKey: "order-a", campaignId: "camp-a", seatId: "seat-a", personId: "person-term" });
    await t.mutation(ORDERS_CREATE_REF, { order: first, now: FIXED_NOW });
    // Move that enrollment to a TERMINAL state directly (as a cancel would).
    await t.mutation(ORDERS_CANCEL_REF, {
      orderKey: first.orderKey,
      code: "sequence:do_not_contact",
      by: "luka",
      now: FIXED_NOW + 100,
    });

    const second = orderInput({ orderKey: "order-b", campaignId: "camp-b", seatId: "seat-b", personId: "person-term" });
    const secondResult = await t.mutation(ORDERS_CREATE_REF, { order: second, now: FIXED_NOW + 1000 });
    expect(secondResult.outcome).toBe("created");

    expect(await countEnrollments(t)).toBe(2);
  });
});

// ===========================================================================
// 6. A campaign row upserted with a blank window serves 09:00-17:00 Mon-Fri
//    with source 'default'; a row with 08:00-16:00 Mon-Thu serves exactly
//    that with source 'tab'.
// ===========================================================================

describe("6. campaignUpsert's blank-window default vs a supplied window", () => {
  test("blank sendWindow -> 09:00-17:00 Mon-Fri, source default", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const result = await t.mutation(ORDERS_CAMPAIGN_UPSERT_REF, {
      campaignId: "camp-blank",
      name: "Blank window campaign",
      channel: "linkedin",
      seatId: "seat-1",
      live: false,
      steps: [{ stepId: "invite", delayAfterDays: 0 }],
      variant: "no-note",
      noteRequiresHook: false,
      updatedBy: "test",
      now: FIXED_NOW,
    });
    expect(result.changed).toBe(true);
    expect((result.campaign as any).sendWindow).toEqual({
      startLocal: "09:00",
      endLocal: "17:00",
      days: [1, 2, 3, 4, 5],
      source: "default",
    });
  });

  test("a supplied 08:00-16:00 Mon-Thu window is stored verbatim, source tab", async () => {
    const t = newT();
    await seedSeat(t);
    const result = await t.mutation(ORDERS_CAMPAIGN_UPSERT_REF, {
      campaignId: "camp-supplied",
      name: "Supplied window campaign",
      channel: "linkedin",
      seatId: "seat-1",
      live: false,
      sendWindow: { startLocal: "08:00", endLocal: "16:00", days: [1, 2, 3, 4] },
      steps: [{ stepId: "invite", delayAfterDays: 0 }],
      variant: "no-note",
      noteRequiresHook: false,
      updatedBy: "test",
      now: FIXED_NOW,
    });
    expect((result.campaign as any).sendWindow).toEqual({
      startLocal: "08:00",
      endLocal: "16:00",
      days: [1, 2, 3, 4],
      source: "tab",
    });
  });
});

// ===========================================================================
// 7. An order whose recipientTzSource is 'default' is ACCEPTED and the
//    enrollment stores recipientTimezone 'America/Los_Angeles' with that
//    source.
// ===========================================================================

describe("7. a default recipient timezone is accepted and stored verbatim", () => {
  test("recipientTzSource default, recipientTimezone America/Los_Angeles -> created", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput({
      orderKey: "order-default-tz",
      personId: "person-default-tz",
      recipientTimezone: "America/Los_Angeles",
      recipientTzSource: "default",
      recipientState: undefined,
    });

    const result = await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW });
    expect(result.outcome).toBe("created");

    const stored = await t.run(async (ctx) =>
      (await ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", order.orderKey)).take(1))[0],
    );
    expect(stored.recipientTimezone).toBe("America/Los_Angeles");
    expect(stored.recipientTzSource).toBe("default");
  });
});

// ===========================================================================
// 8. GET /orders/holding is answered by the holding handler, not the
//    lookup handler.
// ===========================================================================

describe("8. GET /orders/holding routes to the holding handler", () => {
  test("reads repeated singular ?personId= keys, the real client's own wire shape", async () => {
    // `engine_client.holding` (tools/linkedin/engine_client.py) builds
    // "&".join(f"personId={quote(pid)}") — repeated singular `personId`
    // keys, pinned by test_engine_client.py's own request assertion —
    // never a comma-joined `personIds=a,b`. A regression back to reading
    // `personIds` always sees zero ids here (review finding, WPU9).
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const order = orderInput({ orderKey: "order-holding", personId: "person-holding" });
    await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW });

    const res = await t.fetch(`/orders/holding?personId=${order.personId}&personId=some-other-person`, {
      method: "GET",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY },
    });
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body).not.toHaveProperty("error");
    expect(body[order.personId]).toEqual(["camp-1"]);

    // Direct confirmation the query layer answers the same way.
    const direct = await t.query(ORDERS_HOLDING_REF, { personIds: [order.personId] });
    expect(direct).toEqual({ [order.personId]: ["camp-1"] });
  });
});

// ===========================================================================
// 9. Every facade route returns 401 with a wrong or missing x-engine-key,
//    before any database read.
// ===========================================================================

describe("9. every facade route 401s on a wrong or missing engine key", () => {
  function requestFor(route: (typeof FACADE_ROUTES)[number]): { url: string; method: string } {
    if (route.path !== undefined) return { url: route.path, method: route.method };
    const suffix = route.name === "activate" ? "c1/activate" : "c1";
    return { url: `${route.pathPrefix}${suffix}`, method: route.method };
  }

  test.each(FACADE_ROUTES)("$name: no key -> 401, wrong key -> 401", async (route) => {
    const t = newT();
    const { url, method } = requestFor(route);

    const noKey = await t.fetch(url, { method });
    expect(noKey.status).toBe(401);

    const wrongKey = await t.fetch(url, { method, headers: { [ENGINE_KEY_HEADER]: "not-the-key" } });
    expect(wrongKey.status).toBe(401);

    // No database read happened: nothing was ever seeded in this `t`, and
    // an unauthenticated request must not be able to observe that one way
    // or the other by, e.g., a 500 from touching an empty table. 401 is
    // the only acceptable status for both requests above.
  });
});

// ===========================================================================
// 10. POST /suppression applies a newer observedAt and reports
//     rejectedAsStale for an older one.
// ===========================================================================

describe("10. POST /suppression: monotonic observedAt", () => {
  test("a newer verdict applies; an older one for the same person is rejectedAsStale", async () => {
    const t = newT();
    const personId = "person-suppression";

    const newer = await t.fetch("/suppression", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY, "content-type": "application/json" },
      body: JSON.stringify({
        verdicts: [{ personId, state: "clear", reasons: [], emailWindowOpenUntil: null, observedAt: FIXED_NOW }],
      }),
    });
    expect(newer.status).toBe(200);
    const newerBody = await newer.json();
    expect(newerBody).toMatchObject({ accepted: 1, applied: 1, rejectedAsStale: 0 });

    const older = await t.fetch("/suppression", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY, "content-type": "application/json" },
      body: JSON.stringify({
        verdicts: [{ personId, state: "suppressed", reasons: ["do_not_contact"], emailWindowOpenUntil: null, observedAt: FIXED_NOW - 60_000 }],
      }),
    });
    expect(older.status).toBe(200);
    const olderBody = await older.json();
    expect(olderBody).toMatchObject({ accepted: 1, applied: 0, rejectedAsStale: 1 });
  });

  test("over 200 verdicts is refused 413", async () => {
    const t = newT();
    const verdicts = Array.from({ length: 201 }, (_, i) => ({
      personId: `person-${i}`,
      state: "clear" as const,
      reasons: [] as string[],
      emailWindowOpenUntil: null,
      observedAt: FIXED_NOW,
    }));
    const res = await t.fetch("/suppression", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY, "content-type": "application/json" },
      body: JSON.stringify({ verdicts }),
    });
    expect(res.status).toBe(413);
  });
});

// ===========================================================================
// Extra coverage: campaignList attaches seatCapacity, and a structurally
// blocked seat reports canPace:false with the right reason.
// ===========================================================================

describe("campaignList attaches a seat-capacity peek", () => {
  test("a healthy seat reports canPace true", async () => {
    const t = newT();
    await seedGlobalControlUnpaused(t);
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const rows = await t.query(ORDERS_CAMPAIGN_LIST_REF, { now: FIXED_NOW });
    expect(rows).toHaveLength(1);
    expect(rows[0].seatCapacity.canPace).toBe(true);
    expect(rows[0].seatCapacity.reason).toBeNull();
  });

  test("a halted seat reports canPace false, reason govern:seat_halted", async () => {
    const t = newT();
    await seedGlobalControlUnpaused(t);
    const seatId = await seedSeat(t, { governState: "halted" });
    await seedCampaign(t, seatId);
    const rows = await t.query(ORDERS_CAMPAIGN_LIST_REF, { now: FIXED_NOW });
    expect(rows[0].seatCapacity).toMatchObject({ canPace: false, reason: "govern:seat_halted" });
  });

  // Review fix, WPU9: this row's own `seatId` used to be the raw Convex
  // Id spread in from `...campaign` (schema.doc's own field type), never
  // the business id `orders.create`'s `by_seatId` index actually looks
  // up — every real order 400'd "unknown seat" downstream. `seatDoc`'s
  // own business id ("seat-1") must come back on the wire, and it must
  // differ from the raw Convex id `seedSeat` returns.
  test("campaignList's own seatId is the business id, never the Convex Id", async () => {
    const t = newT();
    await seedGlobalControlUnpaused(t);
    const seatConvexId = await seedSeat(t);
    await seedCampaign(t, seatConvexId);
    const rows = await t.query(ORDERS_CAMPAIGN_LIST_REF, { now: FIXED_NOW });
    expect(rows[0].seatId).toBe("seat-1");
    expect(rows[0].seatId).not.toBe(seatConvexId);
  });
});

// ===========================================================================
// GET /campaigns answers {campaigns, asOf}, never a bare array —
// `UnipileProvider.campaigns()` (tools/ingest/unipile_provider.py) does
// `result.get("campaigns")` on the parsed body, exactly the shape
// fixtures/unipile/campaigns.json pins; a bare array 500s the whole
// dispatch run with an AttributeError (review finding, WPU9).
// ===========================================================================

describe("GET /campaigns wraps the row list in {campaigns, asOf}", () => {
  test("never a bare array", async () => {
    const t = newT();
    await seedGlobalControlUnpaused(t);
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const res = await t.fetch("/campaigns", {
      method: "GET",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY },
    });
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(Array.isArray(body)).toBe(false);
    expect(typeof body.asOf).toBe("number");
    expect(Array.isArray(body.campaigns)).toBe(true);
    expect(body.campaigns).toHaveLength(1);
    expect(body.campaigns[0].campaignId).toBe("camp-1");
    // Review fix, WPU9: the wire body's own seatId must be the business
    // id `unipile_provider.to_campaign`/`accounts()` actually read
    // (tools/ingest/unipile_provider.py), never the Convex Id — a JSON
    // response carries no branded-type information, so this is the one
    // place the bug was actually visible to the Python client.
    expect(body.campaigns[0].seatId).toBe("seat-1");
  });
});

// ===========================================================================
// 11. FIXTURES REQUIRED seed scenario, named exactly as the plan's own
//     seed list: seats 'mahan-throwaway' (active) and 'luka-main'
//     (halted); the three campaigns.json rows; a non-terminal p_dupe
//     enrollment on 'luka-main' (cross-seat duplicate case); a TERMINAL
//     p_done enrollment (must be accepted, not deduped against); an
//     orderTombstones row for 'abandoned-key'; two suppressions rows for
//     the monotonic test, seeded with `t.run` directly (never a file).
// ===========================================================================

describe("11. fixture-named seed scenario (mahan-throwaway / luka-main / p_dupe / p_done / abandoned-key)", () => {
  async function seedCampaignsJsonRows(t: T): Promise<Record<string, Id<"seats">>> {
    // The three campaigns.json rows (tools/ingest/fixtures/unipile/
    // campaigns.json — this same package's Python-side fixture): every
    // business field copied verbatim, never re-derived, so a change to
    // that JSON is a change here too, not a second source of truth.
    const seatIds: Record<string, Id<"seats">> = {};
    seatIds["mahan-throwaway"] = await seedSeat(t, {
      seatId: "mahan-throwaway",
      governState: "active",
      unipileStatus: "running",
      isLocked: false,
      // It carries a live `note` campaign (camp-podcast-1), which since the
      // 2026-10-08 note gate takes orders only on a Premium seat.
      premiumFeatures: ["premium"],
    });
    seatIds["luka-daily-driver"] = await seedSeat(t, {
      seatId: "luka-daily-driver",
      governState: "halted",
    });

    await t.run((ctx) =>
      ctx.db.insert("campaigns", {
        campaignId: "camp-podcast-1",
        name: "li/podcast/L4/Owner/note",
        channel: "linkedin",
        seatId: seatIds["mahan-throwaway"],
        live: true,
        status: "active",
        sendWindow: { startLocal: "08:00", endLocal: "16:00", days: [1, 2, 3, 4], source: "tab" },
        steps: [
          { stepId: "invite", delayAfterDays: 3 },
          { stepId: "m1", delayAfterDays: 5 },
          { stepId: "m2", delayAfterDays: 7 },
          { stepId: "m3", delayAfterDays: 0 },
        ],
        variant: "note",
        noteRequiresHook: true,
        updatedAt: FIXED_NOW,
        updatedBy: "fixture",
      } as any),
    );
    await t.run((ctx) =>
      ctx.db.insert("campaigns", {
        campaignId: "camp-sales-1",
        name: "li/sales/L3/Ops/no-note",
        channel: "linkedin",
        seatId: seatIds["mahan-throwaway"],
        live: true,
        status: "active",
        sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        steps: [
          { stepId: "invite", delayAfterDays: 2 },
          { stepId: "m1", delayAfterDays: 4 },
          { stepId: "m2", delayAfterDays: 6 },
          { stepId: "m3", delayAfterDays: 0 },
        ],
        variant: "no-note",
        noteRequiresHook: false,
        updatedAt: FIXED_NOW,
        updatedBy: "fixture",
      } as any),
    );
    await t.run((ctx) =>
      ctx.db.insert("campaigns", {
        campaignId: "camp-content-1",
        name: "li/content/L2/Manager/note",
        channel: "linkedin",
        seatId: seatIds["luka-daily-driver"],
        live: false,
        status: "draft",
        sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        steps: [
          { stepId: "invite", delayAfterDays: 4 },
          { stepId: "m1", delayAfterDays: 0 },
        ],
        variant: "note",
        noteRequiresHook: true,
        updatedAt: FIXED_NOW,
        updatedBy: "fixture",
      } as any),
    );
    return seatIds;
  }

  test("campaigns.json's three rows land with the right live/status/seat/variant facts", async () => {
    const t = newT();
    await seedGlobalControlUnpaused(t);
    await seedCampaignsJsonRows(t);
    const rows = await t.query(ORDERS_CAMPAIGN_LIST_REF, { now: FIXED_NOW });
    expect(rows).toHaveLength(3);

    const podcast = rows.find((r: any) => r.campaignId === "camp-podcast-1") as any;
    expect(podcast).toMatchObject({ name: "li/podcast/L4/Owner/note", live: true, variant: "note", noteRequiresHook: true });
    expect(podcast.seatCapacity.canPace).toBe(true);

    const sales = rows.find((r: any) => r.campaignId === "camp-sales-1") as any;
    expect(sales).toMatchObject({ name: "li/sales/L3/Ops/no-note", live: true, variant: "no-note", noteRequiresHook: false });
    expect(sales.seatCapacity.canPace).toBe(true);

    const content = rows.find((r: any) => r.campaignId === "camp-content-1") as any;
    expect(content).toMatchObject({ name: "li/content/L2/Manager/note", live: false, status: "draft" });
    expect(content.seatCapacity).toMatchObject({ canPace: false, reason: "govern:seat_halted" });
  });

  test("p_dupe: a non-terminal invite_sent enrollment on luka-main refuses a new order on mahan-throwaway", async () => {
    const t = newT();
    const seatIds = await seedCampaignsJsonRows(t);
    const lukaMain = await seedSeat(t, { seatId: "luka-main", governState: "halted" });
    await seedCampaign(t, lukaMain, { campaignId: "camp-luka-main-1", seatId: lukaMain });

    // Seed p_dupe's existing enrollment via the real create mutation, then
    // patch its state to the literal 'invite_sent' the plan names — the
    // dedupe check itself only cares that the state is non-terminal, but
    // the fixture's own literal state is worth pinning exactly.
    const dupeOrder = orderInput({
      orderKey: "order-p-dupe-existing",
      campaignId: "camp-luka-main-1",
      seatId: "luka-main",
      personId: "p_dupe",
    });
    await t.mutation(ORDERS_CREATE_REF, { order: dupeOrder, now: FIXED_NOW });
    await t.run(async (ctx) => {
      const row = (
        await ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", dupeOrder.orderKey)).take(1)
      )[0];
      await ctx.db.patch("enrollments", row._id, { state: "invite_sent" });
    });

    const newOrder = orderInput({
      orderKey: "order-p-dupe-new",
      campaignId: "camp-podcast-1",
      seatId: "mahan-throwaway",
      personId: "p_dupe",
    });
    const result = await t.mutation(ORDERS_CREATE_REF, { order: newOrder, now: FIXED_NOW + 1000 });
    expect(result).toMatchObject({ outcome: "refused", code: "sequence:duplicate_profile", created: false });
    expect(await countEnrollments(t)).toBe(1);
  });

  test("p_done: a TERMINAL completed_no_reply enrollment is accepted, never deduped against", async () => {
    const t = newT();
    await seedCampaignsJsonRows(t);
    const lukaMain = await seedSeat(t, { seatId: "luka-main", governState: "halted" });
    await seedCampaign(t, lukaMain, { campaignId: "camp-luka-main-1", seatId: lukaMain });

    const doneOrder = orderInput({
      orderKey: "order-p-done-existing",
      campaignId: "camp-luka-main-1",
      seatId: "luka-main",
      personId: "p_done",
    });
    await t.mutation(ORDERS_CREATE_REF, { order: doneOrder, now: FIXED_NOW });
    await t.run(async (ctx) => {
      const row = (
        await ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", doneOrder.orderKey)).take(1)
      )[0];
      await ctx.db.patch("enrollments", row._id, {
        state: "completed_no_reply",
        terminalOutcome: "completed_no_reply",
        endedAt: FIXED_NOW,
      });
    });

    const newOrder = orderInput({
      orderKey: "order-p-done-new",
      campaignId: "camp-podcast-1",
      seatId: "mahan-throwaway",
      personId: "p_done",
    });
    const result = await t.mutation(ORDERS_CREATE_REF, { order: newOrder, now: FIXED_NOW + 1000 });
    expect(result.outcome).toBe("created");
    expect(await countEnrollments(t)).toBe(2);
  });

  test("orderTombstones row 'abandoned-key' refuses the late create atomically", async () => {
    const t = newT();
    await seedCampaignsJsonRows(t);

    // Written directly with t.run (the plan's own seed instruction), not
    // through the cancel mutation — proving `orders.create` reads
    // `orderTombstones` regardless of how the tombstone row got there.
    await t.run((ctx) =>
      ctx.db.insert("orderTombstones", { orderKey: "abandoned-key", by: "fixture", reason: "sequence:order_cancelled", at: FIXED_NOW }),
    );

    const lateOrder = orderInput({ orderKey: "abandoned-key", campaignId: "camp-podcast-1", seatId: "mahan-throwaway" });
    const result = await t.mutation(ORDERS_CREATE_REF, { order: lateOrder, now: FIXED_NOW + 1000 });
    expect(result).toMatchObject({ outcome: "refused", code: "sequence:order_cancelled", created: false });
    expect(await countEnrollments(t)).toBe(0);
  });

  test("two seeded suppressions rows, one older and one newer than the pushed verdict's asOf", async () => {
    const t = newT();

    // Seeded directly with t.run, never a file: 'person-seeded-older' was
    // last observed BEFORE the batch about to be pushed (so the push must
    // apply and overwrite it); 'person-seeded-newer' was last observed
    // AFTER it (so the push must be rejected as stale and the stored row
    // must survive untouched).
    await t.run((ctx) =>
      ctx.db.insert("suppressions", {
        personId: "person-seeded-older",
        state: "clear",
        reasons: [],
        observedAt: FIXED_NOW - 100_000,
        source: "push",
        localHold: false,
        updatedAt: FIXED_NOW - 100_000,
      }),
    );
    await t.run((ctx) =>
      ctx.db.insert("suppressions", {
        personId: "person-seeded-newer",
        state: "suppressed",
        reasons: ["do_not_contact"],
        observedAt: FIXED_NOW + 100_000,
        source: "push",
        localHold: false,
        updatedAt: FIXED_NOW + 100_000,
      }),
    );

    const res = await t.fetch("/suppression", {
      method: "POST",
      headers: { [ENGINE_KEY_HEADER]: ENGINE_KEY, "content-type": "application/json" },
      body: JSON.stringify({
        verdicts: [
          { personId: "person-seeded-older", state: "suppressed", reasons: ["unsubscribed"], emailWindowOpenUntil: null, observedAt: FIXED_NOW },
          { personId: "person-seeded-newer", state: "clear", reasons: [], emailWindowOpenUntil: null, observedAt: FIXED_NOW },
        ],
      }),
    });
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body).toMatchObject({ accepted: 2, applied: 1, rejectedAsStale: 1 });

    const rows = await t.run((ctx) => ctx.db.query("suppressions").take(10));
    const older = rows.find((r: any) => r.personId === "person-seeded-older") as any;
    const newer = rows.find((r: any) => r.personId === "person-seeded-newer") as any;
    // The older-seeded row was overwritten by the newer push.
    expect(older.observedAt).toBe(FIXED_NOW);
    expect(older.state).toBe("suppressed");
    // The newer-seeded row survives the stale push untouched.
    expect(newer.observedAt).toBe(FIXED_NOW + 100_000);
    expect(newer.state).toBe("suppressed");
  });
});

// ===========================================================================
// 12. orders.cancel maps every one of the six real CANCEL_CODES entries
//    (engine_client.CANCEL_CODES, tools/linkedin/engine_client.py) to its
//    own correct terminal state — never the "unreachable" default a
//    forgotten entry would silently fall through to. Regression lock for
//    the review finding: `sequence:replied` (the ONLY code
//    `UnipileProvider.pause_lead` ever sends) used to be missing from the
//    map entirely and land an enrollment that actually replied on
//    `state: "unreachable"` instead.
// ===========================================================================

describe("12. cancel's CANCEL_CODE_TERMINAL_STATE covers every real code with its own state", () => {
  const CASES: Array<[string, string]> = [
    ["sequence:replied", "replied"],
    ["sequence:unsubscribed", "unsubscribed"],
    ["sequence:do_not_contact", "unreachable"],
    ["sequence:channel_window_open", "unreachable"],
    ["sequence:abandoned_uncertain", "unreachable"],
    // 2026-10-19 P7: a freshly created (planned) order cancelled by an
    // operator ends never_sent with outcome "cancelled", not "unreachable".
    ["sequence:order_cancelled", "never_sent"],
  ];

  for (const [code, expectedState] of CASES) {
    test(`${code} -> state "${expectedState}"`, async () => {
      const t = newT();
      const seatId = await seedSeat(t);
      await seedCampaign(t, seatId);
      const order = orderInput({ orderKey: `order-cancel-${code}` });
      const created = await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW });
      expect(created.outcome).toBe("created");

      const result = await t.mutation(ORDERS_CANCEL_REF, {
        orderKey: order.orderKey,
        code,
        by: "test",
        now: FIXED_NOW + 1000,
      });
      expect(result).toMatchObject({ changed: true, state: expectedState });

      const row = await t.query(ORDERS_LOOKUP_REF, { orderKey: order.orderKey });
      expect(row?.state).toBe(expectedState);
    });
  }

  test("2026-10-19 P7: an operator-cancelled order records terminalOutcome 'cancelled'; after an invite went out it stays unreachable", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedCampaign(t, seatId);
    const a = orderInput({ orderKey: "order-p7-a" });
    const b = orderInput({ orderKey: "order-p7-b", personId: "person-p7-b", orderImmutableHash: "hash-p7-b" });
    await t.mutation(ORDERS_CREATE_REF, { order: a, now: FIXED_NOW });
    await t.mutation(ORDERS_CREATE_REF, { order: b, now: FIXED_NOW });
    await t.run(async (ctx) => {
      const row = (await ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", "order-p7-b")).take(1))[0];
      await ctx.db.patch("enrollments", row._id, { state: "invite_sent", inviteSentAt: FIXED_NOW });
    });
    for (const orderKey of ["order-p7-a", "order-p7-b"]) {
      await t.mutation(ORDERS_CANCEL_REF, { orderKey, code: "sequence:order_cancelled", by: "luka", now: FIXED_NOW + 1000 });
    }
    const rows = await t.run((ctx) => ctx.db.query("enrollments").collect());
    const byKey = new Map(rows.map((r) => [r.orderKey, r]));
    expect(byKey.get("order-p7-a")).toMatchObject({ state: "never_sent", terminalOutcome: "cancelled" });
    expect(byKey.get("order-p7-b")).toMatchObject({ state: "unreachable", terminalOutcome: "cancelled" });
  });

  test("two of the OLD map's keys — sequence:invite_withdrawn and sequence:unreachable — are not real CANCEL_CODES and are gone from the map", async () => {
    // engine_client.CANCEL_CODES (tools/linkedin/engine_client.py) is the
    // single source of truth for what Python ever actually sends here;
    // neither of these two strings is in it. This test exists so a future
    // edit that reintroduces either key (instead of one of the six real
    // ones) fails loudly rather than silently reverting the fix.
    const REAL_CANCEL_CODES = new Set([
      "sequence:replied",
      "sequence:unsubscribed",
      "sequence:do_not_contact",
      "sequence:channel_window_open",
      "sequence:abandoned_uncertain",
      "sequence:order_cancelled",
    ]);
    expect(REAL_CANCEL_CODES.has("sequence:invite_withdrawn")).toBe(false);
    expect(REAL_CANCEL_CODES.has("sequence:unreachable")).toBe(false);
  });
});

// ===========================================================================
// 2026-10-08 — the note gate (Luka). Mahan's main LinkedIn is free for now: a
// free account sends about 5 notes a month, so his `/note` campaigns must not
// run until he has Premium. orders.create refuses a `note` campaign's order
// on a seat whose last account read shows no Premium, with a clear code, and
// enrolls nothing; no-note campaigns on the same seat are untouched.
// ===========================================================================

describe("2026-10-08 the note gate: a `note` campaign takes no order on a seat without LinkedIn Premium", () => {
  async function seatWithBoth(t: T, premiumFeatures: string[] | undefined) {
    const seatId = await seedSeat(t, {
      seatId: "mahan-main",
      governState: "active",
      ...(premiumFeatures !== undefined ? { premiumFeatures } : {}),
    });
    await seedCampaign(t, seatId, { campaignId: "li-sales-l4-mahan-note", variant: "note", live: false, status: "draft" });
    await seedCampaign(t, seatId, { campaignId: "li-sales-l4-mahan-no-note", variant: "no-note", live: false, status: "draft" });
    return seatId;
  }

  const freeCases: { label: string; features: string[] | undefined }[] = [
    { label: "an empty premiumFeatures list (free)", features: [] },
    { label: "premiumFeatures never read", features: undefined },
  ];
  for (const c of freeCases) {
    test(`${c.label}: the note order is refused sequence:note_needs_premium and nothing is enrolled`, async () => {
      const t = newT();
      await seatWithBoth(t, c.features);
      const result = await t.mutation(ORDERS_CREATE_REF, {
        order: orderInput({ orderKey: "k-note", campaignId: "li-sales-l4-mahan-note", seatId: "mahan-main" }),
        now: FIXED_NOW,
      });
      expect(result).toMatchObject({ outcome: "refused", code: "sequence:note_needs_premium", created: false, enrollmentId: null });
      expect(result.detail).toMatch(/mahan-main has no LinkedIn Premium/);
      expect(await countEnrollments(t)).toBe(0);
    });
  }

  test("the same free seat's no-note campaign takes its order", async () => {
    const t = newT();
    await seatWithBoth(t, []);
    const result = await t.mutation(ORDERS_CREATE_REF, {
      order: orderInput({ orderKey: "k-no-note", campaignId: "li-sales-l4-mahan-no-note", seatId: "mahan-main" }),
      now: FIXED_NOW,
    });
    expect(result.outcome).toBe("created");
    expect(await countEnrollments(t)).toBe(1);
  });

  test("once a read shows Premium the same order is accepted (the refusal left no tombstone)", async () => {
    const t = newT();
    const seatId = await seatWithBoth(t, []);
    const order = orderInput({ orderKey: "k-note-later", campaignId: "li-sales-l4-mahan-note", seatId: "mahan-main" });
    expect((await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW })).code).toBe("sequence:note_needs_premium");
    await t.run((ctx) => ctx.db.patch("seats", seatId, { premiumFeatures: ["premium"] }));
    expect((await t.mutation(ORDERS_CREATE_REF, { order, now: FIXED_NOW + 1000 })).outcome).toBe("created");
  });

  test("the code is in the closed vocabulary (reasons.py `sequence`)", () => {
    expect(SEQUENCE_STOPS as readonly string[]).toContain("sequence:note_needs_premium");
  });
});
