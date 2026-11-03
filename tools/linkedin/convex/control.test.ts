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
  HUMAN_ONLY_FORBIDDEN_ACTORS,
} from "./control";
// applyUnipileStatus is seats.ts's own ctx helper (seats.ts registers no
// Convex functions at all, per its own header comment) — control.test.ts
// imports it directly, same as control.ts itself does, purely to drive the
// exact engine-pause reproduction the seatResume fix below closes.
// writeHandoffRecord/HANDOFF_SCOPE_PREFIX: the WPU7 fixture-bank pass below
// writes a `handoff:` control row directly (bypassing beginConnect) to
// drive seatReport/status's own handoff projection against a persisted
// record, same as control.ts's own connect verbs do internally.
import { applyUnipileStatus, writeHandoffRecord, HANDOFF_SCOPE_PREFIX } from "./seats";
import { localDateKey } from "./timezones";
// Vite's `?raw` suffix (enabled by the "vite/client" types this project's
// tsconfig declares) reads the file's own source as a string, matching
// sweep.test.ts's precedent — no Node `fs` module needed under the
// edge-runtime test environment.
import CONTROL_SOURCE from "./control.ts?raw";
// WPU17 (seat onboarding, at the end of this file).
import { makeFunctionReference } from "convex/server";
import type { Doc } from "./_generated/dataModel";
import { FakeUnipile } from "./fakeUnipile";
import { SEAT_STOPS } from "./reasons";
import { PURGE_BATCH } from "./control";
import { decide } from "./governor";
import { DEFAULT_CAMPAIGN_WINDOW, drawDayPlan } from "./pacing";
import { seatDescriptorFromDoc } from "./sequence";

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

// The resolveAttempt fix's own fixtures (finding 2). Minimal valid docs,
// duplicated rather than imported from schema.test.ts, matching this
// file's own house style.
function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "needs_human",
    stateSince: now,
    updatedAt: now,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [{ stepId: "invite", text: "hi", bodyHash: "hash-1" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: now,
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
  const now = Date.now();
  return {
    actionKey: "camp-1#person-1#invite",
    seatId,
    actionType: "invite",
    stepId: "invite",
    state: "sending",
    attemptId: "attempt-1",
    fence: 0,
    claimedAt: now,
    sendingAt: now,
    retriesUsed: 0,
    noRetry: false,
    attemptHistory: [] as unknown[],
    bodyHash: "hash-1",
    ...overrides,
  } as any;
}

function actionEventDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    actionType: "invite",
    reservedAt: now,
    chargeAt: now,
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

/** Seeds a seat with a live attempt (outbox + actionEvent + the seat's own
 * activeAttempt* mirror) plus the enrollment that attempt belongs to,
 * exactly the shape resolveAttempt expects to find. */
async function seedStuckAttempt(
  t: T,
  overrides: {
    seat?: Record<string, unknown>;
    outbox?: Record<string, unknown>;
    event?: Record<string, unknown>;
    enrollment?: Record<string, unknown>;
  } = {},
) {
  const now = Date.now();
  const seatId = await seedSeat(t, {
    activeAttemptId: "attempt-1",
    fence: 0,
    ...overrides.seat,
  });
  const outbox = outboxDoc(seatId, overrides.outbox);
  const outboxId = await t.run((ctx) => ctx.db.insert("outbox", outbox));
  const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId, overrides.event)));
  await t.run((ctx) =>
    ctx.db.patch("seats", seatId, {
      activeAttemptOutboxId: outboxId,
      activeAttemptEventId: eventId,
      // The binding resolveAttempt/abandonAttempt now check the named
      // enrollment against — same actionKey the outbox row itself carries,
      // so the default fixtures line up unless a test deliberately breaks
      // the binding.
      activeAttemptActionKey: outbox.actionKey,
      updatedAt: now,
    }),
  );
  const enrollmentId = await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, overrides.enrollment)));
  return { seatId, outboxId, eventId, enrollmentId };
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

  // WPU7 (C.5) made rampResetLocalDate OPTIONAL: when omitted, seatResume
  // no longer refuses — it delegates to seats.applyRampReset, which
  // computes the seat-local date itself from the seat's own IANA zone
  // (timezones.ts's localDateKey) rather than requiring the caller to work
  // it out. This replaces WPU2's "refuses without rampResetLocalDate" test,
  // which asserted the old fail-closed behaviour that this unit
  // deliberately removed.
  test("computes the seat-local date itself when rampResetLocalDate is omitted", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      rampStage: 4,
      lastWriteAt: Date.now() - 6 * DAY,
      timezone: "America/Los_Angeles",
    });
    const now = Date.now();
    // Simulates a re-issued seatPause: engagedAt is fresh even though the
    // seat itself has been dormant for 6 days.
    await t.run((ctx) =>
      ctx.db.insert("control", controlDoc({ scope: "seat-1", paused: true, engagedAt: now - 1 * DAY })),
    );

    const result = await t.mutation(internal.control.seatResume, {
      seatId,
      by: "luka",
      reason: "back",
    });
    expect(result.rampReset).toBe(true);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("ramping");
    expect(seat?.rampStage).toBe(1);
    // Computed from the seat's OWN zone (America/Los_Angeles), not UTC and
    // not some other seat's zone — proves seatResume actually reads
    // seat.timezone rather than defaulting to a fixed date.
    expect(seat?.rampStageStartedOn).toBe(localDateKey(now, "America/Los_Angeles"));
    expect(seat?.paused).toBe(false);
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
    expect(seat?.governState).toBe("ramping");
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

  test("does not fire the 5-day rule for a seat stuck in provisioning (later review pass, finding 5)", async () => {
    // The exact failure: a live seat rolls back to "provisioning" mid
    // handoff (rollbackHandoff never touches lastWriteAt), then sits paused
    // there past 5 days before anyone finishes reconnecting it.
    // seatResume must not promote it straight to "ramping" — only
    // completeConnect's own gate (unipileAccountId/isLocked/proxy-country/
    // firstReadOk) may do that.
    const t = newT();
    const seatId = await seedSeat(t, {
      governState: "provisioning",
      rampStage: 4,
      lastWriteAt: Date.now() - 6 * DAY,
    });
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
    expect(result.rampReset).toBe(false);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("provisioning"); // untouched — completeConnect's gate, never bypassed
    expect(seat?.rampStage).toBe(4);
    expect(seat?.paused).toBe(false); // the pause itself still lifts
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

// ---------------------------------------------------------------------------
// 13. Later review pass: seatResume must not strand an engine pause.
// ---------------------------------------------------------------------------

describe("seatResume unsticks an engine pause (governState \"paused\")", () => {
  test("moves a recently engine-paused seat to ramping instead of wiping pauseReason and leaving governState stuck", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      governState: "paused",
      pauseReason: "unipile:errored",
      paused: false, // engine pause only — the operator kill switch was never involved
      rampStage: 3,
      lastWriteAt: Date.now() - 1 * DAY, // well under the 5-day rule
    });

    const result = await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "proxy recovered" });
    expect(result.rampReset).toBe(false); // this is a resume, not a reset

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("ramping");
    expect(seat?.rampStage).toBe(3); // untouched — plain resume, mirrors applyUnipileStatus's own non-reset branch
    expect(seat?.pauseReason).toBeUndefined();
    expect(seat?.paused).toBe(false);
  });

  test("never fires for governState \"halted\" — un-halting stays release's separate act (I6, review F1)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "halted", haltedReason: "halt:checkpoint", lastWriteAt: Date.now() - 1 * DAY });

    await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "back" });

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("halted"); // untouched
  });

  test("the exact reproduction: applyUnipileStatus(errored) -> seatResume -> applyUnipileStatus(running) no longer strands the seat in \"paused\"", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active", lastWriteAt: Date.now() - 1 * DAY });

    const errored = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "errored", isLocked: false, at: Date.now() }));
    expect(errored.governState).toBe("paused");

    await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "proxy recovered" });

    const running = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: Date.now() }));
    // Before the fix: seatResume's unconditional `pauseReason: undefined`
    // erased the one signal applyUnipileStatus's auto-recovery branch reads,
    // so this call's own `governState === "paused" && pauseReason startsWith
    // "unipile:"` check could never match again and governState stayed
    // "paused" forever, with pauseReason undefined, no matter what Unipile
    // reported afterward.
    expect(running.governState).not.toBe("paused");
    expect(running.governState).toBe("ramping");
  });
});

// ---------------------------------------------------------------------------
// 14. Later review pass: resolveAttempt must advance/re-arm the
//     enrollment it resolves, not just the outbox row and the lane
//     (PRD §5.5's runbook, steps 4 and 5).
// ---------------------------------------------------------------------------

describe("resolveAttempt advances or re-arms the enrollment (PRD §5.5 runbook steps 4/5)", () => {
  test("outcome sent: the invite enrollment advances to invite_sent, records the observed send, and the lane frees", async () => {
    const t = newT();
    const { seatId, outboxId, eventId, enrollmentId } = await seedStuckAttempt(t, {
      enrollment: { state: "needs_human" },
    });
    // After the fixture's own reservedAt/chargeAt (both stamped at setup),
    // so Math.max keeps THIS value — round two F4's "never moved backwards"
    // is exercised by the not_sent test instead, where chargeAt must stay
    // put.
    const observedSentAt = Date.now();

    const result = await t.mutation(internal.control.resolveAttempt, {
      seatId,
      attemptId: "attempt-1",
      enrollmentId,
      outcome: "sent",
      externalId: "invite-ext-1",
      observedSentAt,
      by: "mahan",
      note: "confirmed in Sent on LinkedIn",
    });

    expect(result.resolved).toBe(true);
    expect(result.outboxState).toBe("sent");
    expect(result.enrollmentAdvanced).toBe(true);
    expect(result.enrollmentState).toBe("invite_sent");
    expect(result.laneCleared).toBe(true);

    const outbox = await t.run((ctx) => ctx.db.get("outbox", outboxId));
    expect(outbox?.state).toBe("sent");
    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("sent");
    expect(event?.chargeAt).toBe(observedSentAt);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_sent");
    expect(enrollment?.inviteSentAt).toBe(observedSentAt);
    expect(enrollment?.invitationId).toBe("invite-ext-1");
    expect(enrollment?.endedAt).toBeUndefined(); // "no, it advances" — never ends the enrollment

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined(); // the lane freed
  });

  test("outcome sent on an m2 step advances to m2_sent, not the invite's own state", async () => {
    const t = newT();
    const { enrollmentId } = await seedStuckAttempt(t, {
      outbox: { stepId: "m2", actionKey: "camp-1#person-1#m2" },
      enrollment: { state: "needs_human" },
    });
    const observedSentAt = Date.now() - 30_000;

    const result = await t.mutation(internal.control.resolveAttempt, {
      seatId: (await t.run((ctx) => ctx.db.get("enrollments", enrollmentId)))!.seatId,
      attemptId: "attempt-1",
      enrollmentId,
      outcome: "sent",
      externalId: "msg-ext-2",
      observedSentAt,
      by: "mahan",
      note: "message visible in the thread",
    });

    expect(result.enrollmentState).toBe("m2_sent");
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.m2SentAt).toBe(observedSentAt);
    expect(enrollment?.m2MessageId).toBe("msg-ext-2");
  });

  test("outcome not_sent: the enrollment is re-armed at planned with a fresh, immediately-due nextDueAt", async () => {
    const t = newT();
    const { outboxId, enrollmentId } = await seedStuckAttempt(t, {
      enrollment: { state: "needs_human" },
    });
    const before = Date.now();

    const result = await t.mutation(internal.control.resolveAttempt, {
      seatId: (await t.run((ctx) => ctx.db.get("enrollments", enrollmentId)))!.seatId,
      attemptId: "attempt-1",
      enrollmentId,
      outcome: "not_sent",
      by: "mahan",
      note: "nothing in Sent, no thread",
    });

    expect(result.resolved).toBe(true);
    expect(result.enrollmentAdvanced).toBe(true);
    expect(result.enrollmentState).toBe("planned");

    const outbox = await t.run((ctx) => ctx.db.get("outbox", outboxId));
    expect(outbox?.state).toBe("released");
    expect(outbox?.disposition).toBe("retry_once");
    expect(outbox?.noRetry).toBe(false);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("planned");
    expect(enrollment?.nextStepId).toBe("invite");
    expect(enrollment?.nextDueAt).toBeGreaterThanOrEqual(before);
    expect(enrollment?.endedAt).toBeUndefined();
  });

  test("refuses enrollment_seat_mismatch instead of silently touching the wrong lead's enrollment", async () => {
    const t = newT();
    const { seatId, enrollmentId: wrongEnrollmentId } = await seedStuckAttempt(t);
    const otherSeatId = await seedSeat(t);
    const foreignEnrollmentId = await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(otherSeatId)));
    void wrongEnrollmentId;

    const result = await t.mutation(internal.control.resolveAttempt, {
      seatId,
      attemptId: "attempt-1",
      enrollmentId: foreignEnrollmentId,
      outcome: "not_sent",
      by: "mahan",
      note: "wrong id, should refuse",
    });

    expect(result.resolved).toBe(false);
    expect(result.refused).toBe("enrollment_seat_mismatch");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe("attempt-1"); // lane NOT touched by a refused call
  });

  test("late positive evidence on an enrollment already ended elsewhere still records the outbox fact but leaves the enrollment alone", async () => {
    const t = newT();
    const endedAt = Date.now() - 5_000;
    const { seatId, outboxId, enrollmentId } = await seedStuckAttempt(t, {
      enrollment: { state: "unsubscribed", endedAt, terminalOutcome: "unsubscribed" },
    });
    const observedSentAt = Date.now() - 60_000;

    const result = await t.mutation(internal.control.resolveAttempt, {
      seatId,
      attemptId: "attempt-1",
      enrollmentId,
      outcome: "sent",
      externalId: "invite-ext-late",
      observedSentAt,
      by: "mahan",
      note: "found it days later",
    });

    expect(result.resolved).toBe(true);
    expect(result.enrollmentAdvanced).toBe(false);
    expect(result.enrollmentState).toBe("unsubscribed"); // reported as-is, untouched

    // The fact is still recorded (F3: "late evidence... restarts nothing").
    const outbox = await t.run((ctx) => ctx.db.get("outbox", outboxId));
    expect(outbox?.state).toBe("sent");

    // "the sequence stays cancelled" — the enrollment itself is untouched.
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("unsubscribed");
    expect(enrollment?.endedAt).toBe(endedAt);
    expect(enrollment?.inviteSentAt).toBeUndefined();
  });
});

// ---------------------------------------------------------------------------
// 15. Later review pass: abandonAttempt must still free the lane after
//     resolveEnrollment already ended the enrollment first (round two F9,
//     reproduced by the documented-but-dangerous verb order).
// ---------------------------------------------------------------------------

describe("abandonAttempt frees the lane even when resolveEnrollment ran first", () => {
  test("resolveEnrollment then abandonAttempt: the lane frees, the fence bumps, noRetry is set — no refusal", async () => {
    const t = newT();
    const { seatId, outboxId, eventId, enrollmentId } = await seedStuckAttempt(t, {
      enrollment: { state: "needs_human" },
    });

    // Step 1: a human runs the documented, lane-preserving verb first.
    const resolved = await t.mutation(internal.control.resolveEnrollment, {
      enrollmentId,
      terminal: "unreachable",
      by: "mahan",
      reason: "cannot verify, closing the record",
    });
    expect(resolved.resolved).toBe(true);
    expect(resolved.laneTouched).toBe(false);

    const seatAfterResolve = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seatAfterResolve?.activeAttemptId).toBe("attempt-1"); // still stuck, by design

    // Step 2: the exact F9 failure this finding reproduces — before the
    // fix, this refused with "enrollment_already_ended" and left the seat
    // stuck forever (fence unbumped, outbox.noRetry false, no tombstone).
    const result = await t.mutation(internal.control.abandonAttempt, {
      seatId,
      attemptId: "attempt-1",
      enrollmentId,
      terminal: "unreachable",
      by: "mahan",
      reason: "freeing the lane after the enrollment was already closed",
    });

    expect(result.abandoned).toBe(true);
    expect(result.refused).toBeNull();
    expect(result.fence).toBe(1); // bumped
    expect(result.laneCleared).toBe(true);
    expect(result.outboxNoRetry).toBe(true);
    expect(result.enrollmentState).toBe("unreachable"); // resolveEnrollment's own outcome, reported as-is

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBeUndefined();
    expect(seat?.fence).toBe(1);

    const outbox = await t.run((ctx) => ctx.db.get("outbox", outboxId));
    expect(outbox?.noRetry).toBe(true);
    expect(outbox?.state).toBe("abandoned");

    const event = await t.run((ctx) => ctx.db.get("actionEvents", eventId));
    expect(event?.outcome).toBe("indeterminate");

    // The enrollment itself is untouched by abandonAttempt this time —
    // resolveEnrollment's own terminal decision is never overwritten.
    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("unreachable");
    expect(enrollment?.terminalReason).toBe("cannot verify, closing the record");

    const tombstone = await t.run((ctx) => readOrderTombstone(ctx, "order-1"));
    expect(tombstone?.by).toBe("mahan");
  });

  test("a genuinely wrong enrollmentId still refuses enrollment_seat_mismatch, not silently freeing the lane", async () => {
    const t = newT();
    const { seatId } = await seedStuckAttempt(t);
    const otherSeatId = await seedSeat(t);
    const foreignEnrollmentId = await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(otherSeatId)));

    const result = await t.mutation(internal.control.abandonAttempt, {
      seatId,
      attemptId: "attempt-1",
      enrollmentId: foreignEnrollmentId,
      terminal: "unreachable",
      by: "mahan",
      reason: "wrong id",
    });

    expect(result.abandoned).toBe(false);
    expect(result.refused).toBe("enrollment_seat_mismatch");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe("attempt-1"); // untouched
  });
});

// ===========================================================================
// WPU7 test-writer pass: the unit spec's own named fixture bank, closing the
// gaps left by the WPU7 build pass above — every registered operator-door
// verb reached at least once through `t.mutation(internal.control.<verb>,
// ...)` (not just the seats.ts ctx helper it delegates to), the five
// human-only verbs proved refusing every forbidden actor, and `status` /
// `seatReport`'s own output surface exercised against the exact fixtures
// the spec pins by id.
// ===========================================================================

const HOUR = 3_600_000;

/**
 * seats/seat-blocked-uncertain plus its outbox/actionEvents/enrollments
 * rows, built to the unit spec's literal field values — fence 7 (not
 * seedStuckAttempt's generic fence 0), attemptId "att-1", two actionEvents
 * (one live, one "stale-reserved" with no attemptId at all) and two
 * enrollments (camp-1#person-1 mid-send, camp-1#person-2 needs_human). This
 * is the one seat every status-bucket and human-resolution test below reads
 * from, so every fixture row the spec names for it exists exactly once.
 */
async function seedBlockedUncertainBank(t: T) {
  const now = Date.now();
  const seatId = await seedSeat(t, {
    seatId: "seat-blocked-uncertain",
    governState: "active",
    rampStage: 4,
    fence: 7,
    activeAttemptId: "att-1",
    activeAttemptState: "uncertain",
    activeAttemptActionKey: "camp-1#person-1#invite",
    activeAttemptStartedAt: now - 2 * HOUR,
    attemptsStarted: 1,
    attemptsResolved: 0,
    lastWriteAt: now - HOUR,
  });

  const outboxId = await t.run((ctx) =>
    ctx.db.insert("outbox", {
      actionKey: "camp-1#person-1#invite",
      seatId,
      actionType: "invite",
      stepId: "invite",
      state: "sending",
      attemptId: "att-1",
      fence: 7,
      claimedAt: now - 2 * HOUR,
      sendingAt: now - 2 * HOUR + 400,
      retriesUsed: 0,
      noRetry: false,
      attemptHistory: [] as unknown[],
      bodyHash: "body-hash-1",
    } as any),
  );

  const eventId = await t.run((ctx) =>
    ctx.db.insert("actionEvents", {
      seatId,
      actionType: "invite",
      reservedAt: now - 2 * HOUR,
      chargeAt: now - 2 * HOUR,
      chargeBasis: "begin_send",
      source: "machine",
      cost: 1,
      outcome: "reserved",
      actionKey: "camp-1#person-1#invite",
      fence: 7,
      attemptId: "att-1",
    } as any),
  );

  // No attemptId at all — the fixture proving status's reservedOlderThanHorizon
  // counts and names a stale reservation that was never even claimed by a
  // resolvable attempt.
  const staleEventId = await t.run((ctx) =>
    ctx.db.insert("actionEvents", {
      seatId,
      actionType: "invite",
      reservedAt: now - 4 * HOUR,
      chargeAt: now - 4 * HOUR,
      chargeBasis: "reserved",
      source: "machine",
      cost: 1,
      outcome: "reserved",
      actionKey: "camp-1#person-1#invite",
      fence: 6,
    } as any),
  );

  await t.run((ctx) =>
    ctx.db.patch("seats", seatId, { activeAttemptOutboxId: outboxId, activeAttemptEventId: eventId }),
  );

  const enrollment1Id = await t.run((ctx) =>
    ctx.db.insert(
      "enrollments",
      enrollmentDoc(seatId, {
        enrollmentId: "camp-1#person-1",
        orderKey: "ord-1",
        personId: "person-1",
        state: "invite_sending",
        stateSince: now - 2 * HOUR,
        updatedAt: now,
        nextStepId: "invite",
        nextDueAt: now - 2 * HOUR,
        publicIdentifier: "person-one",
        profileUrl: "https://www.linkedin.com/in/person-one",
        steps: [{ stepId: "invite", text: "hi", bodyHash: "body-hash-1" }],
        orderImmutableHash: "hash-1",
        orderAcceptedAt: now - 3 * HOUR,
        recipientTimezone: "America/New_York",
        recipientTzSource: "state",
        recipientState: "NY",
        campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        attempts: { invite: 1 },
        verifyAttempts: 0,
      }),
    ),
  );

  // needs_human, no nextDueAt, no endedAt — the held-enrollment bucket's own
  // fixture, and abandonAttempt/resolveEnrollment's second subject.
  const enrollment2Id = await t.run((ctx) =>
    ctx.db.insert(
      "enrollments",
      enrollmentDoc(seatId, {
        enrollmentId: "camp-1#person-2",
        orderKey: "ord-2",
        personId: "person-2",
        state: "needs_human",
        stateSince: now - 6 * HOUR,
        updatedAt: now,
        nextDueAt: undefined,
        publicIdentifier: "person-two",
        profileUrl: "https://www.linkedin.com/in/person-two",
        steps: [{ stepId: "invite", text: "hi", bodyHash: "body-hash-1" }],
        orderImmutableHash: "hash-2",
        orderAcceptedAt: now - 7 * HOUR,
        recipientTimezone: "America/New_York",
        recipientTzSource: "state",
        recipientState: "NY",
        campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        attempts: { invite: 1 },
        verifyAttempts: 0,
        indeterminateStep: "invite",
        indeterminateSince: now - 6 * HOUR,
      }),
    ),
  );

  return { seatId, outboxId, eventId, staleEventId, enrollment1Id, enrollment2Id, now };
}

// ---------------------------------------------------------------------------
// Human-only enforcement (§2.4): release, resolveAttempt, abandonAttempt,
// resolveEnrollment and releaseSuppression are the five verbs WPU7 adds
// requireNamedHuman to. Every one of them is exercised here through the
// REGISTERED mutation (`t.mutation(internal.control.<verb>, ...)`), the
// only path a rogue caller could actually reach — a rejection from the
// helper function alone would not prove the operator door itself refuses.
// ---------------------------------------------------------------------------

describe("human-only enforcement: forbidden actors are refused, and nothing is written", () => {
  const FORBIDDEN = [...HUMAN_ONLY_FORBIDDEN_ACTORS, "AGENT", " Agent ", " ENGINE "];

  test("release refuses every forbidden actor and never un-halts the seat", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const seatId = await seedSeat(t, {
        governState: "halted",
        haltedAt: Date.now() - HOUR,
        haltedReason: "halt:checkpoint",
      });
      await expect(t.mutation(internal.control.release, { seatId, by, reason: "x" })).rejects.toThrow(/named human/);
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.governState).toBe("halted");
    }
  });

  test("resolveAttempt refuses every forbidden actor and never clears the lane", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const { seatId, enrollmentId } = await seedStuckAttempt(t);
      await expect(
        t.mutation(internal.control.resolveAttempt, {
          seatId,
          attemptId: "attempt-1",
          enrollmentId,
          outcome: "not_sent",
          by,
          note: "x",
        }),
      ).rejects.toThrow(/named human/);
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.activeAttemptId).toBe("attempt-1");
    }
  });

  test("abandonAttempt refuses every forbidden actor and never bumps the fence", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const { seatId, enrollmentId } = await seedStuckAttempt(t);
      await expect(
        t.mutation(internal.control.abandonAttempt, {
          seatId,
          attemptId: "attempt-1",
          enrollmentId,
          terminal: "unreachable",
          by,
          reason: "x",
        }),
      ).rejects.toThrow(/named human/);
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.activeAttemptId).toBe("attempt-1");
      expect(seat?.fence).toBe(0);
    }
  });

  test("resolveEnrollment refuses every forbidden actor and leaves the enrollment open", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const seatId = await seedSeat(t);
      const enrollmentId = await t.run((ctx) =>
        ctx.db.insert("enrollments", enrollmentDoc(seatId, { state: "needs_human" })),
      );
      await expect(
        t.mutation(internal.control.resolveEnrollment, { enrollmentId, terminal: "unreachable", by, reason: "x" }),
      ).rejects.toThrow(/named human/);
      const enr = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
      expect(enr?.state).toBe("needs_human");
      expect(enr?.endedAt).toBeUndefined();
    }
  });

  test("releaseSuppression refuses every forbidden actor and never clears localHold", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      await t.run((ctx) =>
        ctx.db.insert(
          "suppressions",
          suppressionDoc({ localHold: true, localHoldReason: "unsubscribed" }),
        ),
      );
      await expect(
        t.mutation(internal.control.releaseSuppression, { personId: "person-1", by, reason: "x" }),
      ).rejects.toThrow(/named human/);
      const row = await t.run((ctx) =>
        ctx.db
          .query("suppressions")
          .withIndex("by_personId", (q) => q.eq("personId", "person-1"))
          .unique(),
      );
      expect(row?.localHold).toBe(true);
    }
  });

  // Finding: connectSeat un-halts/un-pauses a seat as a side effect of
  // beginConnect's own `wasHalted || wasEnginePaused` branch (seats.ts),
  // which is a kill-switch clear in every sense §2.4 cares about — proved
  // here with `by: "engine"`, the exact repro from the review.
  test("connectSeat refuses every forbidden actor and never clears a halt", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const seatId = await seedSeat(t, {
        unipileAccountId: "",
        governState: "halted",
        haltedAt: Date.now() - HOUR,
        haltedReason: "halt:account_restricted",
      });
      await expect(
        t.mutation(internal.control.connectSeat, { seatId, method: "hosted_auth", seatKind: "throwaway", by, note: "x" }),
      ).rejects.toThrow(/named human/);
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.governState).toBe("halted");
      expect(seat?.haltedReason).toBe("halt:account_restricted");
    }
  });

  test("connectSeat refuses every forbidden actor and never clears an engine pause", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const seatId = await seedSeat(t, {
        unipileAccountId: "acc-1",
        governState: "paused",
        pauseReason: "engine:errored",
      });
      await expect(
        t.mutation(internal.control.connectSeat, { seatId, method: "hosted_auth", seatKind: "throwaway", by, note: "x" }),
      ).rejects.toThrow(/named human/);
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.governState).toBe("paused");
    }
  });

  test("connectSeat still requires no named human for a plain connect (no halt or engine-pause in play)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileAccountId: "", governState: "provisioning" });
    const result = await t.mutation(internal.control.connectSeat, {
      seatId,
      method: "hosted_auth",
      seatKind: "throwaway",
      by: "engine",
      note: "",
    });
    expect(result.connecting).toBe(true);
  });

  test("rollbackSeatHandoff refuses every forbidden actor and never clears a halt", async () => {
    for (const by of FORBIDDEN) {
      const t = newT();
      const seatId = await seedSeat(t, {
        governState: "halted",
        haltedAt: Date.now() - HOUR,
        haltedReason: "halt:rate_limit_repeated",
        unipileStatus: "running",
      });
      await expect(
        t.mutation(internal.control.rollbackSeatHandoff, { seatId, by, reason: "x" }),
      ).rejects.toThrow(/named human/);
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.governState).toBe("halted");
      expect(seat?.haltedReason).toBe("halt:rate_limit_repeated");
    }
  });

  test("connectSeat with a named human DOES clear a halt, recording who released it", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      unipileAccountId: "",
      governState: "halted",
      haltedAt: Date.now() - HOUR,
      haltedReason: "halt:account_restricted",
    });
    const result = await t.mutation(internal.control.connectSeat, {
      seatId,
      method: "hosted_auth",
      seatKind: "throwaway",
      by: "mahan",
      note: "cleared after review",
    });
    expect(result.connecting).toBe(true);
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("provisioning");
    expect(seat?.haltedReason).toBeUndefined();
    expect(seat?.releasedBy).toBe("mahan");
  });
});

// ---------------------------------------------------------------------------
// status: the WPU7 fixture bank's bucket proofs. Every field this section
// asserts is one `status` added past WPU2's bare blocked/dryRun echo, and
// none of it was exercised anywhere else in this file before this pass.
// ---------------------------------------------------------------------------

describe("status: WPU7 bucket proofs", () => {
  test("seat-blocked-uncertain: blocked, blockedOnUncertainAttempt, and reservedOlderThanHorizon names both aged reservations", async () => {
    const t = newT();
    const { seatId, eventId, staleEventId, now } = await seedBlockedUncertainBank(t);

    const result = await t.query(internal.control.status, { now });
    const seatRow = result.seats.find((s) => s.seatId === "seat-blocked-uncertain");
    expect(seatRow).toBeDefined();
    expect(seatRow?.blocked).toBe(true);
    expect(result.blockedSeats).toBe(1);
    expect(seatRow?.blockedOnUncertainAttempt).toBe(true);
    expect(seatRow?.activeAttemptActionKey).toBe("camp-1#person-1#invite");
    expect(seatRow?.activeAttemptId).toBe("att-1");

    // Both att-1's own reservation (2h old) and stale-reserved (4h old, no
    // attemptId at all) are past the 30-minute default reconcile horizon —
    // the bucket counts and names both, by row id and by seat.
    expect(result.reservedOlderThanHorizon.total).toBe(2);
    expect(result.reservedOlderThanHorizon.rowIds).toEqual(expect.arrayContaining([eventId, staleEventId]));
    expect(result.reservedOlderThanHorizon.bySeatId[String(seatId)]).toBe(2);
  });

  test("camp-1#person-2 (needs_human) is the one held-enrollment row; camp-1#person-1 (invite_sending) is not held at all", async () => {
    const t = newT();
    const { enrollment1Id, enrollment2Id, now } = await seedBlockedUncertainBank(t);

    const result = await t.query(internal.control.status, { now });
    const heldIds = result.heldEnrollments.map((r) => r._id);
    expect(heldIds).toContain(enrollment2Id);
    expect(heldIds).not.toContain(enrollment1Id);

    const held = result.heldEnrollments.find((r) => r._id === enrollment2Id);
    expect(held?.state).toBe("needs_human");
    expect(held?.enrollmentId).toBe("camp-1#person-2");
    // No stopReason/terminalReason on this row, so the bucket falls back to
    // the state itself as the reason key (control.ts's own `reason ??
    // row.state`).
    expect(result.heldEnrollmentsByReason["needs_human"]).toBeGreaterThanOrEqual(1);
  });

  test("seat-active-day3: dormancyWarn is true at plan-draw time, and status itself never writes the reset", async () => {
    const t = newT();
    const now = Date.now();
    const seatId = await seedSeat(t, {
      seatId: "seat-active-day3",
      governState: "active",
      rampStage: 3,
      lastWriteAt: now - 3.5 * DAY,
    });

    const result = await t.query(internal.control.status, { now, seatId });
    expect(result.seats[0]?.dormancyWarn).toBe(true);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("active"); // untouched — a query never resets anything
    expect(seat?.rampStage).toBe(3);
  });

  test("seat-halted-checkpoint: alerts carries alert:halt_unattended past the 24-hour escalation, and reports the two-axes state", async () => {
    const t = newT();
    const now = Date.now();
    const seatId = await seedSeat(t, {
      seatId: "seat-halted-checkpoint",
      governState: "halted",
      unipileStatus: "running", // the two-axes proof: halted for us, Unipile still says running
      isLocked: false,
      haltedAt: now - 30 * HOUR,
      haltedReason: "halt:checkpoint",
      haltedDetail: "2FA",
      rampStage: 4,
    });

    const result = await t.query(internal.control.status, { now, seatId });
    const row = result.seats[0];
    expect(row?.alerts.map((a) => a.id)).toContain("alert:halt_unattended");
    expect(row?.governState).toBe("halted");
    expect(row?.unipileStatus).toBe("running");
    expect(row?.haltedReason).toBe("halt:checkpoint");
    expect(row?.haltedDetail).toBe("2FA");
    expect(row?.releasedBy).toBeNull();
  });

  test("dayPlans: status reads the live (non-superseded) revision, never the superseded twin", async () => {
    const t = newT();
    const now = Date.now();
    const seatId = await seedSeat(t, { seatId: "seat-revision-check", timezone: "Asia/Dubai" });
    const localDate = localDateKey(now, "Asia/Dubai");
    await t.run((ctx) =>
      ctx.db.insert("dayPlans", dayPlanDoc(seatId, { localDate, revision: -1, drawnCap: 9, superseded: true })),
    );
    await t.run((ctx) =>
      ctx.db.insert("dayPlans", dayPlanDoc(seatId, { localDate, revision: 0, drawnCap: 14, superseded: false })),
    );

    const result = await t.query(internal.control.status, { now, seatId });
    expect(result.seats[0]?.drawnCapToday).toBe(14);
    expect(result.seats[0]?.dayPlanRevision).toBe(0);
  });

  test("seat-daily-driver: status's compact handoff projection surfaces the persisted limitation and oldProvider", async () => {
    const t = newT();
    const now = Date.now();
    const seatId = await seedSeat(t, {
      seatId: "seat-daily-driver",
      owner: "luka",
      unipileAccountId: "",
      governState: "provisioning",
      humanReserve: 8,
    });
    await t.run((ctx) =>
      writeHandoffRecord(ctx, {
        scope: `${HANDOFF_SCOPE_PREFIX}seat-daily-driver`,
        by: "luka",
        at: now - 2 * HOUR,
        oldProvider: "heyreach",
        accountConnected: false,
        campaignsPausedAt: now - 80 * HOUR,
        quietConfirmedAt: now - 4 * HOUR,
        accountDisconnectedAt: now - 3 * HOUR,
        sessionsCheckedAt: now - 2 * HOUR,
        vendorSessionAppeared: "unknown",
        limitation: "one_session_unproven",
        note: "campaigns disconnected, session unproven",
      }),
    );

    const result = await t.query(internal.control.status, { now, seatId });
    expect(result.seats[0]?.handoff).toEqual({ recorded: true, limitation: "one_session_unproven", oldProvider: "heyreach" });
  });
});

// ---------------------------------------------------------------------------
// seatReport: the registered query itself — buildSeatReportRow's own
// behaviour is seats.test.ts's job; this proves the query wires seatId
// filtering, the unfiltered scan, and the handoff read through correctly.
// ---------------------------------------------------------------------------

describe("seatReport: the registered query", () => {
  test("seat-daily-driver: handoff.recorded/limitation/oldProvider surface from the persisted control row", async () => {
    const t = newT();
    const now = Date.now();
    const seatId = await seedSeat(t, {
      seatId: "seat-daily-driver",
      owner: "luka",
      unipileAccountId: "",
      governState: "provisioning",
      humanReserve: 8,
    });
    await t.run((ctx) =>
      writeHandoffRecord(ctx, {
        scope: `${HANDOFF_SCOPE_PREFIX}seat-daily-driver`,
        by: "luka",
        at: now - 2 * HOUR,
        oldProvider: "heyreach",
        accountConnected: false,
        campaignsPausedAt: now - 80 * HOUR,
        quietConfirmedAt: now - 4 * HOUR,
        accountDisconnectedAt: now - 3 * HOUR,
        sessionsCheckedAt: now - 2 * HOUR,
        vendorSessionAppeared: "unknown",
        limitation: "one_session_unproven",
        note: "campaigns disconnected, session unproven",
      }),
    );

    const report = await t.query(internal.control.seatReport, { now, seatId });
    expect(report.rows).toHaveLength(1);
    const row = report.rows[0];
    expect(row.seatId).toBe("seat-daily-driver");
    expect(row.owner).toBe("luka");
    expect(row.reconnect).toBe("human_only");
    expect(row.handoff).toEqual({ recorded: true, limitation: "one_session_unproven", oldProvider: "heyreach" });
    expect(report.notes.length).toBe(3);
  });

  test("no seatId: seatReport scans every seat and reports each exactly once", async () => {
    const t = newT();
    const now = Date.now();
    await seedSeat(t, { seatId: "seat-report-a" });
    await seedSeat(t, { seatId: "seat-report-b" });

    const report = await t.query(internal.control.seatReport, { now });
    expect(report.rows.map((r) => r.seatId).sort()).toEqual(["seat-report-a", "seat-report-b"]);
    expect(report.truncated).toBe(false);
  });

  test("an unknown seatId returns zero rows rather than throwing", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-to-delete" });
    await t.run((ctx) => ctx.db.delete("seats", seatId));
    const report = await t.query(internal.control.seatReport, { now: Date.now(), seatId });
    expect(report.rows).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// resolveEnrollment: the already_ended / not_needs_human refusal paths, and
// the "frees no lane" half of round two F9 proved independently of
// abandonAttempt (the interplay test above only proves the OTHER order).
// ---------------------------------------------------------------------------

describe("resolveEnrollment: already_ended and not_needs_human refusals, frees no lane", () => {
  test("camp-1#person-2: ends the needs_human enrollment, touches no seat field, and a second call refuses already_ended", async () => {
    const t = newT();
    const { seatId, enrollment2Id } = await seedBlockedUncertainBank(t);

    const first = await t.mutation(internal.control.resolveEnrollment, {
      enrollmentId: enrollment2Id,
      terminal: "unreachable",
      by: "mahan",
      reason: "cannot verify, closing the record",
    });
    expect(first.resolved).toBe(true);
    expect(first.refused).toBeNull();
    expect(first.state).toBe("unreachable");
    expect(first.laneTouched).toBe(false);

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollment2Id));
    expect(enrollment?.state).toBe("unreachable");
    expect(enrollment?.endedAt).toBeDefined();

    // Frees no lane: the seat's OWN active attempt (a different attempt, on
    // person-1) is completely untouched by resolving person-2's record.
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.activeAttemptId).toBe("att-1");

    const second = await t.mutation(internal.control.resolveEnrollment, {
      enrollmentId: enrollment2Id,
      terminal: "unreachable",
      by: "mahan",
      reason: "already handled",
    });
    expect(second.resolved).toBe(false);
    expect(second.refused).toBe("already_ended");
    expect(second.state).toBe("unreachable");
  });

  test("refuses not_needs_human for a live enrollment, and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", enrollmentDoc(seatId, { state: "invite_sent" })),
    );
    const result = await t.mutation(internal.control.resolveEnrollment, {
      enrollmentId,
      terminal: "unreachable",
      by: "mahan",
      reason: "x",
    });
    expect(result.resolved).toBe(false);
    expect(result.refused).toBe("not_needs_human");
    expect(result.state).toBe("invite_sent");

    const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(enrollment?.state).toBe("invite_sent");
    expect(enrollment?.endedAt).toBeUndefined();
  });
});

// ---------------------------------------------------------------------------
// suppressions/person-3: the exact-fixture localHold proof — the same
// mechanism the earlier "localHold is sticky..." test already covers
// generically, pinned here to the spec's own personId and localHoldReason
// ("unsubscribed", not "do_not_contact") so the named fixture row exists.
// ---------------------------------------------------------------------------

test("suppressions/person-3: releaseSuppression is the only thing that clears localHold; a later clear push does not", async () => {
  const t = newT();
  const now = Date.now();
  await t.run((ctx) =>
    ctx.db.insert(
      "suppressions",
      suppressionDoc({
        personId: "person-3",
        state: "clear",
        reasons: [],
        observedAt: now - 60_000,
        source: "push",
        localHold: true,
        localHoldReason: "unsubscribed",
        localHoldAt: now - HOUR,
        updatedAt: now,
      }),
    ),
  );

  // A later, fresher engine-refresh "clear" push must not clear localHold.
  await t.mutation(internal.control.recordSuppression, {
    personId: "person-3",
    state: "clear",
    reasons: [],
    observedAt: now + 1_000,
    source: "engine_refresh",
  });
  const midway = await t.run((ctx) => readSuppressionVerdict(ctx, "person-3", now + 2_000));
  expect(midway.localHold).toBe(true);
  expect(midway.hold).toBe("sequence:unsubscribed");

  const released = await t.mutation(internal.control.releaseSuppression, {
    personId: "person-3",
    by: "luka",
    reason: "manual review cleared it",
  });
  expect(released.released).toBe(true);

  const after = await t.run((ctx) => readSuppressionVerdict(ctx, "person-3", now + 3_000));
  expect(after.localHold).toBe(false);
  expect(after.hold).toBeNull();
});

// ---------------------------------------------------------------------------
// seats/seat-paused-6-days: seatResume lands governState "ramping" +
// rampStage 1 with NO rampResetLocalDate argument — the same mechanism the
// "seatResume's 5-day ramp reset" describe block above already proves
// generically, pinned here to the spec's own literal seat.
// ---------------------------------------------------------------------------

test("seat-paused-6-days: seatResume resets to ramping stage 1 without a rampResetLocalDate argument", async () => {
  const t = newT();
  const now = Date.now();
  const seatId = await seedSeat(t, {
    seatId: "seat-paused-6-days",
    governState: "active",
    paused: true,
    pauseReason: "operator: holiday",
    lastWriteAt: now - 6 * DAY,
    rampStage: 4,
  });
  await t.run((ctx) => ctx.db.insert("control", controlDoc({ scope: "seat-paused-6-days", paused: true, engagedAt: now - DAY })));

  const result = await t.mutation(internal.control.seatResume, { seatId, by: "luka", reason: "back from holiday" });
  expect(result.rampReset).toBe(true);

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.governState).toBe("ramping");
  expect(seat?.rampStage).toBe(1);
  expect(seat?.paused).toBe(false);
});

// ---------------------------------------------------------------------------
// halt / seatPause registered-mutation wiring: cancels a genuinely pending
// scheduled job, leaves an already-completed one alone, and expires every
// open slot with the verb's own closed-list reason. The "pause cancels open
// slot jobs" describe block above proves the exact same mechanism for the
// GLOBAL `pause` verb; this closes the two SEAT-scoped verbs the spec names
// (halt, seatPause) which were never driven through their own registered
// mutation before this pass.
// ---------------------------------------------------------------------------

describe("halt / seatPause: registered-mutation slot cancellation", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  async function seedThreeSlots(t: T, seatId: Id<"seats">) {
    const planId = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
    const jobDone = await t.run((ctx) => ctx.scheduler.runAt(Date.now(), internal.plan.drawAllSeats, {}));
    await t.finishAllScheduledFunctions(vi.runAllTimers);

    return await t.run(async (ctx) => {
      const future = Date.now() + 60_000;
      const pendingJobId = await ctx.scheduler.runAt(future, internal.plan.drawAllSeats, {});
      const slotPendingId = await ctx.db.insert("slots", slotDoc(planId, seatId, { index: 0, jobId: pendingJobId }));
      const slotDoneId = await ctx.db.insert("slots", slotDoc(planId, seatId, { index: 1, jobId: jobDone }));
      const slotNoJobId = await ctx.db.insert("slots", slotDoc(planId, seatId, { index: 2 }));
      return { pendingJobId, jobDone, slotPendingId, slotDoneId, slotNoJobId };
    });
  }

  test("halt cancels the pending job, leaves the completed one alone, and expires all three with govern:seat_halted", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-blocked-uncertain-halt", governState: "active" });
    const { pendingJobId, jobDone, slotPendingId, slotDoneId, slotNoJobId } = await seedThreeSlots(t, seatId);

    const result = await t.mutation(internal.control.halt, {
      seatId,
      reason: "halt:checkpoint",
      by: "engine",
      note: "checkpoint seen mid-send",
    });
    expect(result.halted).toBe(true);
    expect(result.cancelledSlots).toBe(3); // all three open slots are expired

    for (const slotId of [slotPendingId, slotDoneId, slotNoJobId]) {
      const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
      expect(slot?.state).toBe("expired");
      expect(slot?.expiredReason).toBe("govern:seat_halted");
      expect(slot?.jobId).toBeUndefined();
    }

    const pendingJobDoc = await t.run((ctx) => ctx.db.system.get("_scheduled_functions", pendingJobId));
    expect(pendingJobDoc?.state.kind).toBe("canceled");
    const doneJobDoc = await t.run((ctx) => ctx.db.system.get("_scheduled_functions", jobDone));
    expect(doneJobDoc?.state.kind).not.toBe("canceled"); // already completed, untouched

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("halted");
    expect(seat?.haltedReason).toBe("halt:checkpoint");
  });

  test("seatPause cancels the pending job, leaves the completed one alone, and expires all three with govern:kill_switch_seat", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-blocked-uncertain-pause", governState: "active" });
    const { pendingJobId, jobDone, slotPendingId, slotDoneId, slotNoJobId } = await seedThreeSlots(t, seatId);

    const result = await t.mutation(internal.control.seatPause, { seatId, by: "luka", reason: "checkpoint" });
    expect(result.cancelled).toBe(3);

    for (const slotId of [slotPendingId, slotDoneId, slotNoJobId]) {
      const slot = await t.run((ctx) => ctx.db.get("slots", slotId));
      expect(slot?.state).toBe("expired");
      expect(slot?.expiredReason).toBe("govern:kill_switch_seat");
    }
    const pendingJobDoc = await t.run((ctx) => ctx.db.system.get("_scheduled_functions", pendingJobId));
    expect(pendingJobDoc?.state.kind).toBe("canceled");
    const doneJobDoc = await t.run((ctx) => ctx.db.system.get("_scheduled_functions", jobDone));
    expect(doneJobDoc?.state.kind).not.toBe("canceled");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.paused).toBe(true);
    expect(seat?.pauseReason).toBe("checkpoint");
  });
});

// ---------------------------------------------------------------------------
// The remaining registered operator-door verbs, each reached at least once
// through its own `t.mutation(internal.control.<verb>, ...)` call. Every
// verb's underlying behaviour (the seats.ts ctx helper it delegates to) is
// already proved in depth by seats.test.ts; this section proves the DOOR
// itself — the exact `npx convex run control:<verb>` surface — is wired.
// ---------------------------------------------------------------------------

describe("the remaining operator-door verbs are reachable end-to-end", () => {
  test("release: un-halts to ramping stage 1, records previousReason, and schedules a redraw", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      governState: "halted",
      haltedAt: Date.now() - HOUR,
      haltedReason: "halt:checkpoint",
      haltedDetail: "2FA",
      rampStage: 4,
    });

    const result = await t.mutation(internal.control.release, { seatId, by: "luka", reason: "confirmed resolved" });
    expect(result.released).toBe(true);
    expect(result.governState).toBe("ramping");
    expect(result.rampStage).toBe(1);
    expect(result.previousReason).toBe("halt:checkpoint");
    expect(result.planRedrawScheduled).toBe(true);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.releasedBy).toBe("luka");
    expect(seat?.governState).toBe("ramping");
  });

  test("haltFromSend: a mapped provider code halts, a gateway code is ignored and writes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });

    const halted = await t.mutation(internal.control.haltFromSend, { seatId, code: "checkpoint", by: "engine" });
    expect(halted.halted).toBe(true);
    expect(halted.reason).toBe("halt:checkpoint");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("halted");

    const otherSeatId = await seedSeat(t, { governState: "active" });
    const ignored = await t.mutation(internal.control.haltFromSend, {
      seatId: otherSeatId,
      code: "api_auth_error",
      by: "engine",
    });
    expect(ignored.ignored).toBe(true);
    expect(ignored.halted).toBe(false);
    const other = await t.run((ctx) => ctx.db.get("seats", otherSeatId));
    expect(other?.governState).toBe("active");
  });

  test("dormancyCheck: resets a 6-day-dormant active seat to ramping at plan-draw time", async () => {
    const t = newT();
    const now = Date.now();
    const seatId = await seedSeat(t, {
      seatId: "seat-active-dormant",
      governState: "active",
      rampStage: 4,
      rampStageStartedOn: "2026-08-20",
      lastWriteAt: now - 6 * DAY,
    });

    const result = await t.mutation(internal.control.dormancyCheck, { seatId, now });
    expect(result.reset).toBe(true);
    expect(result.from).toBe("active");
    expect(result.to).toBe("ramping");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("ramping");
    expect(seat?.rampStage).toBe(1);
  });

  test("recordSeatStatus / recordCheckpoint / recordPendingInvites: thin delegates that keep recording during a global pause", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("control", controlDoc({ paused: true })));
    const seatId = await seedSeat(t, { governState: "active" });

    const statusResult = await t.mutation(internal.control.recordSeatStatus, {
      seatId,
      unipileStatus: "errored",
      isLocked: false,
    });
    expect(statusResult.governState).toBe("paused");
    expect(statusResult.pauseApplied).toBe("unipile:errored");

    const cpResult = await t.mutation(internal.control.recordCheckpoint, {
      seatId,
      checkpointType: "CAPTCHA",
      source: "ongoing",
    });
    expect(cpResult).toBeDefined();

    const piResult = await t.mutation(internal.control.recordPendingInvites, {
      seatId,
      pendingInvites: 5,
      asOf: Date.now(),
    });
    expect(piResult.pendingInvites).toBe(5);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.pendingInvites).toBe(5); // recorded despite the global pause
  });

  test("connectSeat + completeConnectSeat: the throwaway happy path reaches ramping through the registered doors", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-throwaway-wire", unipileAccountId: "", governState: "provisioning" });

    const begin = await t.mutation(internal.control.connectSeat, {
      seatId,
      method: "hosted_auth",
      seatKind: "throwaway",
      by: "mahan",
      note: "canary connect",
    });
    expect(begin.connecting).toBe(true);
    expect(begin.refused).toBeNull();
    expect(begin.authLinkRequest?.type).toBe("create");

    const complete = await t.mutation(internal.control.completeConnectSeat, {
      seatId,
      unipileAccountId: "acc-throwaway",
      unipileStatus: "running",
      isLocked: false,
      autoProxyCountry: "ae",
      firstReadOk: true,
    });
    expect(complete.connected).toBe(true);
    expect(complete.governState).toBe("ramping");
  });

  test("expireConnectIntentSeat: the operator door reaches expireConnectIntent past the 5-minute TTL", async () => {
    vi.useFakeTimers();
    try {
      const t = newT();
      const seatId = await seedSeat(t, { seatId: "seat-expire-wire", unipileAccountId: "", governState: "provisioning" });
      await t.mutation(internal.control.connectSeat, {
        seatId,
        method: "hosted_auth",
        seatKind: "throwaway",
        by: "mahan",
        note: "",
      });

      const before = await t.mutation(internal.control.expireConnectIntentSeat, { seatId });
      expect(before.expired).toBe(false); // not yet 5 minutes

      vi.advanceTimersByTime(6 * 60_000);
      const after = await t.mutation(internal.control.expireConnectIntentSeat, { seatId });
      expect(after.expired).toBe(true);

      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.connectPhase).toBeUndefined();
    } finally {
      vi.useRealTimers();
    }
  });

  test("rollbackSeatHandoff: the operator door disconnects Unipile on a live seat and names the reconnect step", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-rollback-wire", governState: "ramping", unipileAccountId: "acc-1" });

    const result = await t.mutation(internal.control.rollbackSeatHandoff, {
      seatId,
      by: "luka",
      reason: "operator decided to revert",
    });
    expect(result.rolledBack).toBe(true);
    expect(result.unipileStatus).toBe("disconnected");
    expect(result.governState).toBe("provisioning");
    expect(result.nextStep).toMatch(/reconnect the old vendor/i);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.unipileStatus).toBe("disconnected");
    expect(seat?.governState).toBe("provisioning");
  });
});


// ===========================================================================
// WPU17 — seat onboarding: registerSeat, rebindCampaigns, removeSyntheticSeat.
// Ground truth: decisions.md 2026-09-24 17:53 and 2026-09-18 09:49; PRD
// §4.3's axis-2 table; wp-specs.json WPU17. The Unipile account read is
// served by FakeUnipile (no network); the account body below is shaped on
// the live capture fixtures/unipile/fake/account_get.json (2026-09-18),
// with the pinned identifier in place of its redaction marker.
// ===========================================================================

const THROWAWAY_ACCOUNT_ID = "k199MovCTDSyNl5P-wajbQ";
const PINNED_IDENTIFIER = "mahan-javaheri-b70430173";
const PROBE_ACCOUNT_ID = "SYNTHETIC-NOT-A-REAL-UNIPILE-ACCOUNT";

const REGISTER = makeFunctionReference<"action", Record<string, unknown>, any>("control:registerSeat");
const REMOVE = makeFunctionReference<"action", { seatId: string; by: string }, any>("control:removeSyntheticSeat");

function accountBody(overrides: { id?: string; sources?: unknown[]; publicIdentifier?: string; country?: string } = {}) {
  return {
    object: "Account",
    id: overrides.id ?? THROWAWAY_ACCOUNT_ID,
    name: "<redacted:name>",
    type: "LINKEDIN",
    created_at: "2026-09-18T05:43:16.576Z",
    sources: overrides.sources ?? [{ id: `${overrides.id ?? THROWAWAY_ACCOUNT_ID}_MESSAGING`, status: "OK" }],
    groups: [],
    connection_params: {
      im: {
        id: "<redacted:provider_id>",
        publicIdentifier: overrides.publicIdentifier ?? PINNED_IDENTIFIER,
        username: "<redacted:username>",
        connection_method: "credentials",
        premiumFeatures: [],
        organizations: [],
        proxy: { country: overrides.country ?? "AE" },
      },
    },
  };
}

const NOT_FOUND_BODY = {
  status: 404,
  type: "errors/resource_not_found",
  title: "Resource not found.",
  detail: "The requested resource were not found.\nAccount not found",
};
const UNEXPECTED_500_BODY = {
  status: 500,
  type: "errors/unexpected_error",
  title: "Internal Server Error",
  detail: "An unexpected error occurred.",
};

/** Arms GET /accounts/{accountId} with one response and installs the fake. */
function stubAccountRead(accountId: string, status: number, body: unknown): FakeUnipile {
  const fake = new FakeUnipile({ "account.json": { status, headers: {}, body, _source: "synthetic" } });
  fake.on("GET", `/api/v1/accounts/${accountId}`, "account.json");
  vi.stubGlobal("fetch", fake.fetch);
  return fake;
}

function registerArgs(overrides: Record<string, unknown> = {}) {
  return {
    unipileAccountId: THROWAWAY_ACCOUNT_ID,
    publicIdentifier: PINNED_IDENTIFIER,
    by: "luka",
    owner: "mahan",
    timezone: "Asia/Dubai",
    seatId: "mahan-throwaway",
    ...overrides,
  };
}

async function countAll(t: T) {
  return await t.run(async (ctx) => ({
    seats: (await ctx.db.query("seats").collect()).length,
    runs: (await ctx.db.query("runs").collect()).length,
    control: (await ctx.db.query("control").collect()).length,
    campaigns: (await ctx.db.query("campaigns").collect()).length,
  }));
}

async function seatRuns(t: T) {
  return await t.run(async (ctx) => (await ctx.db.query("runs").collect()).filter((r) => r.kind === "seat"));
}

function expectBalancedSeatRuns(runs: Doc<"runs">[]) {
  for (const run of runs) {
    expect(run.balanced).toBe(true);
    expect(run.stages).toHaveLength(1);
    expect(run.stages[0].name).toBe("seat");
    expect(run.stages[0].arrived).toBe(run.stages[0].passed + run.stages[0].stops.length);
    for (const stop of run.stages[0].stops) expect(SEAT_STOPS as readonly string[]).toContain(stop.reason);
  }
}

function campaignDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return {
    campaignId: "li-podcast-l4-owner-no-note",
    name: "Podcast L4 owner",
    channel: "linkedin",
    seatId,
    live: false,
    status: "draft",
    sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    steps: [{ stepId: "invite", delayAfterDays: 0 }],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: 1,
    updatedBy: "wpu10b-prep",
    ...overrides,
  } as any;
}

describe("WPU17 registerSeat: adopt an already-connected Unipile account", () => {
  beforeEach(() => {
    vi.stubEnv("UNIPILE_DSN", "https://api.unipile.test:1234");
    vi.stubEnv("UNIPILE_API_KEY", "test-key");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  test("verifies live, creates the seat in provisioning, and moves it through completeConnect to ramping stage 1", async () => {
    const t = newT();
    const fake = stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());

    const result = await t.action(REGISTER, registerArgs());

    expect(fake.calls).toHaveLength(1);
    expect(fake.calls[0].method).toBe("GET");
    expect(fake.calls[0].url).toContain(`/api/v1/accounts/${THROWAWAY_ACCOUNT_ID}`);
    expect(result.registered).toBe(true);
    expect(result.reason).toBeNull();
    expect(result.steps.map((s: { step: string; passed: boolean }) => [s.step, s.passed])).toEqual([
      ["verify", true],
      ["create", true],
      ["connect", true],
    ]);
    expect(result.verification).toEqual({
      presence: "running",
      proxyCountry: "ae",
      expectedProxyCountry: "ae",
      premiumFeatures: [],
      sourceStatuses: ["OK"],
    });

    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats).toHaveLength(1);
    const seat = seats[0];
    expect(seat.seatId).toBe("mahan-throwaway");
    expect(seat.unipileAccountId).toBe(THROWAWAY_ACCOUNT_ID);
    expect(seat.governState).toBe("ramping");
    expect(seat.rampStage).toBe(1);
    expect(seat.rampStageStartedOn).toBe(localDateKey(seat.updatedAt, "Asia/Dubai"));
    expect(seat.unipileStatus).toBe("running");
    expect(seat.isLocked).toBe(false);
    expect(seat.proxyCountry).toBe("ae");
    expect(seat.humanReserve).toBe(0);
    expect(seat.activeDays).toEqual([1, 2, 3, 4, 5]);
    expect(seat.caps).toEqual({
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    });
    expect(result.seat).toMatchObject({ _id: seat._id, seatId: "mahan-throwaway", governState: "ramping", rampStage: 1 });

    const runs = await seatRuns(t);
    expect(runs.map((r) => r.runId.split(":")[2])).toEqual(["verify", "create", "connect"]);
    expect(runs.every((r) => r.stages[0].passed === 1 && r.stages[0].stops.length === 0)).toBe(true);
    expectBalancedSeatRuns(runs);
  });

  test("the registered seat is one the governor lets act: provisioning halts seat_not_live, ramping passes group 1", async () => {
    const t = newT();
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());
    await t.action(REGISTER, registerArgs());
    const seat = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    const now = Date.now();
    const input = (descriptor: ReturnType<typeof seatDescriptorFromDoc>, actionType: "poll_relations" | "invite") => ({
      seat: descriptor,
      actionType,
      now,
      control: { globalPaused: true, seatPaused: false, dryRun: true },
      mode: "peek" as const,
      plan: { seatId: seat.seatId, localDate: "2026-09-24", drawnCap: 5, seed: "s", drawnAt: now, windows: [], slots: [], pushedByMinGap: 0, droppedPastClose: 0 },
      windows: { rows: [], atCap: false, asOf: now },
      totals: { rows: [], atCap: false, asOf: now },
      recipient: { zone: "America/New_York", tzSource: "state" as const, campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
      seatAttemptInFlight: false,
    });

    const ramping = seatDescriptorFromDoc(seat);
    expect(decide(input(ramping, "poll_relations")).verdict).toBe("allow");
    // A write on the registered seat is now stopped only by the kill
    // switch (the dev deployment's global pause), not by the seat's state.
    expect(decide(input(ramping, "invite")).reason).toBe("govern:kill_switch_global");

    const provisioning = seatDescriptorFromDoc({ ...seat, governState: "provisioning" });
    expect(decide(input(provisioning, "invite")).reason).toBe("govern:seat_not_live");
  });

  test("idempotent re-register: one seat, unchanged, and a balanced create row stopped seat:already_registered", async () => {
    const t = newT();
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());
    await t.action(REGISTER, registerArgs());
    const before = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];

    const again = await t.action(REGISTER, registerArgs());

    expect(again.registered).toBe(true);
    expect(again.reason).toBe("seat:already_registered");
    expect(again.seat._id).toBe(before._id);
    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats).toHaveLength(1);
    expect(seats[0]).toEqual(before);

    const runs = await seatRuns(t);
    expect(runs).toHaveLength(5); // 3 from the first call, verify + create from the second
    const secondCreate = runs[4];
    expect(secondCreate.runId).toContain(":create:");
    expect(secondCreate.stages[0].stops).toEqual([
      { id: THROWAWAY_ACCOUNT_ID, reason: "seat:already_registered", detail: "seatId=mahan-throwaway governState=ramping" },
    ]);
    expectBalancedSeatRuns(runs);
  });

  test("idempotency is keyed on the Unipile account id, not on the seatId argument", async () => {
    const t = newT();
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());
    await t.action(REGISTER, registerArgs());
    const again = await t.action(REGISTER, registerArgs({ seatId: "some-other-key" }));
    expect(again.reason).toBe("seat:already_registered");
    expect(again.seat.seatId).toBe("mahan-throwaway");
    expect((await countAll(t)).seats).toBe(1);
  });

  test("a seat already holding the account in provisioning is carried on to ramping (no second insert)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      seatId: "mahan-throwaway",
      unipileAccountId: THROWAWAY_ACCOUNT_ID,
      governState: "provisioning",
      caps: {
        invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
        message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
        profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
      },
    });
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());

    const result = await t.action(REGISTER, registerArgs());

    expect(result.registered).toBe(true);
    expect(result.reason).toBeNull();
    expect(result.steps.map((s: { step: string; reason: string | null }) => [s.step, s.reason])).toEqual([
      ["verify", null],
      ["create", "seat:already_registered"],
      ["connect", null],
    ]);
    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats).toHaveLength(1);
    expect(seats[0]._id).toBe(seatId);
    expect(seats[0].governState).toBe("ramping");
    expectBalancedSeatRuns(await seatRuns(t));
  });

  test("a halted seat holding the account is never un-halted by registering: connect stops seat:not_provisioning", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      seatId: "mahan-throwaway",
      unipileAccountId: THROWAWAY_ACCOUNT_ID,
      governState: "halted",
      haltedAt: Date.now() - 1000,
      haltedReason: "halt:checkpoint",
    });
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());

    const result = await t.action(REGISTER, registerArgs());

    expect(result.registered).toBe(false);
    expect(result.reason).toBe("seat:not_provisioning");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("halted");
    expect(seat?.haltedReason).toBe("halt:checkpoint");
    expectBalancedSeatRuns(await seatRuns(t));
  });

  test("a proxy egress outside the pinned country: the seat stays in provisioning and connect stops seat:proxy_country_mismatch", async () => {
    const t = newT();
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody({ country: "US" }));

    const result = await t.action(REGISTER, registerArgs());

    expect(result.registered).toBe(false);
    expect(result.reason).toBe("seat:proxy_country_mismatch");
    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats).toHaveLength(1);
    expect(seats[0].governState).toBe("provisioning");
    const runs = await seatRuns(t);
    expect(runs[2].stages[0].stops[0].reason).toBe("seat:proxy_country_mismatch");
    expectBalancedSeatRuns(runs);
  });

  test("a seatId key held by a different account stops the create step and inserts nothing", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: "some-other-account" });
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());

    const result = await t.action(REGISTER, registerArgs());

    expect(result.registered).toBe(false);
    expect(result.reason).toBe("seat:seat_id_taken");
    expect((await countAll(t)).seats).toBe(1);
    const runs = await seatRuns(t);
    expect(runs.map((r) => r.stages[0].stops.map((s) => s.reason))).toEqual([[], ["seat:seat_id_taken"]]);
    expectBalancedSeatRuns(runs);
  });

  describe("verification failure writes nothing", () => {
    const cases: { name: string; status: number; body: unknown; args?: Record<string, unknown>; reason: string }[] = [
      { name: "Unipile answers 404", status: 404, body: NOT_FOUND_BODY, reason: "seat:account_not_found" },
      { name: "Unipile answers 500", status: 500, body: UNEXPECTED_500_BODY, reason: "seat:account_unreadable" },
      {
        name: "a source is not OK",
        status: 200,
        body: accountBody({ sources: [{ id: "x_MESSAGING", status: "CREDENTIALS" }] }),
        reason: "seat:account_not_running",
      },
      {
        name: "the live publicIdentifier differs from the pinned one",
        status: 200,
        body: accountBody({ publicIdentifier: "mahan-javaheri-real-profile" }),
        reason: "seat:identifier_mismatch",
      },
      {
        name: "the body read back carries a different account id",
        status: 200,
        body: accountBody({ id: "some-other-account" }),
        reason: "seat:account_unreadable",
      },
    ];
    for (const c of cases) {
      test(`${c.name} -> ${c.reason}, and no document is written anywhere`, async () => {
        const t = newT();
        const before = await countAll(t);
        stubAccountRead(THROWAWAY_ACCOUNT_ID, c.status, c.body);

        const result = await t.action(REGISTER, registerArgs(c.args));

        expect(result.registered).toBe(false);
        expect(result.reason).toBe(c.reason);
        expect(result.seat).toBeNull();
        expect(await countAll(t)).toEqual(before);
      });
    }

    test("an identifier Luka has not pinned is refused before any network call, and nothing is written", async () => {
      const t = newT();
      const fake = stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody({ publicIdentifier: "someone-else" }));

      const result = await t.action(REGISTER, registerArgs({ publicIdentifier: "someone-else" }));

      expect(result.reason).toBe("seat:identifier_not_pinned");
      expect(fake.calls).toHaveLength(0);
      expect(await countAll(t)).toEqual({ seats: 0, runs: 0, control: 0, campaigns: 0 });
    });

    test("a forbidden actor, a bad timezone, a colon or 'global' seat key, or a synthetic account id throws before any call", async () => {
      const t = newT();
      const fake = stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());
      for (const bad of [
        { by: "agent" },
        { timezone: "UTC+2" },
        { seatId: "handoff:x" },
        { seatId: "global" },
        { unipileAccountId: PROBE_ACCOUNT_ID },
        { activeDays: [1, 9] },
      ]) {
        await expect(t.action(REGISTER, registerArgs(bad))).rejects.toThrow();
      }
      expect(fake.calls).toHaveLength(0);
      expect(await countAll(t)).toEqual({ seats: 0, runs: 0, control: 0, campaigns: 0 });
    });
  });
});

describe("WPU17 rebindCampaigns: campaigns keep their ids and move their binding", () => {
  test("moves every campaign bound to the probe seat, touching only the binding, in one balanced run", async () => {
    const t = newT();
    const probe = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    const throwaway = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "ramping" });
    const other = await seedSeat(t, { seatId: "someone-else", unipileAccountId: "acc-other" });
    const ids = ["li-podcast-l4-owner-no-note", "li-mentorship-l4-owner-no-note", "li-sales-l3-ops-no-note", "li-content-l2-manager-no-note"];
    const docIds = await t.run(async (ctx) => {
      const out = [];
      for (const campaignId of ids) out.push(await ctx.db.insert("campaigns", campaignDoc(probe, { campaignId })));
      await ctx.db.insert("campaigns", campaignDoc(other, { campaignId: "not-ours" }));
      return out;
    });
    const before = await t.run(async (ctx) => Promise.all(docIds.map((id) => ctx.db.get("campaigns", id))));

    const result = await t.mutation(internal.control.rebindCampaigns, {
      fromSeatId: "wpu11-probe-seat",
      toSeatId: "mahan-throwaway",
      by: "luka",
    });

    expect(result.refused).toBeNull();
    expect([...result.rebound].sort()).toEqual([...ids].sort());
    expect(result.stops).toEqual([]);
    const after = await t.run(async (ctx) => Promise.all(docIds.map((id) => ctx.db.get("campaigns", id))));
    for (let i = 0; i < after.length; i++) {
      const b = before[i]!;
      const a = after[i]!;
      expect(a._id).toBe(b._id);
      expect(a.campaignId).toBe(b.campaignId);
      expect(a.seatId).toBe(throwaway);
      expect(a.updatedBy).toBe("luka");
      const { seatId: _bs, updatedAt: _bu, updatedBy: _bb, ...restBefore } = b;
      const { seatId: _as, updatedAt: _au, updatedBy: _ab, ...restAfter } = a;
      expect(restAfter).toEqual(restBefore);
    }
    const untouched = await t.run((ctx) =>
      ctx.db.query("campaigns").withIndex("by_campaignId", (q) => q.eq("campaignId", "not-ours")).unique(),
    );
    expect(untouched?.seatId).toBe(other);

    const runs = await seatRuns(t);
    expect(runs).toHaveLength(1);
    expect(runs[0].seatId).toBe(throwaway);
    expect(runs[0].stages[0]).toMatchObject({ name: "seat", arrived: 4, passed: 4, stops: [] });
    expectBalancedSeatRuns(runs);
  });

  test("a re-run is a no-op: named campaigns already on the target stop seat:campaign_already_bound; unknown or foreign ones stop seat:campaign_not_on_seat", async () => {
    const t = newT();
    const probe = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    const throwaway = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "ramping" });
    const other = await seedSeat(t, { seatId: "someone-else", unipileAccountId: "acc-other" });
    void probe;
    await t.run(async (ctx) => {
      await ctx.db.insert("campaigns", campaignDoc(throwaway, { campaignId: "already-moved" }));
      await ctx.db.insert("campaigns", campaignDoc(other, { campaignId: "foreign" }));
    });

    const result = await t.mutation(internal.control.rebindCampaigns, {
      fromSeatId: "wpu11-probe-seat",
      toSeatId: "mahan-throwaway",
      by: "luka",
      campaignIds: ["already-moved", "foreign", "never-existed"],
    });

    expect(result.rebound).toEqual([]);
    expect(result.stops.map((s: { id: string; reason: string }) => [s.id, s.reason])).toEqual([
      ["already-moved", "seat:campaign_already_bound"],
      ["foreign", "seat:campaign_not_on_seat"],
      ["never-existed", "seat:campaign_not_on_seat"],
    ]);
    const foreign = await t.run((ctx) =>
      ctx.db.query("campaigns").withIndex("by_campaignId", (q) => q.eq("campaignId", "foreign")).unique(),
    );
    expect(foreign?.seatId).toBe(other);
    const runs = await seatRuns(t);
    expect(runs[0].stages[0]).toMatchObject({ arrived: 3, passed: 0 });
    expectBalancedSeatRuns(runs);
  });

  test("an unknown seat or a retired target refuses and writes nothing", async () => {
    const t = newT();
    const probe = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    await seedSeat(t, { seatId: "retired-seat", unipileAccountId: "acc-r", governState: "retired" });
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(probe)));
    const before = await countAll(t);

    const unknown = await t.mutation(internal.control.rebindCampaigns, { fromSeatId: "wpu11-probe-seat", toSeatId: "nope", by: "luka" });
    const retired = await t.mutation(internal.control.rebindCampaigns, { fromSeatId: "wpu11-probe-seat", toSeatId: "retired-seat", by: "luka" });

    expect(unknown.refused).toBe("seat:unknown");
    expect(retired.refused).toBe("seat:seat_retired");
    expect(await countAll(t)).toEqual(before);
    const campaign = (await t.run((ctx) => ctx.db.query("campaigns").collect()))[0];
    expect(campaign.seatId).toBe(probe);
    await expect(
      t.mutation(internal.control.rebindCampaigns, { fromSeatId: "wpu11-probe-seat", toSeatId: "retired-seat", by: "engine" }),
    ).rejects.toThrow(/named human/);
  });
});

describe("WPU17 removeSyntheticSeat: retire and delete a synthetic seat and everything keyed to it", () => {
  beforeEach(() => {
    vi.stubEnv("UNIPILE_DSN", "https://api.unipile.test:1234");
    vi.stubEnv("UNIPILE_API_KEY", "test-key");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  /** One row in every table keyed to `seatId`, plus its control rows. */
  async function seedDependents(t: T, seatId: Id<"seats">, seatKey: string, tag: string) {
    return await t.run(async (ctx) => {
      const now = Date.now();
      const planId = await ctx.db.insert("dayPlans", dayPlanDoc(seatId));
      const jobId = await ctx.scheduler.runAt(now + 3_600_000, internal.plan.drawAllSeats, {});
      const slotId = await ctx.db.insert("slots", slotDoc(planId, seatId, { jobId, at: now + 3_600_000 }));
      const eventId = await ctx.db.insert("actionEvents", actionEventDoc(seatId, { actionKey: `${tag}#invite` }));
      await ctx.db.insert("decisions", {
        seatId,
        at: now,
        actionType: "poll_relations",
        verdict: "halt",
        reason: "govern:seat_not_live",
        snapshot: {
          dayUsed: 0, dayCap: 0, weekUsed: 0, weekCeiling: 0, humanWeekUsed: 0, totalUsed: 0, totalCap: 0,
          pendingInvites: 0, acceptRate: null, acceptDenominator: 0, windowsAsOf: now, rowsCounted: 0,
          seed: null, recipientTzSource: null, dryRun: true,
        },
        expiresAt: now + 90 * DAY,
      });
      await ctx.db.insert("outbox", outboxDoc(seatId, { actionKey: `${tag}#invite`, state: "released" }));
      await ctx.db.insert("observedInvitations", {
        seatId,
        invitedUserId: `${tag}-member`,
        firstSeenAt: now,
        sentAt: now,
        lastSeenPendingAt: now,
        coverageAtLastSeen: "full",
      });
      await ctx.db.insert("enrollments", enrollmentDoc(seatId, { enrollmentId: `${tag}#person`, orderKey: `${tag}-order` }));
      await ctx.db.insert("messages", {
        seatId,
        chatId: `${tag}-chat`,
        messageId: `${tag}-msg`,
        isSender: false,
        messageType: "MESSAGE",
        text: "hello",
        sentAt: now,
        source: "inbound",
        expiresAt: now + 365 * DAY,
      });
      await ctx.db.insert("control", controlDoc({ scope: seatKey, paused: true }));
      await ctx.db.insert("control", controlDoc({ scope: `${HANDOFF_SCOPE_PREFIX}${seatKey}` }));
      return { planId, slotId, jobId, eventId };
    });
  }

  async function rowsFor(t: T, seatId: Id<"seats">) {
    return await t.run(async (ctx) => {
      const count = async (table: "slots" | "dayPlans" | "decisions" | "outbox" | "actionEvents" | "observedInvitations" | "enrollments" | "messages") =>
        (await ctx.db.query(table).collect()).filter((r) => (r as { seatId: Id<"seats"> }).seatId === seatId).length;
      return {
        slots: await count("slots"),
        dayPlans: await count("dayPlans"),
        decisions: await count("decisions"),
        outbox: await count("outbox"),
        actionEvents: await count("actionEvents"),
        observedInvitations: await count("observedInvitations"),
        enrollments: await count("enrollments"),
        messages: await count("messages"),
      };
    });
  }

  test("proves the account absent (404), retires, purges every keyed row, cancels its slot job, deletes it; another seat is untouched", async () => {
    const t = newT();
    const probe = await seedSeat(t, {
      seatId: "wpu11-probe-seat",
      unipileAccountId: PROBE_ACCOUNT_ID,
      governState: "provisioning",
      unipileStatus: "disconnected",
    });
    const keep = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "ramping" });
    const probeRows = await seedDependents(t, probe, "wpu11-probe-seat", "probe");
    await seedDependents(t, keep, "mahan-throwaway", "keep");
    const fake = stubAccountRead(PROBE_ACCOUNT_ID, 404, NOT_FOUND_BODY);

    const result = await t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "luka" });

    expect(fake.calls).toHaveLength(1);
    expect(fake.calls[0].url).toContain(`/api/v1/accounts/${PROBE_ACCOUNT_ID}`);
    expect(result.removed).toBe(true);
    expect(result.reason).toBeNull();
    expect(result.purged).toEqual({
      slots: 1, dayPlans: 1, decisions: 1, outbox: 1, actionEvents: 1, observedInvitations: 1, enrollments: 1, messages: 1, control: 2,
    });
    expect(result.steps.map((s: { step: string }) => s.step)).toEqual(["verify", "retire", "purge", "delete"]);

    expect(await t.run((ctx) => ctx.db.get("seats", probe))).toBeNull();
    expect(await rowsFor(t, probe)).toEqual({
      slots: 0, dayPlans: 0, decisions: 0, outbox: 0, actionEvents: 0, observedInvitations: 0, enrollments: 0, messages: 0,
    });
    const job = await t.run((ctx) => ctx.db.system.get("_scheduled_functions", probeRows.jobId));
    expect(job?.state.kind).toBe("canceled");
    const probeControl = await t.run(async (ctx) =>
      (await ctx.db.query("control").collect()).filter((r) => r.scope.includes("wpu11-probe-seat")),
    );
    expect(probeControl).toEqual([]);

    // The real seat and everything keyed to it are untouched.
    expect((await t.run((ctx) => ctx.db.get("seats", keep)))?.governState).toBe("ramping");
    expect(await rowsFor(t, keep)).toEqual({
      slots: 1, dayPlans: 1, decisions: 1, outbox: 1, actionEvents: 1, observedInvitations: 1, enrollments: 1, messages: 1,
    });
    const keepControl = await t.run(async (ctx) =>
      (await ctx.db.query("control").collect()).filter((r) => r.scope.includes("mahan-throwaway")),
    );
    expect(keepControl).toHaveLength(2);

    const runs = await seatRuns(t);
    expect(runs.map((r) => r.runId.split(":")[2])).toEqual(["verify", "retire", "purge", "delete"]);
    expect(runs[2].stages[0]).toMatchObject({ arrived: 10, passed: 10 });
    expectBalancedSeatRuns(runs);
  });

  test("purges past one batch (more than PURGE_BATCH rows in one table)", async () => {
    const t = newT();
    const probe = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    const n = PURGE_BATCH + 44;
    await t.run(async (ctx) => {
      for (let i = 0; i < n; i++) await ctx.db.insert("actionEvents", actionEventDoc(probe, { actionKey: `k#${i}` }));
    });
    stubAccountRead(PROBE_ACCOUNT_ID, 404, NOT_FOUND_BODY);

    const result = await t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "luka" });

    expect(result.removed).toBe(true);
    expect(result.purged).toEqual({ actionEvents: n });
    expect((await rowsFor(t, probe)).actionEvents).toBe(0);
  });

  test("refuses a seat bound to a real account id (no synthetic marker) before any network call; nothing written", async () => {
    const t = newT();
    const real = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "ramping" });
    await seedDependents(t, real, "mahan-throwaway", "keep");
    const fake = stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, accountBody());
    const before = await countAll(t);

    const result = await t.action(REMOVE, { seatId: "mahan-throwaway", by: "luka" });

    expect(result.removed).toBe(false);
    expect(result.reason).toBe("seat:not_synthetic");
    expect(fake.calls).toHaveLength(0);
    expect(await countAll(t)).toEqual(before);
    expect((await t.run((ctx) => ctx.db.get("seats", real)))?.governState).toBe("ramping");
  });

  test("refuses a synthetic-marked seat whose account Unipile answers for (a real connected account); nothing written", async () => {
    const t = newT();
    const seat = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    stubAccountRead(PROBE_ACCOUNT_ID, 200, accountBody({ id: PROBE_ACCOUNT_ID }));
    const before = await countAll(t);

    const result = await t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "luka" });

    expect(result.reason).toBe("seat:real_account");
    expect(await countAll(t)).toEqual(before);
    expect((await t.run((ctx) => ctx.db.get("seats", seat)))?.governState).toBe("provisioning");
  });

  test("an unreadable account (500) proves nothing and refuses; nothing written", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    stubAccountRead(PROBE_ACCOUNT_ID, 500, UNEXPECTED_500_BODY);
    const before = await countAll(t);

    const result = await t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "luka" });

    expect(result.reason).toBe("seat:account_unreadable");
    expect(await countAll(t)).toEqual(before);
  });

  test("refuses while campaigns are still bound, on a halted seat, and on an unknown key; nothing written, no call made", async () => {
    const t = newT();
    const probe = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    await seedSeat(t, { seatId: "halted-probe", unipileAccountId: `${PROBE_ACCOUNT_ID}-2`, governState: "halted", haltedAt: 1, haltedReason: "halt:checkpoint" });
    await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(probe)));
    const fake = stubAccountRead(PROBE_ACCOUNT_ID, 404, NOT_FOUND_BODY);
    const before = await countAll(t);

    expect((await t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "luka" })).reason).toBe("seat:campaigns_bound");
    expect((await t.action(REMOVE, { seatId: "halted-probe", by: "luka" })).reason).toBe("seat:not_retirable");
    expect((await t.action(REMOVE, { seatId: "no-such-seat", by: "luka" })).reason).toBe("seat:unknown");
    await expect(t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "swarm" })).rejects.toThrow(/named human/);

    expect(fake.calls).toHaveLength(0);
    expect(await countAll(t)).toEqual(before);
  });

  test("the full order on a deployment: register the throwaway, re-bind the drafts, then remove the probe seat", async () => {
    const t = newT();
    const probe = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    const campaignDocId = await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(probe)));
    const fake = new FakeUnipile({
      "throwaway.json": { status: 200, headers: {}, body: accountBody(), _source: "synthetic" },
      "probe_404.json": { status: 404, headers: {}, body: NOT_FOUND_BODY, _source: "synthetic" },
    });
    fake.on("GET", `/api/v1/accounts/${THROWAWAY_ACCOUNT_ID}`, "throwaway.json");
    fake.on("GET", `/api/v1/accounts/${PROBE_ACCOUNT_ID}`, "probe_404.json");
    vi.stubGlobal("fetch", fake.fetch);

    const registered = await t.action(REGISTER, registerArgs());
    const rebound = await t.mutation(internal.control.rebindCampaigns, { fromSeatId: "wpu11-probe-seat", toSeatId: "mahan-throwaway", by: "luka" });
    const removed = await t.action(REMOVE, { seatId: "wpu11-probe-seat", by: "luka" });

    expect(registered.registered).toBe(true);
    expect(rebound.rebound).toEqual(["li-podcast-l4-owner-no-note"]);
    expect(removed.removed).toBe(true);
    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats.map((s) => s.seatId)).toEqual(["mahan-throwaway"]);
    const campaign = await t.run((ctx) => ctx.db.get("campaigns", campaignDocId));
    expect(campaign?.campaignId).toBe("li-podcast-l4-owner-no-note");
    expect(campaign?.seatId).toBe(seats[0]._id);
    expectBalancedSeatRuns(await seatRuns(t));
  });

  test("the purge and delete helpers refuse any seat that is not a retired synthetic seat, whoever calls them", async () => {
    const t = newT();
    const real = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "retired" });
    const live = await seedSeat(t, { seatId: "wpu11-probe-seat", unipileAccountId: PROBE_ACCOUNT_ID, governState: "provisioning" });
    for (const seatDocId of [real, live]) {
      await expect(t.mutation(internal.control.purgeRetiredSeatBatch, { seatDocId, messagesCursor: null })).rejects.toThrow(
        /not a retired synthetic seat/,
      );
      await expect(t.mutation(internal.control.deleteRetiredSeat, { seatDocId, by: "luka", purged: {} })).rejects.toThrow(
        /not a retired synthetic seat/,
      );
    }
    expect((await countAll(t)).seats).toBe(2);
  });
});

// ===========================================================================
// 2026-10-08 — two real seats (Luka: no trial, no throwaway; Luka's main and
// Mahan's main). registerSeat's `daily_driver` kind: the roster, the
// planner's per-seat number capped at 16, the AE proxy enforced before any
// write, straight into `active`. Then setSeatDailyInvites, the verb that
// carries the planner's number to a seat. FakeUnipile serves the one live
// read; nothing else touches the network.
// ===========================================================================

const LUKA_ACCOUNT_ID = "LukaMainAcct0000000001";
const LUKA_IDENTIFIER = "luka-eric-main";

function dailyArgs(overrides: Record<string, unknown> = {}) {
  return {
    seatKind: "daily_driver",
    unipileAccountId: LUKA_ACCOUNT_ID,
    publicIdentifier: LUKA_IDENTIFIER,
    seatId: "luka-main",
    owner: "luka",
    timezone: "Asia/Dubai",
    invitesPerDay: 5,
    // Luka 2026-10-08: luka-main's proxy is GB (he is in the UK for now).
    expectedProxyCountry: "GB",
    by: "luka",
    ...overrides,
  };
}

/** Luka's account as the live read shows it: proxy GB, Premium. */
function lukaAccount(overrides: { country?: string | null; sources?: unknown[]; premiumFeatures?: string[] } = {}) {
  const body = accountBody({ id: LUKA_ACCOUNT_ID, publicIdentifier: LUKA_IDENTIFIER, sources: overrides.sources, country: "GB" }) as any;
  body.connection_params.im.premiumFeatures = overrides.premiumFeatures ?? ["premium"];
  if (overrides.country === null) delete body.connection_params.im.proxy;
  else if (overrides.country !== undefined) body.connection_params.im.proxy = { country: overrides.country };
  return body;
}

describe("2026-10-08 registerSeat daily_driver: a real seat registers straight into active at the planner's pace", () => {
  beforeEach(() => {
    vi.stubEnv("UNIPILE_DSN", "https://api.unipile.test:1234");
    vi.stubEnv("UNIPILE_API_KEY", "test-key");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  test("verify, create, connect, activate: active, invite cap = the planner's 5, hard stops untouched, human reserve 8", async () => {
    const t = newT();
    const fake = stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount());

    const result = await t.action(REGISTER, dailyArgs());

    expect(fake.calls).toHaveLength(1);
    expect(fake.calls[0].method).toBe("GET");
    expect(result.registered).toBe(true);
    expect(result.reason).toBeNull();
    expect(result.steps.map((s: { step: string; passed: boolean }) => [s.step, s.passed])).toEqual([
      ["verify", true],
      ["create", true],
      ["connect", true],
      ["activate", true],
    ]);
    expect(result.verification).toEqual({
      presence: "running",
      proxyCountry: "gb",
      expectedProxyCountry: "gb",
      premiumFeatures: ["premium"],
      sourceStatuses: ["OK"],
    });
    expect(result.dailyCap).toEqual({ invitesPerDay: 5, clampedFrom: null });
    expect(result.seat).toMatchObject({ seatId: "luka-main", governState: "active", rampStage: 4 });

    const seat = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect(seat.governState).toBe("active");
    expect(seat.owner).toBe("luka");
    expect(seat.humanReserve).toBe(8);
    expect(seat.proxyCountry).toBe("gb");
    expect(seat.expectedProxyCountry).toBe("gb");
    expect(seat.premiumFeatures).toEqual(["premium"]);
    expect(seat.caps).toEqual({
      invite: { dayMax: 5, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    });

    const runs = await seatRuns(t);
    expect(runs.map((r) => r.runId.split(":")[2])).toEqual(["verify", "create", "connect", "activate"]);
    expectBalancedSeatRuns(runs);

    // The governor lets it write: a write is stopped only by the kill switch.
    const now = Date.now();
    const d = decide({
      seat: seatDescriptorFromDoc(seat),
      actionType: "invite",
      now,
      control: { globalPaused: true, seatPaused: false, dryRun: true },
      mode: "peek",
      plan: { seatId: seat.seatId, localDate: "2026-10-08", drawnCap: 5, seed: "s", drawnAt: now, windows: [], slots: [], pushedByMinGap: 0, droppedPastClose: 0 },
      windows: { rows: [], atCap: false, asOf: now },
      totals: { rows: [], atCap: false, asOf: now },
      recipient: { zone: "America/New_York", tzSource: "state", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
      seatAttemptInFlight: false,
    });
    expect(d.reason).toBe("govern:kill_switch_global");
  });

  test("a planner number above 30 is cut to the 30 ceiling and the cut is reported", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount());
    const result = await t.action(REGISTER, dailyArgs({ invitesPerDay: 40 }));
    expect(result.dailyCap).toEqual({ invitesPerDay: 30, clampedFrom: 40 });
    const seat = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect(seat.caps.invite.dayMax).toBe(30);
  });

  test("Unipile's proxy in FR: refused seat:proxy_country_mismatch, the country and the fix reported, NOTHING written", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount({ country: "FR" }));

    const result = await t.action(REGISTER, dailyArgs());

    expect(result.registered).toBe(false);
    expect(result.reason).toBe("seat:proxy_country_mismatch");
    expect(result.verification.proxyCountry).toBe("fr");
    expect(result.verification.expectedProxyCountry).toBe("gb");
    expect(result.steps).toHaveLength(1);
    expect(result.steps[0].detail).toMatch(/Unipile reports the proxy in FR; this seat must egress from GB/);
    expect(result.seat).toBeNull();
    expect(await countAll(t)).toMatchObject({ seats: 0, runs: 0 });
  });

  test("an account read with no proxy country at all is refused the same way (fail closed)", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount({ country: null }));
    const result = await t.action(REGISTER, dailyArgs());
    expect(result.reason).toBe("seat:proxy_country_mismatch");
    expect(result.verification.proxyCountry).toBeNull();
    expect(result.steps[0].detail).toMatch(/no proxy country at all/);
    expect((await countAll(t)).seats).toBe(0);
  });

  test("the old global pin is gone: a GB seat reading AE is refused; once the proxy reads GB the same call registers", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount({ country: "AE" }));
    expect((await t.action(REGISTER, dailyArgs())).reason).toBe("seat:proxy_country_mismatch");
    expect((await countAll(t)).seats).toBe(0);
    vi.unstubAllGlobals();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount({ country: "GB" }));
    const ok = await t.action(REGISTER, dailyArgs());
    expect(ok.registered).toBe(true);
    expect(ok.seat.governState).toBe("active");
  });

  test("a seatId/owner pair off the roster, or the throwaway's identifier, is refused seat:not_on_roster before any read", async () => {
    const t = newT();
    const fake = stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount());

    const wrongOwner = await t.action(REGISTER, dailyArgs({ owner: "mahan" }));
    expect(wrongOwner.reason).toBe("seat:not_on_roster");
    const offRoster = await t.action(REGISTER, dailyArgs({ seatId: "someone-main" }));
    expect(offRoster.reason).toBe("seat:not_on_roster");
    const throwaway = await t.action(REGISTER, dailyArgs({ publicIdentifier: PINNED_IDENTIFIER }));
    expect(throwaway.reason).toBe("seat:not_on_roster");

    expect(fake.calls).toHaveLength(0);
    expect(await countAll(t)).toMatchObject({ seats: 0, runs: 0 });
  });

  test("operator typos throw: no invitesPerDay, a non-whole number, caps passed, no seatId, a non-human `by`", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount());
    const { invitesPerDay: _omit, ...noNumber } = dailyArgs();
    void _omit;
    await expect(t.action(REGISTER, noNumber)).rejects.toThrow(/needs invitesPerDay/);
    await expect(t.action(REGISTER, dailyArgs({ invitesPerDay: -1 }))).rejects.toThrow(/whole number from 0 to 30/);
    await expect(t.action(REGISTER, dailyArgs({ invitesPerDay: 2.5 }))).rejects.toThrow(/whole number from 0 to 30/);
    const { expectedProxyCountry: _c, ...noCountry } = dailyArgs();
    void _c;
    await expect(t.action(REGISTER, noCountry)).rejects.toThrow(/needs expectedProxyCountry/);
    await expect(t.action(REGISTER, dailyArgs({ expectedProxyCountry: "UK" }))).rejects.toThrow(/use "GB"/);
    await expect(t.action(REGISTER, dailyArgs({ expectedProxyCountry: "Britain" }))).rejects.toThrow(/two-letter/);
    await expect(
      t.action(REGISTER, dailyArgs({ caps: { invite: { dayMax: 16, hardStopDay: 20, randomisationFloorPct: 80 } } })),
    ).rejects.toThrow(/caps come from invitesPerDay/);
    const { seatId: _s, ...noSeat } = dailyArgs();
    void _s;
    await expect(t.action(REGISTER, noSeat)).rejects.toThrow(/needs its roster seatId/);
    await expect(t.action(REGISTER, dailyArgs({ by: "agent" }))).rejects.toThrow();
    // invitesPerDay is a daily-driver argument only.
    await expect(t.action(REGISTER, registerArgs({ invitesPerDay: 5 }))).rejects.toThrow(/daily drivers only/);
    expect((await countAll(t)).seats).toBe(0);
  });

  test("idempotent: a second run answers seat:already_registered and changes nothing", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount());
    await t.action(REGISTER, dailyArgs());
    const before = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    const again = await t.action(REGISTER, dailyArgs({ invitesPerDay: 9 }));
    expect(again.registered).toBe(true);
    expect(again.reason).toBe("seat:already_registered");
    const after = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect(after).toEqual(before); // the daily number moves only through setSeatDailyInvites
    expectBalancedSeatRuns(await seatRuns(t));
  });

  test("Mahan's main registers beside Luka's: two active seats, each its own number", async () => {
    const t = newT();
    const fake = new FakeUnipile({
      "luka.json": { status: 200, headers: {}, body: lukaAccount(), _source: "synthetic" },
      "mahan.json": {
        status: 200,
        headers: {},
        body: accountBody({ id: "MahanMainAcct000000001", publicIdentifier: "mahan-main-handle", country: "FR" }),
        _source: "synthetic",
      },
    });
    fake.on("GET", `/api/v1/accounts/${LUKA_ACCOUNT_ID}`, "luka.json");
    fake.on("GET", "/api/v1/accounts/MahanMainAcct000000001", "mahan.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(REGISTER, dailyArgs({ invitesPerDay: 6 }));
    const mahan = await t.action(
      REGISTER,
      dailyArgs({
        unipileAccountId: "MahanMainAcct000000001",
        publicIdentifier: "mahan-main-handle",
        seatId: "mahan-main",
        owner: "mahan",
        invitesPerDay: 4,
        expectedProxyCountry: "FR",
        by: "mahan",
      }),
    );
    expect(mahan.registered).toBe(true);
    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats.map((s) => [s.seatId, s.governState, s.caps.invite.dayMax, s.expectedProxyCountry]).sort()).toEqual([
      ["luka-main", "active", 6, "gb"],
      ["mahan-main", "active", 4, "fr"],
    ]);
  });

  test("invitesPerDay 0 (the planner's LinkedIn total is 0): the seat registers active and the governor lets no invite through", async () => {
    const t = newT();
    stubAccountRead(LUKA_ACCOUNT_ID, 200, lukaAccount());
    const result = await t.action(REGISTER, dailyArgs({ invitesPerDay: 0 }));
    expect(result.registered).toBe(true);
    expect(result.dailyCap).toEqual({ invitesPerDay: 0, clampedFrom: null });
    const seat = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect(seat.caps.invite.dayMax).toBe(0);
    const now = Date.now();
    const descriptor = seatDescriptorFromDoc(seat);
    const plan = drawDayPlan({
      seat: descriptor,
      localDate: localDateKey(now, "Asia/Dubai"),
      planRecipientZone: "America/New_York",
      planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
      seed: "zero",
      drawnAt: now,
    });
    expect(plan.drawnCap).toBe(0);
    expect(plan.slots).toHaveLength(0);
    const d = decide({
      seat: descriptor,
      actionType: "invite",
      now,
      control: { globalPaused: false, seatPaused: false, dryRun: true },
      mode: "peek",
      plan,
      windows: { rows: [], atCap: false, asOf: now },
      totals: { rows: [], atCap: false, asOf: now },
      recipient: { zone: "America/New_York", tzSource: "state", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
      seatAttemptInFlight: false,
    });
    expect(d.verdict).not.toBe("allow");
  });
});

// ===========================================================================
// 2026-10-08 (Luka) — Mahan's main account IS the account the engine had as
// `mahan-throwaway`. registerSeat as `mahan-main` takes that record over in
// place: same document, same Unipile account, never two seat records.
// ===========================================================================

describe("2026-10-08 registerSeat mahan-main takes over the mahan-throwaway record (one record per account)", () => {
  beforeEach(() => {
    vi.stubEnv("UNIPILE_DSN", "https://api.unipile.test:1234");
    vi.stubEnv("UNIPILE_API_KEY", "test-key");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  /** Mahan's main as the live read shows it: proxy FR, free LinkedIn. */
  const mahanAccount = () => accountBody({ country: "FR" });
  const mahanArgs = (overrides: Record<string, unknown> = {}) =>
    dailyArgs({
      unipileAccountId: THROWAWAY_ACCOUNT_ID,
      publicIdentifier: PINNED_IDENTIFIER,
      seatId: "mahan-main",
      owner: "mahan",
      invitesPerDay: 0,
      expectedProxyCountry: "FR",
      ...overrides,
    });

  test("relabels the provisioning record in place: same _id, mahan-main, daily-driver settings, FR, free, active; drafts stay bound", async () => {
    const t = newT();
    const oldId = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "provisioning", humanReserve: 0 });
    const campaignDocId = await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(oldId)));
    await t.run((ctx) => ctx.db.insert("control", { scope: "mahan-throwaway", paused: false, dryRun: true, maxActionsPerTick: 1, updatedAt: 1 } as any));
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, mahanAccount());

    const result = await t.action(REGISTER, mahanArgs());

    expect(result.registered).toBe(true);
    expect(result.reason).toBeNull();
    expect(result.steps.map((s: { step: string; passed: boolean }) => [s.step, s.passed])).toEqual([
      ["verify", true],
      ["create", true],
      ["connect", true],
      ["activate", true],
    ]);
    expect(result.steps[1].detail).toMatch(/relabelled mahan-throwaway -> mahan-main/);
    expect(result.verification).toMatchObject({ proxyCountry: "fr", expectedProxyCountry: "fr", premiumFeatures: [] });

    const seats = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(seats).toHaveLength(1);
    const seat = seats[0];
    expect(seat._id).toBe(oldId);
    expect(seat.seatId).toBe("mahan-main");
    expect(seat.owner).toBe("mahan");
    expect(seat.label).toBe("mahan-main");
    expect(seat.governState).toBe("active");
    expect(seat.humanReserve).toBe(8);
    expect(seat.caps.invite.dayMax).toBe(0);
    expect(seat.expectedProxyCountry).toBe("fr");
    expect(seat.proxyCountry).toBe("fr");
    expect(seat.premiumFeatures).toEqual([]);
    expect((await t.run((ctx) => ctx.db.get("campaigns", campaignDocId)))?.seatId).toBe(oldId);
    const controlScopes = (await t.run((ctx) => ctx.db.query("control").collect())).map((c) => c.scope);
    expect(controlScopes).toEqual(["mahan-main"]);
    expectBalancedSeatRuns(await seatRuns(t));

    // Idempotent afterwards, by either name: one record, unchanged.
    const before = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect((await t.action(REGISTER, mahanArgs())).reason).toBe("seat:already_registered");
    expect((await t.action(REGISTER, registerArgs())).reason).toBe("seat:already_registered");
    const after = await t.run((ctx) => ctx.db.query("seats").collect());
    expect(after).toHaveLength(1);
    expect(after[0]).toEqual(before);
  });

  test("a record that ever left provisioning is not taken over: create stops seat:not_provisioning and nothing changes", async () => {
    const t = newT();
    const oldId = await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "ramping" });
    const before = await t.run((ctx) => ctx.db.get("seats", oldId));
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, mahanAccount());

    const result = await t.action(REGISTER, mahanArgs());

    expect(result.registered).toBe(false);
    expect(result.reason).toBe("seat:not_provisioning");
    expect(await t.run((ctx) => ctx.db.get("seats", oldId))).toEqual(before);
    expectBalancedSeatRuns(await seatRuns(t));
  });

  test("Mahan's proxy is FR and stays FR: an FR expectation registers, a GB or AE expectation is refused with nothing written", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "mahan-throwaway", unipileAccountId: THROWAWAY_ACCOUNT_ID, governState: "provisioning" });
    stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, mahanAccount());
    for (const wrong of ["GB", "AE"]) {
      const refused = await t.action(REGISTER, mahanArgs({ expectedProxyCountry: wrong }));
      expect(refused.reason).toBe("seat:proxy_country_mismatch");
      expect((await t.run((ctx) => ctx.db.query("seats").collect()))[0].seatId).toBe("mahan-throwaway");
    }
    expect((await t.action(REGISTER, mahanArgs())).registered).toBe(true);
  });

  test("luka-main can never take over the throwaway's identifier (only the roster row that names it can)", async () => {
    const t = newT();
    const fake = stubAccountRead(THROWAWAY_ACCOUNT_ID, 200, mahanAccount());
    const result = await t.action(REGISTER, mahanArgs({ seatId: "luka-main", owner: "luka" }));
    expect(result.reason).toBe("seat:not_on_roster");
    expect(fake.calls).toHaveLength(0);
  });
});

describe("2026-10-08 setSeatProxyCountry: the per-seat country, changeable later, fail closed", () => {
  const SETP = internal.control.setSeatProxyCountry;

  test("changing an active GB seat to AE while its last read showed GB pauses it now; a balanced run is written", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "luka-main", owner: "luka", governState: "active", expectedProxyCountry: "gb", proxyCountry: "gb" });
    const result = await t.mutation(SETP, { seatId: "luka-main", country: "AE", by: "luka" });
    expect(result).toEqual({
      refused: null,
      changed: true,
      seatId: "luka-main",
      expectedProxyCountry: "ae",
      previous: "gb",
      observedProxyCountry: "gb",
      pausedNow: true,
    });
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.expectedProxyCountry).toBe("ae");
    expect(seat?.governState).toBe("paused");
    expect(seat?.pauseReason).toBe("unipile:proxy_country_mismatch");
    expect(seat?.paused).toBe(false);
    const runs = await seatRuns(t);
    expect(runs[0].runId.startsWith("seat:proxy:set:luka-main=ae:by=luka:")).toBe(true);
    expectBalancedSeatRuns(runs);

    // The next health read showing AE frees it (the hourly check's own rule).
    const back = await t.run((ctx) =>
      applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "ae", at: Date.now() }),
    );
    expect(back.autoRecovered).toBe(true);
  });

  test("a change that matches the last observed country does not pause; the same country is a no-op", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "mahan-main", owner: "mahan", governState: "active", expectedProxyCountry: "ae", proxyCountry: "fr" });
    const r = await t.mutation(SETP, { seatId: "mahan-main", country: "fr", by: "luka" });
    expect(r.changed).toBe(true);
    expect(r.pausedNow).toBe(false);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.governState).toBe("active");
    const again = await t.mutation(SETP, { seatId: "mahan-main", country: "FR", by: "luka" });
    expect(again.changed).toBe(false);
    expect(await seatRuns(t)).toHaveLength(1);
  });

  test("refusals and typos: unknown seat, retired seat, 'UK', a non-human `by`", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "old-seat", governState: "retired" });
    expect((await t.mutation(SETP, { seatId: "nobody", country: "GB", by: "luka" })).refused).toBe("seat:unknown");
    expect((await t.mutation(SETP, { seatId: "old-seat", country: "GB", by: "luka" })).refused).toBe("seat:seat_retired");
    await expect(t.mutation(SETP, { seatId: "old-seat", country: "UK", by: "luka" })).rejects.toThrow(/use "GB"/);
    await expect(t.mutation(SETP, { seatId: "old-seat", country: "GB", by: "agent" })).rejects.toThrow();
    expect(await seatRuns(t)).toHaveLength(0);
  });

  test("control:status shows each seat's expected and observed country, its premium list and whether notes may run", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "luka-main", owner: "luka", governState: "active", expectedProxyCountry: "gb", proxyCountry: "gb", premiumFeatures: ["premium"] });
    await seedSeat(t, { seatId: "mahan-main", owner: "mahan", governState: "active", expectedProxyCountry: "fr", proxyCountry: "fr", premiumFeatures: [] });
    const status = await t.query(internal.control.status, { now: Date.now() });
    const rows = status.seats.map((s: any) => [s.seatId, s.proxyCountry, s.expectedProxyCountry, s.premiumFeatures, s.notesAllowed]);
    expect(rows.sort()).toEqual([
      ["luka-main", "gb", "gb", ["premium"], true],
      ["mahan-main", "fr", "fr", [], false],
    ]);
  });
});

describe("2026-10-08 setSeatDailyInvites: the planner's number reaches the seat, capped at 16", () => {
  const SET = internal.control.setSeatDailyInvites;
  const CAPS = {
    invite: { dayMax: 5, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
    message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
    profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
  };

  async function redrawJobs(t: T) {
    const rows = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
    return rows.filter((r) => r.name === "plan:redrawDay" && r.state.kind === "pending");
  }

  function todaysPlan(seatId: Id<"seats">, windowOpenMs: number) {
    const now = Date.now();
    return dayPlanDoc(seatId, {
      localDate: localDateKey(now, "Asia/Dubai"),
      windowOpen: new Date(windowOpenMs).toISOString(),
      windowClose: new Date(windowOpenMs + 5 * 60 * 60 * 1000).toISOString(),
    });
  }

  test("raises the invite day cap and records a balanced seat run; with no plan drawn yet today it applies today", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "luka-main", owner: "luka", caps: CAPS });

    const result = await t.mutation(SET, { seatId: "luka-main", invitesPerDay: 8, by: "luka" });

    expect(result).toEqual({
      refused: null,
      changed: true,
      seatId: "luka-main",
      invitesPerDay: 8,
      previous: 5,
      clampedFrom: null,
      redrawScheduled: false,
      appliesToday: true,
    });
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.caps.invite).toEqual({ ...CAPS.invite, dayMax: 8 });
    expect(seat?.caps.message).toEqual(CAPS.message);
    const runs = await seatRuns(t);
    expect(runs).toHaveLength(1);
    expect(runs[0].runId.startsWith("seat:cap:set:luka-main=8:by=luka:")).toBe(true);
    expectBalancedSeatRuns(runs);
    expect(await redrawJobs(t)).toHaveLength(0);
  });

  test("a plan drawn from the old number whose window has not opened yet is redrawn now", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "luka-main", caps: CAPS });
    await t.run((ctx) => ctx.db.insert("dayPlans", todaysPlan(seatId, Date.now() + 3 * 60 * 60 * 1000)));

    const result = await t.mutation(SET, { seatId: "luka-main", invitesPerDay: 8, by: "luka" });

    expect(result.redrawScheduled).toBe(true);
    expect(result.appliesToday).toBe(true);
    const jobs = await redrawJobs(t);
    expect(jobs).toHaveLength(1);
    expect(jobs[0].args[0]).toMatchObject({ seatId, reason: "cap:planner_daily_invites" });
    for (const job of jobs) await t.run((ctx) => ctx.scheduler.cancel(job._id));
  });

  test("a window already open is never redrawn mid-window (past slots would burst): the number applies from tomorrow", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "luka-main", caps: CAPS });
    await t.run((ctx) => ctx.db.insert("dayPlans", todaysPlan(seatId, Date.now() - 60 * 60 * 1000)));

    const result = await t.mutation(SET, { seatId: "luka-main", invitesPerDay: 8, by: "luka" });

    expect(result.changed).toBe(true);
    expect(result.redrawScheduled).toBe(false);
    expect(result.appliesToday).toBe(false);
    expect(await redrawJobs(t)).toHaveLength(0);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.caps.invite.dayMax).toBe(8);
  });

  test("a number above 30 is written as 30 and the cut is reported", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "luka-main", caps: CAPS });
    const result = await t.mutation(SET, { seatId: "luka-main", invitesPerDay: 40, by: "luka" });
    expect(result.invitesPerDay).toBe(30);
    expect(result.clampedFrom).toBe(40);
  });

  test("the same number is a no-op; a provisioning seat takes the number and is never redrawn", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "luka-main", caps: CAPS });
    const mahanId = await seedSeat(t, { seatId: "mahan-main", governState: "provisioning", caps: CAPS });
    await t.run((ctx) => ctx.db.insert("dayPlans", todaysPlan(mahanId, Date.now() + 3 * 60 * 60 * 1000)));
    expect((await t.mutation(SET, { seatId: "luka-main", invitesPerDay: 5, by: "luka" })).changed).toBe(false);
    const mahan = await t.mutation(SET, { seatId: "mahan-main", invitesPerDay: 7, by: "luka" });
    expect(mahan.changed).toBe(true);
    expect(mahan.redrawScheduled).toBe(false);
    expect(await redrawJobs(t)).toHaveLength(0);
  });

  test("0 is the planner's no-invitations number: written as the invite day cap, every other cap untouched", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "luka-main", caps: CAPS });
    const result = await t.mutation(SET, { seatId: "luka-main", invitesPerDay: 0, by: "luka" });
    expect(result.changed).toBe(true);
    expect(result.invitesPerDay).toBe(0);
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.caps.invite).toEqual({ ...CAPS.invite, dayMax: 0 });
    expect(seat?.caps.message).toEqual(CAPS.message);
  });

  test("refusals and typos: unknown seat, retired seat, -1 or 2.5, a non-human `by`", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "old-seat", governState: "retired", caps: CAPS });
    expect((await t.mutation(SET, { seatId: "nobody", invitesPerDay: 5, by: "luka" })).refused).toBe("seat:unknown");
    expect((await t.mutation(SET, { seatId: "old-seat", invitesPerDay: 5, by: "luka" })).refused).toBe("seat:seat_retired");
    await expect(t.mutation(SET, { seatId: "old-seat", invitesPerDay: -1, by: "luka" })).rejects.toThrow(/whole number/);
    await expect(t.mutation(SET, { seatId: "old-seat", invitesPerDay: 2.5, by: "luka" })).rejects.toThrow(/whole number/);
    await expect(t.mutation(SET, { seatId: "old-seat", invitesPerDay: 5, by: "agent" })).rejects.toThrow();
    expect(await seatRuns(t)).toHaveLength(0);
  });
});

describe("2026-11-03 setSeatDailyInvites: an operator can pin the draw floor", () => {
  const SET_FLOOR = makeFunctionReference<"mutation">("control:setSeatDailyInvites");
  const FLOOR_CAPS = {
    invite: { dayMax: 16, weekMax: 80, randomisationFloorPct: 80, hardStopDay: 20, hardStopWeek: 90 },
    message: { dayMax: 25, randomisationFloorPct: 80, hardStopDay: 30 },
    profile_view: { dayMax: 30, randomisationFloorPct: 80, hardStopDay: 50 },
  };
  test("floor 100 is written; a floor outside 50..100 throws; the floor alone counts as a change", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "luka-main", caps: FLOOR_CAPS });
    const r = await t.mutation(SET_FLOOR, { seatId: "luka-main", invitesPerDay: 16, by: "luka", randomisationFloorPct: 100 });
    expect(r.changed).toBe(true);
    const seat = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect(seat.caps.invite.randomisationFloorPct).toBe(100);
    expect(seat.caps.invite.dayMax).toBe(16);
    await expect(
      t.mutation(SET_FLOOR, { seatId: "luka-main", invitesPerDay: 16, by: "luka", randomisationFloorPct: 40 }),
    ).rejects.toThrow(/50 to 100/);
  });

  test("invitesPerWeek sets weekMax and lifts the week hard stop 10 above it", async () => {
    const t = newT();
    await seedSeat(t, { seatId: "luka-main", caps: FLOOR_CAPS });
    const r = await t.mutation(SET_FLOOR, { seatId: "luka-main", invitesPerDay: 30, by: "luka", invitesPerWeek: 158 });
    expect(r.changed).toBe(true);
    const seat = (await t.run((ctx) => ctx.db.query("seats").collect()))[0];
    expect(seat.caps.invite.weekMax).toBe(158);
    expect(seat.caps.invite.hardStopWeek).toBe(168);
    expect(seat.caps.invite.dayMax).toBe(30);
    expect(seat.caps.invite.hardStopDay).toBe(30);
    await expect(
      t.mutation(SET_FLOOR, { seatId: "luka-main", invitesPerDay: 30, by: "luka", invitesPerWeek: 500 }),
    ).rejects.toThrow(/1 to 200/);
  });
});
