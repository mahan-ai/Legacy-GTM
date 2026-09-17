/// <reference types="vite/client" />
//
// Contract tests for convex/schema.ts — WPU2, unit U1.
//
// What this file proves, one section per numbered acceptance item in the
// unit spec: (1) every table accepts its valid fixture, (2) every table
// rejects a malformed one, (3) every one of the 31 declared indexes answers
// a bounded query through its full prefix, (4) the rolling-window pinning
// rule for an unresolved actionEvents row (round two F4), (5) the seven-read
// all-types day cap needs no fourth index on actionEvents (S26), (6)
// enrollments.by_personId_and_state answers without a scan, (7) an
// orderTombstone blocks an enrollment insert inside the same transaction
// (round two F5), (8) a campaign's send window default/narrow/empty
// behaviour (F5, F9), and (9) exactly six tables carry expiresAt.
//
// Nothing here imports convex/reasons.ts (WPU1 owns it and it may not exist
// yet) or convex/orders.ts (WPU9's file) — reason codes below are inline
// string literals, and the orderTombstone/enrollment interaction is proved
// as a plain transaction, not through orders.create.

import { convexTest } from "convex-test";
import { describe, expect, test } from "vitest";
import schema from "./schema";

const modules = import.meta.glob("./**/*.ts");

const DAY = 86_400_000;

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table, field-for-field valid
// against schema.ts. Every helper takes `overrides` so a test can corrupt or
// omit exactly one field without restating the rest.
// ---------------------------------------------------------------------------

function seatDoc(overrides: Record<string, unknown> = {}) {
  return {
    seatId: "seat-1",
    unipileAccountId: "acc-1",
    owner: "mahan",
    label: "throwaway",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {
      invite: { dayMax: 15, randomisationFloorPct: 80, hardStopDay: 20 },
    },
    humanReserve: 8,
    proxyCountry: "ae",
    fence: 1,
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
    fence: 1,
    ...overrides,
  } as any;
}

function observedInvitationDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    invitedUserId: "user-1",
    firstSeenAt: now,
    sentAt: now,
    lastSeenPendingAt: now,
    coverageAtLastSeen: "full",
    ...overrides,
  } as any;
}

function dayPlanDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    localDate: "2026-09-17",
    revision: 1,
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
    nextDueAt: now,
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

function campaignDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    campaignId: "camp-1",
    name: "Podcast L4",
    channel: "linkedin",
    seatId,
    live: false,
    status: "draft",
    sendWindow: {
      startLocal: "09:00",
      endLocal: "17:00",
      days: [1, 2, 3, 4, 5],
      source: "default",
    },
    steps: [{ stepId: "invite", delayAfterDays: 0 }],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: now,
    updatedBy: "luka",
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

function orderTombstoneDoc(overrides: Record<string, unknown> = {}) {
  return {
    orderKey: "order-1",
    by: "luka",
    reason: "operator_abandoned",
    at: Date.now(),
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
    state: "claimed",
    attemptId: "attempt-1",
    fence: 1,
    claimedAt: now,
    sendingAt: now,
    sentAt: now,
    retriesUsed: 0,
    noRetry: false,
    attemptHistory: [] as unknown[],
    bodyHash: "hash-1",
    ...overrides,
  } as any;
}

function messageDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    chatId: "chat-1",
    messageId: "msg-1",
    isSender: true,
    messageType: "MESSAGE",
    text: "hi",
    sentAt: now,
    source: "ours",
    expiresAt: now + 365 * DAY,
    ...overrides,
  } as any;
}

function webhookReceiptDoc(overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    eventId: "event-1",
    type: "message_received",
    accountId: "acc-1",
    raw: "{}",
    receivedAt: now,
    expiresAt: now + 30 * DAY,
    ...overrides,
  } as any;
}

function decisionDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    at: now,
    actionType: "invite",
    verdict: "allow",
    // Field-for-field with governor.ts's `Decision["snapshot"]` (WPU4) — not
    // a renamed/collapsed projection (review finding: schema.ts's snapshot
    // validator must hold exactly what decide() produces).
    snapshot: {
      dayUsed: 3,
      dayCap: 15,
      weekUsed: 10,
      weekCeiling: 80,
      humanWeekUsed: 0,
      totalUsed: 3,
      totalCap: 15,
      pendingInvites: 0,
      acceptRate: 0.3,
      acceptDenominator: 20,
      windowsAsOf: now,
      rowsCounted: 3,
      seed: "seed-1",
      recipientTzSource: "state",
      dryRun: false,
    },
    expiresAt: now + 90 * DAY,
    ...overrides,
  } as any;
}

function controlDoc(overrides: Record<string, unknown> = {}) {
  return {
    scope: "global",
    paused: false,
    dryRun: true,
    maxActionsPerTick: 1,
    updatedAt: Date.now(),
    ...overrides,
  } as any;
}

function runDoc(overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    runId: "run-1",
    kind: "slot",
    startedAt: now,
    endedAt: now,
    stages: [
      { name: "select", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.05 },
      { name: "govern", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.02 },
      { name: "send", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.4 },
      { name: "record", arrived: 1, passed: 1, stops: [] as unknown[], flags: [] as unknown[], seconds: 0.01 },
    ],
    applied: true,
    balanced: true,
    expiresAt: now + 90 * DAY,
    ...overrides,
  } as any;
}

// ---------------------------------------------------------------------------
// (1) Every one of the fifteen tables accepts its valid fixture.
// ---------------------------------------------------------------------------

describe("valid fixtures — all fifteen tables accept", () => {
  test("seats", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("seats", seatDoc());
    });
  });

  test("actionEvents", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("actionEvents", actionEventDoc(seatId));
    });
  });

  test("observedInvitations", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("observedInvitations", observedInvitationDoc(seatId));
    });
  });

  test("dayPlans", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("dayPlans", dayPlanDoc(seatId));
    });
  });

  test("slots", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      const planId = await ctx.db.insert("dayPlans", dayPlanDoc(seatId));
      await ctx.db.insert("slots", slotDoc(planId, seatId));
    });
  });

  test("enrollments", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("enrollments", enrollmentDoc(seatId));
    });
  });

  test("campaigns", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("campaigns", campaignDoc(seatId));
    });
  });

  test("suppressions", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("suppressions", suppressionDoc());
    });
  });

  test("orderTombstones", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("orderTombstones", orderTombstoneDoc());
    });
  });

  test("outbox", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("outbox", outboxDoc(seatId));
    });
  });

  test("messages", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("messages", messageDoc(seatId));
    });
  });

  test("webhookReceipts", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("webhookReceipts", webhookReceiptDoc());
    });
  });

  test("decisions", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("decisions", decisionDoc(seatId));
    });
  });

  // Invariant I2: one decisions row for EVERY call to decide(), including
  // the ones governor.ts's emptySnapshot produces before the minimum
  // accept-rate denominator is met — acceptRate, seed and recipientTzSource
  // are `null` there, not absent, so the validator must accept `null`, not
  // just `v.number()`/`v.string()`.
  test("decisions: accepts governor.ts's emptySnapshot shape (acceptRate/seed/recipientTzSource null)", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert(
        "decisions",
        decisionDoc(seatId, {
          verdict: "halt",
          reason: "govern:window_unreadable",
          snapshot: {
            dayUsed: 0,
            dayCap: 15,
            weekUsed: 0,
            weekCeiling: 80,
            humanWeekUsed: 0,
            totalUsed: 0,
            totalCap: 15,
            pendingInvites: 0,
            acceptRate: null,
            acceptDenominator: 0,
            windowsAsOf: Date.now(),
            rowsCounted: 0,
            seed: null,
            recipientTzSource: null,
            dryRun: false,
          },
        }),
      );
    });
  });

  test("control", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("control", controlDoc());
    });
  });

  test("runs", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("runs", runDoc());
    });
  });
});

// ---------------------------------------------------------------------------
// (1b) Three fixture shapes named by the WPU2 fixture spec that the single
// minimal-valid-document pass above does not exercise: S1's full seven-action
// -type caps record (every seat carries at most seven cap rows, one per
// actionType — the healthy free lane's own caps document is this shape, not
// the one-entry stub every other fixture uses), a webhookReceipt with
// webhookSeenAt actually SET (the field exists for the lag measurement, note
// 05 §5.5, and an always-absent value in every other fixture never proves the
// validator accepts a populated one), and a decisions row shaped like a real
// governor defer — verdict "defer", a govern: reason and nextEligibleAt all
// present together, which D2's bare "allow" fixture cannot stand in for.
// ---------------------------------------------------------------------------

describe("additional fixture shapes named by the WPU2 spec, not covered by the minimal-valid pass", () => {
  test("seats: caps record populated with all seven action types (S1's shape)", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const id = await ctx.db.insert(
        "seats",
        seatDoc({
          seatId: "mahan-throwaway",
          caps: {
            invite: { dayMax: 16, weekMax: 80, randomisationFloorPct: 80, hardStopDay: 20, hardStopWeek: 100 },
            message: { dayMax: 40, weekMax: 200, randomisationFloorPct: 80, hardStopDay: 50, hardStopWeek: 250 },
            profile_view: { dayMax: 50, randomisationFloorPct: 80, hardStopDay: 60 },
            withdraw: { dayMax: 20, randomisationFloorPct: 80, hardStopDay: 25 },
            poll_relations: { dayMax: 6, randomisationFloorPct: 80, hardStopDay: 8 },
            poll_invites: { dayMax: 6, randomisationFloorPct: 80, hardStopDay: 8 },
            poll_messages: { dayMax: 6, randomisationFloorPct: 80, hardStopDay: 8 },
          },
        }),
      );
      const stored = await ctx.db.get(id);
      expect(Object.keys(stored?.caps ?? {}).sort()).toEqual(
        [
          "invite",
          "message",
          "poll_invites",
          "poll_messages",
          "poll_relations",
          "profile_view",
          "withdraw",
        ].sort(),
      );
      expect(stored?.caps.poll_messages.dayMax).toBe(6);
    });
  });

  test("webhookReceipts: webhookSeenAt is accepted when set, not just when absent (lag measurement, note 05 §5.5)", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const now = Date.now();
      const id = await ctx.db.insert(
        "webhookReceipts",
        webhookReceiptDoc({ webhookSeenAt: now, receivedAt: now - 1000 }),
      );
      const stored = await ctx.db.get(id);
      expect(stored?.webhookSeenAt).toBe(now);
    });
  });

  test("decisions: a real defer shape — verdict, govern: reason, and nextEligibleAt all present together (D1)", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      const id = await ctx.db.insert(
        "decisions",
        decisionDoc(seatId, {
          verdict: "defer",
          reason: "govern:min_gap",
          nextEligibleAt: Date.now() + 90_000,
        }),
      );
      const stored = await ctx.db.get(id);
      expect(stored?.verdict).toBe("defer");
      expect(stored?.reason).toBe("govern:min_gap");
      expect(stored?.nextEligibleAt).toBeGreaterThan(Date.now());
    });
  });
});

// ---------------------------------------------------------------------------
// (2) Every one of the fifteen tables rejects a malformed document. Across
// the fifteen, all four defect kinds appear at least once: wrong union
// literal (seats, enrollments, outbox), missing required field (actionEvents,
// slots, campaigns, orderTombstones, webhookReceipts, runs), wrong scalar
// type (observedInvitations, suppressions, decisions), undeclared extra
// field (dayPlans, messages, control).
// ---------------------------------------------------------------------------

describe("malformed fixtures — all fifteen tables reject", () => {
  test("seats: wrong union literal on governState", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("seats", seatDoc({ governState: "zombie" }));
      }),
    ).rejects.toThrow();
  });

  test("seats: missing required timezone", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const doc = seatDoc() as Record<string, unknown>;
        delete doc.timezone;
        await ctx.db.insert("seats", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("seats: wrong scalar type on fence (a string, not a number)", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("seats", seatDoc({ fence: "1" }));
      }),
    ).rejects.toThrow();
  });

  test("seats: undeclared extra field (leaseEpoch — the fence replaced the lease entirely, 3.4)", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("seats", seatDoc({ leaseEpoch: 1 }));
      }),
    ).rejects.toThrow();
  });

  test("actionEvents: missing required chargeBasis", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        const doc = actionEventDoc(seatId) as Record<string, unknown>;
        delete doc.chargeBasis;
        await ctx.db.insert("actionEvents", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("observedInvitations: wrong scalar type on firstSeenAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert(
          "observedInvitations",
          observedInvitationDoc(seatId, { firstSeenAt: "not-a-number" }),
        );
      }),
    ).rejects.toThrow();
  });

  test("dayPlans: undeclared extra field", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("dayPlans", dayPlanDoc(seatId, { notDeclared: true }));
      }),
    ).rejects.toThrow();
  });

  test("slots: missing required expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        const planId = await ctx.db.insert("dayPlans", dayPlanDoc(seatId));
        const doc = slotDoc(planId, seatId) as Record<string, unknown>;
        delete doc.expiresAt;
        await ctx.db.insert("slots", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("enrollments: wrong union literal on state", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("enrollments", enrollmentDoc(seatId, { state: "bogus" }));
      }),
    ).rejects.toThrow();
  });

  test("campaigns: missing required sendWindow", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        const doc = campaignDoc(seatId) as Record<string, unknown>;
        delete doc.sendWindow;
        await ctx.db.insert("campaigns", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("suppressions: wrong scalar type on localHold", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("suppressions", suppressionDoc({ localHold: "true" }));
      }),
    ).rejects.toThrow();
  });

  test("orderTombstones: missing required reason", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const doc = orderTombstoneDoc() as Record<string, unknown>;
        delete doc.reason;
        await ctx.db.insert("orderTombstones", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("outbox: wrong union literal on state", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("outbox", outboxDoc(seatId, { state: "bogus" }));
      }),
    ).rejects.toThrow();
  });

  test("messages: undeclared extra field", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("messages", messageDoc(seatId, { notDeclared: "nope" }));
      }),
    ).rejects.toThrow();
  });

  test("webhookReceipts: missing required expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const doc = webhookReceiptDoc() as Record<string, unknown>;
        delete doc.expiresAt;
        await ctx.db.insert("webhookReceipts", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("decisions: wrong scalar type inside snapshot", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert(
          "decisions",
          decisionDoc(seatId, {
            snapshot: {
              dayUsed: "three", // wrong scalar type
              dayCap: 15,
              weekUsed: 10,
              weekCeiling: 80,
              humanWeekUsed: 0,
              totalUsed: 3,
              totalCap: 15,
              pendingInvites: 0,
              acceptRate: 0.3,
              acceptDenominator: 20,
              windowsAsOf: Date.now(),
              rowsCounted: 3,
              seed: "seed-1",
              recipientTzSource: "state",
              dryRun: false,
            },
          }),
        );
      }),
    ).rejects.toThrow();
  });

  test("control: undeclared extra field", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("control", controlDoc({ notDeclared: "nope" }));
      }),
    ).rejects.toThrow();
  });

  test("runs: missing required stages", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const doc = runDoc() as Record<string, unknown>;
        delete doc.stages;
        await ctx.db.insert("runs", doc as never);
      }),
    ).rejects.toThrow();
  });

  // The persistence boundary for reasons.ts's closed GOVERN_FLAGS
  // vocabulary: a stage with no `flags` field must not silently accept a
  // decide() output that carries them — the flags would be dropped, not
  // rejected, if this field were optional or missing.
  test("runs: a stage missing flags is rejected", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const doc = runDoc({
          stages: [{ name: "govern", arrived: 1, passed: 1, stops: [], seconds: 0.1 }],
        }) as Record<string, unknown>;
        await ctx.db.insert("runs", doc as never);
      }),
    ).rejects.toThrow();
  });

  test("runs: a stage missing seconds is rejected", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const doc = runDoc({
          stages: [{ name: "govern", arrived: 1, passed: 1, stops: [], flags: [] }],
        }) as Record<string, unknown>;
        await ctx.db.insert("runs", doc as never);
      }),
    ).rejects.toThrow();
  });

  // A flag carries the same {id, reason, detail} shape as a stop
  // (tools/ingest/ledger.py's `flag()`/`to_dict()`, mirrored by report.ts's
  // `stageRow`) — proves a real GOVERN_FLAGS entry round-trips.
  test("runs: a stage with a populated flags array is accepted", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const doc = runDoc({
        stages: [
          {
            name: "govern",
            arrived: 5,
            passed: 5,
            stops: [],
            flags: [{ id: "person-1", reason: "govern:near_day_limit", detail: "12/15" }],
            seconds: 0.08,
          },
        ],
      });
      await ctx.db.insert("runs", doc);
    });
  });
});

// ---------------------------------------------------------------------------
// (2a) observedInvitations: the acceptance-rate cohort and the budget
// denominator are read from the same rows, so both shapes must be valid
// documents (round two F6). O1: accepted, with acceptConfirmedAt set — the
// numerator. O2: withdrawn, with NO acceptConfirmedAt — still a denominator
// row, never removed from it just because it was withdrawn.
// ---------------------------------------------------------------------------

describe("observedInvitations — the accepted and the withdrawn shapes (round two F6)", () => {
  test("O1: accepted, with acceptConfirmedAt and a full-coverage last-seen", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatId, {
          resolvedAt: Date.now(),
          resolution: "accepted",
          resolutionSource: "relations_poll",
          acceptConfirmedAt: Date.now(),
          coverageAtLastSeen: "full",
        }),
      );
    });
  });

  test("O2: withdrawn by the machine, partial coverage, NO acceptConfirmedAt", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      const id = await ctx.db.insert(
        "observedInvitations",
        observedInvitationDoc(seatId, {
          resolvedAt: Date.now(),
          resolution: "withdrawn",
          resolutionSource: "invitations_diff",
          withdrawnBy: "machine",
          coverageAtLastSeen: "partial",
        }),
      );
      const stored = await ctx.db.get(id);
      expect(stored?.acceptConfirmedAt).toBeUndefined(); // stays in the denominator, out of the numerator
    });
  });
});

// ---------------------------------------------------------------------------
// (2b) `connectPhase` is a closed two-member union (S35): "auth_link_sent"
// and "needs_checkpoint" only. A seat "connecting" (provisioning +
// needs_checkpoint + checkpointType + connectIntentExpiresAt) is a valid
// document, and a third literal is refused — proving the axis lives entirely
// on this one field with no seventh governState/unipileStatus member added
// to represent it.
// ---------------------------------------------------------------------------

describe("connectPhase — the closed two-member union (S35)", () => {
  test("a seat mid-checkpoint (provisioning, needs_checkpoint, IN_APP_VALIDATION) is accepted", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert(
        "seats",
        seatDoc({
          seatId: "connecting",
          governState: "provisioning",
          connectPhase: "needs_checkpoint",
          checkpointType: "IN_APP_VALIDATION",
          connectIntentExpiresAt: Date.now() + 300_000,
        }),
      );
    });
  });

  test("a seat mid-auth-link (auth_link_sent) is accepted", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      await ctx.db.insert("seats", seatDoc({ seatId: "connecting-2", connectPhase: "auth_link_sent" }));
    });
  });

  test("a third connectPhase literal is refused — no seventh union member", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("seats", seatDoc({ connectPhase: "connected" }));
      }),
    ).rejects.toThrow();
  });
});

// ---------------------------------------------------------------------------
// (3) Every one of the 31 declared indexes is queried at least once through
// .withIndex with its full declared prefix, each read bounded (.take or
// .unique, never .collect).
// ---------------------------------------------------------------------------

test("31 declared indexes — each answers a bounded query through its full prefix", async () => {
  const t = convexTest(schema, modules);

  const ids = await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", seatDoc());
    const eventId = await ctx.db.insert("actionEvents", actionEventDoc(seatId));
    const invId = await ctx.db.insert("observedInvitations", observedInvitationDoc(seatId));
    const planId = await ctx.db.insert("dayPlans", dayPlanDoc(seatId));
    const slotId = await ctx.db.insert("slots", slotDoc(planId, seatId));
    const enrollmentId = await ctx.db.insert("enrollments", enrollmentDoc(seatId));
    const campaignId = await ctx.db.insert("campaigns", campaignDoc(seatId));
    const suppressionId = await ctx.db.insert("suppressions", suppressionDoc());
    const tombstoneId = await ctx.db.insert("orderTombstones", orderTombstoneDoc());
    const outboxId = await ctx.db.insert("outbox", outboxDoc(seatId));
    const messageId = await ctx.db.insert("messages", messageDoc(seatId));
    const webhookId = await ctx.db.insert("webhookReceipts", webhookReceiptDoc());
    const decisionId = await ctx.db.insert("decisions", decisionDoc(seatId));
    const controlId = await ctx.db.insert("control", controlDoc());
    const runId = await ctx.db.insert("runs", runDoc());
    return {
      seatId,
      eventId,
      invId,
      planId,
      slotId,
      enrollmentId,
      campaignId,
      suppressionId,
      tombstoneId,
      outboxId,
      messageId,
      webhookId,
      decisionId,
      controlId,
      runId,
    };
  });

  await t.run(async (ctx) => {
    // seats — 1 index
    const s = await ctx.db
      .query("seats")
      .withIndex("by_seatId", (q) => q.eq("seatId", "seat-1"))
      .unique();
    expect(s?._id).toBe(ids.seatId);

    // actionEvents — 3 indexes
    const a1 = await ctx.db
      .query("actionEvents")
      .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
        q.eq("seatId", ids.seatId).eq("actionType", "invite").gt("chargeAt", 0),
      )
      .take(10);
    expect(a1.length).toBeGreaterThan(0);

    const a2 = await ctx.db
      .query("actionEvents")
      .withIndex("by_actionKey", (q) => q.eq("actionKey", "camp-1#person-1#invite"))
      .take(10);
    expect(a2.length).toBe(1);

    const a3 = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved").gt("chargeAt", 0))
      .take(10);
    expect(a3.length).toBeGreaterThan(0);

    // observedInvitations — 2 indexes
    const o1 = await ctx.db
      .query("observedInvitations")
      .withIndex("by_seat_and_invitedUserId", (q) =>
        q.eq("seatId", ids.seatId).eq("invitedUserId", "user-1"),
      )
      .unique();
    expect(o1?._id).toBe(ids.invId);

    const o2 = await ctx.db
      .query("observedInvitations")
      .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", ids.seatId).gt("sentAt", 0))
      .take(10);
    expect(o2.length).toBe(1);

    // dayPlans — 2 indexes
    const d1 = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) =>
        q.eq("seatId", ids.seatId).eq("localDate", "2026-09-17").eq("revision", 1),
      )
      .unique();
    expect(d1?._id).toBe(ids.planId);

    const d2 = await ctx.db
      .query("dayPlans")
      .withIndex("by_expiresAt", (q) => q.gt("expiresAt", 0))
      .take(10);
    expect(d2.length).toBeGreaterThan(0);

    // slots — 3 indexes
    const sl1 = await ctx.db
      .query("slots")
      .withIndex("by_plan_and_index", (q) => q.eq("planId", ids.planId).eq("index", 0))
      .unique();
    expect(sl1?._id).toBe(ids.slotId);

    const sl2 = await ctx.db
      .query("slots")
      .withIndex("by_seat_and_state_and_at", (q) =>
        q.eq("seatId", ids.seatId).eq("state", "open").gt("at", 0),
      )
      .take(10);
    expect(sl2.length).toBeGreaterThan(0);

    const sl3 = await ctx.db
      .query("slots")
      .withIndex("by_expiresAt", (q) => q.gt("expiresAt", 0))
      .take(10);
    expect(sl3.length).toBeGreaterThan(0);

    // enrollments — 4 indexes (the one named exception, S19/G6)
    const e1 = await ctx.db
      .query("enrollments")
      .withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", ids.seatId).gte("nextDueAt", 0))
      .take(10);
    expect(e1.length).toBeGreaterThan(0);

    const e2 = await ctx.db
      .query("enrollments")
      .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", "planned").gte("nextDueAt", 0))
      .take(10);
    expect(e2.length).toBeGreaterThan(0);

    const e3 = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", "order-1"))
      .unique();
    expect(e3?._id).toBe(ids.enrollmentId);

    const e4 = await ctx.db
      .query("enrollments")
      .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-1").eq("state", "planned"))
      .unique();
    expect(e4?._id).toBe(ids.enrollmentId);

    // campaigns — 1 index
    const c1 = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", "camp-1"))
      .unique();
    expect(c1?._id).toBe(ids.campaignId);

    // suppressions — 1 index
    const su1 = await ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", "person-1"))
      .unique();
    expect(su1?._id).toBe(ids.suppressionId);

    // orderTombstones — 1 index
    const to1 = await ctx.db
      .query("orderTombstones")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", "order-1"))
      .unique();
    expect(to1?._id).toBe(ids.tombstoneId);

    // outbox — 3 indexes
    const ob1 = await ctx.db
      .query("outbox")
      .withIndex("by_actionKey", (q) => q.eq("actionKey", "camp-1#person-1#invite"))
      .unique();
    expect(ob1?._id).toBe(ids.outboxId);

    const ob2 = await ctx.db
      .query("outbox")
      .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", ids.seatId).gte("sentAt", 0))
      .take(10);
    expect(ob2.length).toBeGreaterThan(0);

    const ob3 = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "claimed").gte("sendingAt", 0))
      .take(10);
    expect(ob3.length).toBeGreaterThan(0);

    // messages — 3 indexes
    const m1 = await ctx.db
      .query("messages")
      .withIndex("by_messageId", (q) => q.eq("messageId", "msg-1"))
      .unique();
    expect(m1?._id).toBe(ids.messageId);

    const m2 = await ctx.db
      .query("messages")
      .withIndex("by_chatId_and_sentAt", (q) => q.eq("chatId", "chat-1").gt("sentAt", 0))
      .take(10);
    expect(m2.length).toBeGreaterThan(0);

    const m3 = await ctx.db
      .query("messages")
      .withIndex("by_expiresAt", (q) => q.gt("expiresAt", 0))
      .take(10);
    expect(m3.length).toBeGreaterThan(0);

    // webhookReceipts — 2 indexes
    const w1 = await ctx.db
      .query("webhookReceipts")
      .withIndex("by_eventId", (q) => q.eq("eventId", "event-1"))
      .unique();
    expect(w1?._id).toBe(ids.webhookId);

    const w2 = await ctx.db
      .query("webhookReceipts")
      .withIndex("by_expiresAt", (q) => q.gt("expiresAt", 0))
      .take(10);
    expect(w2.length).toBeGreaterThan(0);

    // decisions — 2 indexes
    const de1 = await ctx.db
      .query("decisions")
      .withIndex("by_seat_and_at", (q) => q.eq("seatId", ids.seatId).gt("at", 0))
      .take(10);
    expect(de1.length).toBeGreaterThan(0);

    const de2 = await ctx.db
      .query("decisions")
      .withIndex("by_expiresAt", (q) => q.gt("expiresAt", 0))
      .take(10);
    expect(de2.length).toBeGreaterThan(0);

    // control — 1 index
    const co1 = await ctx.db
      .query("control")
      .withIndex("by_scope", (q) => q.eq("scope", "global"))
      .unique();
    expect(co1?._id).toBe(ids.controlId);

    // runs — 2 indexes
    const r1 = await ctx.db
      .query("runs")
      .withIndex("by_startedAt", (q) => q.gt("startedAt", 0))
      .take(10);
    expect(r1.length).toBeGreaterThan(0);

    const r2 = await ctx.db
      .query("runs")
      .withIndex("by_expiresAt", (q) => q.gt("expiresAt", 0))
      .take(10);
    expect(r2.length).toBeGreaterThan(0);
  });
  // Tally: 1 + 3 + 2 + 2 + 3 + 4 + 1 + 1 + 1 + 3 + 3 + 2 + 2 + 1 + 2 = 31.
});

// ---------------------------------------------------------------------------
// (4) The rolling-window pinning rule (round two F4). A rolling-window read
// on by_seat_and_actionType_and_chargeAt misses an unresolved row whose
// chargeAt is old; the union with the unresolved-tail read on
// by_outcome_and_chargeAt (outcome "reserved" and "indeterminate") includes
// it. A row with no resolvedAt is pinned in the window whatever its
// chargeAt.
// ---------------------------------------------------------------------------

test("rolling window misses an old-chargeAt unresolved row; the unresolved-tail read pins it", async () => {
  const t = convexTest(schema, modules);
  const now = Date.now();
  const sevenDays = 7 * DAY;

  const ids = await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", seatDoc());
    // E1: a normal, resolved, in-window row.
    const e1 = await ctx.db.insert(
      "actionEvents",
      actionEventDoc(seatId, {
        chargeAt: now - 1 * DAY,
        resolvedAt: now - 1 * DAY,
        chargeBasis: "provider_timestamp",
        outcome: "sent",
        actionKey: "camp-1#person-1#invite",
      }),
    );
    // E2: chargeAt is 30 days old (outside any 7-day window) but resolvedAt
    // is ABSENT — the pin case round two F4 requires.
    const e2 = await ctx.db.insert(
      "actionEvents",
      actionEventDoc(seatId, {
        chargeAt: now - 30 * DAY,
        outcome: "indeterminate",
        actionKey: "camp-1#person-2#invite",
      }),
    );
    return { seatId, e1, e2 };
  });

  await t.run(async (ctx) => {
    // The plain rolling-window read: seatId + actionType pinned, chargeAt > now - 7d.
    const windowRows = await ctx.db
      .query("actionEvents")
      .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
        q.eq("seatId", ids.seatId).eq("actionType", "invite").gt("chargeAt", now - sevenDays),
      )
      .take(2000);
    const windowIds = new Set(windowRows.map((r) => r._id));
    expect(windowIds.has(ids.e1)).toBe(true);
    expect(windowIds.has(ids.e2)).toBe(false); // MISSES E2 — its chargeAt is 30 days old

    // The unresolved tail: by_outcome_and_chargeAt on "reserved" and "indeterminate".
    const reserved = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved").gt("chargeAt", 0))
      .take(2000);
    const indeterminate = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "indeterminate").gt("chargeAt", 0))
      .take(2000);
    const tailIds = new Set([...reserved, ...indeterminate].map((r) => r._id));

    const unionIds = new Set([...windowIds, ...tailIds]);
    expect(unionIds.has(ids.e2)).toBe(true); // INCLUDES E2 via the unresolved tail
  });
});

// ---------------------------------------------------------------------------
// (5) The all-types day cap is seven bounded per-action-type reads summed,
// never a fourth index on actionEvents (S26). Each of the seven action
// types is read through by_seat_and_actionType_and_chargeAt with actionType
// pinned first — the same one index that serves every per-type cap.
// ---------------------------------------------------------------------------

test("all-types day cap: seven bounded per-action-type reads, one shared index", async () => {
  const t = convexTest(schema, modules);
  const now = Date.now();
  const actionTypes = [
    "invite",
    "message",
    "profile_view",
    "withdraw",
    "poll_relations",
    "poll_invites",
    "poll_messages",
  ];

  const seatId = await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", seatDoc());
    for (const actionType of actionTypes) {
      await ctx.db.insert(
        "actionEvents",
        actionEventDoc(seatId, { actionType, resolvedAt: now, chargeBasis: "observed" }),
      );
    }
    return seatId;
  });

  await t.run(async (ctx) => {
    let total = 0;
    for (const actionType of actionTypes) {
      const rows = await ctx.db
        .query("actionEvents")
        .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
          q.eq("seatId", seatId).eq("actionType", actionType).gt("chargeAt", now - DAY),
        )
        .take(2000);
      total += rows.reduce((sum, r) => sum + r.cost, 0);
    }
    expect(total).toBe(actionTypes.length); // all seven reads succeeded and summed
  });
});

// ---------------------------------------------------------------------------
// (5b) The same seven-read cap, exercised over a mixed batch matching the
// package's own fixture set: E3 outcome "failed" (must NOT count), E4
// source "penalty" cost 5 (must count, at its full cost), E5 actionType
// "poll_relations" (proves the seven-read loop reaches a poll type, not just
// the four write types). PRD §3.3: "failed does not count, dry_run does not
// count, indeterminate does" — the caller filters on outcome, the index
// supplies the bounded per-type rows.
// ---------------------------------------------------------------------------

test("the seven-read cap excludes a failed row and includes a full-cost penalty row (E3/E4/E5)", async () => {
  const t = convexTest(schema, modules);
  const now = Date.now();
  const actionTypes = [
    "invite",
    "message",
    "profile_view",
    "withdraw",
    "poll_relations",
    "poll_invites",
    "poll_messages",
  ];
  const COUNTED_OUTCOMES = new Set(["reserved", "sent", "indeterminate"]);

  const seatId = await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", seatDoc());
    // E3: failed, does not count, even though its chargeAt is in-window.
    await ctx.db.insert(
      "actionEvents",
      actionEventDoc(seatId, {
        actionType: "invite",
        outcome: "failed",
        resolvedAt: now - 1000,
        chargeAt: now - 1000,
        chargeBasis: "observed",
      }),
    );
    // E4: a penalty row, cost 5, source "penalty" — counts at full cost.
    await ctx.db.insert(
      "actionEvents",
      actionEventDoc(seatId, {
        actionType: "invite",
        source: "penalty",
        cost: 5,
        outcome: "sent",
        resolvedAt: now,
        chargeBasis: "observed",
        actionKey: undefined,
      }),
    );
    // E5: a poll_relations row — the seven-read loop must reach poll types too.
    await ctx.db.insert(
      "actionEvents",
      actionEventDoc(seatId, {
        actionType: "poll_relations",
        outcome: "sent",
        resolvedAt: now,
        chargeBasis: "observed",
        actionKey: undefined,
      }),
    );
    return seatId;
  });

  await t.run(async (ctx) => {
    let total = 0;
    for (const actionType of actionTypes) {
      const rows = await ctx.db
        .query("actionEvents")
        .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
          q.eq("seatId", seatId).eq("actionType", actionType).gt("chargeAt", now - DAY),
        )
        .take(2000);
      total += rows
        .filter((r) => COUNTED_OUTCOMES.has(r.outcome))
        .reduce((sum, r) => sum + r.cost, 0);
    }
    // invite: E3 (failed, excluded) + E4 (penalty, cost 5, included) = 5.
    // poll_relations: E5 (sent, cost 1, included) = 1. Total = 6.
    expect(total).toBe(6);
  });
});

// ---------------------------------------------------------------------------
// (6) enrollments answers by_personId_and_state without a scan: two
// enrollments for the same personId in different states, queried by
// (personId, state), returns exactly one.
// ---------------------------------------------------------------------------

test("by_personId_and_state returns exactly one of two same-person rows", async () => {
  const t = convexTest(schema, modules);

  const { plannedId } = await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", seatDoc());
    const plannedId = await ctx.db.insert(
      "enrollments",
      enrollmentDoc(seatId, {
        enrollmentId: "camp-1#person-1",
        campaignId: "camp-1",
        orderKey: "order-1",
        state: "planned",
      }),
    );
    await ctx.db.insert(
      "enrollments",
      enrollmentDoc(seatId, {
        enrollmentId: "camp-2#person-1",
        campaignId: "camp-2",
        orderKey: "order-2",
        state: "connected",
      }),
    );
    return { plannedId };
  });

  await t.run(async (ctx) => {
    const rows = await ctx.db
      .query("enrollments")
      .withIndex("by_personId_and_state", (q) => q.eq("personId", "person-1").eq("state", "planned"))
      .take(10);
    expect(rows.length).toBe(1);
    expect(rows[0]._id).toBe(plannedId);
  });
});

// ---------------------------------------------------------------------------
// (6b) by_seat_and_localDate_and_revision is exercised with MORE than one
// revision on the same (seatId, localDate): P1 at revision 0, P1r1 at
// revision 1, both superseded false. A revision-pinned read returns exactly
// the one asked for, never the other.
// ---------------------------------------------------------------------------

test("by_seat_and_localDate_and_revision distinguishes two revisions of the same day", async () => {
  const t = convexTest(schema, modules);

  const { seatId, p1Id, p1r1Id } = await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", seatDoc());
    const p1Id = await ctx.db.insert(
      "dayPlans",
      dayPlanDoc(seatId, { localDate: "2026-09-18", revision: 0, superseded: false }),
    );
    const p1r1Id = await ctx.db.insert(
      "dayPlans",
      dayPlanDoc(seatId, { localDate: "2026-09-18", revision: 1, superseded: false }),
    );
    return { seatId, p1Id, p1r1Id };
  });

  await t.run(async (ctx) => {
    const rev0 = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) =>
        q.eq("seatId", seatId).eq("localDate", "2026-09-18").eq("revision", 0),
      )
      .unique();
    expect(rev0?._id).toBe(p1Id);

    const rev1 = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) =>
        q.eq("seatId", seatId).eq("localDate", "2026-09-18").eq("revision", 1),
      )
      .unique();
    expect(rev1?._id).toBe(p1r1Id);

    const bothForDate = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) =>
        q.eq("seatId", seatId).eq("localDate", "2026-09-18"),
      )
      .take(10);
    expect(bothForDate.length).toBe(2);
  });
});

// ---------------------------------------------------------------------------
// (6c) Round two's newer union members and object shapes are valid
// documents, not just literals in a comment: outbox "abandoned" (disposition
// needs_human, delivered "unknown", one prior attemptHistory entry) and
// "quarantined"; messages source "unresolved" (F4) and an INVITATION message
// with isSender true; enrollments' quarantine fields plus attributionHold
// (F4's unmatched-outbound-message shape).
// ---------------------------------------------------------------------------

describe("round two's newer union members and object shapes are valid documents", () => {
  test("outbox: state 'abandoned' with disposition, delivered, and one attemptHistory entry", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert(
        "outbox",
        outboxDoc(seatId, {
          state: "abandoned",
          noRetry: true,
          disposition: "needs_human",
          delivered: "unknown",
          releasedAt: Date.now(),
          attemptHistory: [
            {
              attemptId: "attempt-0",
              claimedAt: Date.now() - 1000,
              endedAt: Date.now(),
              endState: "uncertain",
              fence: 0,
            },
          ],
        }),
      );
    });
  });

  test("outbox: state 'quarantined'", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("outbox", outboxDoc(seatId, { state: "quarantined" }));
    });
  });

  test("messages: source 'unresolved' with attributionResolvedAt absent (F4)", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert("messages", messageDoc(seatId, { source: "unresolved" }));
    });
  });

  test("messages: an INVITATION with isSender true is a valid document", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert(
        "messages",
        messageDoc(seatId, { messageType: "INVITATION", isSender: true, source: "ours" }),
      );
    });
  });

  test("enrollments: quarantineState + attributionHold (F4's unmatched-outbound shape)", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      await ctx.db.insert(
        "enrollments",
        enrollmentDoc(seatId, {
          quarantineState: "quarantined",
          quarantineReason: "sequence:restore_quarantine",
          quarantinedAt: Date.now(),
          replyStateAsOf: Date.now() - 60_000,
          attributionHold: { since: Date.now(), reason: "unresolved_outbound", messageId: "m-9" },
        }),
      );
    });
  });
});

// ---------------------------------------------------------------------------
// (7) An orderTombstone for an orderKey with NO enrollment is visible to a
// read of by_orderKey inside the SAME transaction that would then insert the
// enrollment, and that transaction refuses the insert (round two F5). This
// proves the DB-level visibility and ordering only; the actual refusal
// (`sequence:order_cancelled`) belongs to orders.create in WPU9.
// ---------------------------------------------------------------------------

test("an orderTombstone is visible in-transaction and blocks the enrollment insert it precedes", async () => {
  const t = convexTest(schema, modules);
  const orderKey = "order-abandoned-1";

  await t.run(async (ctx) => {
    await ctx.db.insert("orderTombstones", orderTombstoneDoc({ orderKey }));
  });

  await expect(
    t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      const tombstones = await ctx.db
        .query("orderTombstones")
        .withIndex("by_orderKey", (q) => q.eq("orderKey", orderKey))
        .take(1);
      if (tombstones.length > 0) {
        throw new Error("sequence:order_cancelled");
      }
      await ctx.db.insert("enrollments", enrollmentDoc(seatId, { orderKey }));
    }),
  ).rejects.toThrow("sequence:order_cancelled");

  await t.run(async (ctx) => {
    const enrollments = await ctx.db
      .query("enrollments")
      .withIndex("by_orderKey", (q) => q.eq("orderKey", orderKey))
      .take(1);
    expect(enrollments.length).toBe(0); // the refused transaction wrote nothing
  });
});

// ---------------------------------------------------------------------------
// (8) campaigns.sendWindow is the F5 decision in the schema. Blank on the
// tab loads as the explicit default; narrowing some cohorts is accepted; a
// window empty against every recipient zone its own targeting can produce is
// rejected at campaign-definition validation. That last rule is targeting
// logic (PRD §7.5 / WPU4 territory) and does NOT belong in schema.ts — it is
// expressed here as a pure predicate, in the test file only.
// ---------------------------------------------------------------------------

type SendWindow = { startLocal: string; endLocal: string; days: number[] };

function toMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

// A window has zero overlap for a recipient zone at `utcOffsetMinutes` when
// its own local range, translated to UTC, is empty or inverted, or when it
// runs on no days at all.
function hasOverlapForZone(window: SendWindow, utcOffsetMinutes: number): boolean {
  if (window.days.length === 0) return false;
  const startUtc = toMinutes(window.startLocal) - utcOffsetMinutes;
  const endUtc = toMinutes(window.endLocal) - utcOffsetMinutes;
  return endUtc > startUtc;
}

// Reject only when the window is empty against EVERY zone the campaign's own
// targeting can produce (F5, F9) — narrowing some cohorts is fine.
function isWindowEmptyAgainstAllZones(window: SendWindow, targetZoneUtcOffsetsMinutes: number[]): boolean {
  return targetZoneUtcOffsetsMinutes.every((offset) => !hasOverlapForZone(window, offset));
}

describe("campaigns.sendWindow — default, narrowed, and the empty-against-every-zone predicate", () => {
  test("a blank tab window is stored as the explicit 09:00-17:00 Mon-Fri default", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      const id = await ctx.db.insert(
        "campaigns",
        campaignDoc(seatId, {
          campaignId: "camp-default",
          sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        }),
      );
      const stored = await ctx.db.get(id);
      expect(stored?.sendWindow).toEqual({
        startLocal: "09:00",
        endLocal: "17:00",
        days: [1, 2, 3, 4, 5],
        source: "default",
      });
    });
  });

  test("a row that narrows some cohorts is accepted", async () => {
    const t = convexTest(schema, modules);
    await t.run(async (ctx) => {
      const seatId = await ctx.db.insert("seats", seatDoc());
      const id = await ctx.db.insert(
        "campaigns",
        campaignDoc(seatId, {
          campaignId: "camp-narrow",
          sendWindow: { startLocal: "08:00", endLocal: "12:00", days: [1, 3, 5], source: "tab" },
        }),
      );
      const stored = await ctx.db.get(id);
      expect(stored?.sendWindow).toEqual({
        startLocal: "08:00",
        endLocal: "12:00",
        days: [1, 3, 5],
        source: "tab",
      });
    });
  });

  test("predicate: the default window overlaps every US mainland zone it targets", () => {
    const window: SendWindow = { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5] };
    // Eastern (-300), Central (-360), Mountain (-420), Pacific (-480) minutes from UTC.
    const usZones = [-300, -360, -420, -480];
    expect(isWindowEmptyAgainstAllZones(window, usZones)).toBe(false);
  });

  test("predicate: a narrowed window that still overlaps at least one targeted zone is accepted", () => {
    const window: SendWindow = { startLocal: "08:00", endLocal: "12:00", days: [1, 3, 5] };
    const eastern = [-300];
    expect(isWindowEmptyAgainstAllZones(window, eastern)).toBe(false);
  });

  test("predicate: a window with zero width is empty against every zone its targeting can produce", () => {
    const window: SendWindow = { startLocal: "09:00", endLocal: "09:00", days: [1, 2, 3, 4, 5] };
    const usZones = [-300, -360, -420, -480];
    expect(isWindowEmptyAgainstAllZones(window, usZones)).toBe(true); // rejected at campaign-definition validation
  });
});

// ---------------------------------------------------------------------------
// (9) Exactly six tables expose expiresAt + by_expiresAt (messages,
// webhookReceipts, decisions, runs, dayPlans, slots); the eight
// never-swept tables named in PRD §3.3 do not, and adding expiresAt to any
// of them is an undeclared-field validation failure.
// ---------------------------------------------------------------------------

describe("expiry is exhaustive — the eight never-swept tables refuse an expiresAt field", () => {
  test("actionEvents refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("actionEvents", actionEventDoc(seatId, { expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  test("outbox refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("outbox", outboxDoc(seatId, { expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  test("observedInvitations refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert(
          "observedInvitations",
          observedInvitationDoc(seatId, { expiresAt: Date.now() }),
        );
      }),
    ).rejects.toThrow();
  });

  test("enrollments refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("enrollments", enrollmentDoc(seatId, { expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  test("seats refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("seats", seatDoc({ expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  test("campaigns refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        const seatId = await ctx.db.insert("seats", seatDoc());
        await ctx.db.insert("campaigns", campaignDoc(seatId, { expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  test("suppressions refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("suppressions", suppressionDoc({ expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  test("orderTombstones refuses expiresAt", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("orderTombstones", orderTombstoneDoc({ expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });

  // Not one of the PRD §3.3 "eight, named exhaustively" — control is a 2-to-5
  // row config table the PRD never puts on either the six-expiring or the
  // eight-never-swept list. It has no expiresAt field regardless, so the same
  // undeclared-field refusal applies; asserted here for completeness, not
  // because the unit spec requires a ninth case.
  test("control also has no expiresAt field (not named in either PRD §3.3 list; asserted for completeness)", async () => {
    const t = convexTest(schema, modules);
    await expect(
      t.run(async (ctx) => {
        await ctx.db.insert("control", controlDoc({ expiresAt: Date.now() }));
      }),
    ).rejects.toThrow();
  });
});
