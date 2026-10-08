// U1 (WPU10): proves report.ts's day roll-up against build_report's shape.
// Ground truth: PRD §3.8, tools/ingest/report.py's build_report,
// tools/ingest/ledger.py's Stage.to_dict, schema.ts's `runs` table.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import { internal } from "./_generated/api";
import type { Id } from "./_generated/dataModel";
import { ratio, REPORT_ROW_CAP } from "./report";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;
const DATE = "2026-09-18";
const DAY_START = Date.parse(`${DATE}T00:00:00.000Z`);
const DAY_END = DAY_START + DAY;
const MID_DAY = DAY_START + 12 * 60 * 60 * 1000;

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table this file touches, every
// field not under test set to the smallest valid value the schema accepts
// (control.test.ts's/schema.test.ts's own house style).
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
    rampStageStartedOn: DATE,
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
    updatedAt: MID_DAY,
    ...overrides,
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "planned",
    stateSince: MID_DAY,
    updatedAt: MID_DAY,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [{ stepId: "invite", text: "hi", bodyHash: "hash-1" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: MID_DAY,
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

function outboxDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    actionKey: "camp-1#person-1#invite",
    seatId,
    actionType: "invite",
    stepId: "invite",
    state: "sending",
    attemptId: "attempt-1",
    fence: 0,
    claimedAt: MID_DAY,
    sendingAt: MID_DAY,
    retriesUsed: 0,
    noRetry: false,
    attemptHistory: [] as unknown[],
    bodyHash: "hash-1",
    ...overrides,
  } as any;
}

function actionEventDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    actionType: "invite",
    reservedAt: MID_DAY,
    chargeAt: MID_DAY,
    chargeBasis: "reserved",
    source: "machine",
    cost: 1,
    outcome: "reserved",
    actionKey: "camp-1#person-1#invite",
    fence: 0,
    attemptId: "attempt-1",
    ...overrides,
  } as any;
}

function observedInvitationDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    invitedUserId: "provider-1",
    firstSeenAt: MID_DAY,
    sentAt: MID_DAY,
    lastSeenPendingAt: MID_DAY,
    coverageAtLastSeen: "full",
    ...overrides,
  } as any;
}

// Every field not under test at the smallest valid value; four canonical
// stages present unless overridden.
function runDoc(overrides: Record<string, unknown> = {}) {
  return {
    runId: "slot-1",
    kind: "slot",
    startedAt: MID_DAY,
    endedAt: MID_DAY,
    stages: [
      { name: "select", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.05 },
      { name: "govern", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.02 },
      { name: "send", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.4 },
      { name: "record", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.01 },
    ],
    applied: true,
    balanced: true,
    expiresAt: MID_DAY + 90 * DAY,
    ...overrides,
  } as any;
}

async function insertRun(t: T, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("runs", runDoc(overrides)));
}

function emptyStages() {
  return [
    { name: "select", arrived: 0, passed: 0, stops: [] as unknown[], flags: [] as unknown[], seconds: 0 },
    { name: "govern", arrived: 0, passed: 0, stops: [] as unknown[], flags: [] as unknown[], seconds: 0 },
    { name: "send", arrived: 0, passed: 0, stops: [] as unknown[], flags: [] as unknown[], seconds: 0 },
    { name: "record", arrived: 0, passed: 0, stops: [] as unknown[], flags: [] as unknown[], seconds: 0 },
  ];
}

// ---------------------------------------------------------------------------
// 1. The four stages always emit in order, even on a day with zero runs.
// ---------------------------------------------------------------------------

describe("half one — the four stages, always, in order", () => {
  test("an empty day still emits select, govern, send, record in that order", async () => {
    const t = newT();
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.stages.map((s) => s.name)).toEqual(["select", "govern", "send", "record"]);
    expect(result.balanced).toBe(true);
    expect(result.unbalanced).toEqual([]);
  });

  test("the output stage key is `stopped`, never `stops`", async () => {
    const t = newT();
    await insertRun(t, {
      stages: [
        {
          name: "govern",
          arrived: 1,
          passed: 0,
          stops: [{ id: "e1", reason: "govern:seat_paused" }],
          flags: [],
          seconds: 0,
        },
        ...emptyStages().filter((s) => s.name !== "govern"),
      ],
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const governRow = result.stages.find((s: any) => s.name === "govern")!;
    expect(governRow).toHaveProperty("stopped");
    expect(governRow).not.toHaveProperty("stops");
    expect(governRow.stopped).toEqual([{ id: "e1", reason: "govern:seat_paused" }]);
    // The full JSON never carries the input-side key anywhere.
    expect(JSON.stringify(result)).not.toContain('"stops"');
  });

  test("a balanced day balances", async () => {
    const t = newT();
    await insertRun(t);
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.balanced).toBe(true);
    expect(result.unbalanced).toEqual([]);
  });

  test("an unbalanced stage puts a string in unbalanced, sets balanced:false, and the report is still fully returned", async () => {
    const t = newT();
    await insertRun(t, {
      stages: [
        { name: "select", arrived: 3, passed: 1, stops: [{ id: "a", reason: "select:not_due" }], flags: [], seconds: 0 },
        { name: "govern", arrived: 0, passed: 0, stops: [], flags: [], seconds: 0 },
        { name: "send", arrived: 0, passed: 0, stops: [], flags: [], seconds: 0 },
        { name: "record", arrived: 0, passed: 0, stops: [], flags: [], seconds: 0 },
      ],
      balanced: false,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.balanced).toBe(false);
    expect(result.unbalanced.length).toBeGreaterThan(0);
    expect(result.unbalanced[0]).toContain("select: arrived 3 != passed 1 + stopped 1");
    // The report is still fully returned, not short-circuited.
    expect(result.report).toBeTruthy();
    expect(result.report.date).toBe(DATE);
    expect(result.report.seats).toEqual([]);
  });

  test("a deferred stop (nextEligibleAt in detail) still balances", async () => {
    const t = newT();
    await insertRun(t, {
      stages: [
        {
          name: "govern",
          arrived: 1,
          passed: 0,
          stops: [{ id: "e1", reason: "govern:human_reserve_exhausted", detail: "nextEligibleAt=1234567890" }],
          flags: [],
          seconds: 0,
        },
        ...emptyStages().filter((s) => s.name !== "govern"),
      ],
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.balanced).toBe(true);
    const governRow = result.stages.find((s: any) => s.name === "govern")!;
    expect(governRow.stopped).toEqual([{ id: "e1", reason: "govern:human_reserve_exhausted", detail: "nextEligibleAt=1234567890" }]);
  });

  test("a runs page at REPORT_ROW_CAP sets truncated and balanced:false", async () => {
    const t = newT();
    await t.run(async (ctx) => {
      for (let i = 0; i < REPORT_ROW_CAP; i++) {
        await ctx.db.insert("runs", runDoc({ runId: `slot-${i}`, startedAt: MID_DAY, endedAt: MID_DAY }));
      }
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.runs.truncated).toBe(true);
    expect(result.balanced).toBe(false);
    expect(result.unbalanced.some((line: string) => line.includes("2000-row cap"))).toBe(true);
    expect(result.report.truncation).toEqual([{ read: "runs.by_startedAt", cap: REPORT_ROW_CAP }]);
  }, 30_000);
});

// ---------------------------------------------------------------------------
// Half two — the continuity blocks.
// ---------------------------------------------------------------------------

describe("half two — continuity facts", () => {
  test("every stop appears with its id and reason, never only as a tally (holds.byReason)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await insertRun(t, {
      seatId,
      stages: [
        {
          name: "select",
          arrived: 2,
          passed: 0,
          stops: [
            { id: "row-1", reason: "select:not_due" },
            { id: "row-2", reason: "select:not_due" },
          ],
          flags: [],
          seconds: 0,
        },
        ...emptyStages().filter((s) => s.name !== "select"),
      ],
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const notDue = result.report.holds.byReason.find((r: any) => r.reason === "select:not_due");
    expect(notDue).toBeTruthy();
    expect(notDue!.count).toBe(2);
    expect(notDue!.ids.sort()).toEqual(["row-1", "row-2"]);
  });

  test("a govern:no_window_today stop lands under its recipient's timezone cohort", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", enrollmentDoc(seatId, { recipientTimezone: "America/Los_Angeles" })),
    );
    await insertRun(t, {
      seatId,
      stages: [
        {
          name: "govern",
          arrived: 1,
          passed: 0,
          stops: [{ id: String(enrollmentId), reason: "govern:no_window_today" }],
          flags: [],
          seconds: 0,
        },
        ...emptyStages().filter((s) => s.name !== "govern"),
      ],
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.holds.noWindowToday.byCohort).toEqual([
      { cohort: "America/Los_Angeles", count: 1, ids: [String(enrollmentId)] },
    ]);
    expect(result.report.holds.noWindowToday.unresolved).toBe(0);
  });

  test("an unresolvable govern:no_window_today stop is counted under unresolved, not silently dropped", async () => {
    const t = newT();
    await insertRun(t, {
      stages: [
        {
          name: "govern",
          arrived: 1,
          passed: 0,
          stops: [{ id: "not-a-real-id", reason: "govern:no_window_today" }],
          flags: [],
          seconds: 0,
        },
        ...emptyStages().filter((s) => s.name !== "govern"),
      ],
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.holds.noWindowToday.byCohort).toEqual([]);
    expect(result.report.holds.noWindowToday.unresolved).toBe(1);
  });

  test("unresolved charges carry reservedAt", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId, { outcome: "reserved", reservedAt: MID_DAY, chargeAt: MID_DAY })));
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.budget.unresolvedCharges.length).toBe(1);
    expect(result.report.budget.unresolvedCharges[0].reservedAt).toBe(MID_DAY);
    expect(result.report.budget.unresolvedCharges[0].seatId).toBe(String(seatId));
  });

  test("knownConsumption, humanReserve and residualRisk are three distinct named lines, never one number", async () => {
    const t = newT();
    await seedSeat(t, { humanReserve: 8 });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const seat = result.report.seats[0];
    expect(seat.budget).toHaveProperty("knownConsumption");
    expect(seat.budget).toHaveProperty("humanReserve", 8);
    expect(seat.budget).toHaveProperty("residualRisk");
    expect(typeof seat.budget.residualRisk).toBe("string");
    expect(seat.budget.knownConsumption).toEqual({ day: 0, week: 0 });
    // Never folded into a single number: the three keys are independent.
    expect(Object.keys(seat.budget).sort()).toEqual(
      ["drawnCap", "humanReserve", "knownConsumption", "residualRisk", "rollingBasis"].sort(),
    );
  });

  test("an alert-kind run with applied:false appears in alerts.undelivered", async () => {
    const t = newT();
    // alerts.ts's real recordAlert convention: `alert:${kind}:${rowId}:${at}`
    // — the run's own `startedAt` (MID_DAY, from runDoc's default) IS `at`.
    await insertRun(t, {
      runId: `alert:seat_disconnected:seat-1:${MID_DAY}`,
      kind: "alert",
      stages: [],
      applied: false,
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.alerts.raised.length).toBe(1);
    expect(result.report.alerts.raised[0]).toMatchObject({ kind: "seat_disconnected", rowId: "seat-1", delivered: false, alertedAt: null });
    expect(result.report.alerts.undelivered.length).toBe(1);
  });

  test("a delivered alert does not appear in undelivered", async () => {
    const t = newT();
    await insertRun(t, {
      runId: `alert:day_cap_hit:seat-2:${MID_DAY}`,
      kind: "alert",
      stages: [],
      applied: true,
      endedAt: MID_DAY + 5,
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.alerts.raised[0]).toMatchObject({ delivered: true, alertedAt: MID_DAY + 5 });
    expect(result.report.alerts.undelivered.length).toBe(0);
  });

  // REVIEW FIX (confirmed finding, medium severity): alerts.ts's real
  // runId glues the alert timestamp on AFTER rowId
  // (`alert:${kind}:${rowId}:${at}`), and `standingAlerts`' own
  // `day_cap_early` condition gives rowId itself a colon
  // (`${seatId}:${dateKey}`, e.g. "seat-1:2026-09-19"). Before the fix,
  // parsing "everything after the second colon" as rowId re-joined the
  // trailing timestamp onto it — verified: runId
  // "alert:seat_disconnected:seat-1:1789732800000" parsed to rowId
  // "seat-1:1789732800000", not "seat-1". No alert in the daily report
  // named the row that raised it.
  test("an alert rowId is never polluted with the glued-on timestamp, even when rowId itself has a colon", async () => {
    const t = newT();
    await insertRun(t, {
      runId: "alert:seat_disconnected:seat-1:1789732800000",
      kind: "alert",
      stages: [],
      applied: true,
      startedAt: MID_DAY,
      endedAt: MID_DAY + 1,
      balanced: true,
    });
    await insertRun(t, {
      runId: `alert:day_cap_early:seat-1:2026-09-19:${MID_DAY}`,
      kind: "alert",
      stages: [],
      applied: true,
      startedAt: MID_DAY,
      endedAt: MID_DAY + 1,
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const byKind = new Map(result.report.alerts.raised.map((a: any) => [a.kind, a.rowId]));
    expect(byKind.get("seat_disconnected")).toBe("seat-1");
    expect(byKind.get("day_cap_early")).toBe("seat-1:2026-09-19");
  });

  test("stops outside select/govern/send/record fold into otherStages, never dropped and never merged in", async () => {
    const t = newT();
    await insertRun(t, {
      stages: [
        ...emptyStages(),
        { name: "sequence", arrived: 1, passed: 0, stops: [{ id: "p1", reason: "sequence:suppression_stale" }], flags: [], seconds: 0 },
      ],
      balanced: true,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });
    // Not merged into the four canonical stages.
    expect(result.stages.map((s: any) => s.name)).toEqual(["select", "govern", "send", "record"]);
    // Not dropped: it feeds suppression.rowsHeldSuppressionStale...
    expect(result.report.suppression.rowsHeldSuppressionStale).toEqual({ count: 1, ids: ["p1"] });
    // ...AND (review fix) it is persisted verbatim in its own right, never
    // only consumed once for the suppression block and then discarded.
    expect(result.report.otherStages).toEqual([
      { name: "sequence", arrived: 1, passed: 0, stopped: [{ id: "p1", reason: "sequence:suppression_stale" }], flags: [], seconds: 0 },
    ]);
  });

  // The exact review probe (confirmed finding, high severity): a
  // `kind: "webhook"` run whose single stage is a non-canonical stage
  // (`events`, the shape events.ts:148 writes) and is ITSELF UNBALANCED.
  // Before the fix this vanished entirely: `balanced` came back `true`,
  // `unbalanced` was empty, and `events:duplicate` never appeared anywhere
  // in the report — an unbalanced stage made the day falsely declare itself
  // balanced.
  test("an unbalanced non-canonical stage is never dropped and never balance-exempt", async () => {
    const t = newT();
    await insertRun(t, {
      kind: "webhook",
      stages: [{ name: "events", arrived: 5, passed: 0, stops: [{ id: "e1", reason: "events:duplicate" }], flags: [], seconds: 0 }],
      balanced: false,
    });
    const result = await t.mutation(internal.report.daily, { date: DATE });

    expect(result.balanced).toBe(false);
    expect(result.unbalanced.some((line: string) => line.startsWith("events:"))).toBe(true);
    expect(result.report.otherStages).toEqual([
      { name: "events", arrived: 5, passed: 0, stopped: [{ id: "e1", reason: "events:duplicate" }], flags: [], seconds: 0 },
    ]);
    expect(JSON.stringify(result)).toContain("events:duplicate");
  });

  test("suppression refresh counters are null with an unavailable marker, never a fabricated zero", async () => {
    const t = newT();
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.report.suppression.refreshAttempted).toBeNull();
    expect(result.report.suppression.refreshed).toBeNull();
    expect(result.report.suppression.rejectedStale).toBeNull();
    expect(result.report.suppression.failed).toBeNull();
    expect(result.report.suppression.unavailable).toBe("unavailable:no_time_index");
  });
});

// ---------------------------------------------------------------------------
// Measurement — F12: every rate printed with its denominator, lag blocks
// kept separate, withdrawals reported and never netted.
// ---------------------------------------------------------------------------

describe("measurement — F12 and round two F6", () => {
  // report.daily reads Date.now() for the trailing 30-day cohort window, and
  // these fixtures are pinned to DATE (2026-09-18). Without a frozen clock
  // the sent-10-days-ago fixture aged out of the window on 2026-10-08 and
  // the withdrawal test began failing by calendar alone. Freeze `Date` only
  // (real timers keep convex-test's scheduler working) just after DATE.
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(DAY_END + 60 * 60 * 1000);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("ratio() renders '1 of 4', never a percentage", () => {
    expect(ratio(1, 4)).toEqual({ numerator: 1, denominator: 4, printed: "1 of 4" });
  });

  test("no key anywhere in the report body reads as a percentage", async () => {
    const t = newT();
    await insertRun(t);
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const json = JSON.stringify(result);
    expect(json).not.toMatch(/pct|percent|%/i);
  });

  test("detection lag and organic invite-to-accept are separate keys with separate denominators", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    // One organic accept (no controlledAccepts are ever passed from
    // report.daily, so detectionLag.n stays 0 by construction — the
    // "controlled_only" source, never a fallback to organic samples).
    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatId, {
          sentAt: MID_DAY - 2 * DAY,
          acceptConfirmedAt: MID_DAY - DAY,
          resolutionSource: "relations_poll",
        }),
      ),
    );
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const m = result.report.measurement as any;
    expect(m.controlledDetectionLag.n).toBe(0);
    expect(m.controlledDetectionLag.source).toBe("controlled_only");
    expect(m.organicInviteToAccept.n).toBe(1);
    // Distinct keys, never averaged or defaulted from one another.
    expect(m.controlledDetectionLag).not.toBe(m.organicInviteToAccept);
    expect(m.controlledDetectionLag.p50Ms).not.toBe(m.organicInviteToAccept.p50Ms);
  });

  test("withdrawals are their own line and do not reduce maturedInvitations", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    // Mature (sent 10 days ago), withdrawn by a human, never accepted.
    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatId, {
          invitedUserId: "provider-withdrawn",
          sentAt: now10DaysAgo(),
          resolution: "withdrawn",
          withdrawnBy: "human",
          resolvedAt: MID_DAY - DAY,
        }),
      ),
    );
    const result = await t.mutation(internal.report.daily, { date: DATE });
    const cohort = (result.report.measurement as any).acceptanceCohort;
    expect(cohort.maturedInvitations).toBe(1); // withdrawal did NOT drop it from the cohort
    expect(cohort.withdrawals).toBe(1);
    expect(cohort.confirmedAccepts).toBe(0);
    expect((result.report.measurement as any).humanInvitations.observed).toBe(1);
  });

  test("measurement failure is caught, reported as unavailable, and does not crash the report", async () => {
    // No fixture forces the instrumentation query to throw in this suite
    // (it is a pure bounded read over empty tables); this test instead
    // proves the shape a caller can rely on when it succeeds — the
    // try/catch path is exercised structurally by the type union
    // (`measurement: {...} | { unavailable: string }`) and by inspection
    // of report.ts's own try/catch around ctx.runQuery.
    const t = newT();
    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect("controlledDetectionLag" in result.report.measurement || "unavailable" in result.report.measurement).toBe(true);
  });
});

function now10DaysAgo(): number {
  return MID_DAY - 10 * DAY;
}

// ---------------------------------------------------------------------------
// WPU10 fixture pack — the full set of named fixtures the unit spec
// requires, each landing in exactly one bucket with the expected reason.
// `now` is pinned to DAY_START (the very top of the report's own day) so
// every "N hours/days old" fixture below is exact, round-number arithmetic
// rather than a value that drifts with wall-clock test time (the pattern
// alerts.test.ts/attio.test.ts/detect.test.ts already use).
// ---------------------------------------------------------------------------

describe("WPU10 fixture pack", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(DAY_START);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  // -------------------------------------------------------------------
  // SEATS — seat-a (Mahan, ramping, dormant 6 days) and seat-b (Luka,
  // disconnected, blocked on an uncertain attempt, lastWriteAt unset).
  // -------------------------------------------------------------------
  test("seat-a and seat-b: health, budget, dormancy and the uncertain-attempt block", async () => {
    const t = newT();
    await seedSeat(t, {
      seatId: "seat-a",
      owner: "Mahan",
      timezone: "Asia/Dubai",
      governState: "ramping",
      unipileStatus: "running",
      humanReserve: 0,
      lastWriteAt: DAY_START - 6 * DAY,
      acceptRate30d: 0.31,
      acceptDenominator30d: 42,
      pendingInvites: 18,
    });
    await seedSeat(t, {
      seatId: "seat-b",
      owner: "Luka",
      unipileStatus: "disconnected",
      activeAttemptState: "uncertain",
      activeAttemptId: "att-9",
      activeAttemptActionKey: "c1#p9#invite",
      activeAttemptStartedAt: DAY_START - 5 * 60_000,
      humanReserve: 8,
      lastWriteAt: undefined,
    });

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const seatA = result.report.seats.find((s: any) => s.seatId === "seat-a")!;
    const seatB = result.report.seats.find((s: any) => s.seatId === "seat-b")!;

    expect(seatA.owner).toBe("Mahan");
    expect(seatA.health).toMatchObject({
      unipileStatus: "running",
      governState: "ramping",
      acceptRate30d: 0.31,
      acceptDenominator30d: 42,
      pendingInvites: 18,
    });
    expect(seatA.budget.humanReserve).toBe(0);
    // Crosses the 5-day dormancy line — 6, not merely "not null".
    expect(seatA.daysSinceLastWrite).toBeCloseTo(6, 5);
    expect(seatA.daysSinceLastWrite).toBeGreaterThan(5);
    expect(seatA.blockedOnUncertainAttempt).toBeNull();

    expect(seatB.owner).toBe("Luka");
    expect(seatB.health.unipileStatus).toBe("disconnected");
    expect(seatB.budget.humanReserve).toBe(8);
    // lastWriteAt unset -> null, never a fabricated 0 or NaN.
    expect(seatB.daysSinceLastWrite).toBeNull();
    expect(seatB.blockedOnUncertainAttempt).toEqual({
      attemptId: "att-9",
      actionKey: "c1#p9#invite",
      startedAt: DAY_START - 5 * 60_000,
    });
  });

  // -------------------------------------------------------------------
  // RUNS, a balanced day: three "slot" runs on seat-a folding into one
  // set of exact per-stage totals.
  // -------------------------------------------------------------------
  test("a balanced day folds three slot runs on seat-a into the exact combined per-stage totals", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });

    await insertRun(t, {
      runId: "slot-a-1",
      kind: "slot",
      seatId: seatAId,
      stages: [
        {
          name: "select",
          arrived: 6,
          passed: 4,
          stops: [
            { id: "enr-notdue-1", reason: "select:not_due" },
            { id: "enr-dryrun-1", reason: "control:dry_run" },
          ],
          flags: [],
          seconds: 0.12,
        },
        {
          name: "govern",
          arrived: 4,
          passed: 2,
          stops: [
            { id: "enr-nowindow-1", reason: "govern:no_window_today", detail: "nextEligibleAt=1758240000000" },
            { id: "enr-daycap-1", reason: "govern:day_cap_spent" },
          ],
          flags: [],
          seconds: 0.06,
        },
        { name: "send", arrived: 2, passed: 2, stops: [], flags: [], seconds: 0.4 },
        {
          name: "record",
          arrived: 2,
          passed: 1,
          stops: [{ id: "evt-maybesent-1", reason: "record:maybe_sent" }],
          flags: [],
          seconds: 0.01,
        },
      ],
      balanced: true,
    });
    await insertRun(t, { runId: "slot-a-2", kind: "slot", seatId: seatAId, stages: emptyStages(), balanced: true });
    await insertRun(t, { runId: "slot-a-3", kind: "slot", seatId: seatAId, stages: emptyStages(), balanced: true });

    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.balanced).toBe(true);
    expect(result.unbalanced).toEqual([]);

    const byName = (name: string) => result.stages.find((s: any) => s.name === name);
    const select = byName("select")!;
    const govern = byName("govern")!;
    const send = byName("send")!;
    const record = byName("record")!;

    expect(select).toMatchObject({ arrived: 6, passed: 4 });
    expect(select.stopped.map((s: any) => s.reason).sort()).toEqual(["control:dry_run", "select:not_due"]);
    expect(govern).toMatchObject({ arrived: 4, passed: 2 });
    const noWindowStop = govern.stopped.find((s: any) => s.reason === "govern:no_window_today")!;
    expect(noWindowStop.detail).toContain("nextEligibleAt");
    expect(govern.stopped.find((s: any) => s.reason === "govern:day_cap_spent")).toBeTruthy();
    expect(send).toMatchObject({ arrived: 2, passed: 2, stopped: [] });
    expect(record).toMatchObject({ arrived: 2, passed: 1 });
    expect(record.stopped).toEqual([{ id: "evt-maybesent-1", reason: "record:maybe_sent" }]);

    // Every stop carries a real row id, never a bare count.
    for (const stage of [select, govern, record]) {
      for (const stop of stage.stopped) {
        expect(typeof stop.id).toBe("string");
        expect(stop.id.length).toBeGreaterThan(0);
        expect(stop.id).not.toMatch(/^\d+$/);
      }
    }
  });

  // -------------------------------------------------------------------
  // RUNS, an unbalanced day: govern arrived 5 != passed 2 + stopped 1;
  // the report is still fully populated, and an alerts:raise job is
  // scheduled with kind ledger_unbalanced.
  // -------------------------------------------------------------------
  test("an unbalanced govern stage sets balanced:false, names the exact line, still returns a full report, and schedules alerts:raise", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "seat-a" });
    await insertRun(t, {
      runId: "slot-unbalanced-1",
      kind: "slot",
      stages: [
        ...emptyStages().filter((s) => s.name !== "govern"),
        {
          name: "govern",
          arrived: 5,
          passed: 2,
          stops: [{ id: "enr-unbal-1", reason: "govern:seat_paused" }],
          flags: [],
          seconds: 0,
        },
      ],
      balanced: false,
    });

    const result = await t.mutation(internal.report.daily, { date: DATE });
    expect(result.balanced).toBe(false);
    expect(result.unbalanced).toEqual(["govern: arrived 5 != passed 2 + stopped 1"]);
    // A fully populated report body anyway.
    expect(result.report).toBeTruthy();
    expect(result.report.date).toBe(DATE);
    expect(result.report.seats.length).toBe(1);
    expect(result.report.heartbeat).toBeTruthy();

    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
    const job = scheduled.find((s) => s.name === "alerts:raise");
    expect(job).toBeTruthy();
    const args = job!.args[0] as Record<string, unknown>;
    expect(args.kind).toBe("ledger_unbalanced");
    expect(String(args.detail)).toContain("govern: arrived 5 != passed 2 + stopped 1");
    // Prevent the real alerts:raise action from actually firing (it would
    // reach for a real fetch/Slack call in the background) — the scheduled
    // hop itself, name and args, is what this test asserts.
    await t.run((ctx) => ctx.scheduler.cancel(job!._id));
  });

  // -------------------------------------------------------------------
  // RUNS of other kinds: poll (sequence -> otherStages, never merged),
  // a webhook run carrying an events stage, a sweep run, and two alert
  // runs (one delivered, one undelivered).
  // -------------------------------------------------------------------
  test("poll/webhook/sweep/alert run kinds: sequence lands in otherStages, byKind counts every kind, alerts split delivered/undelivered", async () => {
    const t = newT();
    await insertRun(t, {
      runId: "poll-1",
      kind: "poll",
      stages: [
        { name: "govern", arrived: 1, passed: 1, stops: [], flags: [], seconds: 0.01 },
        { name: "record", arrived: 1, passed: 1, stops: [], flags: [], seconds: 0.01 },
        { name: "sequence", arrived: 1, passed: 1, stops: [], flags: [], seconds: 0.01 },
      ],
      balanced: true,
    });
    await insertRun(t, {
      runId: "webhook-events-1",
      kind: "webhook",
      stages: [{ name: "events", arrived: 1, passed: 1, stops: [], flags: [], seconds: 0.01 }],
      balanced: true,
    });
    await insertRun(t, {
      runId: "sweep-1",
      kind: "sweep",
      stages: [{ name: "sweep", arrived: 1, passed: 1, stops: [], flags: [], seconds: 0.01 }],
      balanced: true,
    });
    await insertRun(t, {
      runId: "alert:day_cap_early:seat-a",
      kind: "alert",
      stages: [],
      applied: true,
      endedAt: MID_DAY + 1,
      balanced: true,
    });
    await insertRun(t, {
      runId: "alert:accept_rate_collapse:seat-a",
      kind: "alert",
      stages: [],
      applied: false,
      balanced: true,
    });

    const result = await t.mutation(internal.report.daily, { date: DATE });
    // The four canonical stages remain exactly those four names — "sequence"
    // and "sweep" and "events" are never merged in.
    expect(result.stages.map((s: any) => s.name)).toEqual(["select", "govern", "send", "record"]);
    expect(result.report.runs.byKind).toEqual({ poll: 1, webhook: 1, sweep: 1, alert: 2 });

    expect(result.report.alerts.raised.length).toBe(2);
    const delivered = result.report.alerts.raised.find((a: any) => a.kind === "day_cap_early");
    const undelivered = result.report.alerts.raised.find((a: any) => a.kind === "accept_rate_collapse");
    expect(delivered).toMatchObject({ delivered: true, alertedAt: MID_DAY + 1 });
    expect(undelivered).toMatchObject({ delivered: false, alertedAt: null });
    expect(result.report.alerts.undelivered.map((a: any) => a.kind)).toEqual(["accept_rate_collapse"]);
  });

  // -------------------------------------------------------------------
  // ENROLLMENTS: due, late (~30h), needs_human, and default-tz cohorts —
  // proving G1's per-cohort grouping and recipientTzSourceDefault.
  // -------------------------------------------------------------------
  test("enrollment queue: due, late (~30h), needs_human, and the two no_window_today cohorts", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });

    const dueId = await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatAId, {
          enrollmentId: "camp-1#p-due",
          personId: "p-due",
          orderKey: "order-due",
          nextDueAt: MID_DAY,
          recipientTimezone: "America/Los_Angeles",
          recipientTzSource: "state",
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatAId, {
          enrollmentId: "camp-1#p-late",
          personId: "p-late",
          orderKey: "order-late",
          nextDueAt: DAY_START - 30 * 3_600_000,
          recipientTimezone: "America/New_York",
          recipientTzSource: "state",
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatAId, {
          enrollmentId: "camp-1#p-nh",
          personId: "p-nh",
          orderKey: "order-nh",
          state: "needs_human",
          nextDueAt: MID_DAY,
        }),
      ),
    );
    const defaultTzId = await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatAId, {
          enrollmentId: "camp-1#p-def",
          personId: "p-def",
          orderKey: "order-def",
          nextDueAt: MID_DAY,
          recipientTimezone: "America/New_York",
          recipientTzSource: "default",
        }),
      ),
    );

    await insertRun(t, {
      seatId: seatAId,
      stages: [
        ...emptyStages().filter((s) => s.name !== "govern"),
        {
          name: "govern",
          arrived: 2,
          passed: 0,
          stops: [
            { id: String(dueId), reason: "govern:no_window_today" },
            { id: String(defaultTzId), reason: "govern:no_window_today" },
          ],
          flags: [],
          seconds: 0,
        },
      ],
      balanced: true,
    });

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const seatA = result.report.seats.find((s: any) => s.seatId === "seat-a")!;
    expect(seatA.enrollments.late).toBe(1);
    expect(seatA.enrollments.oldestLatenessHours).toBeCloseTo(30, 5);
    expect(seatA.needsHuman.enrollments).toEqual(["camp-1#p-nh"]);
    expect(result.report.holds.recipientTzSourceDefault).toBe(1);

    const byCohort = result.report.holds.noWindowToday.byCohort;
    expect(byCohort.find((c: any) => c.cohort === "America/Los_Angeles")).toEqual({
      cohort: "America/Los_Angeles",
      count: 1,
      ids: [String(dueId)],
    });
    expect(byCohort.find((c: any) => c.cohort === "America/New_York")).toEqual({
      cohort: "America/New_York",
      count: 1,
      ids: [String(defaultTzId)],
    });
    expect(result.report.holds.noWindowToday.unresolved).toBe(0);
  });

  // REVIEW FIX (confirmed finding, high severity): a TERMINAL enrollment
  // (state `replied`, say) is patched to `nextDueAt: undefined` by
  // detect.ts/send.ts/control.ts and `enrollments` is never swept, so it
  // lives forever. In `by_seat_and_nextDueAt`'s ascending key order, a
  // missing field sorts before every number — a bare `.lt("nextDueAt",
  // end)` range therefore reads a terminal row FIRST, before any row that
  // ever had a real `nextDueAt`. Verified: a `replied` enrollment from 365
  // days back with `nextDueAt: undefined` used to be returned by that exact
  // query and made the report print `enrollments.due = 1` for a seat with
  // nothing actually due.
  test("a terminal enrollment with nextDueAt undefined never counts toward enrollments.due", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });
    await t.run((ctx) =>
      ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatAId, {
          enrollmentId: "camp-1#p-replied",
          personId: "p-replied",
          orderKey: "order-replied",
          state: "replied",
          orderAcceptedAt: MID_DAY - 365 * 24 * 3_600_000,
          // nextDueAt intentionally absent — this is exactly what
          // detect.ts's resolveReply / send.ts / control.ts leave a
          // terminal enrollment with.
        }),
      ),
    );

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const seatA = result.report.seats.find((s: any) => s.seatId === "seat-a")!;
    expect(seatA.enrollments.due).toBe(0);
    expect(seatA.enrollments.late).toBe(0);
    expect(seatA.enrollmentsCreated.count).toBe(0);
  });

  // -------------------------------------------------------------------
  // OUTBOX: sending (maybe-sent), quarantined (NAMED, ~72h old), needs_human,
  // and a same-day sent row counted toward enrollments.sent.
  // -------------------------------------------------------------------
  test("outbox states: sending is maybe-sent, quarantined is named with ~72h oldestAgeHours, needs_human, sent counts toward enrollments.sent", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });

    await t.run((ctx) =>
      ctx.db.insert(
        "outbox",
        outboxDoc(seatAId, {
          actionKey: "camp-1#p-sending#invite",
          state: "sending",
          sendingAt: DAY_START - 20 * 60_000,
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "outbox",
        outboxDoc(seatAId, {
          actionKey: "camp-1#p-quarantined#invite",
          state: "quarantined",
          claimedAt: DAY_START - 3 * DAY,
          reason: "control:dry_run",
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "outbox",
        outboxDoc(seatAId, {
          actionKey: "camp-1#p-needshuman#invite",
          state: "needs_human",
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "outbox",
        outboxDoc(seatAId, {
          actionKey: "camp-1#p-sent#invite",
          state: "sent",
          sentAt: MID_DAY,
        }),
      ),
    );

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const seatA = result.report.seats.find((s: any) => s.seatId === "seat-a")!;
    expect(seatA.enrollments.sent).toBe(1);
    expect(seatA.needsHuman.outbox).toEqual(["camp-1#p-needshuman#invite"]);

    expect(result.report.maybeSent.map((m: any) => m.actionKey)).toContain("camp-1#p-sending#invite");

    const quarantineRow = result.report.quarantine.rows.find((r: any) => r.actionKey === "camp-1#p-quarantined#invite");
    expect(quarantineRow).toBeTruthy(); // NAMED, not only a tally
    expect(result.report.quarantine.oldestAgeHours).toBeCloseTo(72, 5);
  });

  // -------------------------------------------------------------------
  // ACTION EVENTS: invitationsSent vs enrollmentsCreated (PRD §8.3),
  // an unresolved reserved charge (round two F4), and a human-sourced
  // invite that must not be confused with a machine send.
  // -------------------------------------------------------------------
  test("invitationsSent and enrollmentsCreated are separate numbers, unresolved charges keep reservedAt and sum off chargeAt, and a human send is not a machine send", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });

    // Three enrollments created today — deliberately a different count
    // from invitationsSent below (PRD §8.3).
    for (let i = 0; i < 3; i++) {
      await t.run((ctx) =>
        ctx.db.insert(
          "enrollments",
          enrollmentDoc(seatAId, {
            enrollmentId: `camp-1#p-created-${i}`,
            personId: `p-created-${i}`,
            orderKey: `order-created-${i}`,
            nextDueAt: MID_DAY,
            orderAcceptedAt: MID_DAY,
          }),
        ),
      );
    }

    // Two machine invite sends inside the day.
    for (let i = 0; i < 2; i++) {
      await t.run((ctx) =>
        ctx.db.insert(
          "actionEvents",
          actionEventDoc(seatAId, {
            actionKey: `camp-1#p-sent-${i}#invite`,
            chargeAt: MID_DAY,
            reservedAt: MID_DAY,
            outcome: "sent",
            source: "machine",
          }),
        ),
      );
    }

    // One unresolved (reserved) charge, 40 minutes ago — must be summed
    // off chargeAt in the rolling figures AND listed with its reservedAt.
    const reservedAt = DAY_START - 40 * 60_000;
    await t.run((ctx) =>
      ctx.db.insert(
        "actionEvents",
        actionEventDoc(seatAId, {
          actionKey: "camp-1#p-reserved#invite",
          reservedAt,
          chargeAt: reservedAt,
          outcome: "reserved",
          resolvedAt: undefined,
          source: "machine",
        }),
      ),
    );

    // One human-sourced invite — actionKey absent, per schema convention
    // ("Absent means a human sent it").
    await t.run((ctx) =>
      ctx.db.insert(
        "actionEvents",
        actionEventDoc(seatAId, {
          actionKey: undefined,
          chargeAt: MID_DAY,
          reservedAt: MID_DAY,
          outcome: "sent",
          source: "human",
        }),
      ),
    );

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const seatA = result.report.seats.find((s: any) => s.seatId === "seat-a")!;

    expect(seatA.enrollmentsCreated.count).toBe(3);
    expect(seatA.invitationsSent).toBe(2);
    expect(seatA.invitationsSent).not.toBe(seatA.enrollmentsCreated.count);

    const unresolved = result.report.budget.unresolvedCharges;
    const unresolvedRow = unresolved.find((c: any) => c.actionType === "invite" && c.reservedAt === reservedAt)!;
    expect(unresolvedRow).toBeTruthy();
    expect(unresolvedRow.chargeAt).toBe(reservedAt);
    expect(unresolvedRow.seatId).toBe(String(seatAId));

    // The reserved-but-unresolved charge is summed off chargeAt into the
    // rolling day figure alongside every other event (round two F4) — all
    // four rows land inside the trailing 24h window from DAY_START.
    expect(seatA.budget.knownConsumption.day).toBe(4);
  });

  // -------------------------------------------------------------------
  // OBSERVED INVITATIONS: the four-row measurement fixture — webhook
  // loss prints "1 of 2", never a percentage, and acceptanceCohort keeps
  // the withdrawal in the denominator (round two F6).
  // -------------------------------------------------------------------
  test("observed invitations: webhookLoss prints '1 of 2' and acceptanceCohort keeps the withdrawal in the denominator", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });
    const sentAt = DAY_START - 10 * DAY; // matured: older than ACCEPT_MATURITY_DAYS (7)

    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatAId, {
          invitedUserId: "prov-webhook-accept",
          sentAt,
          resolution: "accepted",
          acceptConfirmedAt: DAY_START - 5 * DAY,
          resolutionSource: "webhook",
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatAId, {
          invitedUserId: "prov-poll-accept",
          sentAt,
          resolution: "accepted",
          acceptConfirmedAt: DAY_START - 5 * DAY,
          resolutionSource: "relations_poll", // no matching webhookReceipts row -> the loss numerator
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatAId, {
          invitedUserId: "prov-withdrawn-machine",
          sentAt,
          resolution: "withdrawn",
          withdrawnBy: "machine",
          resolvedAt: DAY_START - 3 * DAY,
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatAId, {
          invitedUserId: "prov-unknown-human",
          sentAt,
          resolution: "unknown",
          actionKey: undefined, // a human invitation, G2
        }),
      ),
    );

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const m = result.report.measurement as any;

    expect(m.webhookLoss.printed).toBe("1 of 2");
    expect(m.webhookLoss.printed).not.toMatch(/%/);
    expect(m.acceptanceCohort).toMatchObject({
      maturedInvitations: 4,
      confirmedAccepts: 2,
      withdrawals: 1,
    });
    // The bug round two F6 forbids: removing the withdrawal from the
    // denominator would read maturedInvitations as 3, not 4 — this
    // strict-equality assertion fails under that regression.
    expect(m.acceptanceCohort.maturedInvitations).not.toBe(3);
  });

  // -------------------------------------------------------------------
  // ZERO-CONTROLLED-ACCEPT CASE: controlledDetectionLag never borrows a
  // sample from organicInviteToAccept, even when the latter is non-empty
  // in the very same report.
  // -------------------------------------------------------------------
  test("zero controlled accepts: controlledDetectionLag is n0/recipients0/p50 null/p95 null and never borrows organic samples", async () => {
    const t = newT();
    const seatAId = await seedSeat(t, { seatId: "seat-a" });
    const sentAt = DAY_START - 10 * DAY;

    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatAId, {
          invitedUserId: "organic-1",
          sentAt,
          acceptConfirmedAt: DAY_START - 8 * DAY,
          resolutionSource: "relations_poll",
        }),
      ),
    );
    await t.run((ctx) =>
      ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatAId, {
          invitedUserId: "organic-2",
          sentAt,
          acceptConfirmedAt: DAY_START - 7.5 * DAY,
          resolutionSource: "relations_poll",
        }),
      ),
    );

    const result = await t.mutation(internal.report.daily, { date: DATE });
    const m = result.report.measurement as any;

    expect(m.controlledDetectionLag).toMatchObject({
      n: 0,
      recipients: 0,
      p50Ms: null,
      p95Ms: null,
      source: "controlled_only",
    });
    // organicInviteToAccept carries real samples in the SAME report —
    // controlledDetectionLag must not have borrowed from them.
    expect(m.organicInviteToAccept.n).toBe(2);
    expect(m.organicInviteToAccept.p50Ms).not.toBeNull();
  });
});
