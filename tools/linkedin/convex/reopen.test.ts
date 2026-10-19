// reopen.test.ts — control:reopenCancelledInvite (2026-10-19 c). Each refusal,
// the success path, and that the reopened row then behaves like any
// invite_sent row: the tick closes its accept window from the ORIGINAL
// invite date, and an accept (detect.ts provider-id join) leads to m1 due.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { bodyHash } from "./sequence";

const modules = import.meta.glob("./**/*.*s");
const REOPEN = makeFunctionReference<"mutation">("control:reopenCancelledInvite");
const RESOLVE_ACCEPT = makeFunctionReference<"mutation">("detect:resolveAccept");
const RUN_SLOT = makeFunctionReference<
  "mutation",
  { slotId: Id<"slots"> },
  { reserved: boolean; stop: string | null }
>("tick:runSlot");

const DAY = 86_400_000;
const FIXED_NOW = Date.parse("2026-09-15T19:00:00.000Z"); // Tue 15:00 America/New_York
const PERSON = "person-1";
const PROVIDER = "provider-1";
const OLD_M1 = "Craig,\n\nold hook line.\n\nCarroll booked 40% of its tours.\n\nWant me to send a short video?";
const NEW_M1 = "Craig,\n\nnew business-only hook line.\n\nCarroll booked 40% of its tours.\n\nWant me to send a short video?";

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

function seatDoc() {
  return {
    seatId: "seat-1", unipileAccountId: "acc-1", owner: "test", label: "Test seat", unipileStatus: "running",
    isLocked: false, governState: "active", rampStage: 1, rampStageStartedOn: "2026-09-01", timezone: "America/New_York",
    activeDays: [0, 1, 2, 3, 4, 5, 6],
    caps: {
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    },
    humanReserve: 8, proxyCountry: "ae", fence: 0, attemptsStarted: 0, attemptsResolved: 0, pollState: {},
    acceptRate30d: 0, acceptDenominator30d: 0, pendingInvites: 0, paused: false, updatedAt: Date.now(),
  } as any;
}

function campaignDoc(seatId: Id<"seats">) {
  return {
    campaignId: "camp-1", name: "camp-1", channel: "linkedin", seatId, live: true, status: "active",
    sendWindow: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "tab" },
    // The live shape: invite, m1 right after accept, m2 3 business days later.
    steps: [
      { stepId: "invite", delayAfterDays: 0 },
      { stepId: "m1", delayAfterDays: 3 },
      { stepId: "m2", delayAfterDays: 0 },
    ],
    variant: "no-note", noteRequiresHook: false, updatedAt: Date.now(), updatedBy: "test",
  } as any;
}

/** The live JJ/Craig shape: cancelled with sequence:order_cancelled while invite_sent. */
function cancelledDoc(seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    enrollmentId: `camp-1#${PERSON}`, orderKey: "order-1", seatId, campaignId: "camp-1", personId: PERSON,
    attioRecordId: "attio-1", state: "unreachable", stateSince: now - DAY, updatedAt: now - DAY,
    publicIdentifier: "public-1", profileUrl: "https://linkedin.com/in/person-1", providerId: PROVIDER,
    steps: [
      { stepId: "invite", text: "", bodyHash: "811c9dc5" },
      { stepId: "m1", text: OLD_M1, bodyHash: bodyHash(OLD_M1) },
      { stepId: "m2", text: "Craig, one more thing.", bodyHash: "h-m2" },
    ],
    noteRequiresHook: false, variantIndex: 0, orderImmutableHash: "sha256-1", orderAcceptedAt: now - 10 * DAY,
    recipientTimezone: "America/New_York", recipientTzSource: "state",
    campaignWindowAtOrder: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "default" },
    attempts: {}, verifyAttempts: 0,
    invitationId: "inv-1", inviteSentAt: now - 3 * DAY,
    stopReason: "sequence:order_cancelled", terminalOutcome: "unreachable",
    terminalReason: "bug hunt 2026-10-19: sensitive opener", endedAt: now - DAY,
    ...overrides,
  } as any;
}

async function seed(t: T, overrides: Record<string, unknown> = {}) {
  return await t.run(async (ctx) => {
    await ctx.db.insert("control", { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: Date.now() } as any);
    const seatId = await ctx.db.insert("seats", seatDoc());
    await ctx.db.insert("campaigns", campaignDoc(seatId));
    await ctx.db.insert("suppressions", {
      personId: PERSON, state: "clear", reasons: [], observedAt: Date.now(), source: "engine_refresh", localHold: false, updatedAt: Date.now(),
    });
    const id = await ctx.db.insert("enrollments", cancelledDoc(seatId, overrides));
    const inviteSentAt = (overrides.inviteSentAt as number | undefined) ?? Date.now() - 3 * DAY;
    await ctx.db.insert("observedInvitations", {
      seatId, invitedUserId: PROVIDER, firstSeenAt: inviteSentAt, sentAt: inviteSentAt, lastSeenPendingAt: Date.now(),
      actionKey: `camp-1#${PERSON}#invite`, coverageAtLastSeen: "full",
    });
    return { seatId, id };
  });
}

async function seedSlot(t: T, seatId: Id<"seats">): Promise<Id<"slots">> {
  return await t.run(async (ctx) => {
    const now = Date.now();
    const planId = await ctx.db.insert("dayPlans", {
      seatId, localDate: "2026-09-15", revision: 0, drawnCap: 16, windowOpen: "2026-09-15T00:00:00.000Z",
      windowClose: "2026-09-15T23:59:00.000Z", windowBasis: "test", randomSeed: "seed-1", drawnAt: now, superseded: false,
      expiresAt: now + 90 * DAY,
    } as any);
    return await ctx.db.insert("slots", { planId, seatId, index: 0, at: now, state: "open", expiresAt: now + 90 * DAY } as any);
  });
}

const ok = {
  orderKey: "order-1",
  m1Text: NEW_M1,
  by: "luka",
  approval: "Luka 2026-10-19: hooks 5-7 \"all approved\"; reopen: \"Build a reopen command\"",
  reason: "sensitive opener redone",
};

describe("control:reopenCancelledInvite (2026-10-19 c)", () => {
  beforeEach(() => {
    vi.useRealTimers();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(FIXED_NOW);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("refuses a non-human actor, a blank approval and a blank text", async () => {
    const t = newT();
    await seed(t);
    await expect(t.mutation(REOPEN, { ...ok, by: "agent" })).rejects.toThrow(/named human/);
    await expect(t.mutation(REOPEN, { ...ok, approval: "  " })).rejects.toThrow(/approval/);
    await expect(t.mutation(REOPEN, { ...ok, m1Text: "" })).rejects.toThrow(/empty/);
    await expect(t.mutation(REOPEN, { ...ok, orderKey: "nope" })).rejects.toThrow(/no enrollment/);
  });

  test("refuses a row that was never invited", async () => {
    const t = newT();
    await seed(t, { inviteSentAt: undefined, invitationId: undefined, state: "never_sent" });
    await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/never invited/);
  });

  test("refuses a row that is still live", async () => {
    const t = newT();
    await seed(t, { state: "invite_sent", endedAt: undefined, stopReason: undefined, terminalOutcome: undefined });
    await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/has not ended/);
  });

  for (const [state, stopReason] of [
    ["replied", "sequence:replied"],
    ["unsubscribed", "sequence:unsubscribed"],
    ["unreachable", "sequence:do_not_contact"],
    ["withdrawn", "sequence:invite_withdrawn"],
  ] as const) {
    test(`refuses a row that ended ${state} (${stopReason})`, async () => {
      const t = newT();
      await seed(t, { state, stopReason });
      await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/not an operator cancel/);
    });
  }

  test("refuses a row whose accept, reply or withdraw was recorded", async () => {
    const t1 = newT();
    await seed(t1, { acceptDetectedAt: Date.now() - DAY });
    await expect(t1.mutation(REOPEN, ok)).rejects.toThrow(/accepted/);
    const t2 = newT();
    await seed(t2, { replyDetectedAt: Date.now() - DAY });
    await expect(t2.mutation(REOPEN, ok)).rejects.toThrow(/reply/);
    const t3 = newT();
    await seed(t3, { withdrawnAt: Date.now() - DAY });
    await expect(t3.mutation(REOPEN, ok)).rejects.toThrow(/withdrawn/);
  });

  test("refuses when the person has another live enrollment (duplicate-profile rule)", async () => {
    const t = newT();
    const { seatId } = await seed(t);
    await t.run((ctx) =>
      ctx.db.insert("enrollments", cancelledDoc(seatId, {
        enrollmentId: `camp-2#${PERSON}`, orderKey: "order-2", campaignId: "camp-2", state: "planned",
        endedAt: undefined, stopReason: undefined, terminalOutcome: undefined, inviteSentAt: undefined,
      })),
    );
    await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/live enrollment camp-2#person-1/);
  });

  for (const stepId of ["m1", "m2", "withdraw"]) {
    test(`refuses when ${stepId} has an outbox row`, async () => {
      const t = newT();
      const { seatId } = await seed(t);
      await t.run((ctx) =>
        ctx.db.insert("outbox", {
          actionKey: `camp-1#${PERSON}#${stepId}`, seatId, actionType: stepId === "withdraw" ? "withdraw" : "message", stepId,
          state: "released", attemptId: "a-1", fence: 0, claimedAt: Date.now(), retriesUsed: 0, noRetry: false,
          attemptHistory: [], bodyHash: "h",
        } as any),
      );
      await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/outbox row \(released\)/);
    });
  }

  test("refuses when the observed invitation was withdrawn or accepted", async () => {
    for (const patch of [{ resolution: "withdrawn", withdrawnBy: "human" }, { resolution: "accepted", acceptConfirmedAt: Date.now() }]) {
      const t = newT();
      await seed(t);
      await t.run(async (ctx) => {
        const row = await ctx.db.query("observedInvitations").first();
        await ctx.db.patch("observedInvitations", row!._id, { ...patch, resolvedAt: Date.now() } as any);
      });
      await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/no longer pending/);
    }
  });

  test("refuses a suppressed person", async () => {
    const t = newT();
    await seed(t);
    await t.run(async (ctx) => {
      const row = await ctx.db.query("suppressions").first();
      await ctx.db.patch("suppressions", row!._id, { state: "suppressed", reasons: ["do_not_contact"] });
    });
    await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/suppressed/);
  });

  test("reopens to invite_sent with the original inviteSentAt, the new m1 and one run row; refusing a second time", async () => {
    const t = newT();
    const { id } = await seed(t);
    const before = await t.run((ctx) => ctx.db.get("enrollments", id));
    const r = await t.mutation(REOPEN, ok);
    expect(r).toMatchObject({ state: "invite_sent", inviteSentAt: before!.inviteSentAt, oldM1BodyHash: bodyHash(OLD_M1), m1BodyHash: bodyHash(NEW_M1) });
    const after = await t.run(async (ctx) => ({ e: await ctx.db.get("enrollments", id), runs: await ctx.db.query("runs").take(10) }));
    const e = after.e!;
    expect(e.state).toBe("invite_sent");
    expect(e.inviteSentAt).toBe(before!.inviteSentAt);
    expect(e.invitationId).toBe("inv-1");
    expect(e.endedAt).toBeUndefined();
    expect(e.stopReason).toBeUndefined();
    expect(e.terminalOutcome).toBeUndefined();
    expect(e.terminalReason).toBeUndefined();
    expect(e.nextStepId).toBeUndefined();
    expect(e.nextDueAt).toBeUndefined();
    expect(e.orderImmutableHash).toBe("sha256-1");
    expect(e.steps.find((s) => s.stepId === "m1")).toEqual({ stepId: "m1", text: NEW_M1, bodyHash: bodyHash(NEW_M1) });
    expect(e.steps.filter((s) => s.stepId !== "m1")).toEqual(before!.steps.filter((s) => s.stepId !== "m1"));
    expect(after.runs).toHaveLength(1);
    expect(after.runs[0].kind).toBe("reopen");
    expect(after.runs[0].stages[0].flags[0].detail).toContain("Build a reopen command");
    // Live now, so a second reopen is refused.
    await expect(t.mutation(REOPEN, ok)).rejects.toThrow(/has not ended/);
  });

  test("an accept after reopen joins by provider id, connects, and the next tick reserves m1", async () => {
    const t = newT();
    const { seatId, id } = await seed(t);
    await t.mutation(REOPEN, ok);
    const accept = await t.mutation(RESOLVE_ACCEPT, {
      seatId, providerId: PROVIDER, source: "relations_poll", observedAt: Date.now() - 60_000, now: Date.now(),
    });
    expect(accept.wrote).toBe(true);
    expect(accept.enrollmentId).toBe(id);
    const connected = await t.run((ctx) => ctx.db.get("enrollments", id));
    expect(connected!.state).toBe("connected");
    const slotId = await seedSlot(t, seatId);
    const result = await t.mutation(RUN_SLOT, { slotId });
    expect(result.reserved).toBe(true);
    const outbox = await t.run((ctx) => ctx.db.query("outbox").collect());
    expect(outbox.map((o) => o.stepId)).toEqual(["m1"]);
    expect(outbox[0].bodyHash).toBe(bodyHash(NEW_M1));
  });

  test("an invite older than 7 days closes its window from the ORIGINAL invite date after reopen", async () => {
    const t = newT();
    const inviteSentAt = Date.now() - 9 * DAY;
    const { seatId, id } = await seed(t, { inviteSentAt });
    await t.mutation(REOPEN, ok);
    const slotId = await seedSlot(t, seatId);
    await t.mutation(RUN_SLOT, { slotId });
    const row = await t.run((ctx) => ctx.db.get("enrollments", id));
    expect(row!.state).toBe("accept_window_closed");
    expect(row!.inviteSentAt).toBe(inviteSentAt);
    expect(row!.nextStepId).toBe("withdraw");
    expect(row!.withdrawDueAt).toBeGreaterThan(Date.now());
    expect(row!.withdrawDueAt).toBeLessThan(inviteSentAt + 35 * DAY);
  });
});
