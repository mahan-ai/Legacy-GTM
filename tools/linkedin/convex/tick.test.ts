// tick.test.ts — WPU4 unit U4, tick.ts's own suite. convexTest + real
// fixtures for seats/campaigns/enrollments/dayPlans/slots; no network calls
// (nothing here reaches send.ts's fetch). `RUN_SLOT_REF`/`PEEK_REF` are
// self-references, same convention as events.test.ts's own
// RECEIVE_REF/PROCESS_REF: `_generated/api.d.ts` has no `tick` entry yet.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { REASONS } from "./reasons";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;

// `runSlot` reads `Date.now()` once (tick.ts's own numbered step 1) and every
// default fixture's seat/recipient run on America/New_York (`seatDoc`/
// `enrollmentDoc` below). `sequence.sendableNow` intersects that instant
// against SEAT_SANITY (timezones.ts: 07:00-23:00 SEAT-local), which is
// narrower than the fixtures' own wide 00:00-23:59 campaign window — a real
// run at, say, 09:00 Asia/Dubai lands at 01:00 America/New_York, outside
// that range, and flips these tests to govern:no_window_today/
// select:nothing_due/govern:window_unreadable depending only on the
// machine's wall-clock time of day. Freeze to a fixed instant inside every
// fixture's window instead: Tuesday 15:00 America/New_York (EDT). Only
// `Date` is faked, never real timers — nothing in this file schedules
// anything off a real `setTimeout` the way send.test.ts's jitter does, but
// there is no reason to touch that surface either.
const FIXED_NOW = Date.parse("2026-09-15T19:00:00.000Z"); // Tue 15:00 America/New_York

const RUN_SLOT_REF = makeFunctionReference<
  "mutation",
  { slotId: Id<"slots"> },
  { reserved: boolean; eventId: Id<"actionEvents"> | null; attemptId: string | null; stop: string | null; held: number }
>("tick:runSlot");

// ---------------------------------------------------------------------------
// Fixtures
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
    state: "planned",
    stateSince: now,
    updatedAt: now,
    nextStepId: "invite",
    nextDueAt: now - 1000,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    providerId: "provider-1",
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

function controlRowDoc(overrides: Record<string, unknown> = {}) {
  return { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: Date.now(), ...overrides } as any;
}

async function seedGlobalControl(t: T, overrides: Record<string, unknown> = {}) {
  await t.run((ctx) => ctx.db.insert("control", controlRowDoc(overrides)));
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

async function countAll(t: T, table: "actionEvents" | "outbox" | "decisions" | "runs"): Promise<number> {
  return await t.run(async (ctx) => (await ctx.db.query(table).collect()).length);
}

describe("tick.runSlot", () => {
  beforeEach(() => {
    // Reset first (a prior test's own try/finally may have already done
    // this, but never rely on that), then fake only `Date` at a fixed
    // in-window instant — see FIXED_NOW's own comment above. Individual
    // tests (e.g. "F5 named fixture") that need a DIFFERENT fixed instant
    // still call `vi.useFakeTimers()`/`vi.setSystemTime()` themselves and
    // restore with their own `finally { vi.useRealTimers(); }`, which simply
    // overrides this default for the duration of that one test.
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(FIXED_NOW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  test("F1: a seat with activeAttemptId set refuses govern:seat_locked and writes nothing else, whatever its age", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) =>
      ctx.db.insert(
        "seats",
        seatDoc({ activeAttemptId: "some-other-attempt", activeAttemptState: "in_flight", activeAttemptStartedAt: Date.now() - 24 * 60 * 60 * 1000 }),
      ),
    );
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const beforeEvents = await countAll(t, "actionEvents");
    const beforeOutbox = await countAll(t, "outbox");
    const beforeDecisions = await countAll(t, "decisions");

    const result = await t.mutation(RUN_SLOT_REF, { slotId });

    expect(result.stop).toBe("govern:seat_locked");
    expect(result.reserved).toBe(false);
    expect(await countAll(t, "actionEvents")).toBe(beforeEvents);
    expect(await countAll(t, "outbox")).toBe(beforeOutbox);
    expect(await countAll(t, "decisions")).toBe(beforeDecisions);

    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("expired");
    expect(slot?.expiredReason).toBe("govern:seat_locked");
  });

  test("U4: the seat-lane refusal files a balanced govern-stage run, {arrived:1, passed:0}, with a stop id keyed by the seat and a reason that is a lawful GOVERN_STOPS member", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) =>
      ctx.db.insert(
        "seats",
        seatDoc({ activeAttemptId: "some-other-attempt", activeAttemptState: "in_flight", activeAttemptStartedAt: Date.now() }),
      ),
    );
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBe("govern:seat_locked");

    const run = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("runId"), `slot:${slotId}:-`)).unique());
    expect(run).not.toBeNull();
    const governStage = run!.stages.find((s) => s.name === "govern");
    expect(governStage).toEqual(
      expect.objectContaining({
        name: "govern",
        arrived: 1,
        passed: 0,
        stops: [{ id: String(seatId), reason: "govern:seat_locked" }],
      }),
    );
    // The reason is a lawful member of the closed govern-stage vocabulary —
    // asserted by membership against the imported list, never a
    // hard-coded set, so this test tracks reasons.ts rather than
    // duplicating it.
    expect(REASONS.govern as readonly string[]).toContain(governStage!.stops[0].reason);
    expect(run!.balanced).toBe(true);
    // Exactly one "select" and one "govern" entry — the review finding
    // this reason-vocabulary fix travels with (WPU4f follow-up: a held
    // govern-reasoned row could otherwise land as a SECOND "govern" entry
    // in the same run).
    expect(run!.stages.filter((s) => s.name === "govern")).toHaveLength(1);
  });

  test("U4: two refusals on two different open slots of the same seat file two distinct runIds, both lawful under REASONS.govern", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) =>
      ctx.db.insert(
        "seats",
        seatDoc({ activeAttemptId: "some-other-attempt", activeAttemptState: "in_flight", activeAttemptStartedAt: Date.now() }),
      ),
    );
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotIdA: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));
    const slotIdB: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId, { index: 1 })));

    const resultA = await t.mutation(RUN_SLOT_REF, { slotId: slotIdA });
    const resultB = await t.mutation(RUN_SLOT_REF, { slotId: slotIdB });
    expect(resultA.stop).toBe("govern:seat_locked");
    expect(resultB.stop).toBe("govern:seat_locked");

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const runA = runs.find((r) => r.runId === `slot:${slotIdA}:-`);
    const runB = runs.find((r) => r.runId === `slot:${slotIdB}:-`);
    expect(runA).not.toBeUndefined();
    expect(runB).not.toBeUndefined();
    expect(runA!.runId).not.toBe(runB!.runId);

    const stopA = runA!.stages.find((s) => s.name === "govern")!.stops[0];
    const stopB = runB!.stages.find((s) => s.name === "govern")!.stops[0];
    expect(REASONS.govern as readonly string[]).toContain(stopA.reason);
    expect(REASONS.govern as readonly string[]).toContain(stopB.reason);
    // Both refusals are on the SAME seat lane, so they file the identical
    // id — the collision named in the F1 finding, proven rather than
    // asserted away.
    expect(stopA.id).toBe(String(seatId));
    expect(stopB.id).toBe(String(seatId));
  });

  test("WPU4f (root cause 6): a held candidate's own SEQUENCE_STOPS reason is filed on the sequence stage, never leaked onto the select stage of the run that reserves someone else", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId, { campaignId: "camp-a", live: false })));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId, { campaignId: "camp-b", live: true })));
    await seedSuppressionClear(t, "person-a");
    await seedSuppressionClear(t, "person-b");
    // Inserted FIRST so the due-queue walk evaluates (and holds) it before
    // ever reaching the eligible candidate below — same ordering as
    // sendpath.test.ts's own (c) scenario, which is where this defect was
    // first found (a held OTHER enrollment's reason leaking onto the
    // successful run's "select" stage).
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { enrollmentId: "camp-a#person-a", campaignId: "camp-a", personId: "person-a", orderKey: "order-a" }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { enrollmentId: "camp-b#person-b", campaignId: "camp-b", personId: "person-b", orderKey: "order-b" }),
      ),
    );
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true);
    expect(result.held).toBeGreaterThanOrEqual(1);

    const run = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("runId"), `slot:${slotId}:${result.attemptId}`)).unique());
    expect(run).not.toBeNull();

    const selectStage = run!.stages.find((s) => s.name === "select")!;
    // The held candidate's "sequence:copy_invalid" (rule 9, campaign not
    // live) never appears here — every remaining select-stage stop, if
    // any, is genuine SELECT_STOPS vocabulary.
    for (const stop of selectStage.stops) {
      expect(REASONS.select as readonly string[]).toContain(stop.reason);
    }
    expect(selectStage.stops.some((s) => s.reason === "sequence:copy_invalid")).toBe(false);

    // The held candidate's own reason lands on its OWN closed list's
    // stage instead, as a separate stage entry in the SAME run — balanced
    // on its own terms (arrived === passed(0) + stops.length).
    const sequenceStage = run!.stages.find((s) => s.name === "sequence");
    expect(sequenceStage).toBeDefined();
    expect(sequenceStage!.passed).toBe(0);
    expect(sequenceStage!.arrived).toBe(sequenceStage!.stops.length);
    expect(sequenceStage!.stops).toEqual([{ id: expect.any(String), reason: "sequence:copy_invalid" }]);

    // Every stage on this run obeys the per-stage law, not just the two
    // this test names directly.
    for (const stage of run!.stages) {
      expect(stage.arrived).toBe(stage.passed + stage.stops.length);
      for (const stop of stage.stops) {
        expect((REASONS as Record<string, readonly string[]>)[stage.name] ?? []).toContain(stop.reason);
      }
    }
  });

  test("F1: an attempt left uncertain blocks every later reserve on that seat, 24h elapsed included", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) =>
      ctx.db.insert("seats", seatDoc({ activeAttemptId: "stuck-attempt", activeAttemptState: "uncertain" })),
    );
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, { nextDueAt: Date.now() - 25 * 60 * 60 * 1000 })));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBe("govern:seat_locked");
    expect(result.reserved).toBe(false);
  });

  test("F5: an enrollment held with govern:no_window_today never blocks the next eligible row in the same queue", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-blocked");
    await seedSuppressionClear(t, "person-open");

    const now = Date.now();
    // Row A: a campaign window that can never open today (0 days active) —
    // held, never picked.
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, {
          enrollmentId: "camp-1#person-blocked",
          personId: "person-blocked",
          nextDueAt: now - 1000,
        }),
      ),
    );
    // Row B: eligible, due slightly later in insertion order so A is walked
    // first by the by_seat_and_nextDueAt ascending scan.
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, {
          enrollmentId: "camp-1#person-open",
          personId: "person-open",
          providerId: "provider-open",
          nextDueAt: now - 500,
        }),
      ),
    );

    // Make row A's own campaign window closed by giving IT a private
    // campaign with zero active days, while row B keeps the always-open one
    // from campaignDoc().
    const closedCampaignId = await t.run((ctx) =>
      ctx.db.insert(
        "campaigns",
        campaignDoc(seatId, { campaignId: "camp-closed", sendWindow: { startLocal: "00:00", endLocal: "23:59", days: [], source: "tab" } }),
      ),
    );
    await t.run(async (ctx) => {
      const blocked = await ctx.db
        .query("enrollments")
        .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-blocked"))
        .unique();
      if (blocked) await ctx.db.patch("enrollments", blocked._id, { campaignId: "camp-closed" });
    });
    void closedCampaignId;

    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });

    expect(result.reserved).toBe(true);
    expect(result.held).toBeGreaterThanOrEqual(1);

    const openEnrollment = await t.run((ctx) =>
      ctx.db
        .query("enrollments")
        .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-open"))
        .first(),
    );
    expect(openEnrollment?.state).toBe("invite_sending");

    const blockedEnrollment = await t.run((ctx) =>
      ctx.db
        .query("enrollments")
        .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-blocked"))
        .first(),
    );
    expect(blockedEnrollment?.state).toBe("planned");

    // Review finding (WPU4f follow-up): the RESERVED candidate (row B)
    // writes its own fixed "govern" stage entry (the governor's `decide`
    // call that let it through), while the HELD candidate (row A) carries
    // `govern:no_window_today` — a GOVERN_STOPS reason — re-homed by
    // `bucketHeldRows` onto a stage also named "govern". Before the fix
    // those were two SEPARATE entries named "govern" in the same `runs`
    // document; `tools/ingest/ledger.py` keys stages by name in a dict, so
    // the second would have silently clobbered/merged with the first.
    const run = await t.run((ctx) => ctx.db.query("runs").filter((q) => q.eq(q.field("runId"), `slot:${slotId}:${result.attemptId}`)).unique());
    expect(run).not.toBeNull();
    const governStages = run!.stages.filter((s) => s.name === "govern");
    expect(governStages).toHaveLength(1); // never two entries for the same stage name
    const governStage = governStages[0];
    expect(governStage.arrived).toBe(governStage.passed + governStage.stops.length);
    expect(governStage.passed).toBe(1); // row B's own reservation
    expect(governStage.stops).toEqual([{ id: String(blockedEnrollment!._id), reason: "govern:no_window_today" }]);
    expect(run!.balanced).toBe(true);
  });

  test("2026-10-09 live bug: a fresh order (state planned, nextDueAt never set) is found by the recovery scan and reserves its invite", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    // Exactly what orders.ts inserts: planned, nextStepId invite, nextDueAt undefined.
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", enrollmentDoc(seatId, { nextDueAt: undefined })),
    );
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).not.toBe("select:nothing_due");
    expect(result.reserved).toBe(true);
    const row = await t.run((ctx) => ctx.db.get(enrollmentId));
    expect(row?.nextDueAt).toBeTypeOf("number");
  });

  test("select:nothing_due when the scan finds no eligible row, and every held row is reported", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) =>
      ctx.db.insert("campaigns", campaignDoc(seatId, { campaignId: "camp-closed", sendWindow: { startLocal: "00:00", endLocal: "23:59", days: [], source: "tab" } })),
    );
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, { campaignId: "camp-closed" })));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBe("select:nothing_due");
    expect(result.reserved).toBe(false);
    expect(result.held).toBe(1);

    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("expired");
  });

  test("F3/round two F3: a released retry_once outbox row re-claims under a NEW attemptId with attemptHistory appended, and a second retry is refused", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, { nextDueAt: now - 1000 })));

    // A prior attempt on this exact actionKey failed with a positively
    // classified pre-request non-delivery (connection_failed) and record()
    // released the claim with disposition retry_once — the released-to-
    // claimed transition of round two F3.
    const actionKey = "camp-1#person-1#invite";
    const oldAttemptId = "camp-1#person-1#invite#1#1000";
    await t.run((ctx) =>
      ctx.db.insert("outbox", {
        actionKey,
        seatId,
        actionType: "invite",
        stepId: "invite",
        state: "released",
        attemptId: oldAttemptId,
        fence: 1,
        claimedAt: now - 5000,
        releasedAt: now - 4000,
        disposition: "retry_once",
        errorType: "connection_failed",
        reason: "send:rejected",
        retriesUsed: 0,
        noRetry: false,
        attemptHistory: [],
        bodyHash: "hash-invite",
      }),
    );

    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true);
    expect(result.attemptId).not.toBe(oldAttemptId);

    const outboxRows = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outboxRows).toHaveLength(1); // re-claimed IN PLACE, never a second row
    const row = outboxRows[0];
    expect(row.state).toBe("claimed");
    expect(row.attemptId).toBe(result.attemptId);
    expect(row.retriesUsed).toBe(1);
    expect(row.attemptHistory).toHaveLength(1);
    expect(row.attemptHistory[0]).toMatchObject({ attemptId: oldAttemptId, endState: "released" });

    // A second retry on this same actionKey (now retriesUsed: 1) is refused:
    // release it again and confirm the NEXT tick stops outbox:already_claimed
    // rather than arming a third attempt.
    await t.run((ctx) =>
      ctx.db.patch("outbox", row._id, { state: "released", releasedAt: now, disposition: "retry_once" }),
    );
    await t.run((ctx) => ctx.db.patch("seats", seatId, { activeAttemptId: undefined }));
    const enrollmentRow = await t.run((ctx) => ctx.db.query("enrollments").first());
    await t.run((ctx) => ctx.db.patch("enrollments", enrollmentRow!._id, { state: "planned" }));
    const planId2 = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId, { revision: 1 })));
    const slotId2 = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId2, seatId)));
    const second = await t.mutation(RUN_SLOT_REF, { slotId: slotId2 });
    expect(second.reserved).toBe(false);
    expect(second.stop).toBe("outbox:already_claimed");
  });

  test("withdrawal is an ordinary due step: an accept_window_closed row past withdrawDueAt is picked exactly like a message", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, {
          state: "accept_window_closed",
          nextStepId: "withdraw",
          nextDueAt: now - 1000,
          withdrawDueAt: now - 1000,
          invitationId: "inv-1",
          steps: [{ stepId: "invite", text: "", bodyHash: "hash-invite" }],
        }),
      ),
    );
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true);

    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox).toHaveLength(1);
    expect(outbox[0].stepId).toBe("withdraw");
    expect(outbox[0].actionType).toBe("withdraw");

    const enrollment = await t.run((ctx) => ctx.db.query("enrollments").first());
    // withdraw carries no *_sending state of its own — the row simply stays
    // accept_window_closed across the attempt.
    expect(enrollment?.state).toBe("accept_window_closed");
  });

  test("2026-10-19 S2: an invite past its 7-day accept window closes and gets its withdraw due date; a younger one stays invite_sent", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    const now = Date.now();
    const sent = (personId: string, inviteSentAt: number) => {
      const doc = enrollmentDoc(seatId, {
        enrollmentId: `camp-1#${personId}`,
        personId,
        state: "invite_sent",
        inviteSentAt,
        invitationId: `inv-${personId}`,
      });
      delete doc.nextStepId;
      delete doc.nextDueAt;
      return doc;
    };
    const oldId: Id<"enrollments"> = await t.run((ctx) => ctx.db.insert("enrollments", sent("person-old", now - 8 * DAY)));
    const youngId: Id<"enrollments"> = await t.run((ctx) => ctx.db.insert("enrollments", sent("person-young", now - 3 * DAY)));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(false); // the withdraw is weeks away; nothing else is due

    const old = await t.run((ctx) => ctx.db.get("enrollments", oldId));
    expect(old?.state).toBe("accept_window_closed");
    expect(old?.nextStepId).toBe("withdraw");
    expect(old?.withdrawDueAt).toBeGreaterThan(now + 10 * DAY); // 21 business days from the invite
    expect(old?.nextDueAt).toBe(old?.withdrawDueAt);
    const young = await t.run((ctx) => ctx.db.get("enrollments", youngId));
    expect(young?.state).toBe("invite_sent");
    expect(young?.nextDueAt).toBeUndefined();
  });

  test("2026-10-19 S3: an invite reserve hands the governor the seat's real accept cohort; below the floor it flags, not halts", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const now = Date.now();
    for (let i = 0; i < 30; i++) {
      await t.run((ctx) =>
        ctx.db.insert("observedInvitations", {
          seatId,
          invitedUserId: `member-${i}`,
          firstSeenAt: now - 10 * DAY,
          sentAt: now - 10 * DAY,
          lastSeenPendingAt: now - 10 * DAY,
          coverageAtLastSeen: "full",
          ...(i < 3 ? { acceptConfirmedAt: now - 9 * DAY } : {}),
        }),
      );
    }
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true); // ACCEPT_RATE_ENFORCED is false: no halt

    const decisions = await t.run((ctx) => ctx.db.query("decisions").collect());
    const invite = decisions.find((d) => d.actionType === "invite");
    expect(invite?.snapshot.acceptDenominator).toBe(30);
    expect(invite?.snapshot.acceptRate).toBeCloseTo(0.1);
  });

  // 2026-10-19 capacity fixes ------------------------------------------------
  function sentEvent(seatId: Id<"seats">, actionType: string, at: number, completedAt: number) {
    return {
      seatId,
      actionType,
      reservedAt: at,
      chargeAt: at,
      chargeBasis: "begin_send",
      resolvedAt: completedAt,
      completedAt,
      source: "machine",
      cost: 1,
      outcome: "sent",
      actionKey: `camp-1#someone-${at}#${actionType === "invite" ? "invite" : "m1"}`,
      fence: 1,
    } as any;
  }

  async function scheduledRunSlots(t: T) {
    return await t.run(async (ctx) =>
      (await ctx.db.system.query("_scheduled_functions").collect()).filter((r) => r.name === "tick:runSlot" && r.state.kind === "pending"),
    );
  }

  test("2026-10-19 C1: a slot blocked only by yesterday's sends (rolling day cap) stays open and re-runs when the oldest ages out", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("actionEvents", sentEvent(seatId, "invite", now - 23 * 3_600_000, now - 23 * 3_600_000 + 5000)));
    await t.run((ctx) => ctx.db.insert("actionEvents", sentEvent(seatId, "invite", now - 22 * 3_600_000, now - 22 * 3_600_000 + 5000)));
    const planId = await t.run((ctx) =>
      ctx.db.insert("dayPlans", dayPlanDoc(seatId, { drawnCap: 2, windowClose: new Date(now + 3 * 3_600_000).toISOString() })),
    );
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(false);
    expect(result.stop).toBe("govern:day_cap_spent");

    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("open");
    expect(slot?.at).toBe(now - 23 * 3_600_000 + DAY); // the oldest send's age-out
    const jobs = await scheduledRunSlots(t);
    expect(jobs.map((j) => j.scheduledTime)).toEqual([now + 3_600_000]);
  });

  test("2026-10-19 C1: when the wait ends after today's window closes, the slot still expires as before", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("actionEvents", sentEvent(seatId, "invite", now - 3_600_000, now - 3_600_000 + 5000)));
    const planId = await t.run((ctx) =>
      ctx.db.insert("dayPlans", dayPlanDoc(seatId, { drawnCap: 1, windowClose: new Date(now + 3 * 3_600_000).toISOString() })),
    );
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    await t.mutation(RUN_SLOT_REF, { slotId });
    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("expired");
    expect(slot?.expiredReason).toBe("govern:day_cap_spent");
  });

  test("2026-10-19 C2: a slot that lands inside the 90s gap after the previous send's finish re-runs when the gap clears", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("actionEvents", sentEvent(seatId, "invite", now - 60_000, now - 30_000)));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId, { windowClose: new Date(now + 3 * 3_600_000).toISOString() })));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBe("govern:min_gap");
    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("open");
    expect(slot?.at).toBe(now - 30_000 + 90_000);
  });

  test("2026-10-19 C3: an m1 that takes a slot adds one replacement slot later the same day", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { state: "connected", acceptDetectedAt: now - 10 * DAY, invitationId: "inv-1", nextStepId: "m1", nextDueAt: now - 1000 }),
      ),
    );
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId, { windowClose: new Date(now + 3 * 3_600_000).toISOString() })));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true);
    const slots = await t.run((ctx) => ctx.db.query("slots").withIndex("by_plan_and_index", (q) => q.eq("planId", planId)).collect());
    expect(slots.map((x) => [x.index, x.state])).toEqual([
      [0, "consumed"],
      [1, "open"],
    ]);
    expect(slots[1].at).toBe(now + 180_000);
    expect(slots[1].jobId).toBeDefined();
  });

  test("2026-10-19 C5: an old order with no nextDueAt (recovered) is walked before a newer due order", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-new");
    await seedSuppressionClear(t, "person-old");
    const now = Date.now();
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, { enrollmentId: "camp-1#person-new", personId: "person-new", orderKey: "order-new", orderAcceptedAt: now - 2000 }),
      ),
    );
    const old = enrollmentDoc(seatId, {
      enrollmentId: "camp-1#person-old",
      personId: "person-old",
      orderKey: "order-old",
      orderAcceptedAt: now - 10 * DAY,
      providerId: "provider-old",
    });
    delete old.nextStepId;
    delete old.nextDueAt;
    await t.run((ctx) => ctx.db.insert("enrollments", old));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true);
    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox.map((o) => o.actionKey)).toEqual(["camp-1#person-old#invite"]);
  });

  test("recovery scan: a connected row given no nextDueAt (e.g. an accept detected without recomputing the due queue) is still found and m1 is reserved, backfilling nextDueAt", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    const base = enrollmentDoc(seatId, {
      state: "connected",
      acceptDetectedAt: now - 10 * DAY,
      invitationId: "inv-1",
    });
    delete base.nextStepId;
    delete base.nextDueAt;
    const enrollmentId: Id<"enrollments"> = await t.run((ctx) => ctx.db.insert("enrollments", base));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const before = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(before?.nextDueAt).toBeUndefined();

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(true);

    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox).toHaveLength(1);
    expect(outbox[0].stepId).toBe("m1");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.nextStepId).toBe("m1");
    expect(enrollment?.nextDueAt).toBeDefined();
    expect(enrollment?.state).toBe("m1_sending");
  });

  test("recovery scan: a connected row's own delay is respected — a due date backfilled into the FUTURE holds with select:not_due instead of firing early", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    // m1 waits the PREVIOUS step's delayAfterDays (2026-10-09 fix): a
    // 3-day wait after the invite puts m1's due date in the future.
    const steps = [{ stepId: "invite", delayAfterDays: 3 }, ...campaignDoc(seatId).steps];
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId, { steps })));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    // acceptDetectedAt just now: m1's 3-business-day delay puts its due
    // date days in the future, not now.
    const base = enrollmentDoc(seatId, { state: "connected", acceptDetectedAt: now, invitationId: "inv-1" });
    delete base.nextStepId;
    delete base.nextDueAt;
    const enrollmentId: Id<"enrollments"> = await t.run((ctx) => ctx.db.insert("enrollments", base));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.reserved).toBe(false);
    expect(result.stop).toBe("select:nothing_due");
    expect(result.held).toBeGreaterThanOrEqual(1);

    // Never fired early, but no longer invisible either: nextDueAt is now
    // backfilled to the real future due date instead of staying unset.
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("connected");
    expect(enrollment?.nextStepId).toBe("m1");
    expect(enrollment?.nextDueAt).toBeGreaterThan(now);

    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox).toHaveLength(0);
  });

  test("dry run no longer blocks the reserve at select time — a dry-run seat still reserves, schedules send.run, and writes a full run report (PRD §3.4 puts the dry-run gate in beginSend)", async () => {
    const t = newT();
    await seedGlobalControl(t, { dryRun: true });
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId)));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBeNull();
    expect(result.reserved).toBe(true);

    const decisions = await t.run((ctx) => ctx.db.query("decisions").collect());
    expect(decisions).toHaveLength(1);
    expect(decisions[0].verdict).toBe("allow");

    const events = await t.run((ctx) => ctx.db.query("actionEvents").collect());
    expect(events).toHaveLength(1);
    expect(events[0].outcome).toBe("reserved");

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs.some((r) => r.applied === true)).toBe(true);

    const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
    expect(slot?.state).toBe("consumed");
  });

  test("govern:window_unreadable fails the whole slot closed when a window read comes back at WINDOW_ROW_CAP", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, { nextDueAt: now - 1000 })));
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    // Import WINDOW_ROW_CAP's value (2000) indirectly via the module — kept
    // as a literal here since importing tick.ts's own export would pull the
    // whole module graph into the fixture-generation loop below, which is
    // fine, but the literal is what the assertion is actually about.
    const CAP = 2000;
    await t.run(async (ctx) => {
      for (let i = 0; i < CAP; i++) {
        await ctx.db.insert("actionEvents", {
          seatId,
          actionType: "invite",
          reservedAt: now - i,
          chargeAt: now - i,
          chargeBasis: "reserved",
          source: "machine",
          cost: 1,
          outcome: "sent",
          fence: 0,
          resolvedAt: now - i,
          completedAt: now - i,
        });
      }
    });

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBe("govern:window_unreadable");
  }, 30_000);

  test("F5 named fixture: a narrow-window li/content/L2/Manager/no-note row for a Pacific recipient holds with govern:no_window_today on mahan-throwaway (Dubai) and never blocks a sendable li/podcast/L4/Owner/note row for an Eastern recipient in the same queue", async () => {
    vi.useFakeTimers();
    try {
      // A fixed Monday, fully owned by the test (no wall-clock dependency):
      // 14:00 UTC = 18:00 Asia/Dubai (inside the 07:00-23:00 sanity range,
      // an active weekday) = 10:00 America/New_York (inside its 09:00-17:00
      // recipient-local window) = 07:00 America/Los_Angeles.
      const NOW = Date.UTC(2026, 8, 21, 14, 0, 0);
      vi.setSystemTime(NOW);

      const t = newT();
      await seedGlobalControl(t);
      const seatId: Id<"seats"> = await t.run((ctx) =>
        ctx.db.insert(
          "seats",
          seatDoc({
            seatId: "mahan-throwaway",
            owner: "mahan",
            label: "Mahan throwaway",
            timezone: "Asia/Dubai",
            activeDays: [1, 2, 3, 4, 5],
          }),
        ),
      );

      // li/podcast/L4/Owner/note — the default recipient-local 09:00-17:00
      // window, which comfortably intersects Dubai's sanity range for an
      // Eastern recipient (PRD §2.3/§7.5 default).
      const podcastCampaignId = await t.run((ctx) =>
        ctx.db.insert(
          "campaigns",
          campaignDoc(seatId, {
            campaignId: "li/podcast/L4/Owner/note",
            variant: "note",
            noteRequiresHook: true,
            sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
          }),
        ),
      );
      // li/content/L2/Manager/no-note — a deliberately narrow 12:00-13:00
      // recipient-local window (source "tab") that this file's own probe
      // proved has ZERO intersection with a Dubai seat's sanity range for
      // an America/Los_Angeles recipient on this date.
      const contentCampaignId = await t.run((ctx) =>
        ctx.db.insert(
          "campaigns",
          campaignDoc(seatId, {
            campaignId: "li/content/L2/Manager/no-note",
            variant: "no-note",
            noteRequiresHook: false,
            sendWindow: { startLocal: "12:00", endLocal: "13:00", days: [1, 2, 3, 4, 5], source: "tab" },
          }),
        ),
      );
      void podcastCampaignId;
      void contentCampaignId;

      await seedSuppressionClear(t, "person-eastern-sendable");
      await seedSuppressionClear(t, "person-pacific-held");

      const anchor = NOW - 60 * 60 * 1000; // one hour before "now", same day

      // The held row: America/Los_Angeles recipient on the narrow campaign.
      // Inserted FIRST so it sorts before the sendable row on
      // by_seat_and_nextDueAt and would block a naive implementation.
      await t.run((ctx) =>
        ctx.db.insert(
          "enrollments",
          enrollmentDoc(seatId, {
            enrollmentId: "li/content/L2/Manager/no-note#person-pacific-held",
            campaignId: "li/content/L2/Manager/no-note",
            personId: "person-pacific-held",
            providerId: "provider-pacific",
            state: "planned",
            nextStepId: "invite",
            nextDueAt: NOW - 2000,
            orderAcceptedAt: anchor,
            recipientTimezone: "America/Los_Angeles",
            recipientTzSource: "state",
            steps: [],
          }),
        ),
      );

      // The sendable row: America/New_York recipient on the default-window
      // campaign, due slightly later so the scan visits the held row first.
      await t.run((ctx) =>
        ctx.db.insert(
          "enrollments",
          enrollmentDoc(seatId, {
            enrollmentId: "li/podcast/L4/Owner/note#person-eastern-sendable",
            campaignId: "li/podcast/L4/Owner/note",
            personId: "person-eastern-sendable",
            providerId: "provider-eastern",
            state: "planned",
            nextStepId: "invite",
            nextDueAt: NOW - 1000,
            orderAcceptedAt: anchor,
            recipientTimezone: "America/New_York",
            recipientTzSource: "state",
            steps: [],
          }),
        ),
      );

      const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
      const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

      const result = await t.mutation(RUN_SLOT_REF, { slotId });

      // The held Pacific row never blocks the sendable Eastern row: the
      // slot still reserves, on the other enrollment.
      expect(result.reserved).toBe(true);
      expect(result.held).toBeGreaterThanOrEqual(1);

      const eastern = await t.run((ctx) =>
        ctx.db
          .query("enrollments")
          .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-eastern-sendable"))
          .first(),
      );
      expect(eastern?.state).toBe("invite_sending");

      const pacific = await t.run((ctx) =>
        ctx.db
          .query("enrollments")
          .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-pacific-held"))
          .first(),
      );
      // Held, not advanced, and not consumed by the slot that went to the
      // other row.
      expect(pacific?.state).toBe("planned");

      const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
      expect(outbox).toHaveLength(1);
      expect(outbox[0].actionKey).toContain("person-eastern-sendable");
    } finally {
      vi.useRealTimers();
    }
  });

  test("govern FLAGS are a separate array from stops: a near-day-limit reserve still ALLOWS and counts as passed, and the flag never touches arrived = passed + stopped", async () => {
    const t = newT();
    await seedGlobalControl(t);
    const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
    await seedSuppressionClear(t, "person-1");
    const now = Date.now();
    await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, { nextDueAt: now - 1000 })));
    // dayPlans.drawnCap is 16 (this file's own dayPlanDoc default), and the
    // seat is `governState: "active"`, so effectiveDayCap === drawnCap
    // (pacing.ts). 15 already-resolved invite sends inside the last 24h,
    // plus this reservation's own cost of 1, hits 16 exactly:
    // `dayUsedRaw + cost >= dayCap` fires govern:near_day_limit — but 16 is
    // still under the seat's hardStopDay of 20, so the verdict stays
    // "allow", never a stop.
    // Spaced 5 minutes apart (well past pacing.ts's 90-second min-gap
    // floor) so the ONLY flag this reservation trips is near_day_limit,
    // never govern:min_gap.
    await t.run(async (ctx) => {
      for (let i = 1; i <= 15; i++) {
        await ctx.db.insert("actionEvents", {
          seatId,
          actionType: "invite",
          reservedAt: now - i * 5 * 60_000,
          chargeAt: now - i * 5 * 60_000,
          chargeBasis: "reserved",
          source: "machine",
          cost: 1,
          outcome: "sent",
          fence: 0,
          resolvedAt: now - i * 5 * 60_000,
          completedAt: now - i * 5 * 60_000,
        });
      }
    });
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const slotId = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));

    const result = await t.mutation(RUN_SLOT_REF, { slotId });
    expect(result.stop).toBeNull();
    expect(result.reserved).toBe(true);

    const decisions = await t.run((ctx) => ctx.db.query("decisions").collect());
    expect(decisions).toHaveLength(1);
    expect(decisions[0].verdict).toBe("allow");
    expect(decisions[0].reason).toBeFalsy(); // an "allow" carries no stop reason

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    const govern = runs[0].stages.find((s) => s.name === "govern");
    expect(govern).toBeDefined();
    if (!govern) return;
    // The flag lives on `flags`, never on `stops` — a flag is informational
    // and must never be countable as a stop.
    expect(govern.stops).toHaveLength(0);
    expect(govern.flags.some((f) => f.reason === "govern:near_day_limit")).toBe(true);
    // The ledger law itself: arrived = passed + stopped (stops.length), and
    // a non-empty flags array changes neither side of that equation.
    expect(govern.arrived).toBe(govern.passed + govern.stops.length);
    expect(govern.passed).toBe(1);
  });
});


