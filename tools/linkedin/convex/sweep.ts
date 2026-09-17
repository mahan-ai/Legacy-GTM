// PRD section 3.4's TTL pattern (note 08 §5.5, §9.4): there is no native TTL on
// Convex, so this is the sweep. It deletes ONLY rows past their own `expiresAt`
// on the six tables the schema names (PRD §3.3, S3/G8), and never writes to a
// third party (PRD §3.8, invariant G9) — the Attio mirror repair belongs to
// WPU5's reconciler, not here.
//
// The eight never-swept tables (actionEvents, outbox, observedInvitations,
// enrollments, seats, campaigns, suppressions, orderTombstones) are excluded
// structurally: `sweptTable` is a closed union of exactly the six names below,
// so this file cannot construct a query against any of the eight even by
// mistake.
import { v } from "convex/values";
import { internalMutation } from "./_generated/server";
import { internal } from "./_generated/api";

export const SWEEP_BATCH = 500;

export const SWEPT_TABLES = [
  "messages",
  "webhookReceipts",
  "decisions",
  "runs",
  "dayPlans",
  "slots",
] as const;

export const sweptTable = v.union(
  v.literal("messages"),
  v.literal("webhookReceipts"),
  v.literal("decisions"),
  v.literal("runs"),
  v.literal("dayPlans"),
  v.literal("slots"),
);

export const run = internalMutation({
  args: { table: v.optional(sweptTable) },
  returns: v.object({ deleted: v.number(), continued: v.array(sweptTable) }),
  handler: async (ctx, args) => {
    const now = Date.now(); // a mutation may read the clock (frozen for the whole transaction)
    const tables = args.table ? [args.table] : SWEPT_TABLES;

    let arrived = 0;
    let deleted = 0;
    const continued: Array<(typeof SWEPT_TABLES)[number]> = [];

    for (const t of tables) {
      // Strictly `.lt`, not `.lte`: a row whose expiresAt equals `now` survives
      // this pass.
      const batch = await ctx.db
        .query(t)
        .withIndex("by_expiresAt", (q) => q.lt("expiresAt", now))
        .take(SWEEP_BATCH);

      for (const d of batch) {
        await ctx.db.delete(t, d._id);
      }

      arrived += batch.length;
      deleted += batch.length;

      // A full batch means more expired rows may remain: continue in a FRESH
      // transaction rather than looping here, so one sweep invocation never
      // grows past SWEEP_BATCH deletes on a single table.
      if (batch.length === SWEEP_BATCH) {
        await ctx.scheduler.runAfter(0, internal.sweep.run, { table: t });
        continued.push(t);
      }
    }

    // Every row read this invocation was deleted inside the same transaction:
    // if a delete throws, the whole transaction rolls back, so arrived is
    // always exactly passed and there is no unbalanced case to represent.
    const runId = args.table ? `sweep-${now}-${args.table}` : `sweep-${now}`;
    await ctx.db.insert("runs", {
      runId,
      kind: "sweep",
      startedAt: now,
      endedAt: Date.now(),
      stages: [
        { name: "sweep", arrived, passed: deleted, stops: [], flags: [], seconds: (Date.now() - now) / 1000 },
      ],
      applied: true,
      balanced: true,
      expiresAt: now + 90 * 864e5,
    });

    return { deleted, continued };
  },
});
