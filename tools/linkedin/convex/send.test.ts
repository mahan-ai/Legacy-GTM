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
import { FakeUnipile, type FixtureFile, type FixtureTable } from "./fakeUnipile";
import { env } from "./_generated/server";
import { mayArmRetry } from "./sequence";
import { stageForReason } from "./send";
import { REASONS } from "./reasons";
import { reconcilePass } from "./reconcile";

const RAW_FIXTURES = import.meta.glob("../fixtures/unipile/fake/*.json", { eager: true }) as unknown as FixtureTable;

const modules = import.meta.glob("./**/*.*s");

// Every `newT()` instance is tracked so `afterEach` (below) can drain its
// scheduled functions before the next test's `beforeEach` reassigns the
// global `fetch` stub. WPU4f CHANGE 3 (`record` writing its own
// record-stage row) added one more `await` after `record`'s existing
// `ctx.scheduler.runAfter(0, ATTIO_MIRROR, …)` call — enough extra latency,
// observed directly (not guessed), for a PRIOR test's own real-timer-fired
// `attio:mirror` job to land during THIS test's window instead of its own:
// `fake.fetch` records every call unconditionally regardless of host
// (fakeUnipile.ts's own `this.calls.push` runs before any queue/route
// check) and its FIFO queue is shared across every URL, so a leaked
// `attio:mirror` call silently consumes the fixture a later test enqueued
// for its own Unipile call. Draining here, before the next test's
// `beforeEach` runs, is the fix — never letting a scheduled job survive
// past the test that scheduled it, rather than reordering CHANGE 3's own
// mandated placement (immediately before `record`'s three exit points) to
// dodge a race that was already latent.
function makeT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof makeT>;

const activeTs: T[] = [];
function newT(): T {
  const t = makeT();
  activeTs.push(t);
  return t;
}

const DAY = 86_400_000;

// Every default fixture's seat AND recipient run on America/New_York
// (`seatDoc`/`enrollmentDoc` below), and `beginSend`/`send.run` read
// `Date.now()` directly (send.ts) rather than taking `now` as an argument.
// `sequence.sendableNow` intersects that instant against SEAT_SANITY
// (timezones.ts: 07:00-23:00 SEAT-local, not the wide 00:00-23:59 campaign
// window the fixtures set) — so a real run at, say, 09:00 Asia/Dubai lands
// at 01:00 America/New_York, outside that range, and flips these tests to
// govern:no_window_today/select:nothing_due depending only on the machine's
// wall-clock time of day. Freeze to a fixed instant inside every fixture's
// window instead: Tuesday 15:00 America/New_York (EDT). Only `Date` is
// faked — `setTimeout` stays real so the genuine 400-1500ms send jitter
// (G10's own comment above) still ticks on the real clock. Also chosen
// comfortably (5 days) BEFORE G10's own local `T` ("2026-09-21T00:05:00Z"):
// G10's `seedBase` seeds suppression's `observedAt` off THIS instant before
// G10 sets its own later system time, and control.ts's SUPPRESSION_MAX_AGE_MS
// (15 min) needs that seed to read as stale once G10 checks it again at
// T+20min — otherwise rule 11 (the window check) is reached with G10's own
// `recipientTimezone: "UTC"`, which is not a valid IANA zone and throws.
const FIXED_NOW = Date.parse("2026-09-15T19:00:00.000Z"); // Tue 15:00 America/New_York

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
// tick.ts's own reserve entry point, by wire name for the same reason every
// other reference in this file is (`_generated/api.d.ts` has no `tick` entry
// yet). Used by the gate-condition-3 test below to prove the half that until
// now only lived in tick.test.ts F1 — that a lane left set by an UNKNOWN
// delivery is what refuses the NEXT reserve — driven from a real
// `record({delivered:"unknown"})` rather than a hand-set `activeAttemptId`.
const RUN_SLOT_REF = makeFunctionReference<
  "mutation",
  { slotId: Id<"slots"> },
  { reserved: boolean; eventId: Id<"actionEvents"> | null; attemptId: string | null; stop: string | null; held: number }
>("tick:runSlot");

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

/** The two rows `tick.runSlot` needs to be callable at all — copied from
 * tick.test.ts's own fixtures, since the gate-condition-3 test below drives
 * the real reserve path rather than asserting on the seat document alone. */
function dayPlanDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    localDate: "2026-09-18",
    revision: 0,
    drawnCap: 16,
    windowOpen: "2026-09-18T00:00:00.000Z",
    windowClose: "2026-09-18T23:59:00.000Z",
    windowBasis: "test",
    randomSeed: "seed-1",
    drawnAt: now,
    superseded: false,
    expiresAt: now + 90 * DAY,
    ...overrides,
  } as any;
}

function slotDoc(planId: unknown, seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    planId,
    seatId,
    index: 0,
    at: now,
    state: "open",
    expiresAt: now + 90 * DAY,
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
    const outboxId = await ctx.db.insert("outbox", {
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
      activeAttemptOutboxId: outboxId,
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
  // Freeze the clock BEFORE anything else runs — every fixture builder
  // below (`seatDoc`, `enrollmentDoc`, `dayPlanDoc`, …) calls `Date.now()`
  // at seed time. `toFake: ["Date"]` only replaces `Date`; real timers
  // (`setTimeout`) are untouched, so G10's own fake-timer upgrade and every
  // test's real send jitter keep working exactly as before.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(FIXED_NOW);
  // `env` is `process.env` under `_generated/server.ts` (typed readonly);
  // `Object.assign` sets it at runtime without fighting that typing or
  // needing `@types/node` in this package's tsconfig.
  Object.assign(env, { UNIPILE_DSN: "https://fake.unipile.test", UNIPILE_API_KEY: "test-key", ATTIO_API_KEY: "test-attio-key" });
  fake = new FakeUnipile(RAW_FIXTURES);
  vi.stubGlobal("fetch", fake.fetch);
});

afterEach(async () => {
  // Drain every `t` this test created BEFORE unstubbing `fetch` — see
  // `activeTs`'s own comment above for why a job left running would
  // otherwise fire during the NEXT test, against ITS fetch stub. A no-op
  // "advance timers" callback is correct for the common (real-timer) case;
  // `finishAllScheduledFunctions` falls back to yielding through real
  // timers on its own. Every test in this file now has SOME fake timer
  // installed (this file's own `beforeEach` fakes `Date`; G10 upgrades to
  // faking everything), so `vi.isFakeTimers()` is always true here —
  // `vi.runAllTimers()` is still safe to call when only `Date` is faked: its
  // own fake-timer queue is empty (real `setTimeout` was never hooked), so
  // it no-ops instead of throwing, identical in effect to the old `() => {}`
  // branch.
  const advanceTimers = vi.isFakeTimers() ? vi.runAllTimers : () => {};
  for (const t of activeTs) {
    try {
      await t.finishAllScheduledFunctions(advanceTimers);
    } catch {
      // Best-effort: a scheduled function whose own module doesn't exist
      // yet (alerts.ts, WPU10) already logs and is tolerated everywhere
      // else in this suite — never let draining itself fail a test.
    }
  }
  activeTs.length = 0;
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

  test("review finding 'no reply-state freshness gate at send time': a due m2 with a stale (or missing) replyStateAsOf is refused with sequence:reply_state_stale", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: Date.now() - 10 * 60_000 },
    });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "m2", actionType: "message", now });

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    expect(gate.authorized).toBe(false);
    expect(gate.detail).toBe("sequence:reply_state_stale");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("released");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();
  });

  test("review finding 'no reply-state freshness gate at send time': a due m2 with NO replyStateAsOf at all fails exactly the same way — absent is exactly as stale as too-old", async () => {
    const t2 = newT();
    const { seatId: seatId2, enrollmentId: enrollmentId2 } = await seedBase(t2, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: undefined },
    });
    const { eventId: eventId2, attemptId: attemptId2, fence: fence2 } = await reserve(t2, {
      seatId: seatId2,
      enrollmentId: enrollmentId2,
      stepId: "m2",
      actionType: "message",
      now: Date.now(),
    });
    const gate2 = await t2.mutation(BEGIN_SEND_REF, { eventId: eventId2, attemptId: attemptId2, fence: fence2 });
    expect(gate2.detail).toBe("sequence:reply_state_stale");
  });

  test("review finding 'no reply-state freshness gate at send time': a due m2 with a FRESH replyStateAsOf passes and commits to sending", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: Date.now() - 60_000 },
    });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "m2", actionType: "message", now });

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    expect(gate.authorized).toBe(true);

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("sending");
  });

  test("m1 has no established chat yet and is never gated on replyStateAsOf, even when absent", async () => {
    const t = newT();
    // The default enrollmentDoc fixture (state invite_sending) is for the
    // invite step; drive m1 explicitly instead — "connected", no chatId, no
    // replyStateAsOf, exactly the real shape of a row about to send its
    // first message.
    const { seatId, enrollmentId } = await seedBase(t, {
      enrollmentOverrides: { state: "m1_sending", chatId: undefined, replyStateAsOf: undefined, acceptDetectedAt: Date.now() - DAY },
    });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "m1", actionType: "message", now });

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence });
    expect(gate.authorized).toBe(true);
    expect(gate.detail).not.toBe("sequence:reply_state_stale");
  });

  test("WPU4f CHANGE 2: an attempt/fence mismatch is a lane-ownership fact, not a SEQUENCE_STOPS reason — its run's stage stays \"send\"", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    const gate = await t.mutation(BEGIN_SEND_REF, { eventId, attemptId, fence: fence + 1 });
    expect(gate.authorized).toBe(false);
    expect(gate.reason).toBe("send:begin_refused");
    expect(gate.detail).toBe("attempt_or_fence_mismatch");

    const run = await t.run((ctx) =>
      ctx.db
        .query("runs")
        .filter((q) => q.eq(q.field("runId"), `send:${eventId}:${attemptId}`))
        .unique(),
    );
    expect(run?.kind).toBe("send");
    expect(run?.stages[0]?.name).toBe("send");
    expect(run?.stages[0]?.arrived).toBe(1);
    expect(run?.stages[0]?.passed).toBe(0);
    expect(run?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "send:begin_refused" }]);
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

  test("review finding \"record()'s dry_run branch resurrects a stopped enrollment\": a reply landing mid-flight is never reverted back to a live state", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    // A reply ends the row strictly BETWEEN the reserve and the dry-run
    // record — exactly the race releaseClaim's own comment describes.
    await t.run((ctx) => ctx.db.patch("enrollments", enrollmentId, { state: "replied", replyDetectedAt: now + 1, endedAt: now + 1, stopReason: "sequence:replied" }));

    const result = await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "dry_run" });
    expect(result.enrollmentAdvanced).toBe(false);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied"); // never reverted to "planned"
    expect(enrollment?.endedAt).toBe(now + 1); // terminal bookkeeping intact
  });

  test("review finding \"record()'s halt_seat and needs_human branches overwrite a stopped enrollment's state unguarded\": a reply landing mid-flight survives a halt_seat disposition", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });
    await t.run((ctx) => ctx.db.patch("enrollments", enrollmentId, { state: "replied", replyDetectedAt: now + 1, endedAt: now + 1, stopReason: "sequence:replied" }));

    const result = await t.mutation(RECORD_REF, {
      eventId,
      attemptId,
      fence,
      outcome: "failed",
      disposition: "halt_seat",
      errorType: "checkpoint",
    });
    expect(result.enrollmentAdvanced).toBe(false);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied"); // never "paused_seat_halted"
  });

  test("review finding \"record()'s halt_seat and needs_human branches overwrite a stopped enrollment's state unguarded\": a reply landing mid-flight survives a needs_human disposition", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });
    await t.run((ctx) => ctx.db.patch("enrollments", enrollmentId, { state: "replied", replyDetectedAt: now + 1, endedAt: now + 1, stopReason: "sequence:replied" }));

    const result = await t.mutation(RECORD_REF, {
      eventId,
      attemptId,
      fence,
      outcome: "failed",
      disposition: "needs_human",
      errorType: "internal_error",
    });
    expect(result.enrollmentAdvanced).toBe(false);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied"); // never "needs_human"
  });

  test("review finding \"record() does not itself enforce 'an unknown delivery never clears the lane'\": delivered:\"unknown\" never clears the seat's lane, whatever outcome string the caller used", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    const result = await t.mutation(RECORD_REF, {
      eventId,
      attemptId,
      fence,
      outcome: "failed",
      delivered: "unknown",
      disposition: "needs_human",
      errorType: "internal_error",
    });
    expect(result.mode).toBe("current");
    expect(result.laneCleared).toBe(false);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe(attemptId); // NOT cleared
    expect(seat?.activeAttemptState).toBe("uncertain");

    // gate condition 3's OTHER half (decisions.md 2026-09-18 18:07): an
    // unknown delivery does not merely decline to clear the lane, it parks
    // the row for a human — the outbox row and the enrollment both move to
    // the needs-human side, so nothing automatically retries an ambiguous
    // send (PRD F3).
    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("needs_human");
    expect(outbox?.delivered).toBe("unknown");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_indeterminate");

    // And the still-set lane is what actually refuses the NEXT reserve on
    // this seat. tick.test.ts F1 proves that refusal from a hand-set
    // `activeAttemptId`; this drives it from a real unknown-delivery record,
    // which is the case the gate condition names.
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));
    const next = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(next.reserved).toBe(false);
    expect(next.stop).toBe("govern:seat_locked");

    // Nothing was handed out: the lane still belongs to the uncertain attempt.
    const seatAfter = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seatAfter?.activeAttemptId).toBe(attemptId);
    expect(seatAfter?.activeAttemptState).toBe("uncertain");
  });

  test("review finding \"an indeterminate record sets resolvedAt\": resolvedAt stays absent so the row never ages out of a rolling window", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "indeterminate", errorType: "gateway_request_timeout", delivered: "unknown" });

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("indeterminate");
    expect(event?.resolvedAt).toBeUndefined();

    // The same treatment applies to a "failed" outcome carrying
    // delivered:"unknown" — it is indeterminate in every way that matters,
    // resolvedAt included.
    const { eventId: eventId2, attemptId: attemptId2, fence: fence2 } = await reserve(t, {
      seatId,
      enrollmentId,
      stepId: "m1",
      actionType: "message",
      now: now + 1000,
    });
    await t.mutation(RECORD_REF, { eventId: eventId2, attemptId: attemptId2, fence: fence2, outcome: "failed", delivered: "unknown", disposition: "needs_human" });
    const event2 = await t.run((ctx) => ctx.db.get("actionEvents", eventId2));
    expect(event2?.resolvedAt).toBeUndefined();
  });

  // -------------------------------------------------------------------------
  // WPU4f CHANGE 3: `record` writes its own record-stage ledger row on every
  // applied path — the under-report decisions.md 2026-09-18 19:53 names
  // ("send.record writes no runs row, so post-fetch stops appear as
  // passed"). tools/CLAUDE.md: arrived = passed + stopped, keep the row.
  // -------------------------------------------------------------------------

  test("WPU4f CHANGE 3: a sent outcome writes exactly one record-stage run, passed, balanced, applied", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    await t.mutation(RECORD_REF, { eventId, attemptId, fence, outcome: "sent", externalId: "inv-record-stage" });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const recordRuns = runs.filter((r) => r.kind === "record");
    expect(recordRuns).toHaveLength(1);
    expect(recordRuns[0]?.runId).toBe(`record:${eventId}:${attemptId}`);
    expect(recordRuns[0]?.applied).toBe(true);
    expect(recordRuns[0]?.balanced).toBe(true);
    expect(recordRuns[0]?.stages[0]).toMatchObject({ name: "record", arrived: 1, passed: 1, stops: [] });
  });

  test("WPU4f CHANGE 3: an indeterminate record:maybe_sent outcome writes a record-stage stop on the record stage", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    await t.mutation(RECORD_REF, {
      eventId,
      attemptId,
      fence,
      outcome: "indeterminate",
      delivered: "unknown",
      reason: "record:maybe_sent",
    });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const recordRun = runs.find((r) => r.kind === "record");
    expect(recordRun?.applied).toBe(false);
    expect(recordRun?.stages[0]?.name).toBe("record");
    expect(recordRun?.stages[0]?.arrived).toBe(1);
    expect(recordRun?.stages[0]?.passed).toBe(0);
    expect(recordRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "record:maybe_sent" }]);
  });

  test("WPU4f CHANGE 3: a failed halt_campaign record carrying send:rejected files its record-stage row under stage \"send\"", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    await t.mutation(RECORD_REF, {
      eventId,
      attemptId,
      fence,
      outcome: "failed",
      delivered: "no",
      disposition: "halt_campaign",
      errorType: "content_invalid",
      reason: "send:rejected",
    });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const recordRun = runs.find((r) => r.kind === "record");
    expect(recordRun?.stages[0]?.name).toBe("send");
    expect(recordRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "send:rejected" }]);
  });

  test("WPU4f CHANGE 1: a synthetic non-delivery code (outbox:claim_never_sent) is filed as send:rejected with the original code preserved in detail", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    await t.mutation(RECORD_REF, {
      eventId,
      attemptId,
      fence,
      outcome: "failed",
      delivered: "no",
      disposition: "retry_once",
      reason: "outbox:claim_never_sent",
    });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const recordRun = runs.find((r) => r.kind === "record");
    expect(recordRun?.stages[0]?.name).toBe("send");
    expect(recordRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "send:rejected", detail: "outbox:claim_never_sent" }]);
  });

  test("WPU4f CHANGE 3: a wrong-fence (noop) record writes no record-stage run at all", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    const result = await t.mutation(RECORD_REF, { eventId, attemptId, fence: fence + 1, outcome: "sent" });
    expect(result.mode).toBe("noop");

    const recordRuns = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(recordRuns.some((r) => r.runId.startsWith(`record:${eventId}`))).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// The gate conditions Luka's review of snapshot 667fd9d made blocking —
// context/process/decisions.md, "2026-09-18 18:07 · WPU4 send path: three
// safety gaps are gate conditions". Condition 1 (stale reply evidence) and
// condition 3 (an unknown delivery never clears the lane) are covered by the
// two describes above; these are the cases those suites did not reach.
// ---------------------------------------------------------------------------

describe("send gate conditions", () => {
  test("gate condition 2 halt_campaign: ONE halt_campaign record pauses the campaign in that same mutation, the next beginSend on that campaign refuses, and a different live campaign is untouched", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t);

    // B: a SECOND enrollment on the same campaign. C: a third on a
    // DIFFERENT, still-live campaign — the control that proves the pause is
    // campaign-scoped and not a blanket stop.
    await seedSuppressionClear(t, "person-2");
    await seedSuppressionClear(t, "person-3");
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId, { campaignId: "camp-2", name: "Campaign Two" })));
    const enrollmentB: Id<"enrollments"> = await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { enrollmentId: "camp-1#person-2", orderKey: "order-2", personId: "person-2", attioRecordId: "attio-2" }),
      ),
    );
    const enrollmentC: Id<"enrollments"> = await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, {
          enrollmentId: "camp-2#person-3",
          orderKey: "order-3",
          campaignId: "camp-2",
          personId: "person-3",
          attioRecordId: "attio-3",
        }),
      ),
    );

    const now = Date.now();
    const a = await reserve(t, { seatId, enrollmentId, stepId: "invite", actionType: "invite", now });

    // THE ONE MUTATION. `content_invalid` is errors.ts's own halt_campaign
    // row (a copy/request-shape rejection: the fault is the campaign's
    // content, not this seat and not this one lead).
    const result = await t.mutation(RECORD_REF, {
      eventId: a.eventId,
      attemptId: a.attemptId,
      fence: a.fence,
      outcome: "failed",
      delivered: "no",
      disposition: "halt_campaign",
      errorType: "content_invalid",
      reason: "send:rejected",
    });
    expect(result.applied).toBe(true);
    expect(result.mode).toBe("current");

    const campaignA = await t.run((ctx) =>
      ctx.db.query("campaigns").withIndex("by_campaignId", (q) => q.eq("campaignId", "camp-1")).unique(),
    );
    expect(campaignA?.live).toBe(false);
    expect(campaignA?.updatedBy).toBe("send:halt_campaign");

    // B is refused BEFORE any fetch: evaluateStopRules' rule 9, "campaign
    // missing or not live", cited verbatim as sequence:copy_invalid.
    // NOTE the reserve timestamps: all three are `now`, never a synthetic
    // future instant. `reservedAt` in the future is not a state a real
    // reserve can produce (tick.runSlot stamps it from its own single clock
    // read) and beginSend's own `budgetTimestampInvariant` correctly refuses
    // it — a fixture artefact, not a case under test here.
    const b = await reserve(t, { seatId, enrollmentId: enrollmentB, stepId: "invite", actionType: "invite", now });
    const gateB = await t.mutation(BEGIN_SEND_REF, { eventId: b.eventId, attemptId: b.attemptId, fence: b.fence });
    expect(gateB.authorized).toBe(false);
    expect(gateB.reason).toBe("send:begin_refused");
    expect(gateB.detail).toBe("sequence:copy_invalid");
    expect(fake.calls).toHaveLength(0);

    // The ledger accounts for B's stop by id and reason, and balances
    // (tools/CLAUDE.md: arrived = passed + stopped, never only a tally).
    const runB = await t.run((ctx) =>
      ctx.db
        .query("runs")
        .filter((q) => q.eq(q.field("runId"), `send:${b.eventId}:${b.attemptId}`))
        .unique(),
    );
    expect(runB?.kind).toBe("send");
    expect(runB?.applied).toBe(false);
    expect(runB?.balanced).toBe(true);
    expect(runB?.stages[0]?.arrived).toBe(1);
    expect(runB?.stages[0]?.passed).toBe(0);
    expect(runB?.stages[0]?.stops).toEqual([{ id: String(b.eventId), reason: "sequence:copy_invalid" }]);
    // WPU4f CHANGE 2: "sequence:copy_invalid" is SEQUENCE_STOPS vocabulary,
    // so the stage NAME is "sequence" (tools/CLAUDE.md's per-stage law) —
    // `kind` stays "send" (that names the run, not the stage) per the
    // assertion just above.
    expect(runB?.stages[0]?.name).toBe("sequence");

    // B's own outbox row is released cleanly, not burned.
    const outboxB = await t.run((ctx) =>
      ctx.db.query("outbox").withIndex("by_actionKey", (q) => q.eq("actionKey", b.actionKey)).unique(),
    );
    expect(outboxB?.state).toBe("released");
    expect(outboxB?.reason).toBe("send:begin_refused");

    // C: the other campaign never moved, and its next send is authorized.
    const campaignC = await t.run((ctx) =>
      ctx.db.query("campaigns").withIndex("by_campaignId", (q) => q.eq("campaignId", "camp-2")).unique(),
    );
    expect(campaignC?.live).toBe(true);

    const c = await reserve(t, { seatId, enrollmentId: enrollmentC, stepId: "invite", actionType: "invite", now });
    const gateC = await t.mutation(BEGIN_SEND_REF, { eventId: c.eventId, attemptId: c.attemptId, fence: c.fence });
    expect(gateC.authorized).toBe(true);
    expect(gateC.detail).toBeNull();
  });

  test("gate condition 1 thresholds: a 60-minute-old reply observation is refused as stale, and a 4-minute-old one is inside the 5-minute budget and allowed", async () => {
    // 60 minutes — the literal case decisions.md names ("an enrollment whose
    // last reply observation is 60 minutes old must be refused").
    const tStale = newT();
    const { seatId, enrollmentId } = await seedBase(tStale, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: Date.now() - 60 * 60_000 },
    });
    const staleClaim = await reserve(tStale, { seatId, enrollmentId, stepId: "m2", actionType: "message", now: Date.now() });
    const staleGate = await tStale.mutation(BEGIN_SEND_REF, {
      eventId: staleClaim.eventId,
      attemptId: staleClaim.attemptId,
      fence: staleClaim.fence,
    });
    expect(staleGate.authorized).toBe(false);
    expect(staleGate.detail).toBe("sequence:reply_state_stale");

    // WPU4f CHANGE 2: the beginSend refusal's own ledger row is filed under
    // the stage that owns its reason — "sequence:reply_state_stale" is
    // SEQUENCE_STOPS vocabulary, not SEND_STOPS, so the row's stage NAME is
    // "sequence", never "send" (tools/CLAUDE.md's per-stage law; `kind`
    // stays "send" regardless — that names the RUN, not the stage).
    const staleSendRun = await tStale.run((ctx) =>
      ctx.db
        .query("runs")
        .filter((q) => q.eq(q.field("runId"), `send:${staleClaim.eventId}:${staleClaim.attemptId}`))
        .unique(),
    );
    expect(staleSendRun?.kind).toBe("send");
    expect(staleSendRun?.stages[0]?.name).toBe("sequence");
    expect(staleSendRun?.stages[0]?.arrived).toBe(1);
    expect(staleSendRun?.stages[0]?.passed).toBe(0);
    expect(staleSendRun?.stages[0]?.stops).toEqual([{ id: String(staleClaim.eventId), reason: "sequence:reply_state_stale" }]);

    // 4 minutes. The spec's other half says "5 minutes allowed" and the
    // code's budget (reconcile.ts's FRESHNESS_REPLY_MS) IS 5 minutes, so a
    // literal 5-minute case sits exactly on the boundary and would pass or
    // fail on the scheduler's millisecond. 4 minutes is the same claim off
    // the boundary: inside the budget, authorized.
    const tFresh = newT();
    const { seatId: freshSeatId, enrollmentId: freshEnrollmentId } = await seedBase(tFresh, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: Date.now() - 4 * 60_000 },
    });
    const freshClaim = await reserve(tFresh, { seatId: freshSeatId, enrollmentId: freshEnrollmentId, stepId: "m2", actionType: "message", now: Date.now() });
    const freshGate = await tFresh.mutation(BEGIN_SEND_REF, {
      eventId: freshClaim.eventId,
      attemptId: freshClaim.attemptId,
      fence: freshClaim.fence,
    });
    expect(freshGate.authorized).toBe(true);
    expect(freshGate.detail).not.toBe("sequence:reply_state_stale");

    const freshOutbox = await tFresh.run((ctx) => ctx.db.query("outbox").first());
    expect(freshOutbox?.state).toBe("sending");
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

  test("review finding 'no reply-state freshness gate at send time': a stale reply-state observation on a due m2 triggers the inline refresh, and a FAILED refresh holds the step before the send fetch ever happens", async () => {
    const t = newT();
    const staleAsOf = Date.now() - 10 * 60_000; // stale — budget is 5 minutes
    const { seatId, enrollmentId } = await seedBase(t, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: staleAsOf },
    });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "m2", actionType: "message", now });

    // Only the refresh's own GET is queued — a 500, so it fails.
    fake.enqueue("api_500_unexpected_error.json");

    await t.action(RUN_REF, { eventId, attemptId, fence });

    // Exactly one call happened: the refresh. beginSend refused BEFORE the
    // send fetch, so `sendMessage` was never reached.
    expect(fake.calls).toHaveLength(1);
    expect(fake.calls[0]?.method).toBe("GET");
    expect(fake.calls[0]?.url).toContain("/chats/chat-1/messages");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).toBe("released");
    expect(outbox?.reason).toBe("send:begin_refused");

    // A failed refresh writes NOTHING (reconcile.ts's own invariant) — the
    // stale clock is left exactly as stale as it was.
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.replyStateAsOf).toBe(staleAsOf);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined(); // released cleanly
  }, 20_000);

  test("review finding 'no reply-state freshness gate at send time': a FRESH replyStateAsOf skips the refresh call entirely", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedBase(t, {
      enrollmentOverrides: { state: "m2_sending", chatId: "chat-1", replyStateAsOf: Date.now() - 60_000 },
    });
    const now = Date.now();
    const { eventId, attemptId, fence } = await reserve(t, { seatId, enrollmentId, stepId: "m2", actionType: "message", now });

    // Nothing queued for the refresh — if it tried to call out, FakeUnipile
    // would throw "forgot to arm a route" and fail this test. It should
    // instead skip straight to beginSend, pass, and reach the one real
    // fetch (which itself has nothing queued and so fails as
    // "indeterminate" — that failure is incidental to this test, which only
    // cares that the refresh made no network call and did not block).
    await t.action(RUN_REF, { eventId, attemptId, fence });

    expect(fake.calls).toHaveLength(1); // the one send fetch, not a refresh
    expect(fake.calls[0]?.method).toBe("POST");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").first());
    expect(outbox?.state).not.toBe("released"); // never hit send:begin_refused
  }, 20_000);
});

// ---------------------------------------------------------------------------
// WPU15c: the pre-send reply refresh READS the conversation. Before this
// package it made one `listChatMessages` call (limit 1), kept only `res.ok`
// and stamped `replyStateAsOf` fresh, so a prospect's reply sitting in the
// chat was caught only by the next hourly poll. Every scenario below is an
// m2 due on a stale observation (the last poll an hour ago), reserved by
// hand, and run through the real `send.run`.
// ---------------------------------------------------------------------------

describe("WPU15c: the pre-send reply refresh resolves what it reads", () => {
  const M1_ID = "msg-m1-ours";
  const REPLY_ID = "msg-prospect-reply";
  const HOUR = 3_600_000;

  function wireMessage(id: string, isSender: 0 | 1, atMs: number, text: string) {
    return {
      object: "Message",
      id,
      chat_id: "chat-1",
      account_id: "acc-1",
      is_sender: isSender,
      message_type: "MESSAGE",
      text,
      timestamp: new Date(atMs).toISOString(),
      seen: 0,
      delivered: 1,
      hidden: 0,
      deleted: 0,
      edited: 0,
      is_event: 0,
    };
  }

  function messagesPage(items: unknown[], cursor: string | null = null): FixtureFile {
    return { status: 200, headers: {}, body: { object: "MessageList", items, cursor }, _source: "wpu15c-synthetic" };
  }

  // No POST /chats/{id}/messages success exists under fixtures/unipile/fake/
  // (sendpath.test.ts's SYNTHETIC note), so m2's own send gets one inline.
  const SEND_OK: FixtureFile = {
    status: 201,
    headers: { "content-type": "application/json" },
    body: { object: "MessageSent", message_id: "msg-m2-sent" },
    _source: "wpu15c-synthetic",
  };

  /** A fresh transport serving `pages` on the chat's messages route (the
   * first key on the plain route, any `cursor=<k>` key on its own page) and
   * a success on m2's POST. Standing routes, never `enqueue`: a scheduled
   * `attio:*` job that fires on convex-test's real timer must not be able to
   * eat a queued Unipile response. */
  function installTransport(pages: Record<string, FixtureFile>): FakeUnipile {
    const table: FixtureTable = { ...RAW_FIXTURES, "wpu15c_send_ok.json": SEND_OK };
    const local = new FakeUnipile({ ...table, ...Object.fromEntries(Object.entries(pages).map(([k, f]) => [`wpu15c_${k}.json`, f])) });
    for (const key of Object.keys(pages)) {
      if (key === "first") continue;
      local.on("GET", new RegExp(`/chats/chat-1/messages\\?.*cursor=${key}`), `wpu15c_${key}.json`);
    }
    local.on("GET", "/chats/chat-1/messages", "wpu15c_first.json");
    local.on("POST", "/chats/chat-1/messages", "wpu15c_send_ok.json");
    vi.stubGlobal("fetch", local.fetch);
    return local;
  }

  const unipileCalls = (f: FakeUnipile, method: string) =>
    f.calls.filter((c) => c.method === method && c.url.includes("/api/v1/chats/chat-1/messages"));

  async function scheduledNamed(t: T, name: string) {
    return await t.run(async (ctx) => (await ctx.db.system.query("_scheduled_functions").collect()).filter((s) => s.name === name));
  }

  /** m1 went out three days ago (its outbox row carries the provider's own
   * message id, the join `classifyOutbound` uses to call it ours), m2 is due
   * and reserved, and the last reply observation is an hour old. */
  async function seedDueM2(t: T) {
    const now = Date.now();
    const { seatId, enrollmentId } = await seedBase(t, {
      enrollmentOverrides: {
        state: "m2_sending",
        chatId: "chat-1",
        replyStateAsOf: now - HOUR,
        orderAcceptedAt: now - 10 * DAY,
        acceptDetectedAt: now - 6 * DAY,
        m1SentAt: now - 3 * DAY,
        m1MessageId: M1_ID,
        nextStepId: "m2",
        nextDueAt: now - 1000,
        steps: [
          { stepId: "invite", text: "", bodyHash: "hash-invite" },
          { stepId: "m1", text: "thanks for connecting", bodyHash: "hash-m1" },
          { stepId: "m2", text: "following up on this", bodyHash: "hash-m2" },
        ],
      },
    });
    await seedM1Sent(t, seatId, now);
    const reserved = await reserve(t, { seatId, enrollmentId, stepId: "m2", actionType: "message", now });
    return { seatId, enrollmentId, now, ...reserved };
  }

  /** m1's own outbox row, carrying the provider's message id. */
  async function seedM1Sent(t: T, seatId: Id<"seats">, now: number) {
    await t.run((ctx) =>
      ctx.db.insert("outbox", {
        actionKey: "camp-1#person-1#m1",
        seatId,
        actionType: "message",
        stepId: "m1",
        state: "sent",
        attemptId: "camp-1#person-1#m1#1#0",
        fence: 0,
        claimedAt: now - 3 * DAY,
        sentAt: now - 3 * DAY,
        providerId: M1_ID,
        retriesUsed: 0,
        noRetry: false,
        attemptHistory: [],
        bodyHash: "hash-m1",
      }),
    );
  }

  test("(1) a prospect's reply sitting in the chat, never stored: the refresh stops the enrollment, beginSend refuses sequence:replied, zero sends", async () => {
    const t = newT();
    const { seatId, enrollmentId, eventId, attemptId, fence, now } = await seedDueM2(t);
    const local = installTransport({
      first: messagesPage([wireMessage(REPLY_ID, 0, now - 10 * 60_000, "not interested, thanks"), wireMessage(M1_ID, 1, now - 3 * DAY, "thanks for connecting")]),
    });

    await t.action(RUN_REF, { eventId, attemptId, fence });

    expect(unipileCalls(local, "GET")).toHaveLength(1);
    expect(unipileCalls(local, "POST")).toHaveLength(0); // nothing sent

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.stopReason).toBe("sequence:replied");
    expect(enrollment?.replyMessageId).toBe(REPLY_ID);
    expect(enrollment?.replyChatId).toBe("chat-1");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").withIndex("by_actionKey", (q) => q.eq("actionKey", "camp-1#person-1#m2")).unique());
    expect(outbox?.state).toBe("released");
    expect(outbox?.reason).toBe("send:begin_refused");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();

    const sendRun = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("kind"), "send")).first());
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "sequence:replied" }]);

    const reply = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", REPLY_ID)).unique());
    expect(reply?.source).toBe("inbound");
    expect(reply?.enrollmentId).toBe(enrollmentId);
    expect(await scheduledNamed(t, "attio:mirrorEvent")).toHaveLength(1); // one reply, one mirror
  }, 20_000);

  test("(2) the newest message is our own m1: attributed ours, nothing stops, the observation is stamped and m2 is sent", async () => {
    const t = newT();
    const { enrollmentId, eventId, attemptId, fence, now } = await seedDueM2(t);
    const local = installTransport({ first: messagesPage([wireMessage(M1_ID, 1, now - 3 * DAY, "thanks for connecting")]) });

    await t.action(RUN_REF, { eventId, attemptId, fence });

    const m1 = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", M1_ID)).unique());
    expect(m1?.source).toBe("ours");
    expect(m1?.attributionResolvedAt).toBeDefined();

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.replyDetectedAt).toBeUndefined();
    expect(enrollment?.replyStateAsOf).toBeGreaterThanOrEqual(now); // stamped by THIS read
    expect(enrollment?.state).toBe("m2_sent");
    expect(unipileCalls(local, "POST")).toHaveLength(1);
    expect(await scheduledNamed(t, "attio:mirrorEvent")).toHaveLength(0);
  }, 20_000);

  test("(3) a read that cannot reach the last known message holds the step: page one full and still newer, page two fails — not stamped, not sent", async () => {
    const t = newT();
    const { enrollmentId, eventId, attemptId, fence, now } = await seedDueM2(t);
    // Twenty messages of ours the engine already stored and settled, all
    // newer than the enrollment's start: a full page that has not yet
    // reached what the engine knows.
    const ours = Array.from({ length: 20 }, (_, i) => ({ id: `msg-ours-${i}`, at: now - (i + 1) * 60_000 }));
    await t.run(async (ctx) => {
      for (const m of ours) {
        await ctx.db.insert("messages", {
          seatId: (await ctx.db.get("enrollments", enrollmentId))!.seatId,
          chatId: "chat-1",
          messageId: m.id,
          enrollmentId,
          isSender: true,
          messageType: "MESSAGE",
          text: "ours",
          sentAt: m.at,
          source: "ours",
          attributionResolvedAt: now - 1,
          expiresAt: m.at + 365 * DAY,
        });
      }
    });
    const local = installTransport({
      first: messagesPage(ours.map((m) => wireMessage(m.id, 1, m.at, "ours")), "c2"),
      c2: { status: 500, headers: {}, body: { status: 500, type: "errors/unexpected_error", title: "Unexpected error" }, _source: "wpu15c-synthetic" },
    });

    await t.action(RUN_REF, { eventId, attemptId, fence });

    const gets = unipileCalls(local, "GET");
    expect(gets).toHaveLength(2);
    expect(gets[1]?.url).toContain("cursor=c2");
    expect(unipileCalls(local, "POST")).toHaveLength(0);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.replyStateAsOf).toBe(now - HOUR); // never stamped on an incomplete read
    expect(enrollment?.state).toBe("m1_sent"); // released back, late, never skipped
    const sendRun = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("kind"), "send")).first());
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "sequence:reply_state_stale" }]);
  }, 20_000);

  test("(4) a reply already resolved: the refresh re-reads it without a second stop or a second mirror, and m2 is still refused", async () => {
    const t = newT();
    const { enrollmentId, eventId, attemptId, fence, now } = await seedDueM2(t);
    // The reply was stored and resolved moments ago (the poll's own result:
    // settled inbound row, enrollment stopped), after m2 was reserved.
    const repliedAt = now - 5 * 60_000;
    await t.run(async (ctx) => {
      const e = (await ctx.db.get("enrollments", enrollmentId))!;
      await ctx.db.insert("messages", {
        seatId: e.seatId,
        chatId: "chat-1",
        messageId: REPLY_ID,
        enrollmentId,
        isSender: false,
        messageType: "MESSAGE",
        text: "not interested, thanks",
        sentAt: repliedAt,
        source: "inbound",
        attributionResolvedAt: repliedAt,
        expiresAt: repliedAt + 365 * DAY,
      });
      await ctx.db.patch("enrollments", enrollmentId, {
        state: "replied",
        stateSince: repliedAt,
        updatedAt: repliedAt,
        endedAt: repliedAt,
        replyDetectedAt: repliedAt,
        replyMessageId: REPLY_ID,
        replyChatId: "chat-1",
        stopReason: "sequence:replied",
        terminalOutcome: "replied",
        nextStepId: undefined,
        nextDueAt: undefined,
      });
    });
    const local = installTransport({
      first: messagesPage([wireMessage(REPLY_ID, 0, repliedAt, "not interested, thanks"), wireMessage(M1_ID, 1, now - 3 * DAY, "thanks for connecting")]),
    });

    await t.action(RUN_REF, { eventId, attemptId, fence });

    expect(unipileCalls(local, "POST")).toHaveLength(0);
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.replyDetectedAt).toBe(repliedAt);
    expect(enrollment?.endedAt).toBe(repliedAt);
    expect(enrollment?.stateSince).toBe(repliedAt);
    expect(enrollment?.updatedAt).toBe(repliedAt);
    expect(await scheduledNamed(t, "attio:mirrorEvent")).toHaveLength(0); // no second mirror
    const replies = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", REPLY_ID)).collect());
    expect(replies).toHaveLength(1);
    const sendRun = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("kind"), "send")).first());
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "sequence:replied" }]);
  }, 20_000);

  // -------------------------------------------------------------------------
  // WPU15d: the two remaining holes on the same path.
  // -------------------------------------------------------------------------

  const LUKA_ID = "msg-typed-by-luka";

  test("WPU15d (a) Luka typed a message by hand before m2: the unmatched message holds the enrollment, beginSend refuses sequence:attribution_hold, zero sends", async () => {
    const t = newT();
    const { seatId, enrollmentId, eventId, attemptId, fence, now } = await seedDueM2(t);
    const local = installTransport({
      first: messagesPage([
        wireMessage(LUKA_ID, 1, now - 30 * 60_000, "saw your post on turnover, free for a quick call?"),
        wireMessage(M1_ID, 1, now - 3 * DAY, "thanks for connecting"),
      ]),
    });

    await t.action(RUN_REF, { eventId, attemptId, fence });

    expect(unipileCalls(local, "GET")).toHaveLength(1);
    expect(unipileCalls(local, "POST")).toHaveLength(0); // m2 never went out

    // Our own m2 claim was in flight when the message was read, so it is
    // unresolved, not yet a human takeover (F4): held, released, not ended.
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.attributionHold?.messageId).toBe(LUKA_ID);
    expect(enrollment?.state).toBe("m1_sent");
    expect(enrollment?.endedAt).toBeUndefined();
    const luka = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", LUKA_ID)).unique());
    expect(luka?.source).toBe("unresolved");

    const outbox = await t.run((ctx) => ctx.db.query("outbox").withIndex("by_actionKey", (q) => q.eq("actionKey", "camp-1#person-1#m2")).unique());
    expect(outbox?.state).toBe("released");
    expect(outbox?.reason).toBe("send:begin_refused");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();
    const sendRun = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("kind"), "send")).first());
    expect(sendRun?.stages[0]?.name).toBe("sequence");
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(eventId), reason: "sequence:attribution_hold" }]);
  }, 20_000);

  test("WPU15d (b) the held message turns out to be ours (its attempt resolved to that id): the refresh clears the hold and m2 proceeds", async () => {
    const t = newT();
    const { enrollmentId, eventId, attemptId, fence, now } = await seedDueM2(t);
    // The end state of webhook-before-record: the message was stored and
    // attributed "unresolved" while our attempt was in flight, and that
    // attempt has since resolved with this id (m1's outbox row carries it).
    await t.run(async (ctx) => {
      const e = (await ctx.db.get("enrollments", enrollmentId))!;
      await ctx.db.insert("messages", {
        seatId: e.seatId,
        chatId: "chat-1",
        messageId: M1_ID,
        enrollmentId,
        isSender: true,
        messageType: "MESSAGE",
        text: "thanks for connecting",
        sentAt: now - 3 * DAY,
        source: "unresolved",
        attributionResolvedAt: now - 3 * DAY,
        expiresAt: now + 365 * DAY,
      });
      await ctx.db.patch("enrollments", enrollmentId, {
        attributionHold: { since: now - 3 * DAY, reason: "sequence:indeterminate", messageId: M1_ID },
      });
    });
    const local = installTransport({ first: messagesPage([wireMessage(M1_ID, 1, now - 3 * DAY, "thanks for connecting")]) });

    await t.action(RUN_REF, { eventId, attemptId, fence });

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.attributionHold).toBeUndefined(); // reconciled: ours
    const m1 = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", M1_ID)).unique());
    expect(m1?.source).toBe("ours");
    expect(unipileCalls(local, "POST")).toHaveLength(1);
    expect(enrollment?.state).toBe("m2_sent");
  }, 20_000);

  test("WPU15d fix 1: a reconcile pass minutes before m2's slot folds the reply it reads, so the stamp it leaves is honest — m2 is refused sequence:replied, zero sends", async () => {
    const t = newT();
    const now = Date.now();
    const { seatId, enrollmentId } = await seedBase(t, {
      seatOverrides: { healthCheckedAt: now },
      enrollmentOverrides: {
        state: "m1_sent",
        chatId: "chat-1",
        replyStateAsOf: now - HOUR, // the last poll, an hour ago
        orderAcceptedAt: now - 10 * DAY,
        acceptDetectedAt: now - 6 * DAY,
        m1SentAt: now - 3 * DAY,
        m1MessageId: M1_ID,
        nextStepId: "m2",
        nextDueAt: now + 2 * 60_000, // m2's slot, two minutes out
        steps: [
          { stepId: "invite", text: "", bodyHash: "hash-invite" },
          { stepId: "m1", text: "thanks for connecting", bodyHash: "hash-m1" },
          { stepId: "m2", text: "following up on this", bodyHash: "hash-m2" },
        ],
      },
    });
    await seedM1Sent(t, seatId, now);
    // The prospect replied ten minutes ago; no webhook, no poll has stored it.
    const local = installTransport({
      first: messagesPage([wireMessage(REPLY_ID, 0, now - 10 * 60_000, "not interested, thanks"), wireMessage(M1_ID, 1, now - 3 * DAY, "thanks for connecting")]),
    });

    // The reconciler's freshness pass picks the row up (a message step due
    // within 15 minutes, a stale clock) and stamps it.
    await t.action((ctx) =>
      reconcilePass(ctx, { now, horizonMs: 30 * 60_000, unipile: { baseUrl: "https://fake.unipile.test", apiKey: "test-key" }, scheduleMirrors: false }),
    );

    // m2's slot fires two minutes later, inside the 5-minute budget that
    // stamp opened, so send.run trusts it and makes no read of its own.
    vi.setSystemTime(now + 2 * 60_000);
    await t.run(async (ctx) => {
      // tick.runSlot's write-ahead, on a row it still sees as m1_sent.
      const e = (await ctx.db.get("enrollments", enrollmentId))!;
      if (e.state === "m1_sent") await ctx.db.patch("enrollments", enrollmentId, { state: "m2_sending" });
    });
    const r = await reserve(t, { seatId, enrollmentId, stepId: "m2", actionType: "message", now: Date.now() });
    await t.action(RUN_REF, { eventId: r.eventId, attemptId: r.attemptId, fence: r.fence });

    expect(unipileCalls(local, "GET")).toHaveLength(1); // the pass's read; send.run trusted its stamp
    expect(unipileCalls(local, "POST")).toHaveLength(0); // nothing sent

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.replyMessageId).toBe(REPLY_ID);
    expect(enrollment?.replyStateAsOf).toBe(now);
    const sendRun = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("kind"), "send")).first());
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "sequence:replied" }]);
  }, 20_000);
});

// ---------------------------------------------------------------------------
// WPU4f CHANGE 1: stageForReason — a pure function, no ctx/db, tested
// directly rather than through a mutation.
// ---------------------------------------------------------------------------

describe("send.stageForReason", () => {
  test("every reason in every one of reasons.ts's own closed lists resolves to a stage whose list contains it", () => {
    for (const [, list] of Object.entries(REASONS)) {
      for (const reason of list) {
        const resolved = stageForReason(reason);
        const closed = REASONS[resolved.stage as keyof typeof REASONS] as readonly string[] | undefined;
        expect(closed?.includes(resolved.reason), `${reason} resolved to stage "${resolved.stage}", whose closed list does not contain "${resolved.reason}"`).toBe(true);
      }
    }
  });

  test("an unrecognised reason maps to the closed send:rejected fallback, original string preserved in detail", () => {
    expect(stageForReason("outbox:claim_never_sent")).toMatchObject({ stage: "send", reason: "send:rejected" });
    expect(stageForReason("outbox:claim_never_sent").detail).toBe("outbox:claim_never_sent");

    expect(stageForReason("send:not_dispatched")).toMatchObject({ stage: "send", reason: "send:rejected" });
    expect(stageForReason("send:not_dispatched").detail).toBe("send:not_dispatched");

    expect(stageForReason("nonsense:not_a_real_reason")).toMatchObject({ stage: "send", reason: "send:rejected" });
  });

  test("never throws, whatever string it is handed", () => {
    expect(() => stageForReason("")).not.toThrow();
    expect(() => stageForReason("send")).not.toThrow();
  });
});
