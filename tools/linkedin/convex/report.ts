// report.ts — WPU10 unit U1: the day roll-up into build_report's shape.
//
// OWNS: this file and report.test.ts only. Never schema.ts, crons.ts,
// http.ts, reasons.py or reasons.ts (WPU2/other units own those; crons.ts
// already calls `internal.report.daily` on "5 4 * * *" and http.ts's
// `handleReportDaily` already passes `{ date }` from `?date=` and
// JSON-returns the result verbatim — neither file changes here).
//
// GROUND TRUTH: PRD §3.8 (the ledger law restated for a continuous system,
// "half one" and "half two"), `tools/ingest/report.py`'s `build_report`
// (the top-level key order this file reproduces), `tools/ingest/ledger.py`'s
// `Stage.to_dict` (the per-stage {name, arrived, passed, stopped, flags,
// seconds} shape — note the OUTPUT key is `stopped`, never `stops`),
// schema.ts's `runs` table (the INPUT shape this file rolls up FROM, whose
// per-stage stopped-list key is `stops` — a different key by design, not a
// typo: `runs.stages[].stops` is what every writer in this package inserts,
// `stageRow.stopped` below is what `tools/ingest/report.py` has always
// produced and what every downstream consumer of build_report's shape
// expects), and `_generated/ai/guidelines.md`.
//
// WHY A MUTATION, NOT A QUERY. `Date.now()` is read once, here, as `now`,
// and threaded through everything below — never re-read. A query may not
// read the wall clock (see the guidelines); this function performs no
// writes of its own except the single conditional G-step scheduler call
// when the day is unbalanced.
//
// SELF-REFERENCE. `_generated/api.d.ts` does not list a `reconcile` module
// (regenerating it needs a real deployment this package may not reach), so
// the one call this file makes into `reconcile.ts`'s `instrumentation`
// query goes through `makeFunctionReference` by wire name — the same
// convention `ops.ts`, `http.ts`, `events.ts`, `suppression.ts`, `send.ts`
// and `reconcile.ts` itself already use for exactly this reason. It becomes
// `internal.reconcile.instrumentation` the moment the orchestrator
// regenerates `_generated/`; the wire name is identical either way. The
// `Instrumentation` TYPE (as opposed to the function reference) is a plain
// `import type` from `./reconcile` — that is erased at compile time, costs
// nothing at runtime, and is exactly how `send.ts` already imports a VALUE
// (`FRESHNESS_REPLY_MS`) from the same file, so a type-only import is no
// heavier a coupling than the codebase already accepts.
//
// STYLE. Object-form functions, argument and return validators, every read
// through `withIndex` + `.take(CAP)` — no `.filter()`, no `.collect()`
// anywhere in this file — the two-argument `ctx.db.get`/`.delete` forms, no
// `"use node"`, no wall-clock read inside a query (this is a mutation, so
// `Date.now()` is legal; read once, at the top, as `now`).
import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalMutation } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";

import { SEAT_SCAN_CAP } from "./control";
import { localDateKey } from "./timezones";
import { DAY_MS as PACING_DAY_MS, WEEK_MS } from "./pacing";
import type { Instrumentation } from "./reconcile";

// ===========================================================================
// Wire-name references into other units' registered functions (see header).
// ===========================================================================

const INSTRUMENTATION_REF = makeFunctionReference<
  "query",
  { now: number; windowDays?: number; controlledAccepts?: readonly { providerId: string; loggedAcceptAt: number }[] },
  Instrumentation
>("reconcile:instrumentation");

// U2 (alerts.ts) is not this unit's to import — it may land after this file
// (guardrails). Wire name only, gated behind SCHEDULE_DOWNSTREAM exactly
// like send.ts's and attio.ts's own precedent, so tests can turn it off.
type AlertRaiseArgs = { kind: string; at: number; detail: string };
const ALERTS_RAISE_REF = makeFunctionReference<"action", AlertRaiseArgs, null>("alerts:raise");

export const SCHEDULE_DOWNSTREAM = true;

// The `runs.kind` value U2 (alerts.ts) writes for one alert attempt (PRD
// §3.8's Slack table; the unit spec's own naming). One `runs` document per
// alert attempt, `applied: true` iff the Slack post itself succeeded.
export const ALERT_RUN_KIND = "alert";

// ===========================================================================
// Bounded read caps — every one of this file's `.take()` calls names one of
// these, never a bare number, so the budget is auditable in one place.
// ===========================================================================

export const REPORT_ROW_CAP = 2000;
export const ENROLLMENT_QUEUE_SCAN_CAP = 500;
export const ACTION_EVENT_SCAN_CAP = 2000;
export const OUTBOX_STATE_SCAN_CAP = 200;
const NEEDS_HUMAN_OUTBOX_SCAN_CAP = 200;
const NEEDS_HUMAN_ENROLLMENT_SCAN_CAP = 200;
const QUARANTINE_SCAN_CAP = 200;
const OUTBOX_SENT_SCAN_CAP = 500;
const INVITE_ACTIONEVENT_SCAN_CAP = 500;
const BUDGET_ACTIONEVENT_SCAN_CAP = 500;
const DAYPLAN_REVISION_SCAN_CAP = 5;
const MAYBE_SENT_JOIN_CAP = 100;
const OUTBOX_BY_ACTIONKEY_SCAN_CAP = 3;
// Bounded prefix-query cap when resolving a `govern:no_window_today` stop's
// id as a personId (defensive fallback — see resolveNoWindowEnrollment's
// own comment for why the fast path, not this one, resolves it in
// practice). Mirrors reconcile.ts's own `ENROLLMENT_BY_PERSON_SCAN_CAP` (20)
// and detect.ts's (8) — declared locally because detect.ts does not export
// its copy.
const ENROLLMENT_BY_PERSON_SCAN_CAP = 8;
const NO_WINDOW_JOIN_CAP = 200;

const DAY_MS = 24 * 60 * 60 * 1000;

// The seven actionType values pacing.ts's own `ActionType` union names
// (pacing.ts exports the type but not an array of all seven — control.ts
// keeps its own private `STATUS_ACTION_TYPES` copy for the same reason:
// this list is restated here rather than imported from another unit's
// unexported constant).
const ALL_ACTION_TYPES = [
  "invite",
  "message",
  "profile_view",
  "withdraw",
  "poll_relations",
  "poll_invites",
  "poll_messages",
] as const;

const RESIDUAL_RISK_TEXT =
  "unobserved human activity is not measurable; the human reserve is a policy allowance against it, not a guarantee (PRD §2.2 I1, review F7)";

// ===========================================================================
// Date/time helpers (kept from the WPU2 stub — correct as written).
// ===========================================================================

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

// Every rate in this file goes through this one helper (F12): a printed
// string always carries its denominator, and never a percentage.
export function ratio(numerator: number, denominator: number): { numerator: number; denominator: number; printed: string } {
  return { numerator, denominator, printed: `${numerator} of ${denominator}` };
}

function median(samples: readonly number[]): number | null {
  if (samples.length === 0) return null;
  const sorted = [...samples].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
}

// Nearest-rank p95: ceil(0.95 * n) - 1, 0-indexed into the ascending sort.
// `null` when there is nothing to rank.
function p95(samples: readonly number[]): number | null {
  if (samples.length === 0) return null;
  const sorted = [...samples].sort((a, b) => a - b);
  const idx = Math.ceil(0.95 * sorted.length) - 1;
  return sorted[Math.max(0, Math.min(idx, sorted.length - 1))];
}

// ===========================================================================
// B. The two per-stage shapes. `runStageRow` mirrors schema.ts's
// `runs.stages[]` element exactly (INPUT: `stops`). `stageRow` is the
// EXPORTED output shape this function returns, matching
// `tools/ingest/ledger.py`'s `Stage.to_dict()` exactly (OUTPUT: `stopped`).
// Getting this backwards makes every downstream consumer of build_report's
// shape wrong.
// ===========================================================================

const stopRow = v.object({
  id: v.string(),
  reason: v.string(),
  detail: v.optional(v.string()),
});

// INPUT shape — a `runs.stages[]` element, read off a `runs` doc. Declared
// as a validator (not merely a TS type) so the input contract is checkable
// the same way the output contract is.
export const runStageRow = v.object({
  name: v.string(),
  arrived: v.number(),
  passed: v.number(),
  stops: v.array(stopRow),
  flags: v.array(stopRow),
  seconds: v.number(),
});

// OUTPUT shape — the exported, build_report-compatible stage row.
export const stageRow = v.object({
  name: v.string(),
  arrived: v.number(),
  passed: v.number(),
  stopped: v.array(stopRow),
  flags: v.array(stopRow),
  seconds: v.number(),
});

type StopRowT = { id: string; reason: string; detail?: string };
type RunStageRowT = { name: string; arrived: number; passed: number; stops: StopRowT[]; flags: StopRowT[]; seconds: number };
type StageRowT = { name: string; arrived: number; passed: number; stopped: StopRowT[]; flags: StopRowT[]; seconds: number };

const CANONICAL_STAGE_NAMES = ["select", "govern", "send", "record"] as const;

// A mutable fold accumulator, one per stage name, keyed by name — the exact
// name-keyed-dict shape `tools/ingest/ledger.py`'s `Ledger` uses.
class StageFold {
  arrived = 0;
  passed = 0;
  stopped: StopRowT[] = [];
  flags: StopRowT[] = [];
  seconds = 0;

  absorb(row: RunStageRowT): void {
    this.arrived += row.arrived;
    this.passed += row.passed;
    this.stopped.push(...row.stops);
    this.flags.push(...row.flags);
    this.seconds += row.seconds;
  }

  toRow(name: string): StageRowT {
    return {
      name,
      arrived: this.arrived,
      passed: this.passed,
      stopped: this.stopped,
      flags: this.flags,
      seconds: Math.round(this.seconds * 1000) / 1000,
    };
  }
}

function newFoldMap(): Map<string, StageFold> {
  return new Map();
}

function absorbRunStages(target: Map<string, StageFold>, stages: readonly RunStageRowT[]): void {
  for (const stage of stages) {
    let fold = target.get(stage.name);
    if (!fold) {
      fold = new StageFold();
      target.set(stage.name, fold);
    }
    fold.absorb(stage);
  }
}

// Emits the four canonical stages, ALWAYS, in fixed order, even when a day
// has zero runs (D5). `otherStages` carries anything else (events, sequence,
// sweep, ...) with the same shape, never dropped and never merged in.
function splitCanonicalAndOther(target: Map<string, StageFold>): { canonical: StageRowT[]; otherStages: StageRowT[] } {
  const canonical = CANONICAL_STAGE_NAMES.map((name) => (target.get(name) ?? new StageFold()).toRow(name));
  const otherStages: StageRowT[] = [];
  for (const [name, fold] of target) {
    if ((CANONICAL_STAGE_NAMES as readonly string[]).includes(name)) continue;
    otherStages.push(fold.toRow(name));
  }
  return { canonical, otherStages };
}

function stageBalanceLine(row: StageRowT): string | null {
  if (row.arrived === row.passed + row.stopped.length) return null;
  return `${row.name}: arrived ${row.arrived} != passed ${row.passed} + stopped ${row.stopped.length}`;
}

function groupByReason(rows: readonly StopRowT[]): { reason: string; count: number; ids: string[] }[] {
  const byReason = new Map<string, string[]>();
  for (const row of rows) {
    const ids = byReason.get(row.reason);
    if (ids) ids.push(row.id);
    else byReason.set(row.reason, [row.id]);
  }
  return Array.from(byReason, ([reason, ids]) => ({ reason, count: ids.length, ids }));
}

// ===========================================================================
// `govern:no_window_today` cohort resolution. tick.ts writes this stop's id
// as `String(enrollment._id)` (a real `enrollments` document id), so the
// fast, exact path is `ctx.db.normalizeId` + `ctx.db.get` — a format check
// plus a direct id read, no scan at all. The bounded personId-keyed
// prefix-query the unit spec also names (reconcile.ts's
// `findEnrollmentByActionKey`, detect.ts's `findEnrollmentByPersonAndSeat`)
// is kept as a defensive fallback for an id this file cannot recognise as
// an enrollment id — it is not expected to ever fire against tick.ts's own
// output, but a stop's `id` is only ever a bare string by contract, and
// this file does not own tick.ts to assume its convention never changes.
// ===========================================================================

async function resolveNoWindowEnrollment(ctx: MutationCtx, id: string): Promise<Doc<"enrollments"> | null> {
  const asEnrollmentId = ctx.db.normalizeId("enrollments", id);
  if (asEnrollmentId !== null) {
    const row = await ctx.db.get("enrollments", asEnrollmentId);
    if (row !== null) return row;
  }
  // Fallback: treat `id` as a bare personId and prefix-query
  // `by_personId_and_state`, matching the FIRST enrollment on that person —
  // a person carries at most a handful (the 4-active-slices rule) plus a
  // little history, so ENROLLMENT_BY_PERSON_SCAN_CAP is generous.
  const rows = await ctx.db
    .query("enrollments")
    .withIndex("by_personId_and_state", (q) => q.eq("personId", id))
    .take(ENROLLMENT_BY_PERSON_SCAN_CAP);
  return rows[0] ?? null;
}

// ===========================================================================
// The DailyReportBody type (C, E). `report` on the return validator stays
// `v.any()` as the stub already has it — this type is what U3's Python
// mirrors BY KEY NAME, not a validator this file enforces at the boundary.
// ===========================================================================

export type Ratio = { numerator: number; denominator: number; printed: string };

export type SeatBlock = {
  seatId: string;
  label: string;
  owner: string;
  stages: StageRowT[];
  enrollments: {
    due: number;
    sent: number;
    held: { reason: string; count: number; ids: string[] }[];
    late: number;
    oldestLatenessHours: number | null;
  };
  needsHuman: { enrollments: string[]; outbox: string[] };
  blockedOnUncertainAttempt: { attemptId: string; actionKey: string; startedAt: number } | null;
  daysSinceLastWrite: number | null;
  enrollmentsCreated: { count: number; scanTruncated: boolean };
  invitationsSent: number;
  health: {
    unipileStatus: string;
    isLocked: boolean;
    governState: string;
    rampStage: number;
    paused: boolean;
    pendingInvites: number;
    acceptRate30d: number;
    acceptDenominator30d: number;
    haltedReason: string | null;
    healthCheckedAt: number | null;
  };
  budget: {
    drawnCap: number;
    knownConsumption: { day: number; week: number };
    humanReserve: number;
    residualRisk: string;
    rollingBasis: "chargeAt";
  };
};

export type DailyReportBody = {
  date: string;
  source: "engine";
  heartbeat: { generatedAt: string; generatedAtMs: number; dayStartMs: number; dayEndMs: number };
  runs: { total: number; byKind: Record<string, number>; unbalancedRunIds: string[]; truncated: boolean };
  seats: SeatBlock[];
  // REVIEW FIX (2026-09-19): `splitCanonicalAndOther`'s own comment always
  // claimed otherStages (events, sequence, sweep, ...) is "never dropped and
  // never merged in" — but until this fix it was computed, used ONCE to
  // find the "sequence" row for the suppression block below, and then
  // discarded: never persisted here, never balance-checked (see the
  // `unbalanced` loop in `daily`'s handler). Every stop written under a
  // non-canonical stage name (events.ts, sweep.ts, poll.ts's own "sequence"
  // stage) was invisible to both this durable record and the day's own
  // `balanced` verdict. Persisted here, verbatim, matching `stages`' shape.
  otherStages: StageRowT[];
  budget: {
    unresolvedCharges: { eventId: string; seatId: string; actionType: string; reservedAt: number; chargeAt: number; cost: number }[];
  };
  holds: {
    byReason: { reason: string; count: number; ids: string[] }[];
    noWindowToday: { byCohort: { cohort: string; count: number; ids: string[] }[]; unresolved: number };
    recipientTzSourceDefault: number;
  };
  maybeSent: { actionKey: string; seatId: string; state: string; sendingAt: number | null; delivered: string | null }[];
  quarantine: { rows: { actionKey: string; seatId: string; claimedAt: number; reason: string }[]; oldestAgeHours: number | null };
  suppression: {
    rowsHeldSuppressionStale: { count: number; ids: string[] };
    refreshAttempted: number | null;
    refreshed: number | null;
    rejectedStale: number | null;
    failed: number | null;
    unavailable?: string;
  };
  measurement:
    | {
        controlledDetectionLag: {
          n: number;
          recipients: number;
          p50Ms: number | null;
          p95Ms: number | null;
          printed: string;
          source: "controlled_only";
        };
        organicInviteToAccept: { n: number; p50Ms: number | null; p95Ms: number | null; printed: string };
        webhookLoss: Ratio;
        acceptanceCohort: {
          maturedInvitations: number;
          confirmedAccepts: number;
          withdrawals: number;
          immatureExcluded: number;
          printed: string;
        };
        humanInvitations: { observed: number; resolutionUnknown: number };
      }
    | { unavailable: string };
  alerts: {
    raised: { kind: string; rowId: string; at: number; delivered: boolean; alertedAt: number | null }[];
    undelivered: { kind: string; rowId: string; at: number; delivered: boolean; alertedAt: number | null }[];
  };
  truncation: { read: string; cap: number }[];
  notes: string[];
};

// `alert`-kind runId convention, RESOLVED against alerts.ts's actual
// `recordAlert` (2026-09-19; this was an OPEN ISSUE flagged for
// coordination with U2): `` `alert:${kind}:${rowId}:${at}` `` — FOUR
// fixed-position parts, never three. `rowId` itself may contain colons
// (alerts.ts's own `standingAlerts` builds `day_cap_early`'s rowId as
// `` `${seatId}:${dateKey}` ``, e.g. "seat-1:2026-09-19"), so it can never
// be read as "everything after the second colon" — that re-joins the
// trailing `:${at}` timestamp onto rowId (verified: runId
// `alert:seat_disconnected:seat-1:1789732800000` used to parse to rowId
// `"seat-1:1789732800000"`, not `"seat-1"`). Split from BOTH ends instead:
// `kind` is always parts[1], `at` is always the LAST part, and rowId is
// everything in between, rejoined by ":" — correct regardless of how many
// colons rowId itself carries.
function parseAlertRunId(runId: string): { kind: string; rowId: string } {
  const parts = runId.split(":");
  if (parts.length < 4) return { kind: parts[1] ?? "unknown", rowId: runId };
  return { kind: parts[1], rowId: parts.slice(2, -1).join(":") };
}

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
    const now = Date.now();
    const date = args.date ?? yesterdayUtc(now);
    const { start, end } = utcDayBoundsMs(date);

    // ---------------------------------------------------------------------
    // D1-D3. Read the day's runs, bounded. Partition alert-kind runs (no
    // stages, feed the alerts block only) from everything else (folded).
    // ---------------------------------------------------------------------
    const dayRuns = await ctx.db
      .query("runs")
      .withIndex("by_startedAt", (q) => q.gte("startedAt", start).lt("startedAt", end))
      .take(REPORT_ROW_CAP);

    const truncated = dayRuns.length === REPORT_ROW_CAP;
    const alertRuns = dayRuns.filter((r) => r.kind === ALERT_RUN_KIND);
    const nonAlertRuns = dayRuns.filter((r) => r.kind !== ALERT_RUN_KIND);

    // ---------------------------------------------------------------------
    // D4-D5. Fold every non-alert run's stages, day-wide, into the four
    // canonical stages (always emitted, fixed order) plus otherStages.
    // SUMMATION over runs, never set-uniqueness (D4): the same row id can
    // legitimately arrive in several runs of one day.
    // ---------------------------------------------------------------------
    const dayFold = newFoldMap();
    for (const run of nonAlertRuns) {
      absorbRunStages(dayFold, run.stages as unknown as RunStageRowT[]);
    }
    const { canonical: stages, otherStages } = splitCanonicalAndOther(dayFold);

    // ---------------------------------------------------------------------
    // D6-D7. Balance + timings.
    // ---------------------------------------------------------------------
    const unbalanced: string[] = [];
    if (truncated) {
      unbalanced.push("runs.by_startedAt hit its 2000-row cap; the day is truncated");
    }
    for (const row of stages) {
      const line = stageBalanceLine(row);
      if (line) unbalanced.push(line);
    }
    // REVIEW FIX: otherStages (events, sequence, sweep, ...) balance-checked
    // too, never silently exempt from the ledger law just because it isn't
    // one of the four canonical rows.
    for (const row of otherStages) {
      const line = stageBalanceLine(row);
      if (line) unbalanced.push(line);
    }

    const byStage: Record<string, number> = {};
    for (const row of stages) byStage[row.name] = row.seconds;
    const totalSeconds = Math.round(Object.values(byStage).reduce((a, b) => a + b, 0) * 1000) / 1000;

    // ---------------------------------------------------------------------
    // C. `applied` = true iff any non-alert run of the day has
    // `applied === true`.
    // ---------------------------------------------------------------------
    const applied = nonAlertRuns.some((r) => r.applied === true);

    // ---------------------------------------------------------------------
    // E.3. runs block.
    // ---------------------------------------------------------------------
    const byKind: Record<string, number> = {};
    for (const r of dayRuns) byKind[r.kind] = (byKind[r.kind] ?? 0) + 1;
    const unbalancedRunIds = dayRuns.filter((r) => r.balanced === false).map((r) => r.runId);

    // ---------------------------------------------------------------------
    // E.4. Per-seat blocks, and the global accumulators that ride along
    // with the same per-seat reads (holds.byReason is day-wide across ALL
    // stages; recipientTzSourceDefault sums the seat queue pages already
    // read here — no second scan for it).
    // ---------------------------------------------------------------------
    const seatDocs = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP);

    // Global needs_human pages, read ONCE, then partitioned per seat in JS
    // — the indexes (`by_state_and_sendingAt`, `by_state_and_nextDueAt`)
    // carry no seat predicate, so one bounded global read plus an in-memory
    // group-by costs less than re-querying (with the same bound) per seat.
    const needsHumanOutbox = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "needs_human"))
      .take(NEEDS_HUMAN_OUTBOX_SCAN_CAP);
    const needsHumanEnrollments = await ctx.db
      .query("enrollments")
      .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", "needs_human"))
      .take(NEEDS_HUMAN_ENROLLMENT_SCAN_CAP);

    let recipientTzSourceDefault = 0;
    const globalByReason: StopRowT[] = [];

    const seats: SeatBlock[] = [];
    for (const seat of seatDocs) {
      const seatFold = newFoldMap();
      for (const run of nonAlertRuns) {
        if (run.seatId === seat._id) absorbRunStages(seatFold, run.stages as unknown as RunStageRowT[]);
      }
      const { canonical: seatStages } = splitCanonicalAndOther(seatFold);
      for (const row of seatStages) globalByReason.push(...row.stopped);

      const selectRow = seatStages.find((r) => r.name === "select")!;
      const governRow = seatStages.find((r) => r.name === "govern")!;
      const held = groupByReason([...selectRow.stopped, ...governRow.stopped]);

      // Enrollment queue page: due (< end), late (< start), the source for
      // enrollmentsCreated, and this seat's contribution to
      // recipientTzSourceDefault.
      //
      // REVIEW FIX (2026-09-19): `.gte("nextDueAt", 1)` is load-bearing, not
      // decorative. Every terminal enrollment (replied/withdrawn/completed/
      // unsubscribed/...) is patched to `nextDueAt: undefined` (detect.ts,
      // send.ts, control.ts) and `enrollments` is never swept (schema.ts's
      // own "never sweep" list) — those rows live forever. In this index's
      // ascending key order a MISSING field sorts before every number, so
      // a bare `.lt("nextDueAt", end)` range starts at the beginning of the
      // index and reads every terminal row FIRST, before any row that ever
      // had a real `nextDueAt` — the exact idiom tick.ts:507 already uses
      // to exclude them (`.gte("nextDueAt", 1).lte(...)`). Verified with a
      // probe: a `replied` enrollment from 365 days back with `nextDueAt:
      // undefined` matched the old, bound-less query and inflated
      // `enrollments.due`. Left unbound, a history of terminal rows past
      // ENROLLMENT_QUEUE_SCAN_CAP (500) silently crowds out every genuinely
      // due/late/newly-created row this block exists to report.
      const queuePage = await ctx.db
        .query("enrollments")
        .withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", seat._id).gte("nextDueAt", 1).lt("nextDueAt", end))
        .take(ENROLLMENT_QUEUE_SCAN_CAP);
      const lateRows = queuePage.filter((e) => (e.nextDueAt ?? Infinity) < start);
      const oldestLatenessHours =
        lateRows.length === 0
          ? null
          : (now - Math.min(...lateRows.map((e) => e.nextDueAt as number))) / 3_600_000;
      recipientTzSourceDefault += queuePage.filter((e) => e.recipientTzSource === "default").length;

      const sentOutbox = await ctx.db
        .query("outbox")
        .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", seat._id).gte("sentAt", start).lt("sentAt", end))
        .take(OUTBOX_SENT_SCAN_CAP);

      const needsHumanEnrollmentIds = needsHumanEnrollments.filter((e) => e.seatId === seat._id).map((e) => e.enrollmentId);
      const needsHumanOutboxKeys = needsHumanOutbox.filter((o) => o.seatId === seat._id).map((o) => o.actionKey);

      const blockedOnUncertainAttempt =
        seat.activeAttemptState === "uncertain"
          ? {
              attemptId: seat.activeAttemptId ?? "",
              actionKey: seat.activeAttemptActionKey ?? "",
              startedAt: seat.activeAttemptStartedAt ?? 0,
            }
          : null;

      const daysSinceLastWrite = seat.lastWriteAt !== undefined ? (now - seat.lastWriteAt) / 86_400_000 : null;

      const enrollmentsCreated = {
        count: queuePage.filter((e) => e.orderAcceptedAt >= start && e.orderAcceptedAt < end).length,
        scanTruncated: queuePage.length === ENROLLMENT_QUEUE_SCAN_CAP,
      };

      const inviteEvents = await ctx.db
        .query("actionEvents")
        .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
          q.eq("seatId", seat._id).eq("actionType", "invite").gte("chargeAt", start).lt("chargeAt", end),
        )
        .take(INVITE_ACTIONEVENT_SCAN_CAP);
      // PRD §8.3: "the governor bounds invitations sent" — a MACHINE,
      // governor-paced count, deliberately distinct from enrollmentsCreated
      // (dispatch's count). A human invite (actionKey absent by schema
      // convention: "Absent means a human sent it") happened outside the
      // governor entirely and must never inflate this number — that is
      // exactly what the seat's humanReserve budget exists to separate out.
      const invitationsSent = inviteEvents.filter((e) => e.outcome === "sent" && e.actionKey !== undefined).length;

      const health = {
        unipileStatus: seat.unipileStatus,
        isLocked: seat.isLocked,
        governState: seat.governState,
        rampStage: seat.rampStage,
        paused: seat.paused,
        pendingInvites: seat.pendingInvites,
        acceptRate30d: seat.acceptRate30d,
        acceptDenominator30d: seat.acceptDenominator30d,
        haltedReason: seat.haltedReason ?? null,
        healthCheckedAt: seat.healthCheckedAt ?? null,
      };

      // Budget: drawnCap from the latest non-superseded dayPlans row.
      const localDate = localDateKey(now, seat.timezone);
      const revisions = await ctx.db
        .query("dayPlans")
        .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", seat._id).eq("localDate", localDate))
        .order("desc")
        .take(DAYPLAN_REVISION_SCAN_CAP);
      const currentPlan = revisions.find((p) => !p.superseded) ?? null;
      const drawnCap = currentPlan?.drawnCap ?? 0;

      let dayCost = 0;
      let weekCost = 0;
      for (const actionType of ALL_ACTION_TYPES) {
        const dayRows = await ctx.db
          .query("actionEvents")
          .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
            q.eq("seatId", seat._id).eq("actionType", actionType).gte("chargeAt", now - PACING_DAY_MS),
          )
          .take(BUDGET_ACTIONEVENT_SCAN_CAP);
        dayCost += dayRows.reduce((sum, r) => sum + r.cost, 0);
        const weekRows = await ctx.db
          .query("actionEvents")
          .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
            q.eq("seatId", seat._id).eq("actionType", actionType).gte("chargeAt", now - WEEK_MS),
          )
          .take(BUDGET_ACTIONEVENT_SCAN_CAP);
        weekCost += weekRows.reduce((sum, r) => sum + r.cost, 0);
      }

      seats.push({
        seatId: seat.seatId,
        label: seat.label,
        owner: seat.owner,
        stages: seatStages,
        enrollments: {
          due: queuePage.length,
          sent: sentOutbox.length,
          held,
          late: lateRows.length,
          oldestLatenessHours,
        },
        needsHuman: { enrollments: needsHumanEnrollmentIds, outbox: needsHumanOutboxKeys },
        blockedOnUncertainAttempt,
        daysSinceLastWrite,
        enrollmentsCreated,
        invitationsSent,
        health,
        budget: {
          drawnCap,
          knownConsumption: { day: dayCost, week: weekCost },
          humanReserve: seat.humanReserve,
          residualRisk: RESIDUAL_RISK_TEXT,
          rollingBasis: "chargeAt",
        },
      });
    }

    // ---------------------------------------------------------------------
    // E.5. budget.unresolvedCharges — global, listed separately with their
    // reservedAt (F4).
    // ---------------------------------------------------------------------
    const reservedEvents = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved"))
      .take(ACTION_EVENT_SCAN_CAP);
    const unresolvedCharges = reservedEvents.map((e) => ({
      eventId: String(e._id),
      seatId: String(e.seatId),
      actionType: e.actionType,
      reservedAt: e.reservedAt,
      chargeAt: e.chargeAt,
      cost: e.cost,
    }));

    // ---------------------------------------------------------------------
    // E.6. holds.
    // ---------------------------------------------------------------------
    const byReason = groupByReason(globalByReason);

    const governRowGlobal = stages.find((r) => r.name === "govern")!;
    const noWindowStops = governRowGlobal.stopped.filter((s) => s.reason === "govern:no_window_today");
    const byCohort = new Map<string, string[]>();
    let noWindowUnresolved = 0;
    for (let i = 0; i < noWindowStops.length; i++) {
      const stop = noWindowStops[i];
      if (i >= NO_WINDOW_JOIN_CAP) {
        noWindowUnresolved++;
        continue;
      }
      const enrollment = await resolveNoWindowEnrollment(ctx, stop.id);
      if (enrollment === null) {
        noWindowUnresolved++;
        continue;
      }
      const cohort = enrollment.recipientTimezone;
      const ids = byCohort.get(cohort);
      if (ids) ids.push(stop.id);
      else byCohort.set(cohort, [stop.id]);
    }
    const noWindowToday = {
      byCohort: Array.from(byCohort, ([cohort, ids]) => ({ cohort, count: ids.length, ids })),
      unresolved: noWindowUnresolved,
    };

    // ---------------------------------------------------------------------
    // E.7. maybeSent — the day's record:maybe_sent stops (id = the
    // actionEvent's own document id, per send.ts's writeRecordRun) PLUS
    // outbox rows in state "sending".
    // ---------------------------------------------------------------------
    const recordRowGlobal = stages.find((r) => r.name === "record")!;
    const maybeSentStops = recordRowGlobal.stopped.filter((s) => s.reason === "record:maybe_sent");
    const maybeSentByKey = new Map<string, DailyReportBody["maybeSent"][number]>();
    for (let i = 0; i < Math.min(maybeSentStops.length, MAYBE_SENT_JOIN_CAP); i++) {
      const stop = maybeSentStops[i];
      const eventId = ctx.db.normalizeId("actionEvents", stop.id);
      if (eventId === null) continue;
      const event = await ctx.db.get("actionEvents", eventId);
      if (event === null || event.actionKey === undefined) continue;
      const outboxRows = await ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", event.actionKey as string))
        .take(OUTBOX_BY_ACTIONKEY_SCAN_CAP);
      const outboxRow = outboxRows[0];
      maybeSentByKey.set(event.actionKey, {
        actionKey: event.actionKey,
        seatId: String(event.seatId),
        state: outboxRow?.state ?? "unknown",
        sendingAt: outboxRow?.sendingAt ?? null,
        delivered: outboxRow?.delivered ?? null,
      });
    }
    const sendingOutbox = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "sending"))
      .take(OUTBOX_STATE_SCAN_CAP);
    for (const row of sendingOutbox) {
      maybeSentByKey.set(row.actionKey, {
        actionKey: row.actionKey,
        seatId: String(row.seatId),
        state: row.state,
        sendingAt: row.sendingAt ?? null,
        delivered: row.delivered ?? null,
      });
    }
    const maybeSent = Array.from(maybeSentByKey.values());

    // ---------------------------------------------------------------------
    // E.8. quarantine — round two F7.
    // ---------------------------------------------------------------------
    const quarantinedOutbox = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "quarantined"))
      .take(QUARANTINE_SCAN_CAP);
    const quarantineRows = quarantinedOutbox.map((row) => ({
      actionKey: row.actionKey,
      seatId: String(row.seatId),
      claimedAt: row.claimedAt,
      reason: row.reason ?? "unknown",
    }));
    const oldestQuarantineAgeHours =
      quarantineRows.length === 0 ? null : (now - Math.min(...quarantineRows.map((r) => r.claimedAt))) / 3_600_000;

    // ---------------------------------------------------------------------
    // E.9. suppression — round two F1. No durable, time-ordered refresh
    // record exists in suppression.ts or send.ts (confirmed: `suppressions`
    // carries only `by_personId`, and the two refresh outcome fields on the
    // doc, `lastRefreshAttemptAt`/`lastRefreshError`, are neither indexed
    // by time nor counters — a per-day count would need an unbounded scan).
    // So the four counters are `null` with `unavailable`, never a
    // fabricated zero.
    // ---------------------------------------------------------------------
    const sequenceOther = otherStages.find((r) => r.name === "sequence");
    const suppressionStaleStops = (sequenceOther?.stopped ?? []).filter((s) => s.reason === "sequence:suppression_stale");
    const suppression: DailyReportBody["suppression"] = {
      rowsHeldSuppressionStale: { count: suppressionStaleStops.length, ids: suppressionStaleStops.map((s) => s.id) },
      refreshAttempted: null,
      refreshed: null,
      rejectedStale: null,
      failed: null,
      unavailable: "unavailable:no_time_index",
    };

    // ---------------------------------------------------------------------
    // E.10. measurement — never re-derived. reconcile.ts's `instrumentation`
    // already computes this; mapped into three strictly separate blocks
    // plus the acceptance cohort and human-invitations lines.
    // ---------------------------------------------------------------------
    let measurement: DailyReportBody["measurement"];
    try {
      const instrumentation = await ctx.runQuery(INSTRUMENTATION_REF, { now }, { transactionLimits: { documentsRead: 12000 } });
      const detectionLagPrinted = ratio(instrumentation.detectionLag.n, instrumentation.detectionLag.recipients).printed;
      measurement = {
        controlledDetectionLag: {
          n: instrumentation.detectionLag.n,
          recipients: instrumentation.detectionLag.recipients,
          p50Ms: instrumentation.detectionLag.p50,
          p95Ms: p95(instrumentation.detectionLag.samples),
          printed: detectionLagPrinted,
          // No durable source for controlledAccepts exists yet (this file
          // never passes any into INSTRUMENTATION_REF), so n legitimately
          // stays 0 — named here, never silently defaulted from organic
          // samples (E.10's own open issue).
          source: "controlled_only",
        },
        organicInviteToAccept: {
          n: instrumentation.inviteToAcceptOrganic.n,
          p50Ms: instrumentation.inviteToAcceptOrganic.p50,
          p95Ms: p95(instrumentation.inviteToAcceptOrganic.samples),
          // inviteToAcceptOrganic carries no separate denominator of its
          // own (unlike detectionLag's `recipients`) — printed as a bare
          // "n of n" sample count so this block still names its own size,
          // never averaged with or defaulted from detectionLag (F12).
          printed: ratio(instrumentation.inviteToAcceptOrganic.n, instrumentation.inviteToAcceptOrganic.n).printed,
        },
        webhookLoss: ratio(instrumentation.webhookLoss.numerator, instrumentation.webhookLoss.denominator),
        acceptanceCohort: {
          maturedInvitations: instrumentation.acceptCohort.denominator,
          confirmedAccepts: instrumentation.acceptCohort.numerator,
          withdrawals: instrumentation.acceptCohort.withdrawnInDenominator,
          immatureExcluded: instrumentation.acceptCohort.immatureExcluded,
          printed: ratio(instrumentation.acceptCohort.numerator, instrumentation.acceptCohort.denominator).printed,
        },
        // G2: "human invitations observed" and the resolution:unknown count
        // are instrumentation's own withdrawnBy.human and resolutionUnknown
        // fields, reshaped under this name — not re-derived, only renamed.
        humanInvitations: {
          observed: instrumentation.withdrawnBy.human,
          resolutionUnknown: instrumentation.resolutionUnknown,
        },
      };
    } catch {
      measurement = { unavailable: "unavailable:read_limit" };
      unbalanced.push("measurement:unavailable:read_limit — instrumentation query rolled back under its read-limit guard");
    }

    // ---------------------------------------------------------------------
    // E.11. alerts — from the day's kind==="alert" runs (U2's contract).
    // ---------------------------------------------------------------------
    const raised = alertRuns.map((run) => {
      const { kind, rowId } = parseAlertRunId(run.runId);
      const delivered = run.applied === true;
      return { kind, rowId, at: run.startedAt, delivered, alertedAt: delivered ? run.endedAt : null };
    });
    const undelivered = raised.filter((a) => a.alertedAt === null);

    // ---------------------------------------------------------------------
    // E.12 / C. truncation, notes, and the final balanced verdict.
    // ---------------------------------------------------------------------
    const truncation: DailyReportBody["truncation"] = [];
    if (truncated) truncation.push({ read: "runs.by_startedAt", cap: REPORT_ROW_CAP });

    const notes: string[] = [RESIDUAL_RISK_TEXT];
    if (suppression.unavailable) notes.push(suppression.unavailable);
    if ("unavailable" in measurement) notes.push(measurement.unavailable);

    const balanced = unbalanced.length === 0;

    const report: DailyReportBody = {
      date,
      source: "engine",
      heartbeat: { generatedAt: isoSeconds(now), generatedAtMs: now, dayStartMs: start, dayEndMs: end },
      runs: { total: dayRuns.length, byKind, unbalancedRunIds, truncated },
      seats,
      otherStages,
      budget: { unresolvedCharges },
      holds: { byReason, noWindowToday, recipientTzSourceDefault },
      maybeSent,
      quarantine: { rows: quarantineRows, oldestAgeHours: oldestQuarantineAgeHours },
      suppression,
      measurement,
      alerts: { raised, undelivered },
      truncation,
      notes,
    };

    // -----------------------------------------------------------------
    // G. Scheduling — the only write-ish thing this file does. Wire name
    // only; alerts.ts is not imported (U2 owns it, may land after us).
    // -----------------------------------------------------------------
    if (!balanced && SCHEDULE_DOWNSTREAM) {
      await ctx.scheduler.runAfter(0, ALERTS_RAISE_REF, {
        kind: "ledger_unbalanced",
        at: now,
        detail: unbalanced.join("; ").slice(0, 512),
      });
    }

    return {
      tool: "linkedin",
      run_id: `${date}-daily`,
      label: "daily",
      started: isoSeconds(start),
      ended: isoSeconds(end),
      applied,
      stages,
      cost: {},
      timings: { total_seconds: totalSeconds, by_stage: byStage },
      balanced,
      unbalanced,
      report,
    };
  },
});
