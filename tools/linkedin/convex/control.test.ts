// U2 (WPU2): proves control.ts's kill switch (readControl, pause/resume,
// seatPause/seatResume, setDryRun, status), the suppression verdict
// (readSuppressionVerdict, recordSuppression, releaseSuppression) and the
// order-tombstone read, against the thirteen numbered acceptance items in
// the unit spec. Ground truth: PRD §3.4, §3.6, §3.9; note 08 §7.11, §9.1;
// review F1/F2; round two F1/F5.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import { internal } from "./_generated/api";
import type { Id } from "./_generated/dataModel";
import {
  readControl,
  readOrderTombstone,
  readSuppressionVerdict,
  SEAT_SCAN_CAP,
  OPEN_SLOT_BATCH,
} from "./control";
// Vite's `?raw` suffix (enabled by the "vite/client" types this project's
// tsconfig declares) reads the file's own source as a string, matching
// sweep.test.ts's precedent — no Node `fs` module needed under the
// edge-runtime test environment.
import CONTROL_SOURCE from "./control.ts?raw";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table this file touches, every
// field not under test set to the smallest valid value the schema accepts.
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
    updatedAt: Date.now(),
    ...overrides,
  } as any;
}

function dayPlanDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    localDate: "2026-09-17",
    revision: 0,
    drawnCap: 12,
    windowOpen: "2026-09-17T05:00:00.000Z",
    windowClose: "2026-09-17T13:00:00.000Z",
    windowBasis: "campaign-default x recipient-zone",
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

function suppressionDoc(overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    personId: "person-1",
    state: "unknown",
    reasons: [] as string[],
    observedAt: now,
    source: "engine_refresh",
    localHold: false,
    updatedAt: now,
    ...overrides,
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

// ---------------------------------------------------------------------------
// Source-inspection helper for tests 7 & 8: extracts every balanced
// `ctx.db.patch(...)` call from control.ts's own source text, so "no code
// path in this file patches X" is checked against the file as written, not
// just against the specific scenarios the behavioural tests happen to cover.
// ---------------------------------------------------------------------------

function extractBalancedCalls(source: string, needle: string): string[] {
  const calls: string[] = [];
  let searchFrom = 0;
  for (;;) {
    const start = source.indexOf(needle, searchFrom);
    if (start === -1) break;
    const openParen = start + needle.length - 1;
    let depth = 0;
    let end = openParen;
    for (let i = openParen; i < source.length; i++) {
      if (source[i] === "(") depth++;
      else if (source[i] === ")") {
        depth--;
        if (depth === 0) {
          end = i;
          break;
        }
      }
    }
    calls.push(source.slice(start, end + 1));
    searchFrom = end + 1;
  }
  return calls;
}

// ---------------------------------------------------------------------------
// 1. A paused control document is visible to the very next mutation with no
//    cache to bypass.
// ---------------------------------------------------------------------------

test("a paused global control row is visible to the very next transaction", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ paused: true, reason: "checkpoint" })));

  const read = await t.run((ctx) => readControl(ctx, null));
  expect(read.globalPaused).toBe(true);
  expect(read.mayCause).toBe(false);
  expect(read.reason).toBe("control:paused");
  expect(read.pauseScope).toBe("global");
});

// ---------------------------------------------------------------------------
// 2. A mutation that RECORDS a result commits while the global row is
//    paused (mayRecord true); a mutation that would CAUSE a new effect does
//    not (mayCause false) — review F2.
// ---------------------------------------------------------------------------

test("recording commits during a pause; causing is refused", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ paused: true, reason: "checkpoint" })));

  // recordSuppression is a "records a fact" verb: it must commit regardless
  // of the pause.
  const result = await t.mutation(internal.control.recordSuppression, {
    personId: "person-1",
    state: "clear",
    reasons: [],
    observedAt: Date.now(),
    source: "push",
  });
  expect(result.applied).toBe(true);

  const row = await t.run((ctx) =>
    ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", "person-1"))
      .unique(),
  );
  expect(row?.state).toBe("clear");

  const read = await t.run((ctx) => readControl(ctx, null));
  expect(read.mayRecord).toBe(true);
  expect(read.mayCause).toBe(false);
});

// ---------------------------------------------------------------------------
// 3. A missing global control row reads as paused.
// ---------------------------------------------------------------------------

test("a missing global control row reads as paused", async () => {
  const t = newT();
  const read = await t.run((ctx) => readControl(ctx, null));
  expect(read.globalPaused).toBe(true);
  expect(read.mayCause).toBe(false);
  expect(read.reason).toBe("control:paused");
  expect(read.invariantBreach).toBe("missing_global_row");
});

test("a seatId that does not resolve to a seat document fails closed, even with a healthy global row", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc())); // healthy, unpaused global row
  const seatId = await seedSeat(t);
  await t.run((ctx) => ctx.db.delete("seats", seatId)); // a restore/retire that dropped the row

  const read = await t.run((ctx) => readControl(ctx, seatId));
  expect(read.seatPaused).toBe(true);
  expect(read.mayCause).toBe(false); // never fall through to "not paused"
  expect(read.reason).toBe("control:paused");
  expect(read.invariantBreach).toBe("missing_seat_row");
});

// ---------------------------------------------------------------------------
// 4. maxActionsPerTick: no verb accepts a value other than 1, and a
//    hand-written row with 2 makes readControl refuse to cause.
// ---------------------------------------------------------------------------

describe("maxActionsPerTick is pinned at 1", () => {
  test("every verb that writes a control row writes 1", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    await t.mutation(internal.control.pause, { by: "luka", reason: "r" });
    await t.mutation(internal.control.resume, { by: "luka", reason: "r" });
    await t.mutation(internal.control.setDryRun, { dryRun: true, by: "luka", reason: "r" });
    await t.mutation(internal.control.seatPause, { seatId, by: "luka", reason: "r" });
    await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "r" });

    const rows = await t.run((ctx) => ctx.db.query("control").collect());
    expect(rows.length).toBeGreaterThan(0);
    for (const row of rows) {
      expect(row.maxActionsPerTick).toBe(1);
    }
  });

  test("a hand-written row with maxActionsPerTick 2 refuses to cause", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("control", controlDoc({ paused: false, maxActionsPerTick: 2 })));

    const read = await t.run((ctx) => readControl(ctx, null));
    expect(read.mayCause).toBe(false);
    expect(read.invariantBreach).toBe("max_actions_per_tick");
    expect(read.maxActionsPerTick).toBe(2);
  });
});

// ---------------------------------------------------------------------------
// 5. pause cancels open slot jobs: three scheduled slot jobs, one already
//    completed. Pause cancels the pending ones, expires all three slots
//    with govern:kill_switch_global, and the completed job does not throw
//    and does not roll the pause back.
// ---------------------------------------------------------------------------

describe("pause cancels open slot jobs", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("pending jobs are canceled, a completed job is left alone, all three slots expire", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("control", controlDoc()));
    const seatId = await seedSeat(t);
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));

    // Slot C's job runs to completion BEFORE the other two are even
    // scheduled, so it is a genuinely finished job by the time pause runs.
    const jobC = await t.run((ctx) => ctx.scheduler.runAt(Date.now(), internal.plan.drawAllSeats, {}));
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const { jobA, jobB, slotAId, slotBId, slotCId } = await t.run(async (ctx) => {
      const future = Date.now() + 60_000;
      const jobA = await ctx.scheduler.runAt(future, internal.plan.drawAllSeats, {});
      const jobB = await ctx.scheduler.runAt(future, internal.plan.drawAllSeats, {});
      const slotAId = await ctx.db.insert("slots", slotDoc(planId, seatId, { jobId: jobA }));
      const slotBId = await ctx.db.insert("slots", slotDoc(planId, seatId, { jobId: jobB, index: 1 }));
      const slotCId = await ctx.db.insert("slots", slotDoc(planId, seatId, { jobId: jobC, index: 2 }));
      return { jobA, jobB, slotAId, slotBId, slotCId };
    });

    const result = await t.mutation(internal.control.pause, { by: "luka", reason: "checkpoint" });
    expect(result.cancelled).toBe(3);

    await t.run(async (ctx) => {
      const jobADoc = await ctx.db.system.get("_scheduled_functions", jobA);
      const jobBDoc = await ctx.db.system.get("_scheduled_functions", jobB);
      const jobCDoc = await ctx.db.system.get("_scheduled_functions", jobC);
      expect(jobADoc?.state.kind).toBe("canceled");
      expect(jobBDoc?.state.kind).toBe("canceled");
      expect(jobCDoc?.state.kind).not.toBe("canceled"); // already completed, untouched

      for (const slotId of [slotAId, slotBId, slotCId]) {
        const slot = await ctx.db.get("slots", slotId);
        expect(slot?.state).toBe("expired");
        expect(slot?.expiredReason).toBe("govern:kill_switch_global");
        expect(slot?.jobId).toBeUndefined();
      }
    });

    // The pause itself committed cleanly — the completed job did not throw
    // and roll it back.
    const read = await t.run((ctx) => readControl(ctx, null));
    expect(read.globalPaused).toBe(true);
  });

  test("more than SEAT_SCAN_CAP seats: the batch terminates and reaches every seat", async () => {
    // Regression for the un-cursored scan: without a cursor, cancelling
    // seats past the first SEAT_SCAN_CAP re-reads the same first page on
    // every self-schedule and never terminates, so seat #(SEAT_SCAN_CAP + 1)
    // onward is never reached.
    const t = newT();
    await t.run((ctx) => ctx.db.insert("control", controlDoc()));

    const seatCount = SEAT_SCAN_CAP + 5;
    const seatIds: Id<"seats">[] = await t.run(async (ctx) => {
      const ids: Id<"seats">[] = [];
      for (let i = 0; i < seatCount; i++) {
        const seatId = await ctx.db.insert("seats", seatDoc({ seatId: `seat-scan-${i}` }));
        const planId = await ctx.db.insert("dayPlans", dayPlanDoc(seatId));
        await ctx.db.insert("slots", slotDoc(planId, seatId));
        ids.push(seatId);
      }
      return ids;
    });

    await t.mutation(internal.control.pause, { by: "luka", reason: "checkpoint" });
    // Drains the self-rescheduled cancelOpenSlotsBatch continuations. A
    // buggy, cursor-less scan would keep rescheduling itself forever here.
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    const stillOpen = await t.run(async (ctx) => {
      let count = 0;
      for (const seatId of seatIds) {
        const openSlots = await ctx.db
          .query("slots")
          .withIndex("by_seat_and_state_and_at", (q) => q.eq("seatId", seatId).eq("state", "open"))
          .collect();
        count += openSlots.length;
      }
      return count;
    });
    // Every seat's slot, including seat #(SEAT_SCAN_CAP + 1) onward, was
    // reached and expired — not just the first SEAT_SCAN_CAP.
    expect(stillOpen).toBe(0);
  });
});

// ---------------------------------------------------------------------------
// 6. setDryRun is readable from a mutation.
// ---------------------------------------------------------------------------

test("setDryRun is readable from a mutation", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc()));

  await t.mutation(internal.control.setDryRun, { dryRun: true, by: "luka", reason: "rehearsal" });

  const status = await t.query(internal.control.status, { now: Date.now() });
  expect(status.global?.dryRun).toBe(true);

  const read = await t.run((ctx) => readControl(ctx, null));
  expect(read.dryRun).toBe(true);
  expect(read.reason).toBe("control:dry_run");
});

// ---------------------------------------------------------------------------
// 7 & 8. A seat whose activeAttemptId is set reports blocked regardless of
// the attempt's age, and no exported function in this file ever patches
// activeAttemptId or activeAttemptState — proved both behaviourally and by
// source inspection.
// ---------------------------------------------------------------------------

describe("activeAttemptId / activeAttemptState are never this file's to clear", () => {
  test("status reports blocked true for a 10-second-old and a 10-day-old attempt alike", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("control", controlDoc()));
    const now = Date.now();

    const freshSeat = await seedSeat(t, {
      seatId: "seat-fresh",
      activeAttemptId: "attempt-fresh",
      activeAttemptState: "in_flight",
      activeAttemptStartedAt: now - 10_000,
    });
    const staleSeat = await seedSeat(t, {
      seatId: "seat-stale",
      activeAttemptId: "attempt-stale",
      activeAttemptState: "uncertain",
      activeAttemptStartedAt: now - 10 * DAY,
    });

    const status = await t.query(internal.control.status, { now });
    const bySeatId = new Map(status.seats.map((s) => [s.seatId, s]));
    expect(bySeatId.get("seat-fresh")?.blocked).toBe(true);
    expect(bySeatId.get("seat-stale")?.blocked).toBe(true);
    expect(status.blockedSeats).toBe(2);
    void freshSeat;
    void staleSeat;
  });

  test("resume/seatResume never clear activeAttemptId or activeAttemptState on the seat that holds one", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("control", controlDoc({ paused: true })));
    const seatId = await seedSeat(t, {
      governState: "halted",
      activeAttemptId: "attempt-1",
      activeAttemptState: "uncertain",
    });

    await t.mutation(internal.control.resume, { by: "luka", reason: "back" });
    await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "back" });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe("attempt-1");
    expect(seat?.activeAttemptState).toBe("uncertain");
    expect(seat?.governState).toBe("halted"); // un-halting is a separate, deliberate act
  });

  test("source inspection: no ctx.db.patch call in control.ts touches activeAttemptId or activeAttemptState", () => {
    const patchCalls = extractBalancedCalls(CONTROL_SOURCE, "ctx.db.patch(");
    expect(patchCalls.length).toBeGreaterThan(0); // sanity: the extractor actually found calls
    for (const call of patchCalls) {
      expect(call).not.toContain("activeAttemptId");
      expect(call).not.toContain("activeAttemptState");
    }
  });
});

// ---------------------------------------------------------------------------
// 9. A suppressions write carrying an older observedAt than the stored row
//    is REJECTED and COUNTED, never applied.
// ---------------------------------------------------------------------------

test("an older observedAt is rejected as stale, not applied", async () => {
  const t = newT();
  const now = Date.now();
  await t.run((ctx) => ctx.db.insert("suppressions", suppressionDoc({ state: "clear", observedAt: now })));

  const result = await t.mutation(internal.control.recordSuppression, {
    personId: "person-1",
    state: "suppressed",
    reasons: ["do_not_contact"],
    observedAt: now - 60_000, // older than the stored row
    source: "push",
  });
  expect(result.applied).toBe(false);
  expect(result.rejected).toBe("stale_observation");

  const row = await t.run((ctx) =>
    ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", "person-1"))
      .unique(),
  );
  expect(row?.state).toBe("clear"); // the loser did not undo the winner
});

test("a stale-observedAt push still sets localHold: a stop word we saw ourselves never loses to a fresher clear", async () => {
  const t = newT();
  const now = Date.now();
  // The engine's own refresh already wrote a fresher "clear" verdict (an
  // Attio read a minute ago).
  await t.run((ctx) => ctx.db.insert("suppressions", suppressionDoc({ state: "clear", observedAt: now })));

  // A stop word observed a minute BEFORE that refresh arrives afterward —
  // the natural order for an inbound message the engine processes late.
  const result = await t.mutation(internal.control.recordSuppression, {
    personId: "person-1",
    state: "clear",
    reasons: [],
    observedAt: now - 60_000,
    source: "engine_refresh",
    localHold: true,
    localHoldReason: "do_not_contact",
  });
  expect(result.rejected).toBe("stale_observation"); // the verdict itself is still rejected

  const row = await t.run((ctx) =>
    ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", "person-1"))
      .unique(),
  );
  expect(row?.state).toBe("clear"); // the verdict did not move backwards
  expect(row?.localHold).toBe(true); // but the localHold still stuck
  expect(row?.localHoldReason).toBe("do_not_contact");

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "person-1", now + 1000));
  expect(verdict.hold).toBe("sequence:do_not_contact");
});

// ---------------------------------------------------------------------------
// 9b. A failed refresh on a person with NO PRIOR ROW never writes a verdict
//     it did not actually read — suppressions rule 4 (PRD §3.3) failing open
//     on exactly the population it matters most for: never checked before.
// ---------------------------------------------------------------------------

test("a failed refresh with no existing row inserts unknown, never the supplied verdict", async () => {
  const t = newT();
  const now = Date.now();

  const result = await t.mutation(internal.control.recordSuppression, {
    personId: "p-new",
    state: "clear",
    reasons: [],
    observedAt: now,
    source: "engine_refresh",
    lastRefreshError: "attio 503",
  });
  expect(result.applied).toBe(false);

  const row = await t.run((ctx) =>
    ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", "p-new"))
      .unique(),
  );
  expect(row?.state).toBe("unknown"); // never "clear" — the refresh never actually read anything
  expect(row?.lastRefreshError).toBe("attio 503");

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "p-new", now));
  expect(verdict.hold).not.toBeNull(); // beginSend must not proceed against an unread person
});

// ---------------------------------------------------------------------------
// 10. A person with no suppressions row reads as unknown, hold
//     sequence:suppression_stale, holdDetail "no_row" — never as clear.
// ---------------------------------------------------------------------------

test("no suppressions row reads as unknown, never as clear", async () => {
  const t = newT();
  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "nobody-checked-yet", Date.now()));
  expect(verdict.state).toBe("unknown");
  expect(verdict.hold).toBe("sequence:suppression_stale");
  expect(verdict.holdDetail).toBe("no_row");
});

// ---------------------------------------------------------------------------
// 10b. SU3: a "clear" row observed 20 minutes ago (older than the 15-minute
// freshness budget, §6.2) holds the write as stale — a checked-and-clear
// verdict that has simply gone stale is not the same answer as a fresh
// clear, and must not be read as clear.
// ---------------------------------------------------------------------------

test("SU3: a clear row older than the 15-minute budget holds as stale, not clear", async () => {
  const t = newT();
  const now = Date.now();
  await t.run((ctx) =>
    ctx.db.insert(
      "suppressions",
      suppressionDoc({ personId: "p4", state: "clear", observedAt: now - 20 * 60_000 }),
    ),
  );

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "p4", now));
  expect(verdict.state).toBe("clear");
  expect(verdict.ageMs).toBe(20 * 60_000);
  expect(verdict.hold).toBe("sequence:suppression_stale");
  expect(verdict.holdDetail).toBe("stale");
});

test("a clear row within the 15-minute budget holds nothing", async () => {
  const t = newT();
  const now = Date.now();
  await t.run((ctx) =>
    ctx.db.insert("suppressions", suppressionDoc({ personId: "p1", state: "clear", observedAt: now - 60_000 })),
  );

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "p1", now));
  expect(verdict.hold).toBeNull();
});

// ---------------------------------------------------------------------------
// 11. A localHold survives a later clear push, and only releaseSuppression
//     with a named `by` clears it.
// ---------------------------------------------------------------------------

test("localHold is sticky across a later clear push, and only a named release clears it", async () => {
  const t = newT();
  const now = Date.now();
  await t.run((ctx) =>
    ctx.db.insert(
      "suppressions",
      suppressionDoc({ state: "suppressed", reasons: ["do_not_contact"], localHold: true, localHoldReason: "do_not_contact", observedAt: now }),
    ),
  );

  // A later, fresher "clear" push must not clear localHold.
  await t.mutation(internal.control.recordSuppression, {
    personId: "person-1",
    state: "clear",
    reasons: [],
    observedAt: now + 1000,
    source: "engine_refresh",
  });

  const midway = await t.run((ctx) => readSuppressionVerdict(ctx, "person-1", now + 2000));
  expect(midway.localHold).toBe(true);
  expect(midway.hold).toBe("sequence:do_not_contact");

  const release = await t.mutation(internal.control.releaseSuppression, {
    personId: "person-1",
    by: "luka",
    reason: "manual review cleared it",
  });
  expect(release.released).toBe(true);

  const after = await t.run((ctx) => readSuppressionVerdict(ctx, "person-1", now + 3000));
  expect(after.localHold).toBe(false);
  expect(after.hold).toBe(null); // the underlying state is now the clear pushed above
});

// ---------------------------------------------------------------------------
// 12. An orderTombstone written for an orderKey with no enrollment is
//     visible to readOrderTombstone inside the same t.run transaction that
//     would insert the enrollment (round two F5).
// ---------------------------------------------------------------------------

test("an orderTombstone with no enrollment is visible in the same transaction", async () => {
  const t = newT();
  await t.run(async (ctx) => {
    await ctx.db.insert("orderTombstones", { orderKey: "order-abandoned", by: "luka", reason: "operator_abandoned", at: Date.now() });

    // No enrollment for "order-abandoned" exists — the read must still see
    // the tombstone, in the very transaction orders.create would also run
    // its by_orderKey lookup and its tombstone check in.
    const existingEnrollment = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", "order-abandoned"))
      .unique();
    expect(existingEnrollment).toBeNull();

    const tombstone = await readOrderTombstone(ctx, "order-abandoned");
    expect(tombstone).not.toBeNull();
    expect(tombstone?.by).toBe("luka");
    expect(tombstone?.reason).toBe("operator_abandoned");
  });
});

// ---------------------------------------------------------------------------
// 13. resume schedules internal.plan.drawAllSeats and does NOT clear
//     governState "halted" or activeAttemptId (covered together with 7/8's
//     behavioural test above; this test only proves the scheduling half).
// ---------------------------------------------------------------------------

test("resume schedules internal.plan.drawAllSeats", async () => {
  const t = newT();
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ paused: true })));

  const before = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  await t.mutation(internal.control.resume, { by: "luka", reason: "back" });
  const after = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());

  expect(after.length).toBe(before.length + 1);
  const scheduled = after[after.length - 1];
  expect(scheduled.name).toContain("drawAllSeats");
});

// ---------------------------------------------------------------------------
// Bonus coverage: seatResume's fail-closed 5-day rule (spec'd behaviour, not
// one of the 13 numbered items, but the one branch with real logic to get
// wrong).
// ---------------------------------------------------------------------------

describe("seatResume's 5-day ramp reset", () => {
  // The clock is write-based (seats.lastWriteAt), never pause-based
  // (control.engagedAt) — a re-issued seatPause on an already-paused seat
  // stamps engagedAt forward on every write, so a test that only ages
  // engagedAt would pass against either the buggy or the fixed
  // implementation. Every case below ages `lastWriteAt` and keeps
  // `engagedAt` fresh, so only the write-based rule can pass them.

  test("refuses without rampResetLocalDate when the seat has not written in over 5 days", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { lastWriteAt: Date.now() - 6 * DAY });
    const now = Date.now();
    // Simulates a re-issued seatPause: engagedAt is fresh even though the
    // seat itself has been dormant for 6 days.
    await t.run((ctx) =>
      ctx.db.insert("control", controlDoc({ scope: "seat-1", paused: true, engagedAt: now - 1 * DAY })),
    );

    await expect(
      t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "back" }),
    ).rejects.toThrow(/rampResetLocalDate/);
  });

  test("resets ramp to W1 when rampResetLocalDate is supplied", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { rampStage: 4, lastWriteAt: Date.now() - 6 * DAY });
    const now = Date.now();
    await t.run((ctx) =>
      ctx.db.insert("control", controlDoc({ scope: "seat-1", paused: true, engagedAt: now - 1 * DAY })),
    );

    const result = await t.mutation(internal.control.seatResume, {
      seatId,
      by: "luka",
      reason: "back",
      rampResetLocalDate: "2026-09-18",
    });
    expect(result.rampReset).toBe(true);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.rampStage).toBe(1);
    expect(seat?.rampStageStartedOn).toBe("2026-09-18");
    expect(seat?.paused).toBe(false);
  });

  test("does not fire the 5-day rule for a seat that wrote less than 5 days ago", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { rampStage: 4, lastWriteAt: Date.now() - 1 * DAY });
    const now = Date.now();
    await t.run((ctx) =>
      ctx.db.insert("control", controlDoc({ scope: "seat-1", paused: true, engagedAt: now - 1 * DAY })),
    );

    const result = await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "back" });
    expect(result.rampReset).toBe(false);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.rampStage).toBe(4); // untouched
  });

  test("does not fire the 5-day rule for a seat that has never completed a write", async () => {
    // No `lastWriteAt` (a brand-new seat) is not dormancy evidence, so a
    // fresh seat can resume without rampResetLocalDate.
    const t = newT();
    const seatId = await seedSeat(t, { rampStage: 4 });

    const result = await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "back" });
    expect(result.rampReset).toBe(false);
  });

  test("re-issued seatPause does not reset the dormancy clock (repeat-pause immunity)", async () => {
    // The concrete failure this guards: an operator re-issuing seatPause on
    // an already-paused seat every morning must not keep the seat eligible
    // for a same-day resume just because control.engagedAt is fresh.
    const t = newT();
    const seatId = await seedSeat(t, { rampStage: 4, lastWriteAt: Date.now() - 21 * DAY });

    await t.mutation(internal.control.seatPause, { seatId, by: "cron", reason: "daily re-pause" });
    // Simulate several more days of the same re-pause without any actual
    // seat activity in between.
    await t.mutation(internal.control.seatPause, { seatId, by: "cron", reason: "daily re-pause" });

    const result = await t.mutation(internal.control.seatResume, {
      seatId,
      by: "luka",
      reason: "back",
      rampResetLocalDate: "2026-09-18",
    });
    expect(result.rampReset).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// 12. SEAT_SCAN_CAP * OPEN_SLOT_BATCH — the worst-case size of `pause`'s
//     inline slot cancellation and of `status`'s per-request slot read —
//     stays well under Convex's documented per-transaction limits (note 08
//     §1.5: 32,000 documents scanned, 16,000 written).
// ---------------------------------------------------------------------------

test("SEAT_SCAN_CAP * OPEN_SLOT_BATCH cannot exceed Convex's per-transaction document limits", () => {
  const worstCaseWrites = SEAT_SCAN_CAP * OPEN_SLOT_BATCH; // one patch per slot
  // Reads: the seat page, the slots query per seat, and up to one
  // scheduled-function lookup per slot.
  const worstCaseReads = SEAT_SCAN_CAP + 2 * SEAT_SCAN_CAP * OPEN_SLOT_BATCH;
  expect(worstCaseWrites).toBeLessThan(16_000);
  expect(worstCaseReads).toBeLessThan(32_000);
});
