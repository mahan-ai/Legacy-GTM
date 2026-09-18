/// <reference types="vite/client" />
//
// U3 (WPU4): proves plan.ts's day-plan draw — insert-if-absent, one runAt
// per slot with the job id patched back on, the re-draw revision, the
// 30-minute cron's per-seat local-date computation and stale-slot sweep —
// against this unit's own numbered test list. Ground truth: PRD §3.4's
// "Draw the day plan" row, §3.6's cron table, §5.4; note 08 §9.2; this
// unit's own brief.
//
// House style (deliberately duplicated from schema.test.ts / control.test.ts
// / governor.test.ts, never imported from any of them): convexTest +
// import.meta.glob, local fixture factories, convexTest + vi.useFakeTimers.
//
// `internal.plan.drawDay`/`drawAllSeats` already resolve through
// `_generated/api.d.ts` (control.ts and crons.ts already call them);
// `internal.plan.redrawDay` resolves the same way once this unit's own
// `plan.ts` exports it, since `api.d.ts` types the whole module as
// `typeof plan` rather than naming each export.

import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import { internal } from "./_generated/api";
import type { Id } from "./_generated/dataModel";
import { drawDayPlan, DEFAULT_CAMPAIGN_WINDOW } from "./pacing";
import { DEFAULT_ZONE, localDateKey } from "./timezones";
import { seatDescriptorFromDoc } from "./sequence";
import { SLOT_STALE_MS } from "./plan";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;

// A fixed Monday so every window-intersection computation in this file is
// deterministic regardless of which real calendar day the suite runs on
// (2026-09-14T12:00:00Z is a Monday in every zone this file uses).
const FIXED_NOW = new Date("2026-09-14T12:00:00.000Z").getTime();
const FIXED_LOCAL_DATE = "2026-09-14";

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table this file touches,
// matching schema.ts field-for-field (duplicated from schema.test.ts /
// control.test.ts's own fixture factories on purpose, per house style).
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
    rampStage: 4,
    rampStageStartedOn: FIXED_LOCAL_DATE,
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    // PRD §2.3's numbers table, same values governor.test.ts's own
    // makeSeat fixture uses.
    caps: {
      invite: { dayMax: 16, weekMax: 80, randomisationFloorPct: 80, hardStopDay: 20, hardStopWeek: 90 },
      message: { dayMax: 25, randomisationFloorPct: 80, hardStopDay: 30 },
      profile_view: { dayMax: 30, randomisationFloorPct: 80, hardStopDay: 50 },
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
    updatedAt: FIXED_NOW,
    ...overrides,
  } as any;
}

function campaignDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    campaignId: "camp-1",
    name: "Test campaign",
    channel: "linkedin",
    seatId,
    live: true,
    status: "active",
    sendWindow: {
      startLocal: "09:00",
      endLocal: "17:00",
      days: [1, 2, 3, 4, 5],
      source: "default",
    },
    steps: [{ stepId: "invite", delayAfterDays: 0 }],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: FIXED_NOW,
    updatedBy: "test",
    ...overrides,
  } as any;
}

function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "invite_sent",
    stateSince: FIXED_NOW,
    updatedAt: FIXED_NOW,
    nextDueAt: FIXED_NOW,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [{ stepId: "invite", text: "hi", bodyHash: "hash-1" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: FIXED_NOW,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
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

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

// ---------------------------------------------------------------------------

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(FIXED_NOW));
});
afterEach(() => {
  vi.useRealTimers();
});

// ---------------------------------------------------------------------------
// 1. Insert-if-absent: two concurrent drawDay calls for the same
//    (seatId, localDate) produce exactly one plan; the second returns null.
// ---------------------------------------------------------------------------

test("two concurrent drawDay calls for the same seat-day produce exactly one plan", async () => {
  // convex-test does not simulate the OCC retry path (note 08 §6.5) — this
  // proves the insert-if-absent LOGIC (query desc-first, insert only when
  // absent/superseded), not the real concurrency guarantee itself, which
  // is what WPU11's dev-deployment ops.raceProbe exists to prove for the
  // sibling seat-lane claim.
  const t = newT();
  const seatId = await seedSeat(t);

  const [a, b] = await Promise.all([
    t.mutation(internal.plan.drawDay, { seatId, localDate: FIXED_LOCAL_DATE }),
    t.mutation(internal.plan.drawDay, { seatId, localDate: FIXED_LOCAL_DATE }),
  ]);

  const results = [a, b];
  const wins = results.filter((r) => r !== null);
  expect(wins.length).toBe(1);

  const plans = await t.run((ctx) => ctx.db.query("dayPlans").collect());
  expect(plans.length).toBe(1);
  expect(plans[0].revision).toBe(0);
  expect(plans[0].superseded).toBe(false);
});

// ---------------------------------------------------------------------------
// 2. Every slot carries a jobId after the draw, and a matching
//    _scheduled_functions entry exists at slot.at.
// ---------------------------------------------------------------------------

test("every slot carries a jobId matching a _scheduled_functions entry at slot.at", async () => {
  const t = newT();
  const seatId = await seedSeat(t);

  const planId = await t.mutation(internal.plan.drawDay, { seatId, localDate: FIXED_LOCAL_DATE });
  expect(planId).not.toBeNull();

  const slots = await t.run((ctx) => ctx.db.query("slots").collect());
  expect(slots.length).toBeGreaterThan(0); // Dubai seat x default Pacific recipient window is nonzero (PRD §7.5)

  for (const slot of slots) {
    expect(slot.jobId).toBeDefined();
    const job = await t.run((ctx) => ctx.db.system.get("_scheduled_functions", slot.jobId as Id<"_scheduled_functions">));
    expect(job).not.toBeNull();
    expect(job?.scheduledTime).toBe(slot.at);
    expect(job?.state.kind).toBe("pending");
  }
});

// ---------------------------------------------------------------------------
// 3. A re-draw cancels every open slot job, marks the old plan superseded,
//    inserts revision 1, and leaves a consumed slot untouched.
// ---------------------------------------------------------------------------

describe("redrawDay", () => {
  test("cancels open slots, supersedes the old plan, draws revision 1, leaves a consumed slot alone", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const { planId, openSlotId, consumedSlotId, openJobId } = await t.run(async (ctx) => {
      const planId = await ctx.db.insert("dayPlans", {
        seatId,
        localDate: FIXED_LOCAL_DATE,
        revision: 0,
        drawnCap: 5,
        windowOpen: new Date(FIXED_NOW).toISOString(),
        windowClose: new Date(FIXED_NOW + 3600_000).toISOString(),
        windowBasis: `default@${DEFAULT_ZONE}`,
        randomSeed: "seed-manual",
        drawnAt: FIXED_NOW,
        superseded: false,
        expiresAt: FIXED_NOW + 90 * DAY,
      });
      // A dummy scheduled target — same trick control.test.ts's own pause
      // tests use — the job's target function does not matter, only that
      // it exists and is genuinely pending.
      const openJobId = await ctx.scheduler.runAt(FIXED_NOW + 60_000, internal.report.daily, {});
      const openSlotId = await ctx.db.insert("slots", {
        planId,
        seatId,
        index: 0,
        at: FIXED_NOW + 60_000,
        state: "open",
        jobId: openJobId,
        expiresAt: FIXED_NOW + 90 * DAY,
      });
      const consumedSlotId = await ctx.db.insert("slots", {
        planId,
        seatId,
        index: 1,
        at: FIXED_NOW - 60_000,
        state: "consumed",
        consumedAt: FIXED_NOW - 30_000,
        expiresAt: FIXED_NOW + 90 * DAY,
      });
      return { planId, openSlotId, consumedSlotId, openJobId };
    });

    const newPlanId = await t.mutation(internal.plan.redrawDay, {
      seatId,
      localDate: FIXED_LOCAL_DATE,
      reason: "test:manual_redraw",
    });
    expect(newPlanId).not.toBeNull();
    expect(newPlanId).not.toBe(planId);

    await t.run(async (ctx) => {
      const oldPlan = await ctx.db.get("dayPlans", planId);
      expect(oldPlan?.superseded).toBe(true);

      const newPlan = await ctx.db.get("dayPlans", newPlanId as Id<"dayPlans">);
      expect(newPlan?.revision).toBe(1);
      expect(newPlan?.superseded).toBe(false);

      const openSlot = await ctx.db.get("slots", openSlotId);
      expect(openSlot?.state).toBe("expired");
      expect(openSlot?.expiredReason).toBe("test:manual_redraw");
      expect(openSlot?.jobId).toBeUndefined();

      const openJob = await ctx.db.system.get("_scheduled_functions", openJobId);
      expect(openJob?.state.kind).toBe("canceled");

      // The consumed slot is untouched, field for field.
      const consumedSlot = await ctx.db.get("slots", consumedSlotId);
      expect(consumedSlot?.state).toBe("consumed");
      expect(consumedSlot?.consumedAt).toBe(FIXED_NOW - 30_000);
      expect(consumedSlot?.expiredReason).toBeUndefined();
    });
  });
});

// ---------------------------------------------------------------------------
// 4. drawAllSeats computes a DIFFERENT localDate for a seat in
//    Asia/Dubai vs one in America/New_York at the same UTC instant.
// ---------------------------------------------------------------------------

test("drawAllSeats computes each seat's own local date from its IANA zone", async () => {
  const t = newT();
  // 02:00 UTC: 06:00 in Dubai (still the 14th) but 22:00 the PREVIOUS day
  // in New York (EDT, UTC-4) — the two seats must land on different
  // localDates from the identical UTC instant.
  const instant = new Date("2026-09-14T02:00:00.000Z").getTime();
  vi.setSystemTime(new Date(instant));

  const dubaiSeatId = await seedSeat(t, { seatId: "seat-dubai", timezone: "Asia/Dubai" });
  const nySeatId = await seedSeat(t, { seatId: "seat-ny", timezone: "America/New_York" });

  expect(localDateKey(instant, "Asia/Dubai")).toBe("2026-09-14");
  expect(localDateKey(instant, "America/New_York")).toBe("2026-09-13");

  await t.mutation(internal.plan.drawAllSeats, {});

  const dubaiPlan = await t.run((ctx) =>
    ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", dubaiSeatId))
      .first(),
  );
  const nyPlan = await t.run((ctx) =>
    ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", nySeatId))
      .first(),
  );

  expect(dubaiPlan?.localDate).toBe("2026-09-14");
  expect(nyPlan?.localDate).toBe("2026-09-13");
});

// ---------------------------------------------------------------------------
// 5. A halted, retired, paused or locked seat draws nothing.
// ---------------------------------------------------------------------------

describe("ineligible seats draw nothing", () => {
  const cases: [string, Record<string, unknown>][] = [
    ["halted", { governState: "halted" }],
    ["retired", { governState: "retired" }],
    ["provisioning", { governState: "provisioning" }],
    ["operator-paused", { paused: true }],
    ["Unipile-locked", { isLocked: true }],
  ];

  for (const [label, override] of cases) {
    test(`${label} seat: drawDay returns null and inserts no plan`, async () => {
      const t = newT();
      const seatId = await seedSeat(t, { seatId: `seat-${label}`, ...override });

      const result = await t.mutation(internal.plan.drawDay, { seatId, localDate: FIXED_LOCAL_DATE });
      expect(result).toBeNull();

      const plans = await t.run((ctx) => ctx.db.query("dayPlans").collect());
      expect(plans.length).toBe(0);
    });
  }
});

// ---------------------------------------------------------------------------
// 6. A seat whose live campaigns' widest window does not intersect its
//    sanity range at all produces a plan with ZERO slots and a
//    windowBasis naming the union — and no throw.
// ---------------------------------------------------------------------------

test("no intersection at all: zero slots, windowBasis names the union, no throw", async () => {
  const t = newT();
  const seatId = await seedSeat(t);

  // Two LIVE campaigns for this seat, both with an empty `days` array —
  // intersectWindows refuses every candidate weekday unconditionally
  // (campaignWindow.days.includes(rWeekday) is false for every weekday),
  // so the union stays empty regardless of which real day this runs on.
  // This is what makes the case deterministic rather than relying on
  // "today happens to be a weekend".
  await t.run((ctx) =>
    ctx.db.insert("campaigns", campaignDoc(seatId, { campaignId: "camp-a", sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [], source: "tab" } })),
  );
  await t.run((ctx) =>
    ctx.db.insert("campaigns", campaignDoc(seatId, { campaignId: "camp-b", sendWindow: { startLocal: "10:00", endLocal: "18:00", days: [], source: "tab" } })),
  );

  const planId = await t.mutation(internal.plan.drawDay, { seatId, localDate: FIXED_LOCAL_DATE });
  expect(planId).not.toBeNull();

  const plan = await t.run((ctx) => ctx.db.get("dayPlans", planId as Id<"dayPlans">));
  expect(plan).not.toBeNull();
  expect(plan?.windowBasis).toBe(`union:2@${DEFAULT_ZONE}`); // no enrollments -> DEFAULT_ZONE
  expect(plan?.windowOpen).toBe(plan?.windowClose); // "no window" is recorded, not omitted

  const slots = await t.run((ctx) => ctx.db.query("slots").collect());
  expect(slots.length).toBe(0);
});

// ---------------------------------------------------------------------------
// 7. A stale open slot older than SLOT_STALE_MS is expired with
//    govern:outside_business_hours and its job cancelled.
// ---------------------------------------------------------------------------

test("drawAllSeats expires a stale open slot and cancels its job", async () => {
  const t = newT();
  const seatId = await seedSeat(t);
  const localDate = localDateKey(FIXED_NOW, "Asia/Dubai");

  const { staleSlotId, staleJobId, freshSlotId } = await t.run(async (ctx) => {
    // A dayPlans row already exists for today, non-superseded, so
    // drawAllSeats's own draw step is a no-op this pass — isolating the
    // stale-slot sweep this test is actually about.
    const planId = await ctx.db.insert("dayPlans", {
      seatId,
      localDate,
      revision: 0,
      drawnCap: 5,
      windowOpen: new Date(FIXED_NOW).toISOString(),
      windowClose: new Date(FIXED_NOW).toISOString(),
      windowBasis: `default@${DEFAULT_ZONE}`,
      randomSeed: "seed-manual",
      drawnAt: FIXED_NOW,
      superseded: false,
      expiresAt: FIXED_NOW + 90 * DAY,
    });
    const staleAt = FIXED_NOW - SLOT_STALE_MS - 1;
    const staleJobId = await ctx.scheduler.runAt(staleAt, internal.report.daily, {});
    const staleSlotId = await ctx.db.insert("slots", {
      planId,
      seatId,
      index: 0,
      at: staleAt,
      state: "open",
      jobId: staleJobId,
      expiresAt: FIXED_NOW + 90 * DAY,
    });
    const freshSlotId = await ctx.db.insert("slots", {
      planId,
      seatId,
      index: 1,
      at: FIXED_NOW - 1000, // recent, well inside SLOT_STALE_MS
      state: "open",
      expiresAt: FIXED_NOW + 90 * DAY,
    });
    return { staleSlotId, staleJobId, freshSlotId };
  });

  await t.mutation(internal.plan.drawAllSeats, {});

  await t.run(async (ctx) => {
    const stale = await ctx.db.get("slots", staleSlotId);
    expect(stale?.state).toBe("expired");
    expect(stale?.expiredReason).toBe("govern:outside_business_hours");
    expect(stale?.jobId).toBeUndefined();

    const staleJob = await ctx.db.system.get("_scheduled_functions", staleJobId);
    expect(staleJob?.state.kind).toBe("canceled");

    // The fresh slot is inside the staleness window and must be left alone.
    const fresh = await ctx.db.get("slots", freshSlotId);
    expect(fresh?.state).toBe("open");
  });
});

// ---------------------------------------------------------------------------
// 8. The seed is recorded, and replaying pacing.drawDayPlan with the exact
//    same recorded inputs reproduces the identical slot times.
// ---------------------------------------------------------------------------

test("the recorded seed reproduces identical slot times on replay", async () => {
  const t = newT();
  const seatId = await seedSeat(t);

  const planId = await t.mutation(internal.plan.drawDay, { seatId, localDate: FIXED_LOCAL_DATE });
  expect(planId).not.toBeNull();

  const { plan, slots, seatDoc: storedSeat } = await t.run(async (ctx) => {
    const plan = await ctx.db.get("dayPlans", planId as Id<"dayPlans">);
    const slots = await ctx.db
      .query("slots")
      .withIndex("by_plan_and_index", (q) => q.eq("planId", planId as Id<"dayPlans">))
      .collect();
    const seatDoc = await ctx.db.get("seats", seatId);
    return { plan, slots, seatDoc };
  });
  expect(plan).not.toBeNull();
  expect(plan?.randomSeed.length).toBeGreaterThan(0);
  expect(slots.length).toBeGreaterThan(0);

  // No campaigns/enrollments were seeded for this seat, so plan.ts's own
  // fallbacks (DEFAULT_CAMPAIGN_WINDOW, DEFAULT_ZONE) are exactly what
  // produced this plan — replaying with those same fallbacks and the
  // recorded seed must reproduce the identical slot instants.
  const replay = drawDayPlan({
    seat: seatDescriptorFromDoc(storedSeat!),
    localDate: FIXED_LOCAL_DATE,
    planRecipientZone: DEFAULT_ZONE,
    planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
    seed: plan!.randomSeed,
    drawnAt: plan!.drawnAt,
  });

  const storedTimes = slots.sort((a, b) => a.index - b.index).map((s) => s.at);
  const replayTimes = replay.slots.map((s) => s.atMs);
  expect(replayTimes).toEqual(storedTimes);
});
