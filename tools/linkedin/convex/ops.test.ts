// U3 (WPU11a) — proves ops.ts's two race-probe functions against this
// unit's own 11-item acceptance list. Ground truth: PRD §3.7, §10.2
// WPU11a/WPU11, §11.2 Q19/Q20; research note 08 §4.6, §4.8, §6.5, §6.7,
// §6.8, §6.10; review F1, F14 (both rounds); `_generated/ai/guidelines.md`.
//
// `internal.ops.*` does not exist (`_generated/api.d.ts` predates this
// file and this package may not regenerate it) — every reference to
// raceProbe, latenessProbe and probeSeatState below goes through
// `makeFunctionReference`, exactly as ops.ts itself does for its own
// self-calls.
//
// House style (deliberately duplicated from seats.test.ts / control.test.ts,
// never imported from either): convexTest + import.meta.glob, local
// fixture factories, `?raw` source inspection for the structural tests.
/// <reference types="vite/client" />
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { PROBE_REFUSALS } from "./ops";
import { SEND_STOPS } from "./reasons";
import OPS_SOURCE from "./ops.ts?raw";
import CRONS_SOURCE from "./crons.ts?raw";
import HTTP_SOURCE from "./http.ts?raw";
import PLAN_SOURCE from "./plan.ts?raw";

const modules = import.meta.glob("./**/*.ts");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

// ---------------------------------------------------------------------------
// Function references — see header. Return types are the minimal shape
// this file actually asserts on, not a re-declaration of ops.ts's full
// validators.
// ---------------------------------------------------------------------------

type RaceProbeResult = {
  probe: "raceProbe";
  refused: boolean;
  reason: string | null;
  mode: "lane" | "slot" | "draw";
  seatId: Id<"seats"> | null;
  repeats: number;
  concurrent: {
    rounds: number;
    allowed: number;
    refused: number;
    refusedByReason: Record<string, number>;
    violations: { round: number; allowed: number; detail: string }[];
  };
  suspendedAttempt: {
    ran: boolean;
    secondRefused: boolean;
    secondReason: string | null;
    secondWroteNothing: boolean;
    laneFreedExactlyOnce: boolean;
    attemptsResolvedDelta: number;
  };
  slotStops: Record<string, number>;
  slotConclusive: boolean;
  slotViolations: { round: number; reserved: number; detail: string }[];
  draw: {
    ran: boolean;
    rounds: number;
    plansCreated: number;
    roundsWithExactlyOnePlan: number;
    violations: { round: number; plans: number }[];
  };
  roundErrors: { round: number; message: string }[];
  laneCleanOnExit: boolean;
  notes: string[];
};

type LatenessProbeResult = {
  probe: "latenessProbe";
  refused: boolean;
  reason: string | null;
  seatDay: string;
  jobs: number;
  spanMinutes: number;
  scheduledAt: number;
  scheduled: { index: number; jobId: Id<"_scheduled_functions">; intendedRunAt: number }[];
  lateness: {
    measured: boolean;
    source: "_scheduled_functions";
    bucketEdgesMs: number[];
    counts: number[];
    sampleCount: number;
    p50Ms: number | null;
    p90Ms: number | null;
    p99Ms: number | null;
    maxMs: number | null;
  };
  crossSeatDeCollision: "not_measured_review_F14";
  notes: string[];
};

const RACE = makeFunctionReference<
  "action",
  {
    repeats: number;
    seatId?: Id<"seats">;
    mode?: "lane" | "slot" | "draw";
    slotPairs?: { slotIdA: Id<"slots">; slotIdB: Id<"slots"> }[];
  },
  RaceProbeResult
>("ops:raceProbe");

const LATENESS = makeFunctionReference<
  "action",
  { seatDay?: string; jobs: number; spanMinutes: number },
  LatenessProbeResult
>("ops:latenessProbe");

// ---------------------------------------------------------------------------
// Fixtures — control row and seat, copied in spirit from control.test.ts's
// controlDoc and seats.test.ts's seatDoc/seedSeat.
// ---------------------------------------------------------------------------

// Default fixture is dryRun: true — this is the shape every NON-refusal
// test seeds; the three dry-run-refusal tests (1, 2's absence, and
// latenessProbe's own) override dryRun: false or omit the row entirely.
// maxActionsPerTick is pinned at 1 (control.ts: any other value reports the
// invariant breach "max_actions_per_tick").
function controlDoc(overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    scope: "global",
    paused: false,
    dryRun: true,
    maxActionsPerTick: 1,
    engagedBy: "wpu11a-test",
    engagedAt: now,
    reason: "probe fixture",
    updatedAt: now,
    ...overrides,
  } as any;
}

let seatCounter = 0;

function seatDoc(overrides: Record<string, unknown> = {}) {
  seatCounter += 1;
  return {
    seatId: `seat-${seatCounter}`,
    unipileAccountId: "",
    owner: "mahan",
    label: "Test seat",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {},
    humanReserve: 0,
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
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

// dayPlanDoc/slotDoc — deliberately duplicated from tick.test.ts's own
// fixtures (house style, see header), minimal fields only: mode "slot"'s
// new probe:slot_seat_mismatch guard (review finding) never races these
// slots, so nothing beyond a real seatId/planId pairing is needed.
const DAY_MS = 86_400_000;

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
    expiresAt: now + 90 * DAY_MS,
    ...overrides,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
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
    expiresAt: now + 90 * DAY_MS,
    ...overrides,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

async function seedOpenSlot(t: T, seatId: Id<"seats">): Promise<Id<"slots">> {
  const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
  return await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId)));
}

const ALL_TABLES = [
  "seats",
  "actionEvents",
  "observedInvitations",
  "dayPlans",
  "slots",
  "enrollments",
  "campaigns",
  "suppressions",
  "orderTombstones",
  "outbox",
  "messages",
  "webhookReceipts",
  "decisions",
  "control",
  "runs",
] as const;

async function tableCounts(t: T): Promise<Record<string, number>> {
  const counts: Record<string, number> = {};
  for (const table of ALL_TABLES) {
    counts[table] = (await t.run((ctx) => ctx.db.query(table).collect())).length;
  }
  return counts;
}

// ---------------------------------------------------------------------------
// 1 & 2. raceProbe refuses probe:dry_run_not_engaged before touching
//    anything, whether the global control row says dryRun: false or is
//    absent entirely — absence is never an answer.
// ---------------------------------------------------------------------------

test("raceProbe refuses probe:dry_run_not_engaged when the global control row has dryRun: false; the seat lane and fence are unchanged", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: false })));
  const seatId = await seedSeat(t);
  const before = await t.run((ctx) => ctx.db.get("seats", seatId));

  const result = await t.action(RACE, { repeats: 5, seatId });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:dry_run_not_engaged");

  const after = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(after?.fence).toBe(before?.fence);
  expect(after?.activeAttemptId).toBeUndefined();
});

test("raceProbe refuses probe:dry_run_not_engaged when there is NO global control row at all", async () => {
  const t = newT();
  // No control row inserted at all.
  const seatId = await seedSeat(t);

  const result = await t.action(RACE, { repeats: 5, seatId });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:dry_run_not_engaged");

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.activeAttemptId).toBeUndefined();
  expect(seat?.fence).toBe(0);
});

// ---------------------------------------------------------------------------
// 3. latenessProbe refuses probe:dry_run_not_engaged when dryRun is false;
//    scheduled is empty and nothing was scheduled.
// ---------------------------------------------------------------------------

test("latenessProbe refuses probe:dry_run_not_engaged when dryRun is false; nothing was scheduled", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: false })));

  const before = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  const result = await t.action(LATENESS, { seatDay: "probe-seat:2026-09-18", jobs: 12, spanMinutes: 60 });
  const after = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:dry_run_not_engaged");
  expect(result.scheduled).toEqual([]);
  expect(after.length).toBe(before.length);
});

// ---------------------------------------------------------------------------
// 4. raceProbe { repeats: 5 } on a clean seat: exactly one allow and one
//    refusal every round, no violations, no round errors, lane clean.
// ---------------------------------------------------------------------------

test("raceProbe repeats:5 on a clean seat: 5 rounds, 5 allowed, 5 refused by outbox:seat_attempt_in_flight, no violations", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t);

  const result = await t.action(RACE, { repeats: 5, seatId });

  expect(result.refused).toBe(false);
  expect(result.concurrent.rounds).toBe(5);
  expect(result.concurrent.allowed).toBe(5);
  expect(result.concurrent.refused).toBe(5);
  expect(result.concurrent.refusedByReason["outbox:seat_attempt_in_flight"]).toBe(5);
  expect(result.concurrent.violations).toEqual([]);
  expect(result.roundErrors).toEqual([]);
  expect(result.laneCleanOnExit).toBe(true);
});

// ---------------------------------------------------------------------------
// 5. THE F1 BRANCH — a suspended first reservation blocks a second, writes
//    nothing, and frees the lane exactly once. Asserted both from the
//    probe's own report and, independently, by reading the seat row.
// ---------------------------------------------------------------------------

test("F1: the suspended first reservation refuses a second and frees the lane exactly once", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t);

  const result = await t.action(RACE, { repeats: 1, seatId });

  expect(result.suspendedAttempt.ran).toBe(true);
  expect(result.suspendedAttempt.secondRefused).toBe(true);
  expect(result.suspendedAttempt.secondReason).toBe("outbox:seat_attempt_in_flight");
  expect(result.suspendedAttempt.secondWroteNothing).toBe(true);
  expect(result.suspendedAttempt.laneFreedExactlyOnce).toBe(true);
  expect(result.suspendedAttempt.attemptsResolvedDelta).toBe(1);

  // Independently of the probe's self-report: the seat's own lane is free.
  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.activeAttemptId).toBeUndefined();
  expect(seat?.activeAttemptState).toBeUndefined();
});

// ---------------------------------------------------------------------------
// 6. raceProbe refuses probe:seat_lane_occupied on a seat already holding
//    an attempt — never stomp a real in-flight attempt. Seat row unchanged.
// ---------------------------------------------------------------------------

test("raceProbe refuses probe:seat_lane_occupied when the seat already holds an attempt; the seat row is identical afterwards", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  // The hour-old activeAttemptStartedAt is deliberate (review F1): the
  // refusal must hold WHATEVER the attempt's age, because no timeout
  // releases a lane — there is no code path here that even reads this
  // field, which is the point.
  const seatId = await seedSeat(t, {
    activeAttemptId: "held-elsewhere",
    activeAttemptState: "in_flight",
    activeAttemptActionKey: "someone-else#1",
    activeAttemptStartedAt: Date.now() - 3_600_000,
    attemptsStarted: 1,
  });
  const before = await t.run((ctx) => ctx.db.get("seats", seatId));

  const result = await t.action(RACE, { repeats: 5, seatId });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:seat_lane_occupied");
  // REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity):
  // `refuse()` used to hardcode `laneCleanOnExit: true` on every refusal,
  // including this one — raised precisely BECAUSE the lane is occupied.
  // A reader of the committed evidence JSON must never see "clean" next
  // to the one reason that means "not clean".
  expect(result.laneCleanOnExit).toBe(false);

  const after = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(after).toEqual(before);
});

// ---------------------------------------------------------------------------
// 6b. WPU17: raceProbe never races a seat bound to a real Unipile account.
//     Once the synthetic probe seat is removed, the real throwaway is the
//     only seat on the dev deployment and the no-seatId auto-resolution
//     would pick it; the probe refuses before any claim instead.
// ---------------------------------------------------------------------------

test("raceProbe refuses probe:seat_not_synthetic on a real-account seat, auto-resolved or named; the seat row is identical afterwards", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t, { unipileAccountId: "k199MovCTDSyNl5P-wajbQ", governState: "ramping" });
  const before = await t.run((ctx) => ctx.db.get("seats", seatId));

  const auto = await t.action(RACE, { repeats: 5 });
  const named = await t.action(RACE, { repeats: 5, seatId, mode: "draw" });

  for (const result of [auto, named]) {
    expect(result.refused).toBe(true);
    expect(result.reason).toBe("probe:seat_not_synthetic");
    expect(result.concurrent.rounds).toBe(0);
  }
  const after = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(after).toEqual(before);
});

test("raceProbe still races a synthetic-marked seat (the WPU11 probe seat's own account id)", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t, { unipileAccountId: "SYNTHETIC-NOT-A-REAL-UNIPILE-ACCOUNT" });

  const result = await t.action(RACE, { repeats: 2, seatId });

  expect(result.refused).toBe(false);
  expect(result.concurrent.rounds).toBe(2);
});

// ---------------------------------------------------------------------------
// 7. raceProbe refuses probe:bad_bounds outside 1..200.
// ---------------------------------------------------------------------------

test("raceProbe refuses probe:bad_bounds for repeats: 0 and repeats: 1000", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t);

  const zero = await t.action(RACE, { repeats: 0, seatId });
  expect(zero.refused).toBe(true);
  expect(zero.reason).toBe("probe:bad_bounds");
  // The lane genuinely was never touched here, unlike probe:seat_lane_
  // occupied above — the honest laneCleanOnExit reads true for THIS
  // refusal, not because it is hardcoded, but because the seat really is
  // clean.
  expect(zero.laneCleanOnExit).toBe(true);

  const thousand = await t.action(RACE, { repeats: 1000, seatId });
  expect(thousand.refused).toBe(true);
  expect(thousand.reason).toBe("probe:bad_bounds");
});

// ---------------------------------------------------------------------------
// 8. raceProbe { mode: "slot" } refuses probe:reserve_fn_missing, names
//    tick:runSlot, schedules nothing, touches nothing.
// ---------------------------------------------------------------------------

test('raceProbe { mode: "slot" } refuses probe:reserve_fn_missing, names tick:runSlot, and touches nothing', async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t);
  const before = await t.run((ctx) => ctx.db.get("seats", seatId));
  const scheduledBefore = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());

  const result = await t.action(RACE, { repeats: 1, seatId, mode: "slot" });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:reserve_fn_missing");
  expect(result.notes.some((n) => n.includes("tick:runSlot"))).toBe(true);

  const scheduledAfter = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  expect(scheduledAfter.length).toBe(scheduledBefore.length);

  const after = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(after).toEqual(before);
});

// ---------------------------------------------------------------------------
// 8b. REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity):
//     mode "slot" refuses probe:slot_seat_mismatch, before racing
//     anything, when a supplied slot does not belong to the probe's own
//     seat — tick:runSlot resolves its seat from the slot itself, so an
//     unvalidated cross-seat pair would reserve on the WRONG seat while
//     this probe's release/teardown targets only its own.
// ---------------------------------------------------------------------------

test('raceProbe { mode: "slot" } refuses probe:slot_seat_mismatch when a slot belongs to a DIFFERENT seat, touching neither seat', async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t);
  const otherSeatId = await seedSeat(t);
  const ownSlot = await seedOpenSlot(t, seatId);
  const otherSeatSlot = await seedOpenSlot(t, otherSeatId);

  const beforeOwn = await t.run((ctx) => ctx.db.get("seats", seatId));
  const beforeOther = await t.run((ctx) => ctx.db.get("seats", otherSeatId));

  const result = await t.action(RACE, {
    repeats: 1,
    seatId,
    mode: "slot",
    slotPairs: [{ slotIdA: ownSlot, slotIdB: otherSeatSlot }],
  });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:slot_seat_mismatch");
  expect(result.slotViolations).toEqual([]);

  // Neither seat was touched — the whole point of refusing BEFORE racing.
  const afterOwn = await t.run((ctx) => ctx.db.get("seats", seatId));
  const afterOther = await t.run((ctx) => ctx.db.get("seats", otherSeatId));
  expect(afterOwn).toEqual(beforeOwn);
  expect(afterOther).toEqual(beforeOther);

  // Neither slot's own state changed either (still "open", not consumed).
  const ownSlotAfter = await t.run((ctx) => ctx.db.get("slots", ownSlot));
  const otherSlotAfter = await t.run((ctx) => ctx.db.get("slots", otherSeatSlot));
  expect(ownSlotAfter?.state).toBe("open");
  expect(otherSlotAfter?.state).toBe("open");
});

// ---------------------------------------------------------------------------
// 8c. mode "draw" — Q19 half one, previously untested in this suite.
//     probe:seat_not_eligible refuses up front on a seat drawDayForSeat
//     itself would draw nothing for, and a clean multi-round run tears
//     every dayPlans/slots row down completely (review finding — a round
//     that threw used to skip teardown, leaving a real plan behind for
//     the next round to collide with; genuinely forcing that OCC-conflict
//     window is only provable on the real dev deployment, same
//     limitation the module header already documents for mode "lane"'s
//     `concurrent` counts — this proves the refactored loop still tears
//     down completely on every normal round).
// ---------------------------------------------------------------------------

test('raceProbe { mode: "draw" } refuses probe:seat_not_eligible on a paused seat, touching no dayPlans', async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t, { paused: true });

  const result = await t.action(RACE, { repeats: 3, seatId, mode: "draw" });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:seat_not_eligible");
  expect(result.draw.ran).toBe(false);
  const plans = await t.run((ctx) => ctx.db.query("dayPlans").collect());
  expect(plans.length).toBe(0);
});

test('raceProbe { mode: "draw" } repeats:3 on an eligible seat tears every dayPlans/slots row down after every round', async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  // caps.invite is required by sequence.ts's seatDescriptorFromDoc, which
  // drawDayForSeat calls — the shared seatDoc() fixture above (lane-mode's
  // own, caps: {}) never needed it since lane mode never reaches plan.ts.
  const seatId = await seedSeat(t, {
    caps: {
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    },
  });

  const result = await t.action(RACE, { repeats: 3, seatId, mode: "draw" });

  expect(result.refused).toBe(false);
  expect(result.draw.ran).toBe(true);
  expect(result.draw.rounds).toBe(3);
  expect(result.roundErrors).toEqual([]);
  // Insert-if-absent: exactly one of the two racing drawDay calls wins
  // every round on a correctly-behaving deployment (convex-test does not
  // simulate the OCC retry window a real double-insert would need — see
  // the module header), so every round is exactly-one and there are no
  // violations to report here.
  expect(result.draw.roundsWithExactlyOnePlan).toBe(3);
  expect(result.draw.violations).toEqual([]);
  // Every round's teardown ran — no leftover dayPlans/slots row survives
  // into the next round or past the loop's end (review finding: this used
  // to only happen on the happy path, never after a round that threw).
  const plans = await t.run((ctx) => ctx.db.query("dayPlans").collect());
  const slots = await t.run((ctx) => ctx.db.query("slots").collect());
  expect(plans.length).toBe(0);
  expect(slots.length).toBe(0);
});

// ---------------------------------------------------------------------------
// 9. latenessProbe's returned shape, then run the scheduled functions to
//    completion and assert probeTick wrote nothing at all.
// ---------------------------------------------------------------------------

test("latenessProbe schedules 12 jobs across an hour with the documented shape; probeTick writes nothing", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));
  const seatId = await seedSeat(t);
  const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));
  const before = await tableCounts(t);

  const result = await t.action(LATENESS, { seatDay: "probe-seat:2026-09-18", jobs: 12, spanMinutes: 60 });

  expect(result.refused).toBe(false);
  expect(result.scheduled).toHaveLength(12);
  for (let i = 1; i < result.scheduled.length; i++) {
    expect(result.scheduled[i].intendedRunAt).toBeGreaterThan(result.scheduled[i - 1].intendedRunAt);
  }
  expect(result.scheduled[0].intendedRunAt).toBe(result.scheduledAt);
  const first = result.scheduled[0].intendedRunAt;
  const last = result.scheduled[result.scheduled.length - 1].intendedRunAt;
  expect(last - first).toBe(Math.round((11 * 3_600_000) / 12));

  expect(result.lateness.measured).toBe(false);
  expect(result.lateness.counts).toHaveLength(result.lateness.bucketEdgesMs.length);
  expect(result.lateness.counts.every((c) => c === 0)).toBe(true);
  expect(result.lateness.sampleCount).toBe(0);
  expect(result.lateness.p50Ms).toBeNull();
  expect(result.lateness.p90Ms).toBeNull();
  expect(result.lateness.p99Ms).toBeNull();
  expect(result.lateness.maxMs).toBeNull();
  expect(result.crossSeatDeCollision).toBe("not_measured_review_F14");

  await t.finishAllScheduledFunctions(vi.runAllTimers);

  const seatAfter = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seatAfter).toEqual(seatBefore);
  const after = await tableCounts(t);
  expect(after).toEqual(before);
});

// ---------------------------------------------------------------------------
// 9b. latenessProbe with NO seatDay given — WPU11's own documented
//     acceptance command (12-linkedin-engine-prd.md:3999) is exactly
//     `{"jobs":100,"spanMinutes":60}`, no seatDay — still schedules real
//     jobs and defaults the label rather than raising an
//     ArgumentValidationError before anything runs.
// ---------------------------------------------------------------------------

test("latenessProbe with no seatDay given (WPU11's documented acceptance shape) still schedules jobs and defaults seatDay", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ dryRun: true })));

  const result = await t.action(LATENESS, { jobs: 5, spanMinutes: 10 });

  expect(result.refused).toBe(false);
  expect(result.scheduled).toHaveLength(5);
  expect(typeof result.seatDay).toBe("string");
  expect(result.seatDay.length).toBeGreaterThan(0);
});

// ---------------------------------------------------------------------------
// 10. raceProbe with NO seatId given resolves the lone seat exactly the way
//     probeSeatState's bounded take(2) is documented to: one seat in the
//     table, no seatId argument, and the probe proceeds exactly as if the
//     seat had been named explicitly.
// ---------------------------------------------------------------------------

test("raceProbe auto-resolves the seat when no seatId is given and exactly one seat exists", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc()));
  const seatId = await seedSeat(t);

  const result = await t.action(RACE, { repeats: 1 });

  expect(result.refused).toBe(false);
  expect(result.seatId).toBe(seatId);
  expect(result.concurrent.rounds).toBe(1);
  expect(result.concurrent.allowed).toBe(1);
  expect(result.laneCleanOnExit).toBe(true);
});

// ---------------------------------------------------------------------------
// 11 & 12. raceProbe with NO seatId given refuses probe:seat_unknown when
//     the seats table does not hold exactly one row — zero rows, and two
//     rows. Both are "ambiguous", not "obviously the other one": the probe
//     never guesses which seat a caller meant.
// ---------------------------------------------------------------------------

test("raceProbe refuses probe:seat_unknown when no seatId is given and there are zero seats", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc()));
  // No seat inserted at all.

  const result = await t.action(RACE, { repeats: 5 });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:seat_unknown");
  expect(result.seatId).toBeNull();
});

test("raceProbe refuses probe:seat_unknown when no seatId is given and the seats table holds two or more rows", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc()));
  await seedSeat(t);
  await seedSeat(t);

  const result = await t.action(RACE, { repeats: 5 });

  expect(result.refused).toBe(true);
  expect(result.reason).toBe("probe:seat_unknown");
  expect(result.seatId).toBeNull();
});

// ---------------------------------------------------------------------------
// 13. latenessProbe refuses probe:bad_bounds outside jobs 1..200 and
//     spanMinutes 1..180; nothing is scheduled on any of the four cases.
// ---------------------------------------------------------------------------

test("latenessProbe refuses probe:bad_bounds outside jobs 1..200 and spanMinutes 1..180; nothing is scheduled", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc()));
  const before = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());

  const cases: { jobs: number; spanMinutes: number }[] = [
    { jobs: 0, spanMinutes: 10 },
    { jobs: 201, spanMinutes: 10 },
    { jobs: 5, spanMinutes: 0 },
    { jobs: 5, spanMinutes: 181 },
  ];
  for (const { jobs, spanMinutes } of cases) {
    const result = await t.action(LATENESS, { seatDay: "probe-seat:2026-09-18", jobs, spanMinutes });
    expect(result.refused).toBe(true);
    expect(result.reason).toBe("probe:bad_bounds");
    expect(result.scheduled).toEqual([]);
  }

  const after = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  expect(after.length).toBe(before.length);
});

// ---------------------------------------------------------------------------
// 14. Structural: PROBE_REFUSALS is sorted, every member is prefixed
//     "probe:", and the engine code the claim path cites is a real member
//     of SEND_STOPS (proves it was imported, not retyped).
// ---------------------------------------------------------------------------

describe("structural", () => {
  test("PROBE_REFUSALS is sorted and prefixed; the claim path's engine code is a real SEND_STOPS member", () => {
    const sorted = [...PROBE_REFUSALS].sort((a, b) => a.localeCompare(b));
    expect([...PROBE_REFUSALS]).toEqual(sorted);
    for (const code of PROBE_REFUSALS) {
      expect(code.startsWith("probe:")).toBe(true);
    }
    expect(SEND_STOPS).toContain("outbox:seat_attempt_in_flight");
  });

  // -------------------------------------------------------------------------
  // 11. Source inspection, in the style of control.test.ts:566 — ops.ts
  //     registers nothing public, contains no httpAction/cronJobs/crons.,
  //     and is never referenced by crons.ts, http.ts or plan.ts.
  // -------------------------------------------------------------------------

  test("ops.ts registers nothing public and is wired into nothing that schedules it", () => {
    // Excludes anything preceded by a letter (internalMutation/internalQuery/
    // internalAction) OR a "." (ctx.db.query(...), ctx.runMutation(...),
    // ctx.runQuery(...)) — this checks for a bare top-level registration
    // call, not every substring that happens to end in one of these words.
    expect(OPS_SOURCE).not.toMatch(/(?<![a-zA-Z.])mutation\(/);
    expect(OPS_SOURCE).not.toMatch(/(?<![a-zA-Z.])query\(/);
    expect(OPS_SOURCE).not.toMatch(/(?<![a-zA-Z.])action\(/);
    expect(OPS_SOURCE).not.toContain("httpAction");
    expect(OPS_SOURCE).not.toContain("cronJobs");
    expect(OPS_SOURCE).not.toContain("crons.");

    expect(CRONS_SOURCE).not.toContain("ops");
    expect(HTTP_SOURCE).not.toContain("ops");
    expect(PLAN_SOURCE).not.toContain("ops");
  });
});
