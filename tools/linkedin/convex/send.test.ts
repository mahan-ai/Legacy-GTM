// send.test.ts — WPU4 unit U4, send.ts's own suite: the six-step write path
// (reserve done by hand here, jitter, suppression refresh, beginSend, the
// one fetch, fenced record). convexTest + real fixtures via FakeUnipile
// (`./fakeUnipile`, over `fixtures/unipile/fake/`). No test drains the
// scheduled chain to reach `send.run` — each one reserves a fixture by
// hand (as `tick.runSlot` would have) and calls `send.run`/`beginSend`/
// `record` directly by wire-name reference, which is what lets the G10
// clock test advance `Date.now()` BETWEEN the reserve and `beginSend`.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { FakeUnipile, type FixtureTable } from "./fakeUnipile";
import { env } from "./_generated/server";
import { mayArmRetry } from "./sequence";

const RAW_FIXTURES = import.meta.glob("../fixtures/unipile/fake/*.json", { eager: true }) as unknown as FixtureTable;

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;

const RUN_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; attemptId: string; fence: number }, null>("send:run");
const BEGIN_SEND_REF = makeFunctionReference<
  "mutation",
  { eventId: Id<"actionEvents">; attemptId: string; fence: number },
  { authorized: boolean; reason: string | null; detail: string | null; dryRun: boolean }
>("send:beginSend");
const RECORD_REF = makeFunctionReference<"mutation", Record<string, unknown>, { applied: boolean; mode: string; laneCleared: boolean; enrollmentAdvanced: boolean; stop: string | null }>(
  "send:record",
);
const SWEEP_REF = makeFunctionReference<"mutation", { limit?: number }, { swept: number }>("send:sweepMaybeSent");

// ---------------------------------------------------------------------------
// Fixtures (same house style as tick.test.ts)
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
    timezone: "America/New_York",
    activeDays: [0, 1, 2, 3, 4, 5, 6],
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

function campaignDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    campaignId: "camp-1",
    name: "Campaign One",
    channel: "linkedin",
    seatId,
    live: true,
    status: "active",
    sendWindow: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "tab" },
    steps: [
      { stepId: "m1", delayAfterDays: 3 },
      { stepId: "m2", delayAfterDays: 3 },
      { stepId: "m3", delayAfterDays: 4 },
    ],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: Date.now(),
    updatedBy: "test",
    ...overrides,
  } as any;
}

function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "invite_sending",
    stateSince: now,
    updatedAt: now,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    providerId: "ACoAABproviderId1234567",
    steps: [{ stepId: "invite", text: "", bodyHash: "hash-invite" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: now - 2000,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
    campaignWindowAtOrder: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "default" },
    attempts: {},
    verifyAttempts: 0,
    ...overrides,
  } as any;
}

async function seedGlobalControl(t: T, overrides: Record<string, unknown> = {}) {
  await t.run((ctx) => ctx.db.insert("control", { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: Date.now(), ...overrides }));
}

async function seedSuppressionClear(t: T, personId: string) {
  await t.run((ctx) =>
    ctx.db.insert("suppressions", {
      personId,
      state: "clear",
      reasons: [],
      observedAt: Date.now(),
      source: "engine_refresh",
      localHold: false,
      updatedAt: Date.now(),
    }),
  );
}

/** Reserves exactly what `tick.runSlot`'s step 9 would have, by hand — the
 * fenced attemptId, the `reserved` actionEvents row, the `claimed` outbox
 * row, the seat's activeAttempt* fields, and the enrollment's `*_sending`
 * state — so this file can drive `send.ts` in isolation, per its own header
 * comment. */
async function reserve(
  t: T,
  input: { seatId: Id<"seats">; enrollmentId: Id<"enrollments">; stepId: string; actionType: string; now: number },
): Promise<{ eventId: Id<"actionEvents">; attemptId: string; fence: number; actionKey: string }> {
  return await t.run(async (ctx) => {
    const seat = (await ctx.db.get("seats", input.seatId))!;
    const enrollment = (await ctx.db.get("enrollments", input.enrollmentId))!;
    const fence = seat.fence + 1;
    const actionKey = `${enrollment.campaignId}#${enrollment.personId}#${input.stepId}`;
    const attemptId = `${actionKey}#${fence}#${input.now}`;

    const eventId = await ctx.db.insert("actionEvents", {
      seatId: input.seatId,
      actionType: input.actionType,
      reservedAt: input.now,
      chargeAt: input.now,
      chargeBasis: "reserved",
      attemptId,
      source: "machine",
      cost: 1,
      outcome: "reserved",
      actionKey,
      fence,
      targetProviderId: enrollment.providerId,
    });
    await ctx.db.insert("outbox", {
      actionKey,
      seatId: input.seatId,
      actionType: input.actionType,
      stepId: input.stepId,
      state: "claimed",
      attemptId,
      fence,
      claimedAt: input.now,
      retriesUsed: 0,
      noRetry: false,
      attemptHistory: [],
      bodyHash: "hash-invite",
    });
    await ctx.db.patch("seats", input.seatId, {
      activeAttemptId: attemptId,
      activeAttemptEventId: eventId,
      activeAttemptActionKey: actionKey,
      activeAttemptStartedAt: input.now,
      activeAttemptState: "in_flight",
      attemptsStarted: seat.attemptsStarted + 1,
      lastReserveAt: input.now,
      fence,
      updatedAt: input.now,
    });
    return { eventId, attemptId, fence, actionKey };
  });
}

async function seedBase(
  t: T,
  opts: { seatOverrides?: Record<string, unknown>; enrollmentOverrides?: Record<string, unknown>; controlOverrides?: Record<string, unknown> } = {},
) {
  await seedGlobalControl(t, opts.controlOverrides);
  const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc(opts.seatOverrides)));
  await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
  await seedSuppressionClear(t, "person-1");
  const enrollmentId: Id<"enrollments"> = await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, opts.enrollmentOverrides)));
  return { seatId, enrollmentId };
}

let fake: FakeUnipile;

beforeEach(() => {
  // `env` is `process.env` under `_generated/server.ts` (typed readonly);
  // `Object.assign` sets it at runtime without fighting that typing or
  // needing `@types/node` in this package's tsconfig.
  Object.assign(env, { UNIPILE_DSN: "https://fake.unipile.test", UNIPILE_API_KEY: "test-key", ATTIO_API_KEY: "test-attio-key" });
  fake = new FakeUnipile(RAW_FIXTURES);
  vi.stubGlobal("fetch", fake.fetch);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("send.beginSend", () => {
  test("F2: a pause landing between the reservation and the jitter makes beginSend refuse with send:begin_refused, and releases the claim cleanly", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    // The pause lands AFTER the reserve, before beginSend re-checks.
    await t.run(async (ctx) => {
      const row = (await ctx.db.query("control").withIndex("by_scope", (q) => q.eq("scope", "global")).unique())!;
      await ctx.db.patch("control", row._id, { paused: true });
    });

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    expect(gate.authorized).toBe(false);
    expect(gate.reason).toBe("send:begin_refused");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("released");
    expect(outbox?.reason).toBe("send:begin_refused");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("planned");
  });

  test("F2: a reply landing between the reservation and beginSend stops the send WITHOUT resurrecting the enrollment's replied state", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    // The reply lands strictly BETWEEN the reservation and beginSend's own
    // re-check — evaluateStopRules' rule 5 must catch it (sequence:replied)
    // and beginSend must refuse, but the row it releases must NOT be
    // stomped back to "planned": a reply already ended this sequence and
    // that decision outranks the release.
    await t.run((ctx) => ctx.db.patch("enrollments", enrollmentId, { state: "replied", replyDetectedAt: now + 1 }));

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    expect(gate.authorized).toBe(false);
    expect(gate.detail).toBe("sequence:replied");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("released");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied"); // never resurrected to "planned"
  });

  test("G10 THE CLOCK TEST: reserve at T, cross the recipient's window close by T+20min, invoke send.run directly, and the row is late — never re-anchored", async () => {
    vi.useFakeTimers();
    const t = newT();
    // A campaign window open only 00:00-00:10 UTC-local (recipient tz UTC)
    // so 20 minutes later is provably closed.
    const { seatId, enrollmentId } = await seedBase(t, {
      seatOverrides: { timezone: "America/New_York", activeDays: [0, 1, 2, 3, 4, 5, 6] },
    });
    await t.run(async (ctx) => {
      const campaign = (await ctx.db.query("campaigns").first())!;
      await ctx.db.patch("campaigns", campaign._id, {
        sendWindow: { startLocal: "00:00", endLocal: "00:10", days: [0, 1, 2, 3, 4, 5, 6], source: "tab" },
      });
      const enrollment = (await ctx.db.get("enrollments", enrollmentId))!;
      await ctx.db.patch("enrollments", enrollment._id, { recipientTimezone: "UTC" });
    });

    const T = Date.parse("2026-09-21T00:05:00.000Z"); // inside the 00:00-00:10 window
    vi.setSystemTime(T);
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now: T });

    // Advance the clock by 20 minutes WHILE `run()` is in flight — its own
    // 400-1500ms jitter is a real `setTimeout` under fake timers, so this
    // single advance both clears that wait and lands the system clock past
    // the window close, all inside the gap between the reserve and
    // `beginSend`'s own re-check.
    const runPromise = t.action(RUN_REF, { eventId, attemptId, fence });
    await vi.advanceTimersByTimeAsync(20 * 60_000 + 2000);
    await runPromise;

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("failed");
    expect(event?.chargeAt).toBe(T); // late, never re-anchored
    expect(event?.chargeBasis).toBe("reserved");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("released");
    expect(outbox?.reason).toBe("send:begin_refused");
  });

  test("dry run: beginSend refuses non-destructively, record writes outcome dry_run, and NO fetch happens", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t, { controlOverrides: { dryRun: true } });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    expect(gate.authorized).toBe(false);
    expect(gate.dryRun).toBe(true);

    // Non-destructive: the claim is still standing.
    const outboxBefore = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outboxBefore?.state).toBe("claimed");

    await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "dry_run" });

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("dry_run");
    expect(event?.resolvedAt).toBeDefined();

    expect(fake.calls.length).toBe(0);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined(); // record() clears the lane on dry_run

    // review finding "a dry run is recorded as a real send": the step must
    // NOT be permanently burned — outbox is released (never "sent"), and
    // the enrollment reverts to its pre-send state so a real attempt can
    // still happen once dry run is off.
    const outboxAfter = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outboxAfter?.state).toBe("released");
    expect(outboxAfter?.disposition).toBe("retry_once");
    expect(outboxAfter?.retriesUsed).toBe(0);
    expect(outboxAfter?.noRetry).toBe(false);
    expect(outboxAfter?.sentAt).toBeUndefined();
    expect(outboxAfter?.providerId).toBeUndefined();

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("planned"); // reverted, never invite_sent
  });

  test("a dry run never spends the real retry budget: the outbox row released by record() re-arms for a genuine next attempt", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t, { controlOverrides: { dryRun: true } });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "dry_run" });

    const outbox = (await t.run((ctx) => ctx.db.query("outbox").first()))!;
    expect(mayArmRetry(outbox)).toEqual({ armed: true, reason: "outbox:retry_armed" });
  });
});

describe("send.record", () => {
  test("round two F9: a second call, and a call carrying a stale fence, write nothing", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    const first = await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "sent", externalId: "inv-abc" });
    expect(first.mode).toBe("current");

    const second = await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "sent", externalId: "inv-should-not-apply" });
    expect(second.mode).toBe("noop");
    expect(second.applied).toBe(false);

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.externalId).toBe("inv-abc"); // unchanged by the noop

    // A stale-fence call against a FRESH reserve (new attemptId/fence) also
    // writes nothing when it names the OLD fence.
    const { eventId: eventId2, attemptId: attemptId2 } = await reserve(t, {
      seatId,
      enrollmentId,
      stepId: "m1",
      actionType: "message",
      now: now + 1000,
    });
    const stale = await t.mutation(RECORD_REF, { eventId: eventId2, attemptId: attemptId2, fence: fence /* the OLD fence */, outcome: "sent" });
    expect(stale.mode).toBe("noop");
  });

  test("round two F9: a call carrying a RETIRED attempt id writes the fact and never the lane, the enrollment, or nextDueAt", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    // The seat's lane moves on to a DIFFERENT attempt before this call
    // arrives — late positive evidence for the retired one.
    await t.run((ctx) => ctx.db.patch("seats", seatId, { activeAttemptId: "someone-elses-attempt" }));

    const result = await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "sent", externalId: "inv-late" });
    expect(result.mode).toBe("retired");
    expect(result.laneCleared).toBe(false);
    expect(result.enrollmentAdvanced).toBe(false);

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("sent");
    expect(event?.externalId).toBe("inv-late");
    expect(event?.resolvedAt).toBeDefined();

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe("someone-elses-attempt"); // untouched

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_sending"); // never advanced
    expect(enrollment?.nextDueAt).toBeUndefined();
  });

  test("F2: record on an attempt that already sent still writes its outcome and does not advance a sequence a reply already stopped", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    // A reply lands after the fetch, before record — the enrollment is
    // already terminal by the time record() runs.
    await t.run((ctx) => ctx.db.patch("enrollments", enrollmentId, { state: "replied", replyDetectedAt: now + 1 }));

    const result = await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "sent", externalId: "inv-xyz" });
    expect(result.applied).toBe(true);
    expect(result.mode).toBe("current");
    expect(result.enrollmentAdvanced).toBe(false); // sequence.transition("replied", {kind:"sent",...}) returns null

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("sent");
    expect(event?.externalId).toBe("inv-xyz");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied"); // untouched — never resurrected
  });

  test("round two F4: charges the rolling window from the ACTUAL send time (begin_send's commit instant), forward only, never back to the reservation", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const T = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now: T });

    const laterCommit = T + 20 * 60_000;
    await t.run((ctx) => ctx.db.patch("actionEvents", eventId, { chargeAt: laterCommit, chargeBasis: "begin_send" }));

    await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "sent", externalId: "inv-1" });

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.chargeAt).toBe(laterCommit); // stays at begin_send's commit instant, not T
    expect(event?.chargeBasis).toBe("begin_send");
  });

  test("an unresolved reserved row never ages out: 8 days old, it still counts (no resolvedAt)", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const eightDaysAgo = Date.now() - 8 * DAY;
    const { eventId } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now: eightDaysAgo });

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("reserved");
    expect(event?.resolvedAt).toBeUndefined();
    // pacing.ts's own inRollingWindow() treats an unresolved row as ALWAYS
    // in-window regardless of chargeAt age — asserted directly here since
    // this file does not import pacing.ts's internals.
    const { isUnresolved } = await import("./pacing");
    expect(isUnresolved({ eventId: String(eventId), actionType: "invite", source: "machine", cost: 1, outcome: "reserved", chargeAt: event!.chargeAt, completedAt: null })).toBe(true);
  });
});

describe("send.sweepMaybeSent", () => {
  test("a sending row older than the sweep age moves to needs_human, the event becomes indeterminate with resolvedAt still absent, and the seat's lane is untouched", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    const staleSendingAt = now - 32 * 60_000; // past CALL_TIMEOUT_MS + 60s
    await t.run((ctx) => ctx.db.query("outbox").first().then((row) => ctx.db.patch("outbox", row!._id, { state: "sending", sendingAt: staleSendingAt })));

    const result = await t.mutation(SWEEP_REF, {});
    expect(result.swept).toBe(1);

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("needs_human");

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("indeterminate");
    expect(event?.resolvedAt).toBeUndefined(); // charge stays pinned

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe(attemptId); // the sweep never frees the lane
  });
});

describe("send.run end to end", () => {
  test("a successful invite: one fetch, outbox sent, enrollment invite_sent, the lane cleared", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    fake.enqueue("invite_ok_no_note.json");

    await t.action(RUN_REF, { eventId, attemptId, fence });

    expect(fake.calls).toHaveLength(1);

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("sent");
    expect(event?.externalId).toBe("7506655919657693184");
    expect(event?.chargeBasis).toBe("begin_send");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("sent");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_sent");
    expect(enrollment?.invitationId).toBe("7506655919657693184");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();
    expect(seat?.lastWriteAt).toBeDefined();
  }, 20_000);

  test("a timeout (504) records indeterminate, goes to needs_human, and leaves the seat blocked (no lane clear)", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    fake.enqueue("gateway_request_timeout.json");

    await t.action(RUN_REF, { eventId, attemptId, fence });

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("indeterminate");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("needs_human");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe(attemptId); // still blocked
    expect(seat?.activeAttemptState).toBe("uncertain");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_indeterminate");
  }, 20_000);
});
