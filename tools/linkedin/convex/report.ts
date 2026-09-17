// STUB — WPU10 owns this file.
//
// WPU10 replaces this with the real roll-up: fold the day's `runs` rows
// (PRD section 3.3's `runs` table, one document per run with a `stages`
// array) into the shape `tools/ingest/report.py`'s `build_report` already
// produces (note 04 §3.8, PRD 10.2), which `GET /report/daily` serves.
// Shipped here as a no-op stub — over the real `runs` table and its real
// `by_startedAt` index, so the index is exercised and downstream code
// typechecks against the final return shape — only because implementing the
// roll-up in this unit would take a file WPU10 owns.
//
// It is an internalMutation rather than an internalQuery so Date.now() is
// legal (a query may not read the wall clock; see the Convex guidelines and
// PRD section 3.10). It performs no writes.
import { v } from "convex/values";
import { internalMutation } from "./_generated/server";

// Bounded read cap for the day's `runs` rows — a `.take()`, never `.collect()`
// (tools/linkedin/convex/_generated/ai/guidelines.md).
export const REPORT_ROW_CAP = 2000;

const DAY_MS = 24 * 60 * 60 * 1000;

// "YYYY-MM-DD" in UTC, one day before `nowMs`.
function yesterdayUtc(nowMs: number): string {
  return new Date(nowMs - DAY_MS).toISOString().slice(0, 10);
}

// The UTC day's [start, end) millisecond bounds for a "YYYY-MM-DD" string.
function utcDayBoundsMs(dateStr: string): { start: number; end: number } {
  const start = Date.parse(`${dateStr}T00:00:00.000Z`);
  return { start, end: start + DAY_MS };
}

// ISO-8601 UTC, seconds precision, trailing Z — matches `tools/ingest/report.py`'s
// `now_iso`.
function isoSeconds(ms: number): string {
  return new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
}

// Matches schema.ts's `runs.stages[]` element exactly (field names and
// optionality) — this is the shape `daily` rolls up from the `runs` table,
// not a shape of its own invention.
const stopRow = v.object({
  id: v.string(),
  reason: v.string(),
  detail: v.optional(v.string()),
});

const stageRow = v.object({
  name: v.string(),
  arrived: v.number(),
  passed: v.number(),
  stops: v.array(stopRow),
  flags: v.array(stopRow),
  seconds: v.number(),
});

export const daily = internalMutation({
  // "YYYY-MM-DD" UTC; defaults to yesterday from Date.now().
  args: { date: v.optional(v.string()) },
  returns: v.object({
    tool: v.string(),
    run_id: v.string(),
    label: v.string(),
    started: v.string(),
    ended: v.string(),
    applied: v.boolean(),
    stages: v.array(stageRow),
    cost: v.any(),
    timings: v.object({ total_seconds: v.number(), by_stage: v.any() }),
    balanced: v.boolean(),
    unbalanced: v.array(v.string()),
    report: v.any(),
  }),
  handler: async (ctx, args) => {
    const date = args.date ?? yesterdayUtc(Date.now());
    const { start, end } = utcDayBoundsMs(date);

    // Exercises the by_startedAt index over a bounded window. Never
    // .collect() — the ledger law's "balanced empty report" stub still owns
    // a real, bounded read of the table it will one day roll up.
    await ctx.db
      .query("runs")
      .withIndex("by_startedAt", (q) => q.gte("startedAt", start).lt("startedAt", end))
      .take(REPORT_ROW_CAP);

    return {
      tool: "linkedin",
      run_id: `${date}-daily`,
      label: "daily",
      started: isoSeconds(start),
      ended: isoSeconds(end),
      applied: false,
      stages: [],
      cost: {},
      timings: { total_seconds: 0, by_stage: {} },
      balanced: true,
      unbalanced: [],
      report: {},
    };
  },
});
