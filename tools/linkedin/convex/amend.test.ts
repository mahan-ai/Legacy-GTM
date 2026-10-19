import { convexTest } from "convex-test";
import { describe, expect, test } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import { bodyHash } from "./sequence";

const modules = import.meta.glob("./**/*.ts");
const amend = makeFunctionReference<"mutation">("control:amendStepCasing");


describe("amendStepCasing (bug hunt 2026-10-19 P1)", () => {
  test("refuses a non-human actor before anything else", async () => {
    const t = convexTest(schema, modules);
    await expect(t.mutation(amend, { orderKey: "x", stepId: "m1", text: "A", by: "agent", reason: "r" })).rejects.toThrow(/named human/);
  });
  test("refuses an unknown order", async () => {
    const t = convexTest(schema, modules);
    await expect(t.mutation(amend, { orderKey: "nope", stepId: "m1", text: "A", by: "luka", reason: "r" })).rejects.toThrow(/no enrollment/);
  });
});

// ---------------------------------------------------------------------------
// amendStepText (2026-10-19 b): word-level edits, Luka-approved.
// ---------------------------------------------------------------------------
const amendText = makeFunctionReference<"mutation">("control:amendStepText");
const NOW = Date.UTC(2026, 9, 19, 12, 0, 0);

async function seed(t: ReturnType<typeof convexTest>, enrollment: Record<string, unknown> = {}) {
  return await t.run(async (ctx) => {
    const seatId = await ctx.db.insert("seats", {
      seatId: "seat-1", unipileAccountId: "acc-1", owner: "luka", label: "Test seat", unipileStatus: "running",
      isLocked: false, governState: "active", rampStage: 1, rampStageStartedOn: "2026-10-01", timezone: "Asia/Dubai",
      activeDays: [1, 2, 3, 4, 5], caps: {}, humanReserve: 8, proxyCountry: "GB", fence: 0, attemptsStarted: 0,
      attemptsResolved: 0, healthCheckedAt: NOW, pollState: {}, acceptRate30d: 0, acceptDenominator30d: 0,
      pendingInvites: 0, paused: false, updatedAt: NOW,
    } as any);
    const id = await ctx.db.insert("enrollments", {
      enrollmentId: "camp-1#person-1", orderKey: "order-1", seatId, campaignId: "camp-1", personId: "person-1",
      attioRecordId: "attio-1", state: "connected", stateSince: NOW, updatedAt: NOW, publicIdentifier: "public-1",
      profileUrl: "https://linkedin.com/in/person-1",
      steps: [
        { stepId: "invite", text: "", bodyHash: "h-invite" },
        { stepId: "m1", text: "Hi Stephanie, my cofounder Luka hosts a podcast. My cofounder Luka hosts it weekly.", bodyHash: "h-m1" },
      ],
      noteRequiresHook: false, variantIndex: 0, orderImmutableHash: "sha256-1", orderAcceptedAt: NOW,
      recipientTimezone: "America/New_York", recipientTzSource: "state",
      campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
      attempts: {}, verifyAttempts: 0, ...enrollment,
    } as any);
    return { seatId, id };
  });
}

const ok = {
  orderKey: "order-1",
  stepId: "m1",
  text: "Hi Stephanie, our podcast talks to leasing leaders. Would you join us?",
  by: "luka",
  approval: "yes fix stephanie's m1 to say our podcast",
  reason: "P5",
};

describe("amendStepText (2026-10-19 b)", () => {
  test("refuses a non-human actor", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    await expect(t.mutation(amendText, { ...ok, by: "agent" })).rejects.toThrow(/named human/);
  });
  test("refuses an empty or blank approval", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    await expect(t.mutation(amendText, { ...ok, approval: "" })).rejects.toThrow(/approval/);
    await expect(t.mutation(amendText, { ...ok, approval: "   " })).rejects.toThrow(/approval/);
  });
  test("refuses an unknown order and an unknown step", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    await expect(t.mutation(amendText, { ...ok, orderKey: "nope" })).rejects.toThrow(/no enrollment/);
    await expect(t.mutation(amendText, { ...ok, stepId: "m3" })).rejects.toThrow(/no step/);
  });
  test("refuses once the step has any outbox row", async () => {
    const t = convexTest(schema, modules);
    const { seatId } = await seed(t);
    await t.run((ctx) =>
      ctx.db.insert("outbox", {
        actionKey: "camp-1#person-1#m1", seatId, actionType: "message", stepId: "m1", state: "claimed",
        attemptId: "a-1", fence: 0, claimedAt: NOW, retriesUsed: 0, noRetry: false, attemptHistory: [], bodyHash: "h-m1",
      } as any),
    );
    await expect(t.mutation(amendText, ok)).rejects.toThrow(/outbox row \(claimed\)/);
  });
  test("refuses an ended enrollment (endedAt or a terminal state)", async () => {
    const t1 = convexTest(schema, modules);
    await seed(t1, { endedAt: NOW });
    await expect(t1.mutation(amendText, ok)).rejects.toThrow(/has ended/);
    const t2 = convexTest(schema, modules);
    await seed(t2, { state: "withdrawn" });
    await expect(t2.mutation(amendText, ok)).rejects.toThrow(/has ended/);
  });
  test("refuses an invite note over the preflight limit", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    await expect(t.mutation(amendText, { ...ok, stepId: "invite", text: "x".repeat(400) })).rejects.toThrow(/preflight/);
  });
  test("rewrites the words, recomputes bodyHash, logs one run, leaves other steps alone", async () => {
    const t = convexTest(schema, modules);
    const { id } = await seed(t);
    const r = await t.mutation(amendText, ok);
    expect(r.changed).toBe(true);
    expect(r.bodyHash).toBe(bodyHash(ok.text));
    const after = await t.run(async (ctx) => {
      const e = await ctx.db.get(id);
      const runs = await ctx.db.query("runs").take(10);
      return { e, runs };
    });
    const m1 = after.e!.steps.find((s) => s.stepId === "m1")!;
    expect(m1.text).toBe(ok.text);
    expect(m1.bodyHash).toBe(bodyHash(ok.text));
    expect(after.e!.steps.find((s) => s.stepId === "invite")!.bodyHash).toBe("h-invite");
    expect(after.e!.orderImmutableHash).toBe("sha256-1");
    expect(after.runs.length).toBe(1);
    expect(after.runs[0].kind).toBe("amend");
    expect(after.runs[0].stages[0].flags[0].detail).toContain("approval=\"yes fix stephanie's m1 to say our podcast\"");
    // The same text again is a no-op with no second run.
    const again = await t.mutation(amendText, ok);
    expect(again.changed).toBe(false);
    expect((await t.run((ctx) => ctx.db.query("runs").take(10))).length).toBe(1);
  });
});
