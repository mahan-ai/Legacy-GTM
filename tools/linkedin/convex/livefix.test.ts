// livefix.test.ts — the two LinkedIn engine bugs found live on 2026-10-09,
// driven through the REAL tick.runSlot / send.run / send.record (only the
// Unipile transport is faked, with FakeUnipile, and only `Date` is frozen).
// Both groups were written to FAIL on the code before the fix.
//
// (a) Every new enrollment was held `sequence:no_provider_id`: nothing ever
//     set `enrollments.providerId`, and the order's publicIdentifier is the
//     finder's Sales Navigator `ACw…` id (21 of the 22 live rows) or a vanity
//     slug (1 row), neither of which a classic invite accepts. The invite now
//     resolves it by one governed profile fetch, right before the invite.
// (b) The m-step delays were read in the wrong direction: m1 waited 3
//     business days after the accept and m2 went out in the same minute as
//     m1. Each m-step now waits the PREVIOUS step's `delayAfterDays`.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { env } from "./_generated/server";
import { FakeUnipile, type FixtureFile, type FixtureTable } from "./fakeUnipile";
import { REASONS } from "./reasons";

const RAW_FIXTURES = import.meta.glob("../fixtures/unipile/fake/*.json", { eager: true }) as unknown as FixtureTable;
const modules = import.meta.glob("./**/*.*s");

const activeTs: ReturnType<typeof convexTest>[] = [];
function newT() {
  const t = convexTest(schema, modules);
  activeTs.push(t);
  return t;
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;
const HOUR = 3_600_000;
// Tuesday 15:00 America/New_York (EDT), inside every window below.
const FIXED_NOW = Date.parse("2026-09-15T19:00:00.000Z");
// Friday 15:00 America/New_York: three Mon-Fri business days after FIXED_NOW.
const FRIDAY_SAME_TIME = Date.parse("2026-09-18T19:00:00.000Z");

const SALES_NAV_ID = "ACwAAAPxTEST00000000001";
const CLASSIC_ID = "ACoAAClassicTEST0000001";

const RUN_SLOT_REF = makeFunctionReference<
  "mutation",
  { slotId: Id<"slots"> },
  { reserved: boolean; eventId: Id<"actionEvents"> | null; attemptId: string | null; stop: string | null; held: number }
>("tick:runSlot");
const RUN_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; attemptId: string; fence: number }, null>("send:run");
const RECORD_REF = makeFunctionReference<"mutation", Record<string, unknown>, { applied: boolean }>("send:record");

// Two synthetic profile reads, shaped like fixtures/unipile/fake/profile_recipient_a.json
// (the live v1 UserProfile) with the one field these tests are about made explicit.
function profileFixture(providerId: string, publicIdentifier: string): FixtureFile {
  return {
    status: 200,
    headers: { "content-type": "application/json" },
    body: {
      object: "UserProfile",
      provider: "LINKEDIN",
      provider_id: providerId,
      public_identifier: publicIdentifier,
      member_urn: "123456789",
      first_name: "Jane",
      last_name: "Test",
      network_distance: "SECOND_DEGREE",
      is_relationship: false,
      is_self: false,
    },
    _source: "livefix-synthetic: v1 UserProfile shape from profile_recipient_a.json",
  } as FixtureFile;
}
const SYNTHETIC: FixtureTable = {
  "livefix/profile_classic.json": profileFixture(CLASSIC_ID, "jane-test-1a2b3c"),
  "livefix/profile_sales_nav_echo.json": profileFixture(SALES_NAV_ID, "jane-test-1a2b3c"),
};

// The live campaign row, verbatim in shape (`npx convex data campaigns`,
// 2026-10-09): every live campaign is [invite 0, m1 3, m2 0], 09:00-17:00
// Mon-Fri recipient-local.
const LIVE_STEPS = [
  { stepId: "invite", delayAfterDays: 0 },
  { stepId: "m1", delayAfterDays: 3 },
  { stepId: "m2", delayAfterDays: 0 },
];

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
    rampStageStartedOn: "2026-09-01",
    timezone: "America/New_York",
    activeDays: [1, 2, 3, 4, 5],
    caps: {
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    },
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

function campaignDoc(seatId: unknown) {
  return {
    campaignId: "li-sales-l4-luka-no-note",
    name: "li/sales/L4/luka/no-note",
    channel: "linkedin",
    seatId,
    live: true,
    status: "active",
    sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    steps: LIVE_STEPS,
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: Date.now(),
    updatedBy: "test",
  } as any;
}

/** What orders.ts inserts for a live order: planned, no providerId, the
 * finder's `ACw…` id as publicIdentifier. */
function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    enrollmentId: "li-sales-l4-luka-no-note#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "li-sales-l4-luka-no-note",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "planned",
    stateSince: now,
    updatedAt: now,
    nextStepId: "invite",
    nextDueAt: now - 1000,
    publicIdentifier: SALES_NAV_ID,
    profileUrl: `https://www.linkedin.com/in/${SALES_NAV_ID}`,
    steps: [
      { stepId: "invite", text: "", bodyHash: "hash-invite" },
      { stepId: "m1", text: "Jane, hello.", bodyHash: "hash-m1" },
      { stepId: "m2", text: "Jane, following up.", bodyHash: "hash-m2" },
    ],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: now - 2000,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
    campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    attempts: {},
    verifyAttempts: 0,
    ...overrides,
  } as any;
}

async function seed(
  t: T,
  opts: { enrollment?: Record<string, unknown>; control?: Record<string, unknown>; seat?: Record<string, unknown> } = {},
): Promise<{ seatId: Id<"seats">; enrollmentId: Id<"enrollments">; slotId: Id<"slots"> }> {
  const now = Date.now();
  await t.run((ctx) => ctx.db.insert("control", { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: now, ...opts.control } as any));
  const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc(opts.seat)));
  await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
  await t.run((ctx) =>
    ctx.db.insert("suppressions", { personId: "person-1", state: "clear", reasons: [], observedAt: now, source: "engine_refresh", localHold: false, updatedAt: now }),
  );
  const enrollmentId: Id<"enrollments"> = await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, opts.enrollment)));
  const planId = await t.run((ctx) =>
    ctx.db.insert("dayPlans", {
      seatId,
      localDate: "2026-09-15",
      revision: 0,
      drawnCap: 16,
      windowOpen: "2026-09-15T00:00:00.000Z",
      windowClose: "2026-09-15T23:59:00.000Z",
      windowBasis: "test",
      randomSeed: "seed-1",
      drawnAt: now,
      superseded: false,
      expiresAt: now + 90 * DAY,
    } as any),
  );
  const slotId = await t.run((ctx) => ctx.db.insert("slots", { planId, seatId, index: 0, at: now, state: "open", expiresAt: now + 90 * DAY } as any));
  return { seatId, enrollmentId, slotId };
}

/** Reserves one step by hand, exactly as tick.runSlot's step 9 would. */
async function reserve(
  t: T,
  input: { seatId: Id<"seats">; enrollmentId: Id<"enrollments">; stepId: "invite" | "m1"; actionType: "invite" | "message" },
): Promise<{ eventId: Id<"actionEvents">; attemptId: string; fence: number; actionKey: string }> {
  const now = Date.now();
  return await t.run(async (ctx) => {
    const seat = (await ctx.db.get("seats", input.seatId))!;
    const enrollment = (await ctx.db.get("enrollments", input.enrollmentId))!;
    const fence = seat.fence + 1;
    const actionKey = `${enrollment.campaignId}#${enrollment.personId}#${input.stepId}`;
    const attemptId = `${actionKey}#${fence}#${now}`;
    const eventId = await ctx.db.insert("actionEvents", {
      seatId: input.seatId,
      actionType: input.actionType,
      reservedAt: now,
      chargeAt: now,
      chargeBasis: "reserved",
      attemptId,
      source: "machine",
      cost: 1,
      outcome: "reserved",
      actionKey,
      fence,
      targetProviderId: enrollment.providerId,
    });
    const outboxId = await ctx.db.insert("outbox", {
      actionKey,
      seatId: input.seatId,
      actionType: input.actionType,
      stepId: input.stepId,
      state: "claimed",
      attemptId,
      fence,
      claimedAt: now,
      retriesUsed: 0,
      noRetry: false,
      attemptHistory: [],
      bodyHash: `hash-${input.stepId}`,
    });
    await ctx.db.patch("seats", input.seatId, {
      activeAttemptId: attemptId,
      activeAttemptOutboxId: outboxId,
      activeAttemptEventId: eventId,
      activeAttemptActionKey: actionKey,
      activeAttemptStartedAt: now,
      activeAttemptState: "in_flight",
      attemptsStarted: seat.attemptsStarted + 1,
      lastReserveAt: now,
      fence,
      updatedAt: now,
    });
    await ctx.db.patch("enrollments", input.enrollmentId, { state: input.stepId === "invite" ? "invite_sending" : "m1_sending" });
    return { eventId, attemptId, fence, actionKey };
  });
}

let fake: FakeUnipile;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(FIXED_NOW);
  Object.assign(env, { UNIPILE_DSN: "https://fake.unipile.test", UNIPILE_API_KEY: "test-key", ATTIO_API_KEY: "test-attio-key" });
  fake = new FakeUnipile({ ...RAW_FIXTURES, ...SYNTHETIC });
  vi.stubGlobal("fetch", fake.fetch);
});

afterEach(async () => {
  // Same drain as send.test.ts: a "sent" outcome schedules attio:mirror,
  // which must not fire into the next test's fetch stub.
  for (const t of activeTs) {
    try {
      await t.finishAllScheduledFunctions(vi.runAllTimers);
    } catch {
      // best effort, as in send.test.ts
    }
  }
  activeTs.length = 0;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** tick.runSlot schedules the real `send:run`; convex-test fires it on a
 * real timer, so left alone it would reach Unipile during a LATER test.
 * Same fix as sendpath.test.ts `reserveOne`: cancel the scheduled copy. */
async function runSlot(t: T, slotId: Id<"slots">) {
  const result = await t.mutation(RUN_SLOT_REF, { slotId });
  const jobs = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  for (const job of jobs) {
    if (job.name === "send:run" && job.state.kind === "pending") await t.run((ctx) => ctx.scheduler.cancel(job._id));
  }
  return result;
}

function unipileCalls(): { method: string; path: string; body: unknown }[] {
  return fake.calls
    .filter((c) => c.url.startsWith("https://fake.unipile.test/"))
    .map((c) => ({ method: c.method, path: c.url.replace("https://fake.unipile.test", ""), body: c.body }));
}

function assertLedgerLawful(runs: { runId: string; stages: { name: string; arrived: number; passed: number; stops: { reason: string }[] }[] }[]): void {
  for (const run of runs) {
    for (const stage of run.stages) {
      expect(stage.arrived, `${run.runId}/${stage.name}`).toBe(stage.passed + stage.stops.length);
      const closed = new Set<string>((REASONS as Record<string, readonly string[]>)[stage.name] ?? []);
      for (const stop of stage.stops) expect(closed.has(stop.reason), `${run.runId}/${stage.name}: ${stop.reason}`).toBe(true);
    }
  }
}

// ===========================================================================
// (a) the invite resolves its provider id
// ===========================================================================

describe("(a) an invite with no stored providerId", () => {
  test("is selected and reserved by the tick (it used to be held sequence:no_provider_id forever), and the governor also answers for the profile view it will spend", async () => {
    const t = newT();
    const { slotId, enrollmentId } = await seed(t);

    const result = await runSlot(t, slotId);
    expect(result.stop).toBeNull();
    expect(result.reserved).toBe(true);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_sending");

    const decisions = await t.run((ctx) => ctx.db.query("decisions").collect());
    expect(decisions.map((d) => [d.actionType, d.verdict]).sort()).toEqual([
      ["invite", "allow"],
      ["profile_view", "allow"],
    ]);
  });

  test("is not reserved when the seat's profile-view budget is spent: the slot expires govern:day_cap_spent and nothing is claimed", async () => {
    const t = newT();
    const { seatId, slotId } = await seed(t);
    const now = Date.now();
    // 30 views in the last day: profile_view dayMax is 30.
    await t.run(async (ctx) => {
      for (let i = 0; i < 30; i++) {
        const at = now - 2 * HOUR - i * 60_000;
        await ctx.db.insert("actionEvents", {
          seatId,
          actionType: "profile_view",
          reservedAt: at,
          chargeAt: at,
          chargeBasis: "observed",
          resolvedAt: at,
          completedAt: at,
          source: "machine",
          cost: 1,
          outcome: "sent",
          fence: 0,
        });
      }
    });

    const result = await runSlot(t, slotId);
    expect(result.reserved).toBe(false);
    expect(result.stop).toBe("govern:day_cap_spent");

    expect(await t.run(async (ctx) => (await ctx.db.query("outbox").collect()).length)).toBe(0);
    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("expired");
    expect(slot?.expiredReason).toBe("govern:day_cap_spent");
  });

  test("send.run fetches the profile by the ACw id (notify=false), stores the CLASSIC provider_id, charges one profile view, then invites with the classic id", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t);
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    fake.enqueue("profile_classic.json");
    fake.enqueue("invite_ok_no_note.json");
    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    const calls = unipileCalls();
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      `GET /api/v1/users/${SALES_NAV_ID}?account_id=acc-1&notify=false`,
      "POST /api/v1/users/invite",
    ]);
    expect(calls[1]?.body).toEqual({ account_id: "acc-1", provider_id: CLASSIC_ID });

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.providerId).toBe(CLASSIC_ID);
    expect(enrollment?.providerIdResolvedAt).toBeTypeOf("number");
    expect(enrollment?.state).toBe("invite_sent");
    expect(enrollment?.invitationId).toBe("7506655919657693184");

    const events = await t.run((ctx) => ctx.db.query("actionEvents").collect());
    const invite = events.find((e) => e._id === r.eventId);
    expect(invite?.outcome).toBe("sent");
    expect(invite?.targetProviderId).toBe(CLASSIC_ID);
    const views = events.filter((e) => e.actionType === "profile_view");
    expect(views).toHaveLength(1);
    expect(views[0]).toMatchObject({ source: "machine", cost: 1, outcome: "sent", actionKey: r.actionKey, targetProviderId: CLASSIC_ID });
    expect(views[0]?.resolvedAt).toBeTypeOf("number");
    expect(views[0]?.completedAt).toBeTypeOf("number");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();
  }, 20_000);

  test("a vanity slug (the one live row that has one) resolves the same way", async () => {
    const t = newT();
    const slug = "joseph-test-5a4a8b";
    const { seatId, enrollmentId } = await seed(t, { enrollment: { publicIdentifier: slug, profileUrl: `https://www.linkedin.com/in/${slug}` } });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    fake.enqueue("profile_classic.json");
    fake.enqueue("invite_ok_no_note.json");
    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    const calls = unipileCalls();
    expect(calls[0]?.path).toBe(`/api/v1/users/${slug}?account_id=acc-1&notify=false`);
    expect(calls[1]?.body).toEqual({ account_id: "acc-1", provider_id: CLASSIC_ID });
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_sent");
  }, 20_000);

  test("a profile fetch that hands back a Sales Navigator id never invites: the invite is recorded failed (nothing sent), the row is parked needs_human, the lane is freed, the view is still charged", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t);
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    fake.enqueue("profile_sales_nav_echo.json");
    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    expect(unipileCalls().map((c) => c.method)).toEqual(["GET"]);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.providerId).toBeUndefined();
    expect(enrollment?.state).toBe("needs_human");
    expect(enrollment?.nextDueAt).toBeUndefined();

    const events = await t.run((ctx) => ctx.db.query("actionEvents").collect());
    expect(events.find((e) => e._id === r.eventId)?.outcome).toBe("failed");
    expect(events.filter((e) => e.actionType === "profile_view")).toHaveLength(1);

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("needs_human");
    expect(outbox?.reason).toBe("sequence:no_provider_id");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();

    assertLedgerLawful(await t.run((ctx) => ctx.db.query("runs").collect()));
  }, 20_000);

  test("a 404 on the profile fetch parks the row needs_human and never terminates the lead as unreachable", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t);
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    fake.enqueue("profile_recipient_a_404.json");
    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    expect(unipileCalls().map((c) => c.method)).toEqual(["GET"]);
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("needs_human");
    expect(enrollment?.terminalOutcome).toBeUndefined();
    assertLedgerLawful(await t.run((ctx) => ctx.db.query("runs").collect()));
  }, 20_000);

  test("under dry run nothing reaches Unipile at all: no profile fetch, no view charged, the row goes back to planned", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t, { control: { dryRun: true } });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    expect(unipileCalls()).toEqual([]);
    const events = await t.run((ctx) => ctx.db.query("actionEvents").collect());
    expect(events.filter((e) => e.actionType === "profile_view")).toHaveLength(0);
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("planned");
  }, 20_000);

  test("an enrollment that already has a providerId sends the invite with it and makes no profile fetch", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t, { enrollment: { providerId: CLASSIC_ID } });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    fake.enqueue("invite_ok_no_note.json");
    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    expect(unipileCalls().map((c) => c.method)).toEqual(["POST"]);
    expect(unipileCalls()[0]?.body).toEqual({ account_id: "acc-1", provider_id: CLASSIC_ID });
  }, 20_000);
});

// ===========================================================================
// (b) the m-step delays
// ===========================================================================

describe("(b) the m-step delays on the live campaign shape [invite 0, m1 3, m2 0]", () => {
  test("m1 is due on the accept itself, not 3 business days later (tick recovery scan reserves it at once)", async () => {
    const t = newT();
    const now = Date.now();
    // A fresh accept: detect.ts writes connected + acceptDetectedAt and leaves
    // nextDueAt unset for the tick's recovery scan to compute.
    const { slotId, enrollmentId } = await seed(t, {
      enrollment: { state: "connected", providerId: CLASSIC_ID, invitationId: "inv-1", inviteSentAt: now - DAY, acceptDetectedAt: now, nextStepId: undefined, nextDueAt: undefined },
    });

    const result = await runSlot(t, slotId);
    expect(result.stop).toBeNull();
    expect(result.reserved).toBe(true);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.nextStepId).toBe("m1");
    expect(enrollment?.nextDueAt).toBe(now);
    expect(enrollment?.state).toBe("m1_sending");
  });

  test("m2 is due 3 business days after m1 (Tue 15:00 -> Fri 15:00 New York), not in the same minute", async () => {
    const t = newT();
    const now = Date.now();
    const { seatId, enrollmentId } = await seed(t, {
      enrollment: { state: "connected", providerId: CLASSIC_ID, invitationId: "inv-1", inviteSentAt: now - 2 * DAY, acceptDetectedAt: now - HOUR, nextStepId: "m1", nextDueAt: now - 1000 },
    });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "m1", actionType: "message" });

    await t.mutation(RECORD_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence, outcome: "sent", externalId: "msg-m1", chatId: "chat-1" });

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("m1_sent");
    expect(enrollment?.m1SentAt).toBe(now);
    expect(enrollment?.nextStepId).toBe("m2");
    expect(enrollment?.nextDueAt).toBe(FRIDAY_SAME_TIME);
  });
});

// ===========================================================================
// (c) review 2026-10-09: messages before invites, orders due at once, the
//     last message, a lane taken over mid-fetch. Each test fails on the code
//     before the fix.
// ===========================================================================

const ORDERS_CREATE_REF = makeFunctionReference<"mutation", { order: Record<string, unknown>; now: number }, { outcome: string; enrollmentId: string | null }>(
  "orders:create",
);

/** One more planned invite on the seat's live campaign, its own person. */
async function seedInvite(t: T, seatId: Id<"seats">, i: number, nextDueAt: number): Promise<Id<"enrollments">> {
  const now = Date.now();
  await t.run((ctx) =>
    ctx.db.insert("suppressions", { personId: `person-${i}`, state: "clear", reasons: [], observedAt: now, source: "engine_refresh", localHold: false, updatedAt: now }),
  );
  return await t.run((ctx) =>
    ctx.db.insert(
      "enrollments",
      enrollmentDoc(seatId, {
        enrollmentId: `li-sales-l4-luka-no-note#person-${i}`,
        orderKey: `order-${i}`,
        personId: `person-${i}`,
        attioRecordId: `attio-${i}`,
        nextDueAt,
        orderAcceptedAt: nextDueAt,
      }),
    ),
  );
}

describe("(c) review 2026-10-09", () => {
  test("messages first: 3 older due invites plus 1 fresh accept, the slot reserves message 1 (it used to take the oldest invite)", async () => {
    const t = newT();
    const now = Date.now();
    const { seatId, slotId, enrollmentId } = await seed(t, {
      enrollment: { state: "connected", providerId: CLASSIC_ID, invitationId: "inv-1", inviteSentAt: now - DAY, acceptDetectedAt: now, nextStepId: undefined, nextDueAt: undefined },
    });
    const invites = [];
    for (let i = 2; i <= 4; i++) invites.push(await seedInvite(t, seatId, i, now - 10 * DAY + i));

    const result = await runSlot(t, slotId);
    expect(result.reserved).toBe(true);
    const accepted = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(accepted?.state).toBe("m1_sending");
    for (const id of invites) expect((await t.run((ctx) => ctx.db.get("enrollments", id)))?.state).toBe("planned");
  });

  test("messages first: a due message 2 behind 51 older due invites (past the 50-row scan) is still read and reserved", async () => {
    const t = newT();
    const now = Date.now();
    const { seatId, slotId, enrollmentId } = await seed(t, {
      enrollment: {
        state: "m1_sent",
        providerId: CLASSIC_ID,
        invitationId: "inv-1",
        inviteSentAt: now - 6 * DAY,
        acceptDetectedAt: now - 5 * DAY,
        m1SentAt: now - 4 * DAY,
        m1MessageId: "msg-m1",
        chatId: "chat-1",
        nextStepId: "m2",
        nextDueAt: now - 1000,
      },
    });
    for (let i = 2; i <= 52; i++) await seedInvite(t, seatId, i, now - 20 * DAY + i);

    const result = await runSlot(t, slotId);
    expect(result.reserved).toBe(true);
    expect((await t.run((ctx) => ctx.db.get("enrollments", enrollmentId)))?.state).toBe("m2_sending");
  });

  test("orders are due at once: 26 orders on one seat never hide the other seat's own order (the recovery scan read 25 rows across both seats)", async () => {
    const t = newT();
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("control", { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: now } as any));
    const seatA: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc({ seatId: "seat-a", unipileAccountId: "acc-a" })));
    const seatB: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc({ seatId: "seat-b", unipileAccountId: "acc-b" })));
    await t.run((ctx) => ctx.db.insert("campaigns", { ...campaignDoc(seatA), campaignId: "camp-a" }));
    await t.run((ctx) => ctx.db.insert("campaigns", { ...campaignDoc(seatB), campaignId: "camp-b" }));
    const order = (seat: string, campaignId: string, person: string) => ({
      orderKey: `order-${person}`,
      orderImmutableHash: `hash-${person}`,
      campaignId,
      personId: person,
      seatId: seat,
      attioRecordId: `attio-${person}`,
      publicIdentifier: SALES_NAV_ID,
      profileUrl: `https://www.linkedin.com/in/${person}`,
      steps: [
        { stepId: "invite", text: "", bodyHash: "hash-invite" },
        { stepId: "m1", text: "Hello.", bodyHash: "hash-m1" },
        { stepId: "m2", text: "Following up.", bodyHash: "hash-m2" },
      ],
      noteRequiresHook: false,
      variantIndex: 0,
      recipientTimezone: "America/New_York",
      recipientTzSource: "state",
      recipientState: "NY",
      campaignWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
      orderedAt: now,
    });
    const people = [...Array.from({ length: 26 }, (_, i) => ["seat-a", "camp-a", `a${i + 1}`]), ["seat-b", "camp-b", "b1"]];
    for (const [seat, campaignId, person] of people) {
      await t.run((ctx) =>
        ctx.db.insert("suppressions", { personId: person, state: "clear", reasons: [], observedAt: now, source: "engine_refresh", localHold: false, updatedAt: now }),
      );
      const created = await t.mutation(ORDERS_CREATE_REF, { order: order(seat, campaignId, person), now });
      expect(created.outcome).toBe("created");
    }
    const b1 = await t.run((ctx) => ctx.db.query("enrollments").withIndex("by_orderKey", (q) => q.eq("orderKey", "order-b1")).unique());
    expect(b1?.nextDueAt).toBe(now);

    const planId = await t.run((ctx) =>
      ctx.db.insert("dayPlans", {
        seatId: seatB,
        localDate: "2026-09-15",
        revision: 0,
        drawnCap: 16,
        windowOpen: "2026-09-15T00:00:00.000Z",
        windowClose: "2026-09-15T23:59:00.000Z",
        windowBasis: "test",
        randomSeed: "seed-b",
        drawnAt: now,
        superseded: false,
        expiresAt: now + 90 * DAY,
      } as any),
    );
    const slotId = await t.run((ctx) => ctx.db.insert("slots", { planId, seatId: seatB, index: 0, at: now, state: "open", expiresAt: now + 90 * DAY } as any));

    const result = await runSlot(t, slotId);
    expect(result.stop).toBeNull();
    expect(result.reserved).toBe(true);
    expect((await t.run((ctx) => ctx.db.get("enrollments", b1!._id)))?.state).toBe("invite_sending");
  });

  test("the last message (m2 on [invite, m1, m2]) records cleanly: m2_sent, nothing more scheduled, the lane freed (recording it used to throw 'has no step m3' and roll back)", async () => {
    const t = newT();
    const now = Date.now();
    const { seatId, enrollmentId } = await seed(t, {
      enrollment: {
        state: "m1_sent",
        providerId: CLASSIC_ID,
        invitationId: "inv-1",
        inviteSentAt: now - 6 * DAY,
        acceptDetectedAt: now - 5 * DAY,
        m1SentAt: now - 4 * DAY,
        chatId: "chat-1",
        nextStepId: "m2",
        nextDueAt: now - 1000,
      },
    });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "m1", actionType: "message" });
    // `reserve` only knows invite/m1: turn this attempt into the m2 send.
    await t.run(async (ctx) => {
      const outbox = (await ctx.db.query("outbox").first())!;
      await ctx.db.patch("outbox", outbox._id, { stepId: "m2", actionKey: "li-sales-l4-luka-no-note#person-1#m2" });
      await ctx.db.patch("actionEvents", r.eventId, { actionKey: "li-sales-l4-luka-no-note#person-1#m2" });
      await ctx.db.patch("seats", seatId, { activeAttemptActionKey: "li-sales-l4-luka-no-note#person-1#m2" });
      await ctx.db.patch("enrollments", enrollmentId, { state: "m2_sending" });
    });

    const recorded = await t.mutation(RECORD_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence, outcome: "sent", externalId: "msg-m2", chatId: "chat-1" });
    expect(recorded.applied).toBe(true);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("m2_sent");
    expect(enrollment?.m2SentAt).toBe(now);
    expect(enrollment?.nextStepId).toBeUndefined();
    expect(enrollment?.nextDueAt).toBeUndefined();
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.activeAttemptId).toBeUndefined();
  });

  test("a lane taken over during the invite's profile fetch: no invite, and the attempt is closed as not sent (event failed, outbox released), never left reserved/sending", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t);
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    fake.enqueue("profile_classic.json");
    fake.enqueue("invite_ok_no_note.json");
    const inner = fake.fetch;
    vi.stubGlobal("fetch", (async (input: Parameters<typeof fetch>[0], init?: Parameters<typeof fetch>[1]) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.includes("/api/v1/users/") && (init?.method ?? "GET") === "GET") {
        // A human / the reconciler takes the seat's lane while the fetch is out.
        await t.run((ctx) => ctx.db.patch("seats", seatId, { activeAttemptId: "taken-over#9" }));
      }
      return inner(input, init);
    }) as typeof fetch);

    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    expect(unipileCalls().map((c) => c.method)).toEqual(["GET"]);
    const event = await t.run((ctx) => ctx.db.get("actionEvents", r.eventId));
    expect(event?.outcome).toBe("failed");
    expect(event?.resolvedAt).toBeTypeOf("number");
    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("released");
    expect(outbox?.reason).toBe("send:begin_refused");
    // A retired attempt never touches the lane it lost.
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.activeAttemptId).toBe("taken-over#9");
    assertLedgerLawful(await t.run((ctx) => ctx.db.query("runs").collect()));
  }, 20_000);
});

// ===========================================================================
// (d) 2026-10-23: a certainly-not-sent, closed failure ends the outbox row
//     `failed`, not `needs_human` (two cannot_invite_attendee invites posted
//     row_needs_human to #alerts every 30 minutes for a day).
// ===========================================================================

describe("(d) record() closes a certainly-not-sent failure as failed", () => {
  test("cannot_invite_attendee: outbox failed, enrollment unreachable", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t, { enrollment: { providerId: CLASSIC_ID } });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    await t.mutation(RECORD_REF, {
      eventId: r.eventId, attemptId: r.attemptId, fence: r.fence, outcome: "failed",
      errorType: "invalid_target", reason: "sequence:unreachable", disposition: "terminate", delivered: "no",
    });

    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox.map((o) => o.state)).toEqual(["failed"]);
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("unreachable");
  });

  test("a halt_seat failure still parks the outbox row at needs_human", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seed(t, { enrollment: { providerId: CLASSIC_ID } });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite" });

    await t.mutation(RECORD_REF, {
      eventId: r.eventId, attemptId: r.attemptId, fence: r.fence, outcome: "failed",
      errorType: "checkpoint", reason: "send:checkpoint", disposition: "halt_seat", delivered: "no",
    });

    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox.map((o) => o.state)).toEqual(["needs_human"]);
  });
});
