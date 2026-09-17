// U3 (WPU2): proves sweep.ts deletes ONLY expired rows on exactly the six
// swept tables, never touches the eight never-swept tables, continues past
// SWEEP_BATCH in a fresh transaction, writes a balanced ledger row, and never
// cascades a dayPlans/slots expiry into the other table. Ground truth: PRD
// §3.3, §3.4, §3.8 (G9); tools/CLAUDE.md and context/process/e2e-tests.md for
// the ledger law.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import { internal } from "./_generated/api";
import { SWEEP_BATCH, SWEPT_TABLES } from "./sweep";
import type { Id } from "./_generated/dataModel";
// Vite's `?raw` import (declared by vite/client, already in tsconfig's
// "types") loads the file's own source as a string with no Node builtins,
// which tsc here has no ambient types for.
import sweepSource from "./sweep.ts?raw";

const modules = import.meta.glob("./**/*.*s");

// Frozen for the whole test file so every "boundary" row (expiresAt === now)
// is checked against the EXACT `now` the mutation itself reads, with no race
// against real wall-clock drift between seeding and invoking.
const FIXED_NOW = 1_760_000_000_000;

function newT() {
  return convexTest(schema, modules);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
});

afterEach(() => {
  vi.useRealTimers();
});

// ---------------------------------------------------------------------------
// Fixture builders. Every field not under test is the smallest valid value
// the schema's validators accept.
// ---------------------------------------------------------------------------

type T = ReturnType<typeof newT>;

async function seedSeat(t: T, seatId = "seat-1"): Promise<Id<"seats">> {
  return await t.run((ctx) =>
    ctx.db.insert("seats", {
      seatId,
      unipileAccountId: "acc-1",
      owner: "test",
      label: "Test seat",
      unipileStatus: "running",
      isLocked: false,
      governState: "active",
      rampStage: 4,
      rampStageStartedOn: "2026-01-01",
      timezone: "America/Los_Angeles",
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
      updatedAt: FIXED_NOW,
    }),
  );
}

// A dayPlans row used only as a foreign key target for `slots` fixtures. Kept
// alive with a far-future expiresAt so it is never itself the thing under
// test (dedicated dayPlans expiry tests build their own rows).
async function seedLiveDayPlan(t: T, seatId: Id<"seats">): Promise<Id<"dayPlans">> {
  return await t.run((ctx) =>
    ctx.db.insert("dayPlans", {
      seatId,
      localDate: "2026-09-18",
      revision: 0,
      drawnCap: 40,
      windowOpen: "17:00Z",
      windowClose: "01:00Z",
      windowBasis: "campaign-default",
      randomSeed: "seed-live",
      drawnAt: FIXED_NOW,
      superseded: false,
      expiresAt: FIXED_NOW + 90 * 864e5,
    }),
  );
}

let seq = 0;
function uniq(prefix: string): string {
  seq += 1;
  return `${prefix}-${seq}`;
}

// One valid document per swept table, parameterized on expiresAt.
function sweptDoc(
  table: (typeof SWEPT_TABLES)[number],
  expiresAt: number,
  ids: { seatId: Id<"seats">; planId: Id<"dayPlans"> },
): Record<string, unknown> {
  switch (table) {
    case "messages":
      return {
        seatId: ids.seatId,
        chatId: uniq("chat"),
        messageId: uniq("msg"),
        isSender: true,
        messageType: "MESSAGE",
        text: "hi",
        sentAt: FIXED_NOW,
        source: "ours",
        expiresAt,
      };
    case "webhookReceipts":
      return {
        eventId: uniq("evt"),
        type: "message",
        accountId: "acc-1",
        raw: "{}",
        receivedAt: FIXED_NOW,
        expiresAt,
      };
    case "decisions":
      return {
        seatId: ids.seatId,
        at: FIXED_NOW,
        actionType: "invite",
        verdict: "allow",
        snapshot: {
          dayUsed: 0,
          dayCap: 40,
          weekUsed: 0,
          weekCeiling: 80,
          humanWeekUsed: 0,
          totalUsed: 0,
          totalCap: 40,
          pendingInvites: 0,
          acceptRate: null,
          acceptDenominator: 0,
          windowsAsOf: FIXED_NOW,
          rowsCounted: 0,
          seed: null,
          recipientTzSource: null,
          dryRun: false,
        },
        expiresAt,
      };
    case "runs":
      return {
        runId: uniq("run"),
        kind: "poll",
        startedAt: FIXED_NOW,
        endedAt: FIXED_NOW,
        stages: [],
        applied: true,
        balanced: true,
        expiresAt,
      };
    case "dayPlans":
      return {
        seatId: ids.seatId,
        localDate: uniq("2026-09"),
        revision: 0,
        drawnCap: 40,
        windowOpen: "17:00Z",
        windowClose: "01:00Z",
        windowBasis: "campaign-default",
        randomSeed: uniq("seed"),
        drawnAt: FIXED_NOW,
        superseded: false,
        expiresAt,
      };
    case "slots":
      return {
        planId: ids.planId,
        seatId: ids.seatId,
        index: seq,
        at: FIXED_NOW,
        state: "open",
        expiresAt,
      };
  }
}

// One valid document per never-swept table. No expiresAt field on any of
// them, by construction of the schema.
function neverSweptDocs(seatId: Id<"seats">): Record<string, Record<string, unknown> | null> {
  return {
    actionEvents: {
      seatId,
      actionType: "invite",
      reservedAt: FIXED_NOW,
      chargeAt: FIXED_NOW,
      chargeBasis: "reserved",
      source: "machine",
      cost: 1,
      outcome: "reserved",
      fence: 0,
    },
    outbox: {
      actionKey: "c1#p1#invite",
      seatId,
      actionType: "invite",
      stepId: "invite",
      state: "claimed",
      attemptId: "attempt-1",
      fence: 0,
      claimedAt: FIXED_NOW,
      retriesUsed: 0,
      noRetry: false,
      attemptHistory: [],
      bodyHash: "hash-1",
    },
    observedInvitations: {
      seatId,
      invitedUserId: "provider-user-1",
      firstSeenAt: FIXED_NOW,
      sentAt: FIXED_NOW,
      lastSeenPendingAt: FIXED_NOW,
      coverageAtLastSeen: "full",
    },
    enrollments: {
      enrollmentId: "c1#p1",
      orderKey: "order-1",
      seatId,
      campaignId: "c1",
      personId: "p1",
      attioRecordId: "attio-1",
      state: "planned",
      stateSince: FIXED_NOW,
      updatedAt: FIXED_NOW,
      publicIdentifier: "pub-1",
      profileUrl: "https://linkedin.com/in/pub-1",
      steps: [],
      noteRequiresHook: false,
      variantIndex: 0,
      orderImmutableHash: "hash-1",
      orderAcceptedAt: FIXED_NOW,
      recipientTimezone: "America/Los_Angeles",
      recipientTzSource: "default",
      campaignWindowAtOrder: {
        startLocal: "09:00",
        endLocal: "17:00",
        days: [1, 2, 3, 4, 5],
        source: "default",
      },
      attempts: {},
      verifyAttempts: 0,
    },
    seats: null, // seeded separately: it is the FK root, not an extra row
    campaigns: {
      campaignId: "c1",
      name: "Campaign 1",
      channel: "linkedin",
      seatId,
      live: false,
      status: "draft",
      sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
      steps: [],
      variant: "no-note",
      noteRequiresHook: false,
      updatedAt: FIXED_NOW,
      updatedBy: "test",
    },
    suppressions: {
      personId: "p1",
      state: "unknown",
      reasons: [],
      observedAt: FIXED_NOW,
      source: "push",
      localHold: false,
      updatedAt: FIXED_NOW,
    },
    orderTombstones: {
      orderKey: "order-abandoned",
      by: "test",
      reason: "test",
      at: FIXED_NOW,
    },
  };
}

const NEVER_SWEPT_TABLES = [
  "actionEvents",
  "outbox",
  "observedInvitations",
  "enrollments",
  "seats",
  "campaigns",
  "suppressions",
  "orderTombstones",
] as const;

// ---------------------------------------------------------------------------
// 1. Per-table lt-boundary: expired deleted, boundary kept, future kept.
// ---------------------------------------------------------------------------

describe("expiresAt boundary, once per swept table", () => {
  for (const table of SWEPT_TABLES) {
    test(`${table}: expired is deleted, boundary and future survive`, async () => {
      const t = newT();
      const seatId = await seedSeat(t);
      const planId = await seedLiveDayPlan(t, seatId);
      const ids = { seatId, planId };

      const expiredId = await t.run((ctx) =>
        ctx.db.insert(table, sweptDoc(table, FIXED_NOW - 1, ids) as never),
      );
      const boundaryId = await t.run((ctx) =>
        ctx.db.insert(table, sweptDoc(table, FIXED_NOW, ids) as never),
      );
      const futureId = await t.run((ctx) =>
        ctx.db.insert(table, sweptDoc(table, FIXED_NOW + 864e5, ids) as never),
      );

      await t.mutation(internal.sweep.run, { table });

      await t.run(async (ctx) => {
        expect(await ctx.db.get(table, expiredId)).toBeNull();
        expect(await ctx.db.get(table, boundaryId)).not.toBeNull();
        expect(await ctx.db.get(table, futureId)).not.toBeNull();
      });
    });
  }
});

// ---------------------------------------------------------------------------
// 2. The eight never-swept tables survive a full sweep untouched.
// ---------------------------------------------------------------------------

test("all eight never-swept tables survive a full sweep", async () => {
  const t = newT();
  const seatId = await seedSeat(t);
  const docs = neverSweptDocs(seatId);

  for (const table of NEVER_SWEPT_TABLES) {
    if (table === "seats") continue; // the seat itself is already seeded
    const doc = docs[table];
    await t.run((ctx) => ctx.db.insert(table, doc as never));
  }

  await t.mutation(internal.sweep.run, {});

  await t.run(async (ctx) => {
    for (const table of NEVER_SWEPT_TABLES) {
      const rows = await ctx.db.query(table).collect();
      expect(rows.length).toBe(1);
    }
  });
});

// ---------------------------------------------------------------------------
// 3. Continuation past SWEEP_BATCH, in a fresh transaction.
// ---------------------------------------------------------------------------

test("continues past SWEEP_BATCH via a scheduled fresh transaction", async () => {
  const t = newT();
  const seatId = await seedSeat(t);
  const planId = await seedLiveDayPlan(t, seatId);
  const ids = { seatId, planId };

  const overflow = SWEEP_BATCH + 1;
  await t.run(async (ctx) => {
    for (let i = 0; i < overflow; i++) {
      await ctx.db.insert("webhookReceipts", sweptDoc("webhookReceipts", FIXED_NOW - 1, ids) as never);
    }
  });

  const first = await t.mutation(internal.sweep.run, {});
  expect(first.deleted).toBe(SWEEP_BATCH);
  expect(first.continued).toContain("webhookReceipts");

  await t.finishAllScheduledFunctions(vi.runAllTimers);

  await t.run(async (ctx) => {
    const remaining = await ctx.db.query("webhookReceipts").collect();
    expect(remaining.length).toBe(0);
  });
});

// ---------------------------------------------------------------------------
// 4. A single-table invocation touches only that table.
// ---------------------------------------------------------------------------

test("run({ table: 'decisions' }) sweeps only decisions", async () => {
  const t = newT();
  const seatId = await seedSeat(t);
  const planId = await seedLiveDayPlan(t, seatId);
  const ids = { seatId, planId };

  const expiredIds: Record<string, string> = {};
  for (const table of SWEPT_TABLES) {
    const id = await t.run((ctx) =>
      ctx.db.insert(table, sweptDoc(table, FIXED_NOW - 1, ids) as never),
    );
    expiredIds[table] = id as string;
  }

  await t.mutation(internal.sweep.run, { table: "decisions" });

  await t.run(async (ctx) => {
    expect(await ctx.db.get("decisions", expiredIds.decisions as Id<"decisions">)).toBeNull();
    for (const table of SWEPT_TABLES) {
      if (table === "decisions") continue;
      expect(await ctx.db.get(table, expiredIds[table] as never)).not.toBeNull();
    }
  });
});

// ---------------------------------------------------------------------------
// 5. The runs document itself: balanced, arrived === passed, own expiresAt.
// ---------------------------------------------------------------------------

test("writes a balanced runs document with its own 90-day expiresAt", async () => {
  const t = newT();
  const seatId = await seedSeat(t);
  const planId = await seedLiveDayPlan(t, seatId);
  const ids = { seatId, planId };

  await t.run((ctx) => ctx.db.insert("decisions", sweptDoc("decisions", FIXED_NOW - 1, ids) as never));

  await t.mutation(internal.sweep.run, {});

  await t.run(async (ctx) => {
    const rows = await ctx.db.query("runs").collect();
    const sweepRow = rows.find((r) => r.kind === "sweep");
    expect(sweepRow).toBeDefined();
    expect(sweepRow!.runId).toBe(`sweep-${FIXED_NOW}`);
    expect(sweepRow!.applied).toBe(true);
    expect(sweepRow!.balanced).toBe(true);
    expect(sweepRow!.stages).toHaveLength(1);
    const stage = sweepRow!.stages[0];
    expect(stage.name).toBe("sweep");
    expect(stage.arrived).toBe(stage.passed);
    expect(stage.stops).toEqual([]);
    expect(sweepRow!.expiresAt).toBe(sweepRow!.startedAt + 90 * 864e5);
  });
});

// ---------------------------------------------------------------------------
// 6. dayPlans and slots expire independently; the sweep never cascades.
// ---------------------------------------------------------------------------

test("a slot may outlive its plan; the sweep does not cascade", async () => {
  const t = newT();
  const seatId = await seedSeat(t);

  // The plan expires now; the slot it belongs to expires later. This is
  // expected: nothing reads a superseded plan once its slots are drawn, and
  // a later package must not "fix" this with a cascading delete.
  const expiringPlanId = await seedDayPlanExpiring(t, seatId, FIXED_NOW - 1);
  const outlivingSlotId = await t.run((ctx) =>
    ctx.db.insert("slots", {
      planId: expiringPlanId,
      seatId,
      index: 0,
      at: FIXED_NOW,
      state: "open",
      expiresAt: FIXED_NOW + 864e5,
    }),
  );

  await t.mutation(internal.sweep.run, {});

  await t.run(async (ctx) => {
    expect(await ctx.db.get("dayPlans", expiringPlanId)).toBeNull();
    const slot = await ctx.db.get("slots", outlivingSlotId);
    expect(slot).not.toBeNull();
    expect(slot!.planId).toBe(expiringPlanId); // dangling on purpose, uncascaded
  });
});

async function seedDayPlanExpiring(t: T, seatId: Id<"seats">, expiresAt: number): Promise<Id<"dayPlans">> {
  return await t.run((ctx) =>
    ctx.db.insert("dayPlans", {
      seatId,
      localDate: uniq("2026-09"),
      revision: 0,
      drawnCap: 40,
      windowOpen: "17:00Z",
      windowClose: "01:00Z",
      windowBasis: "campaign-default",
      randomSeed: uniq("seed"),
      drawnAt: FIXED_NOW,
      superseded: false,
      expiresAt,
    }),
  );
}

// ---------------------------------------------------------------------------
// 7. Static rule: no .collect(), no .collect().length, no .filter() in
// sweep.ts. Read the source so the rule fails loudly, not silently.
// ---------------------------------------------------------------------------

test("sweep.ts contains no .collect() and no .filter()", () => {
  expect(sweepSource).not.toContain(".collect(");
  expect(sweepSource).not.toContain(".filter(");
});
