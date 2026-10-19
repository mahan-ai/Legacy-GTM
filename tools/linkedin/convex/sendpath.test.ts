/// <reference types="vite/client" />
// sendpath.test.ts — WPU4i, the whole send-path integration suite, one
// owner, one file (decisions.md 2026-09-18 18:07, "Integration owner";
// PRD §5.5/§5.6, §12 F1/F3). Every scenario here starts at a REAL
// `tick.runSlot` reserve that passes the REAL governor, runs the REAL
// `send.run` action (its own jitter, its own inline suppression/reply-state
// refreshes, its own one fetch), and ends in WPU5's REAL `reconcilePass`.
// Only the transport (FakeUnipile over global `fetch`) and the clock
// (vitest fake timers) are controlled. send.ts, tick.ts, reconcile.ts,
// fakeUnipile.ts, sequence.ts, governor.ts, control.ts, seats.ts,
// suppression.ts and unipile.ts are never mocked.
//
// send.test.ts already covers the three gate conditions from decisions.md
// 2026-09-18 18:07 as unit regressions (commit db6603c) by hand-reserving
// the outbox/actionEvents rows and calling beginSend/record/run directly.
// This file is different: every scenario reserves through the real
// `tick:runSlot` (governor included), drives the real `send:run` action end
// to end, and, where the scenario calls for it, drives WPU5's real
// `reconcilePass` afterward. Findings about defects in the modules under
// test are reported, not fixed here — see the result at the end of this
// unit's work.
//
// EXPECTED REDS, THE COMPLETE LIST (review finding "four of the six reds
// fall outside WPU4f's scope, so the suite can never reach green under the
// planned follow-up" — decisions.md 2026-09-18 19:53 names only two).
// `npx vitest run --config tools/linkedin/vitest.config.ts` currently fails
// SEVEN scenarios, every one a real defect in the module under test, never
// a defect in this file, and every one traced to its own root cause below.
// WPU4f (decisions.md 2026-09-18 19:53) covers exactly TWO of the seven —
// the other five need new, currently-unowned work:
//   - (d) "…gate condition 3…"        reconcile.ts: selectAttempts' state
//     filter never selects a resolved row       — WPU4f item 2 (owned)
//   - (f) "…outer catch records…"      same reconcile.ts defect as (d)
//                                               — WPU4f item 2 (owned)
//   - (f) "…should leave a 'record'…"  send.ts: `record` never writes a
//     "record"-stage runs row for ANY outcome    — WPU4f item 1 (owned)
//   - (b1) "…send-stage row carries…"  send.ts: `writeSendRun` always
//     stages a beginSend refusal "send", never the stage its OWN reason
//     belongs to (sequence:reply_state_stale)     — UNOWNED, no WPU4f item
//     covers this; item 1 is `record` writing ITS OWN row, not re-staging
//     beginSend refusals
//   - (c)  "…send-stage row carries…"  the SAME send.ts defect as (b1),
//     on `sequence:copy_invalid`                  — UNOWNED, same gap
//   - (b4) "…send-stage row carries…"  the SAME send.ts defect as (b1)/(c),
//     on `sequence:suppression_stale` (gate condition 1's suppression
//     half, exercised here for the first time)    — UNOWNED, same gap
//   - (d)/second test, "…SELECT-stage row carries…" tick.ts: `writeSlotRun`
//     used to file a seat-in-flight refusal under stage "select" with
//     SEND_STOPS vocabulary (`outbox:seat_attempt_in_flight`) — FIXED by a
//     WPU4f follow-up (review finding "closed-vocabulary drift... the
//     mirror gate test fails"): the check now cites `govern:seat_locked`
//     under the `govern` stage, a code both `reasons.py` and `reasons.ts`
//     already carried for exactly this fact, so no vocabulary edit was
//     needed on either side. Still keyed by the SEAT id, not the
//     slot/enrollment actually refused — tick.ts's own comment there
//     explains why (no enrollment is in scope yet at this point in
//     `runSlot`); that part of the original finding is a design question,
//     not touched by this fix.
// So WPU4f landing exactly as specified leaves FOUR reds, not zero — three
// instances of one send.ts defect (`writeSendRun`'s stage labelling,
// UNOWNED) plus the tick.ts closed-vocabulary defect just above (now
// fixed). This is a scope gap in decisions.md 2026-09-18 19:53 itself (out
// of this file's reach — this unit owns only sendpath.test.ts), reported
// here as an open issue rather than guessed at.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Doc, Id } from "./_generated/dataModel";
import { env } from "./_generated/server";
import { FakeUnipile, type FixtureTable, type FixtureFile } from "./fakeUnipile";
import { reconcilePass, type ReconcileReport } from "./reconcile";
import { REASONS, FLAGS } from "./reasons";
// Side-effect imports only (never referenced by name — every call to these two
// modules goes through makeFunctionReference by wire name, per the unit brief).
// Without this, convex-test's lazy `import.meta.glob` loader has to dynamically
// import them on first use from INSIDE a nested action->mutation call, which
// hangs indefinitely once `vi.useFakeTimers()` has faked `Date` (a Vite
// transform-pipeline interaction, not a send.ts/tick.ts defect) — reported as
// a finding. Importing them statically here, like every other test file in
// this package already does with "./reconcile", makes them resolve from Vite's
// module graph instead, sidestepping the hang entirely.
import "./send";
import "./tick";
// Same reason as send/tick above, now that `driveAttioMirror` calls
// "attio:mirror" directly by wire name: without this, convex-test's lazy
// `import.meta.glob` loader resolves the module late enough that the call
// does not execute synchronously when awaited — observed directly, not
// guessed, as the mirror's own console.log line landing during a LATER
// test's window instead of the one that called it.
import "./attio";
// Same reason again (WPU15d). send.ts used to import poll.ts, which pulled
// poll.ts and alerts.ts into this file's module graph for free; since the
// shared read-and-fold moved to reconcile.ts/detect.ts it no longer does.
// Without these, the `alerts:slack` job attio:mirror schedules on failure
// (driveAttioMirror cancels it) starts, marks itself in progress, then
// stalls on the lazy module load past the cancel, and convex-test raises
// "Unexpected scheduled function state after it finished running:
// canceled" into a later test. Observed directly, not guessed.
import "./poll";
import "./alerts";

const RAW_FIXTURES = import.meta.glob("../fixtures/unipile/fake/*.json", { eager: true }) as unknown as FixtureTable;
const modules = import.meta.glob("./**/*.*s");
function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

// ---------------------------------------------------------------------------
// Wire-name references. `_generated/api.d.ts` has no `tick`/`send`/
// `reconcile` entry (same precedent as send.test.ts/tick.test.ts/
// reconcile.test.ts — see each file's own header comment).
// ---------------------------------------------------------------------------

const RUN_SLOT_REF = makeFunctionReference<
  "mutation",
  { slotId: Id<"slots"> },
  { reserved: boolean; eventId: Id<"actionEvents"> | null; attemptId: string | null; stop: string | null; held: number }
>("tick:runSlot");
const SEND_RUN_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; attemptId: string; fence: number }, null>(
  "send:run",
);
const BEGIN_SEND_REF = makeFunctionReference<
  "mutation",
  { eventId: Id<"actionEvents">; attemptId: string; fence: number },
  { authorized: boolean; reason: string | null; detail: string | null; dryRun: boolean }
>("send:beginSend");
const RECORD_REF = makeFunctionReference<
  "mutation",
  Record<string, unknown>,
  { applied: boolean; mode: "current" | "retired" | "noop"; laneCleared: boolean; enrollmentAdvanced: boolean; stop: string | null }
>("send:record");
// WPU8's mirror (attio.ts), landed in this working tree after this unit's
// own header comment was written — see `driveAttioMirror`'s own doc for
// why this file now calls it directly instead of leaving it to
// convex-test's background auto-fire. Same reference shape as
// attio.test.ts's own `MIRROR_REF` and reconcile.ts's `ATTIO_MIRROR_REF`.
const ATTIO_MIRROR_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents"> }, null>("attio:mirror");

// ---------------------------------------------------------------------------
// THE ONE FIXTURE GAP (see the unit brief). `fixtures/unipile/fake/` has no
// success fixture for `POST /chats/{chat_id}/messages` — adding one would
// break FIXTURE_OWNERSHIP's hard contract in fakeUnipile.ts (errors.test.ts,
// unipile.test.ts). Follow reconcile.test.ts's precedent: FakeUnipile takes
// its table as a constructor argument, so merge one inline synthetic entry.
// ---------------------------------------------------------------------------

const SYNTHETIC: FixtureTable = {
  "wpu4i/send_message_ok.json": {
    status: 201,
    headers: { "content-type": "application/json" },
    body: { object: "MessageSent", message_id: "7506656000000000000" },
    _source:
      "wpu4i-synthetic: fixtures/unipile/fake/ has no POST /chats/{id}/messages success; shape from tools/linkedin/CLAUDE.md's v1 route table and unipile.ts sendMessage's parse (`message_id`)",
  } as FixtureFile,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const T0 = Date.parse("2026-09-18T15:00:00.000Z"); // Friday, 11:00 America/New_York
const MIN = 60_000;
const DAY = 86_400_000;
const UNIPILE_CFG = { baseUrl: "https://fake.unipile.test", apiKey: "test-key", timeoutMs: 5000 };

// ---------------------------------------------------------------------------
// Seed fixtures — house style from send.test.ts/tick.test.ts.
// ---------------------------------------------------------------------------

type SeatSeed = { seatId: Id<"seats">; planId: Id<"dayPlans">; slotIds: Id<"slots">[] };

function seatDoc(seatBusinessId: string, unipileAccountId: string, overrides: Record<string, unknown> = {}) {
  return {
    seatId: seatBusinessId,
    unipileAccountId,
    owner: "test",
    label: "Test seat",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "America/New_York",
    activeDays: [0, 1, 2, 3, 4, 5, 6],
    caps: {
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    },
    humanReserve: 8,
    proxyCountry: "ae",
    fence: 0,
    attemptsStarted: 0,
    attemptsResolved: 0,
    healthCheckedAt: T0,
    pollState: {},
    acceptRate30d: 0,
    acceptDenominator30d: 0,
    pendingInvites: 0,
    paused: false,
    updatedAt: T0,
    ...overrides,
  } as any;
}

function campaignDoc(seatId: unknown, campaignId: string, overrides: Record<string, unknown> = {}) {
  return {
    campaignId,
    name: `Campaign ${campaignId}`,
    channel: "linkedin",
    seatId,
    live: true,
    status: "active",
    sendWindow: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "tab" },
    steps: [
      { stepId: "m1", delayAfterDays: 3 },
      { stepId: "m2", delayAfterDays: 3 },
      { stepId: "m3", delayAfterDays: 4 },
    ],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: T0,
    updatedBy: "test",
    ...overrides,
  } as any;
}

function enrollmentDoc(
  seatId: unknown,
  opts: { campaignId: string; personId: string; providerId: string },
  overrides: Record<string, unknown> = {},
) {
  return {
    enrollmentId: `${opts.campaignId}#${opts.personId}`,
    orderKey: `order-${opts.personId}`,
    seatId,
    campaignId: opts.campaignId,
    personId: opts.personId,
    attioRecordId: `attio-${opts.personId}`,
    state: "planned",
    stateSince: T0,
    updatedAt: T0,
    nextStepId: "invite",
    nextDueAt: T0 - 1000,
    publicIdentifier: `public-${opts.personId}`,
    profileUrl: `https://linkedin.com/in/${opts.personId}`,
    providerId: opts.providerId,
    steps: [{ stepId: "invite", text: "", bodyHash: "hash-invite" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: `sha256-${opts.personId}`,
    orderAcceptedAt: T0 - 2000,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
    campaignWindowAtOrder: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "default" },
    attempts: {},
    verifyAttempts: 0,
    ...overrides,
  } as any;
}

function dayPlanDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    localDate: "2026-09-18",
    revision: 0,
    drawnCap: 16,
    windowOpen: "2026-09-18T00:00:00.000Z",
    windowClose: "2026-09-18T23:59:00.000Z",
    windowBasis: "test",
    randomSeed: "seed-1",
    drawnAt: T0,
    superseded: false,
    expiresAt: T0 + 90 * DAY,
    ...overrides,
  } as any;
}

function slotDoc(planId: unknown, seatId: unknown, index: number, overrides: Record<string, unknown> = {}) {
  return {
    planId,
    seatId,
    index,
    at: T0,
    state: "open",
    expiresAt: T0 + 90 * DAY,
    ...overrides,
  } as any;
}

async function seedControl(t: T, overrides: Record<string, unknown> = {}): Promise<void> {
  await t.run((ctx) =>
    ctx.db.insert("control", { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: T0, ...overrides }),
  );
}

let seatCounter = 0;

async function seedSeat(
  t: T,
  opts: { seatId?: string; unipileAccountId?: string; slots?: number; overrides?: Record<string, unknown> } = {},
): Promise<SeatSeed> {
  seatCounter += 1;
  const seatBusinessId = opts.seatId ?? `seat-${seatCounter}`;
  const unipileAccountId = opts.unipileAccountId ?? `acc-${seatCounter}`;
  const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc(seatBusinessId, unipileAccountId, opts.overrides)));
  const planId: Id<"dayPlans"> = await t.run((ctx) => ctx.db.insert("dayPlans", dayPlanDoc(seatId)));
  const slotCount = opts.slots ?? 1;
  const slotIds: Id<"slots">[] = [];
  for (let i = 0; i < slotCount; i++) {
    const slotId: Id<"slots"> = await t.run((ctx) => ctx.db.insert("slots", slotDoc(planId, seatId, i)));
    slotIds.push(slotId);
  }
  return { seatId, planId, slotIds };
}

async function seedCampaign(
  t: T,
  seatId: Id<"seats">,
  campaignId: string,
  overrides: Record<string, unknown> = {},
): Promise<Id<"campaigns">> {
  return await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId, campaignId, overrides)));
}

async function seedEnrollment(
  t: T,
  seatId: Id<"seats">,
  opts: { campaignId: string; personId: string; providerId: string; overrides?: Record<string, unknown> },
): Promise<Id<"enrollments">> {
  return await t.run((ctx) =>
    ctx.db.insert(
      "enrollments",
      enrollmentDoc(seatId, { campaignId: opts.campaignId, personId: opts.personId, providerId: opts.providerId }, opts.overrides),
    ),
  );
}

async function seedSuppressionClear(t: T, personId: string): Promise<void> {
  await t.run((ctx) =>
    ctx.db.insert("suppressions", {
      personId,
      state: "clear",
      reasons: [],
      observedAt: Date.now(),
      source: "engine_refresh",
      localHold: false,
      updatedAt: Date.now(),
    }),
  );
}

// ---------------------------------------------------------------------------
// The harness
// ---------------------------------------------------------------------------

/** Step 1: the REAL reserve. Returns tick.runSlot's own result plus the fence
 *  read back off the inserted actionEvents row (runSlot does not return it). */
async function reserveOne(
  t: T,
  slotId: Id<"slots">,
): Promise<{
  reserved: boolean;
  stop: string | null;
  held: number;
  eventId: Id<"actionEvents"> | null;
  attemptId: string | null;
  fence: number | null;
}> {
  const result = await t.mutation(RUN_SLOT_REF, { slotId });
  let fence: number | null = null;
  if (result.eventId) {
    const event = await t.run((ctx) => ctx.db.get("actionEvents", result.eventId!));
    fence = event?.fence ?? null;

    // convex-test fires a scheduled job automatically off a REAL background
    // timer the moment `ctx.scheduler.runAfter` inserts it (no
    // `t.finishAllScheduledFunctions` needed — this package's own probing
    // found that out; the unit brief's "the scheduler hop is Convex's, never
    // drained" assumed the older, drain-required behaviour). Left alone, the
    // reserve's own scheduled `send:run` and this file's own explicit
    // `runSend()` call below would BOTH execute against the same
    // {eventId,attemptId,fence} — a real double-fire, not a defect in
    // tick.ts/send.ts. Cancelling the scheduled copy (never draining it,
    // never running it) is the fix that stays true to that sentence: the
    // hop itself is asserted (name + args, right below) and then owned by
    // this harness exactly once.
    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
    const job = scheduled.find(
      (s) => s.name === "send:run" && (s.args[0] as Record<string, unknown> | undefined)?.eventId === result.eventId,
    );
    if (job) {
      expect((job.args[0] as Record<string, unknown>).attemptId).toBe(result.attemptId);
      expect((job.args[0] as Record<string, unknown>).fence).toBe(fence);
      await t.run((ctx) => ctx.scheduler.cancel(job._id));
    }
  }
  return { reserved: result.reserved, stop: result.stop, held: result.held, eventId: result.eventId, attemptId: result.attemptId, fence };
}

/** Step 2-6: the REAL send action. `advanceMs` is the ONE fake-timer advance
 *  that clears send.run's 400-1500 ms jitter; pass a larger value to move the
 *  world on inside the reserve->beginSend gap. Default 2_000. */
async function runSend(t: T, r: { eventId: Id<"actionEvents">; attemptId: string; fence: number }, advanceMs?: number): Promise<void> {
  const p = t.action(SEND_RUN_REF, r);
  await vi.advanceTimersByTimeAsync(advanceMs ?? 2_000);
  await p;
}

/** The five-way read every scenario asserts on, in one pass. */
type PathSnapshot = {
  seat: Doc<"seats">;
  enrollment: Doc<"enrollments"> | null;
  outbox: Doc<"outbox"> | null;
  event: Doc<"actionEvents"> | null;
  runs: Doc<"runs">[];
  scheduled: { name: string; args: Record<string, unknown> }[];
};

async function snapshot(
  t: T,
  ids: { seatId: Id<"seats">; enrollmentId: Id<"enrollments">; actionKey: string; eventId?: Id<"actionEvents"> },
): Promise<PathSnapshot> {
  return await t.run(async (ctx) => {
    const seat = (await ctx.db.get("seats", ids.seatId))!;
    const enrollment = await ctx.db.get("enrollments", ids.enrollmentId);
    const outbox = await ctx.db
      .query("outbox")
      .withIndex("by_actionKey", (q) => q.eq("actionKey", ids.actionKey))
      .unique();
    const event = ids.eventId ? await ctx.db.get("actionEvents", ids.eventId) : null;
    const runs = await ctx.db.query("runs").collect();
    const scheduledRaw = await ctx.db.system.query("_scheduled_functions").collect();
    const scheduled = scheduledRaw.map((s) => ({
      name: s.name,
      args: (Array.isArray(s.args) ? (s.args[0] as Record<string, unknown>) : {}) ?? {},
    }));
    return { seat, enrollment, outbox, event, runs, scheduled };
  });
}

/** tools/CLAUDE.md's law is PER STAGE, not over the union of every stage's
 *  vocabulary: "every stop carries a code from the closed per-stage list in
 *  that tool's reasons.py" — reasons.ts:140-151 keys `REASONS` (and `FLAGS`)
 *  by stage name exactly so a `send`-stage stop can never legally carry a
 *  `sequence:*` or `govern:*` code, even though those codes are valid
 *  SOMEWHERE in the union. Checking the union instead of `REASONS[stage.name]`
 *  would let a stage emit another stage's vocabulary and still read as
 *  lawful — reported in this unit's own findings as exactly that: it was
 *  hiding `send`-stage rows carrying `sequence:reply_state_stale` (scenario
 *  b1) and `sequence:copy_invalid` (scenario c), neither of which
 *  `SEND_STOPS` admits. Asserted in EVERY scenario: for every row and every
 *  stage, arrived === passed + stops.length, and every stop.reason /
 *  flag.reason is a member of THAT STAGE's own closed list. Fails with
 *  runId + stage name + offending reason. */
const REASONS_BY_STAGE: Readonly<Record<string, ReadonlySet<string>>> = Object.fromEntries(
  Object.entries(REASONS).map(([stage, list]) => [stage, new Set<string>(list)]),
);
const FLAGS_BY_STAGE: Readonly<Record<string, ReadonlySet<string>>> = Object.fromEntries(
  Object.entries(FLAGS).map(([stage, list]) => [stage, new Set<string>(list)]),
);

function assertLedgerBalanced(runs: Doc<"runs">[]): void {
  for (const run of runs) {
    for (const stage of run.stages) {
      expect(
        stage.arrived,
        `run ${run.runId} stage ${stage.name}: arrived (${stage.arrived}) !== passed (${stage.passed}) + stops (${stage.stops.length})`,
      ).toBe(stage.passed + stage.stops.length);
      const closedStops = REASONS_BY_STAGE[stage.name] ?? new Set<string>();
      for (const stop of stage.stops) {
        expect(
          closedStops.has(stop.reason),
          `run ${run.runId} stage "${stage.name}": stop reason "${stop.reason}" is not in stage "${stage.name}"'s own closed list (tools/CLAUDE.md's per-stage law)`,
        ).toBe(true);
      }
      const closedFlags = FLAGS_BY_STAGE[stage.name] ?? new Set<string>();
      for (const flag of stage.flags) {
        expect(
          closedFlags.has(flag.reason),
          `run ${run.runId} stage "${stage.name}": flag reason "${flag.reason}" is not in stage "${stage.name}"'s own closed list (tools/CLAUDE.md's per-stage law)`,
        ).toBe(true);
      }
    }
  }
}

/** WPU5, driven exactly as reconcile.test.ts drives it. */
function driveReconcile(t: T, overrides: Partial<Parameters<typeof reconcilePass>[1]> = {}): Promise<ReconcileReport> {
  return t.action((ctx) =>
    reconcilePass(ctx, {
      now: Date.now(),
      horizonMs: 30 * MIN,
      unipile: UNIPILE_CFG,
      scheduleMirrors: false,
      ...overrides,
    }),
  );
}

/**
 * FIXED (review finding "attio:mirror runs and fails on every successful
 * send, and nothing asserts it"). `attio.ts` (WPU8) is now in the tree —
 * landed by a parallel package after this unit's own header comments (and
 * send.ts's own, predating WPU8) were written assuming it did not exist.
 * `send.record` schedules `attio:mirror` the moment it applies a "sent"
 * outcome (send.ts:912); left alone, convex-test fires that job on a REAL
 * background `setTimeout` immune to this file's fake clock, landing
 * whenever real wall-clock time lets it — often during a LATER, unrelated
 * test's window (see `noNetworkLeaked`'s own comment for the empirical
 * proof and the flakiness that caused). This drives the SAME real
 * `attio:mirror` action deterministically instead: cancel the scheduled
 * copy (same pattern `reserveOne` already uses for the redundant scheduled
 * `send:run`), then call it directly, inside this test, under this test's
 * own fake clock and its own `installFetchStub`.
 *
 * `runMirror`'s first read (`queryRecords("campaign_enrollments", …)`,
 * attio.ts ~810) always fails here: it calls `globalThis.fetch` for
 * `api.attio.com`, which `installFetchStub` refuses exactly as it would
 * refuse any other cross-host leak (see that stub's own comment) — never
 * a mock of `attio.ts` itself, only the same one shared transport stub
 * every scenario in this file already goes through. `attio.ts`'s own
 * `queryRecords`/`attioFetch` already convert a thrown fetch into an
 * `{ok:false, status:undefined}` result, so the mirror's own `fail()`
 * path runs for real and logs `{at:"attio.mirror", outcome:"failed",
 * code:"enrollment_query_network", …}` via `console.log`.
 *
 * THE CAPTURE MECHANISM. `console` is one of convex-test's own isolated
 * globals (`PATCHABLE_GLOBALS`, convex-test/dist/index.js) — handler code
 * reads it through a getter/setter pair, and that same file's own comment
 * warns that `vi.spyOn`/`vi.stubGlobal` on the EXISTING object's property
 * "bypasses them", i.e. a handler still sees the real, unpatched
 * `console.log` (confirmed directly: a `vi.spyOn(console, "log")` here
 * intercepted nothing — the mirror's raw JSON still printed to real
 * stdout). The documented workaround is what this does instead: assign a
 * whole REPLACEMENT OBJECT to `globalThis.console`, which does trigger the
 * setter and is what the handler actually sees, then restore the original
 * object afterward — never leaked to any other test.
 *
 * On failure the mirror also schedules `alerts:slack` (attio.ts:805,
 * `SCHEDULE_DOWNSTREAM`), which has no module yet; that scheduled copy is
 * cancelled the same way, before it can background-fire "Could not find
 * module for: alerts" into some later, unrelated test.
 *
 * Returns whether a job was actually found+cancelled (proving
 * `send.record` really scheduled it, the one thing the old code checked)
 * and the mirror's own parsed log line (or `null` if it logged nothing
 * parseable) so the caller can assert on the real outcome.
 */
async function driveAttioMirror(t: T, eventId: Id<"actionEvents">): Promise<{ scheduled: boolean; log: Record<string, unknown> | null }> {
  const before = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  const mirrorJob = before.find(
    (s) => s.name === "attio:mirror" && (s.args[0] as Record<string, unknown> | undefined)?.eventId === eventId,
  );
  const scheduled = mirrorJob !== undefined;
  if (mirrorJob) await t.run((ctx) => ctx.scheduler.cancel(mirrorJob._id));

  const originalConsole = globalThis.console;
  const captured: unknown[] = [];
  globalThis.console = { ...originalConsole, log: (...args: unknown[]) => captured.push(args[0]) } as Console;
  try {
    await t.action(ATTIO_MIRROR_REF, { eventId });
  } finally {
    globalThis.console = originalConsole;
  }

  const after = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
  const alertJob = after.find((s) => s.name === "alerts:slack");
  if (alertJob) await t.run((ctx) => ctx.scheduler.cancel(alertJob._id));

  const log = captured
    .filter((arg): arg is string => typeof arg === "string")
    .map((arg) => {
      try {
        return JSON.parse(arg) as Record<string, unknown>;
      } catch {
        return null;
      }
    })
    .find((parsed): parsed is Record<string, unknown> => parsed !== null && parsed.at === "attio.mirror");

  return { scheduled, log: log ?? null };
}

/** Standing FakeUnipile routes shared by every scenario. Registration order IS
 * match order and FakeUnipile matches with url.includes / RegExp.test, so the
 * chat-messages route MUST be registered before the bare /chats route. */
function armBaseRoutes(fake: FakeUnipile): void {
  fake.on("GET", /\/api\/v1\/chats\/[^/]+\/messages/, "chat_messages_page.json");
  // FakeUnipile's constructor and `resolveFixture` both key by BASENAME
  // (`basenameOf()` strips any directory prefix) — the "wpu4i/" folder on
  // the SYNTHETIC entry above is provenance-only, matching its own key;
  // `.on()` must be armed with the same basename the constructor filed it
  // under, or `resolveFixture` throws "no fixture loaded".
  fake.on("POST", /\/api\/v1\/chats\/[^/]+\/messages/, "send_message_ok.json");
  fake.on("GET", "/api/v1/chats", "chats_list.json");
  fake.on("GET", "/api/v1/accounts/", "account_get.json");
  fake.on("GET", "/api/v1/users/invite/sent", "invitations_sent_page_after.json");
  fake.on("GET", "/api/v1/users/relations", "relations_page.json");
  fake.on("POST", "/api/v1/users/invite", "invite_ok_no_note.json");
  // Third rung of reconcile's invite waterfall (verifyInvite: sent-invitations
  // page, then relations, then a direct profile fetch — reconcile.ts's own
  // comment cites PRD §5.5's exact waterfall). Registered LAST and scoped to
  // exclude "relations"/"invite" so it never shadows the two routes above —
  // registration order is match order (FakeUnipile matches by array position,
  // first hit wins), so a call that already matches "/api/v1/users/relations"
  // or the invite routes above is served by THOSE, never reaching this one.
  // No scenario in this file currently drives reconcile far enough to reach
  // this rung (every scenario that calls driveReconcile is blocked earlier by
  // the documented reconcile.selectAttempts state-filter finding — see
  // scenarios (d) and (f)), but arming it here is what keeps a future
  // regression from failing on "no route or fixture armed" instead of on the
  // actual assertion, which is the whole reason this fixture is on the
  // required list at all.
  fake.on("GET", /\/api\/v1\/users\/(?!relations\b|invite\b)[^/?]+/, "profile_recipient_a.json");
}

/**
 * FIXED (review finding "noNetworkLeaked is structurally incapable of
 * failing"). The old body checked only `fake.calls`, which
 * `FakeUnipile.fetch` populates — and `installFetchStub` below only ever
 * calls `unipile.fetch` for a URL that ALREADY matched `fake.unipile.test`
 * (fakeUnipile.ts:348). A stray call to any other host was refused by
 * `installFetchStub` itself and never reached `fake.calls`, which is why
 * that assertion was structurally unable to fail — it proved nothing about
 * a genuine leak, yet was still called at every call site as if it did.
 *
 * The straightforward fix — check `fetchAttemptUrls` (below), which
 * `installFetchStub` populates for EVERY call, Unipile or not, before it
 * decides whether to route or refuse — was tried once before and reverted:
 * a "sent" outcome schedules `attio:mirror` on a REAL `setTimeout` immune
 * to this file's fake clock, and that job's own `queryRecords` call to
 * `api.attio.com` (attio.ts ~810) landed, confirmed empirically, in a
 * LATER, unrelated test's window — nondeterministic on exactly which
 * scenario ate the stray call.
 *
 * The actual fix is the root cause, not this function: every scenario that
 * reaches a "sent" outcome now drives its own `attio:mirror` job itself,
 * deterministically, via `driveAttioMirror` below — cancelling the
 * scheduled copy the same way `reserveOne` already cancels the redundant
 * scheduled `send:run` — so no attio:mirror job is ever left for
 * convex-test's background real timer to fire into a later test. With that
 * source of cross-test contamination gone, checking the wider
 * `fetchAttemptUrls` (every attempt, Unipile or not) is safe: it allows the
 * two hosts this package legitimately calls — `fake.unipile.test` (this
 * file's own FakeUnipile) and `api.attio.com` (WPU8's mirror, driven and
 * asserted on deliberately by `driveAttioMirror`, never silently) — and
 * fails on anything else, which is what an actual leak would be.
 */
function noNetworkLeaked(): void {
  const leaked = fetchAttemptUrls.filter(
    (url) => !url.startsWith("https://fake.unipile.test/") && !url.startsWith("https://api.attio.com/"),
  );
  expect(leaked, `unexpected non-Unipile, non-Attio fetch(es): ${JSON.stringify(leaked)}`).toEqual([]);
}

async function actionKeyOf(t: T, enrollmentId: Id<"enrollments">, stepId: string): Promise<string> {
  const enrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
  return `${enrollment!.campaignId}#${enrollment!.personId}#${stepId}`;
}

let fake: FakeUnipile;

/** Every URL the stubbed global `fetch` ever received, Unipile-bound or not
 *  (reset each test in `beforeEach`) — see `noNetworkLeaked`'s own comment
 *  for why this exists and what it fixes. Populated by `installFetchStub`
 *  BEFORE it decides whether to route to `unipile.fetch` or refuse. */
let fetchAttemptUrls: string[];

/**
 * `attio.ts` (WPU8) now exists in this working tree — landed by a parallel
 * package after this unit's own header comments (and send.ts's own,
 * predating WPU8) were written assuming it did not. A "sent" outcome
 * schedules `attio:mirror`; convex-test fires a scheduled function on a REAL
 * `setTimeout` (captured before any test's `vi.useFakeTimers()`, so it is
 * immune to this file's fake clock and lands whenever real wall-clock time
 * lets it — often during a LATER test's window, not the one that scheduled
 * it). Draining the scheduler is the guardrailed-against fix (`send.record`
 * also schedules `alerts:slack`, which does not exist yet, and draining
 * throws); this wrapper is the one available instead: every genuine Unipile
 * call goes to THIS test's own `FakeUnipile` instance exactly as armed,
 * while a straggling non-Unipile call (attio.ts's own fetch to
 * `api.attio.com`, reaching the SAME stubbed global `fetch` this file
 * installs) is refused immediately, before it can steal a one-shot
 * `enqueue()`d fixture meant for THIS test's own next real call — the
 * concrete failure mode this finding reports below. It is never a mock of
 * send.ts/tick.ts/reconcile.ts/fakeUnipile.ts/sequence.ts/governor.ts/
 * control.ts/seats.ts/suppression.ts/unipile.ts, and it never changes what
 * a Unipile call gets served.
 */
function installFetchStub(unipile: FakeUnipile): void {
  const stub: typeof fetch = (async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : (input as Request).url;
    fetchAttemptUrls.push(url);
    if (url.includes("fake.unipile.test")) return unipile.fetch(input, init);
    throw new Error(`sendpath.test.ts: refused a non-Unipile fetch to ${url} (see installFetchStub's own comment)`);
  }) as typeof fetch;
  vi.stubGlobal("fetch", stub);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  Object.assign(env, { UNIPILE_DSN: "https://fake.unipile.test", UNIPILE_API_KEY: "test-key", ATTIO_API_KEY: "test-attio-key" });
  fake = new FakeUnipile({ ...RAW_FIXTURES, ...SYNTHETIC });
  fetchAttemptUrls = [];
  armBaseRoutes(fake);
  installFetchStub(fake);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ===========================================================================
// (a) HAPPY INVITE
// ===========================================================================

describe("sendpath (a) happy invite", () => {
  test("reserve -> beginSend -> the one fetch -> record -> reconcile does not re-touch a completed send", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "ACoAAprovider1" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const seatBefore = await t.run((ctx) => ctx.db.get("seats", seatId));
    const fenceBefore = seatBefore!.fence;

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);
    expect(r.stop).toBeNull();
    expect(r.eventId).not.toBeNull();
    expect(r.attemptId).not.toBeNull();
    expect(r.fence).not.toBeNull();

    // decisions: exactly one, verdict allow.
    const decisionRows = await t.run((ctx) => ctx.db.query("decisions").collect());
    expect(decisionRows).toHaveLength(1);
    expect(decisionRows[0]?.verdict).toBe("allow");

    const midOutbox = await t.run((ctx) => ctx.db.query("outbox").withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey)).unique());
    expect(midOutbox?.state).toBe("claimed");

    const midEnrollment = await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
    expect(midEnrollment?.state).toBe("invite_sending");

    const seatMid = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seatMid?.activeAttemptId).toBe(r.attemptId);
    expect(seatMid?.fence).toBeGreaterThan(fenceBefore);

    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const inviteCalls = fake.calls.filter((c) => c.method === "POST" && c.url.includes("/users/invite"));
    expect(inviteCalls).toHaveLength(1);
    expect(inviteCalls[0]?.body).toEqual({ account_id: "acc-1", provider_id: "ACoAAprovider1" });
    expect((inviteCalls[0]?.body as Record<string, unknown>)?.message).toBeUndefined();
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });

    expect(snap.seat.activeAttemptId).toBeUndefined();
    expect(snap.seat.lastWriteAt).toBeDefined();

    expect(snap.enrollment?.state).toBe("invite_sent");
    expect(snap.enrollment?.invitationId).toBe("7506655919657693184");
    expect(snap.enrollment?.inviteSentAt).toBeDefined();

    expect(snap.outbox?.state).toBe("sent");
    expect(snap.outbox?.providerId).toBe("7506655919657693184");
    expect(snap.outbox?.sentAt).toBeDefined();

    expect(snap.event?.outcome).toBe("sent");
    expect(snap.event?.chargeBasis).toBe("begin_send");
    expect(snap.event?.chargeAt).toBeGreaterThanOrEqual(T0);
    expect(snap.event?.resolvedAt).toBeDefined();

    const slotRun = snap.runs.find((r2) => r2.kind === "slot");
    expect(slotRun?.stages.find((s) => s.name === "select")).toMatchObject({ arrived: 1, passed: 1, stops: [] });
    expect(slotRun?.stages.find((s) => s.name === "govern")).toMatchObject({ arrived: 1, passed: 1, stops: [] });
    const sendRun = snap.runs.find((r2) => r2.kind === "send");
    expect(sendRun?.stages[0]).toMatchObject({ arrived: 1, passed: 1, stops: [] });
    assertLedgerBalanced(snap.runs);

    // FIXED (review finding "attio:mirror runs and fails on every
    // successful send, and nothing asserts it"): drive WPU8's mirror
    // deterministically and assert on its real outcome — see
    // `driveAttioMirror`'s own comment for the full mechanism.
    const mirror = await driveAttioMirror(t, r.eventId!);
    expect(mirror.scheduled).toBe(true);
    expect(mirror.log).toMatchObject({ outcome: "failed", code: "enrollment_query_network" });

    // reconcile: a completed send is NOT re-verified. FINDING, fixed here:
    // without a clock advance this assertion could never fail regardless of
    // what reconcile does — the row is only a couple of seconds old, so
    // selectAttempts' own 30-minute horizon (reconcile.ts:382) excludes it
    // by AGE ALONE, the same way it does before every other scenario's
    // clock advance. Advancing past the horizon here makes the exclusion
    // come from the outbox row's STATE ("sent", never "sending") instead —
    // which is what "reconcile does not re-touch a completed send" actually
    // means, and the only way this assertion can genuinely prove it.
    await vi.advanceTimersByTimeAsync(31 * MIN);
    const report = await driveReconcile(t);
    expect(report.attempts.arrived).toBe(0);
    expect(report.quarantine.arrived).toBe(0);
    const secondInviteCalls = fake.calls.filter((c) => c.method === "POST" && c.url.includes("/users/invite"));
    expect(secondInviteCalls).toHaveLength(1);
    noNetworkLeaked();
  }, 20_000);
});

// ===========================================================================
// (b) REPLY-STATE FRESHNESS (gate condition 1)
// ===========================================================================

describe("sendpath (b) reply-state freshness (gate condition 1)", () => {
  async function seedM2Enrollment(t: T, seatId: Id<"seats">, replyStateAsOf: number) {
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, {
      campaignId: "camp-1",
      personId: "person-1",
      providerId: "ACoAAprovider1",
      overrides: {
        state: "m1_sent",
        m1SentAt: T0 - 10 * DAY,
        chatId: "chat-1",
        nextStepId: undefined,
        nextDueAt: T0 - 1000,
        replyStateAsOf,
        steps: [
          { stepId: "invite", text: "", bodyHash: "hash-invite" },
          { stepId: "m1", text: "thanks for connecting", bodyHash: "hash-m1" },
          { stepId: "m2", text: "Following up on this", bodyHash: "hash-m2" },
        ],
      },
    });
    return enrollmentId;
  }

  test("b1 REFUSED (FINDING: send-stage row carries sequence:reply_state_stale) — EXPECTED TO FAIL assertLedgerBalanced: a 60-minute-old reply observation, with the refresh's own GET failing, is refused", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    const enrollmentId = await seedM2Enrollment(t, seatId, T0 - 60 * MIN);
    const actionKey = await actionKeyOf(t, enrollmentId, "m2");

    fake.enqueue("api_500_unexpected_error.json");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const messagesCalls = fake.calls.filter((c) => c.method === "POST" && /\/chats\/[^/]+\/messages/.test(c.url));
    expect(messagesCalls).toHaveLength(0);
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.outbox?.state).toBe("released");
    expect(snap.outbox?.reason).toBe("send:begin_refused");
    expect(snap.outbox?.disposition).toBe("retry_once");
    expect(snap.outbox?.retriesUsed).toBe(0);

    expect(snap.enrollment?.state).toBe("m1_sent");
    expect(snap.seat.activeAttemptId).toBeUndefined();
    expect(snap.event?.outcome).toBe("failed");

    const sendRun = snap.runs.find((run) => run.kind === "send");
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "sequence:reply_state_stale" }]);
    // FINDING (reported, not fixed; left red on purpose — same defect this
    // unit's result also reports against scenario (c) below): `writeSendRun` (send.ts)
    // always files a beginSend refusal's stop under stage "send", even when
    // the refusal's own reason is SEQUENCE_STOPS vocabulary
    // ("sequence:reply_state_stale", not a member of SEND_STOPS in
    // reasons.ts). tools/CLAUDE.md's law is per-stage ("a code from the
    // closed per-stage list in that tool's reasons.py"), so
    // `assertLedgerBalanced` (this file, per-stage by design) correctly
    // fails here. Note the apparent conflict with send.test.ts:836, which
    // asserts a send-stage row carrying `sequence:copy_invalid` as CORRECT
    // — that assertion codifies the same mislabelling this finding reports;
    // it does not make the mislabelling lawful under tools/CLAUDE.md, and
    // relaxing this check to the union of every stage's vocabulary (which
    // would silence both) is exactly the weakening this unit's own brief
    // forbids. Left red and reported, not patched.
    assertLedgerBalanced(snap.runs);
  }, 20_000);

  test("b2 ALLOWED INSIDE THE BUDGET: a 4-minute-old observation skips the refresh entirely and the send completes", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    const enrollmentId = await seedM2Enrollment(t, seatId, T0 - 4 * MIN);
    const actionKey = await actionKeyOf(t, enrollmentId, "m2");

    // Deliberately NOTHING enqueued for a refresh GET: FakeUnipile's queue is
    // a single FIFO shared across every call regardless of method, so
    // enqueueing a failing fixture "in case the code wrongly refreshes" would
    // instead be consumed by the real send POST below the moment the refresh
    // is correctly skipped — proving the wrong thing. The assertion that
    // actually proves the skip is `fake.calls` having exactly the one POST,
    // with no GET to the messages route anywhere in it.
    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    expect(fake.calls).toHaveLength(1);
    expect(fake.calls[0]?.method).toBe("POST");
    expect(fake.calls[0]?.url).toContain("/chats/chat-1/messages");
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.outbox?.state).toBe("sent");
    expect(snap.enrollment?.state).toBe("m2_sent");
    assertLedgerBalanced(snap.runs);

    // FIXED (review finding on attio:mirror, see (a)'s own comment for the
    // full mechanism) — this is the scenario that finding's OWN comment
    // named as the accidental victim of the reverted fix (a stray mirror
    // call from scenario (a) landing here); driving (a)'s mirror
    // deterministically there removes that hazard, and driving THIS
    // scenario's own mirror here removes it as a source for whichever
    // scenario runs next.
    const mirror = await driveAttioMirror(t, r.eventId!);
    expect(mirror.scheduled).toBe(true);
    expect(mirror.log).toMatchObject({ outcome: "failed", code: "enrollment_query_network" });
  }, 20_000);

  // b3 THE REFRESH RESCUES A STALE ROW. `chat_messages_page.json`'s one item
  // is `is_sender: 1` — a message WE sent, not a reply — so this fixture
  // proves the narrower, spec'd claim: a reachable chat (any 200) patches
  // `replyStateAsOf` to the refresh instant (reconcile.ts's `applyFreshness`,
  // the single writer) and lets beginSend authorize on top of it. Whether the
  // refresh would also catch a genuine unread reply in the same body is a
  // separate question this scenario does not exercise (send.ts:601-618 keeps
  // only `res.ok` and discards the body either way) — out of this unit's six
  // named scenarios, reported only as a side observation, not asserted here.
  test("b3 THE REFRESH RESCUES A STALE ROW: a reachable chat patches replyStateAsOf and the send completes", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    const enrollmentId = await seedM2Enrollment(t, seatId, T0 - 60 * MIN);
    const actionKey = await actionKeyOf(t, enrollmentId, "m2");

    fake.enqueue("chat_messages_page.json");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const getMessages = fake.calls.filter((c) => c.method === "GET" && /\/chats\/[^/]+\/messages/.test(c.url));
    const postMessages = fake.calls.filter((c) => c.method === "POST" && /\/chats\/[^/]+\/messages/.test(c.url));
    expect(getMessages).toHaveLength(1);
    expect(postMessages).toHaveLength(1);
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.enrollment?.replyStateAsOf).toBeGreaterThan(T0 - 60 * MIN);
    expect(snap.outbox?.state).toBe("sent");
    expect(snap.enrollment?.state).toBe("m2_sent");
    assertLedgerBalanced(snap.runs);

    // FIXED (review finding on attio:mirror — see (a)'s own comment).
    const mirror = await driveAttioMirror(t, r.eventId!);
    expect(mirror.scheduled).toBe(true);
    expect(mirror.log).toMatchObject({ outcome: "failed", code: "enrollment_query_network" });
  }, 20_000);

  // b4 SUPPRESSION STALE — gate condition 1's OTHER half. NEW (review
  // finding "gate condition 1's suppression half is never exercised"):
  // decisions.md 2026-09-18 18:07 names the refusal literally — "beginSend
  // refuses (send:begin_refused, detail suppression_stale) when the
  // person's reply/suppression evidence is older than the freshness
  // window" — and every scenario in this file, until now, seeded suppression
  // via `seedSuppressionClear` with `observedAt: Date.now()` (age 0 against
  // control.ts's 15-minute `SUPPRESSION_MAX_AGE_MS`), so `hold` was always
  // `null` and this half of the gate never ran. Driven here with NO
  // network-mocking beyond the one shared `installFetchStub` every other
  // scenario in this file already uses: no suppression row at all for
  // "person-1" means `readSuppressionVerdict`'s "no row means unknown, and
  // unknown holds" rule (control.ts:1787-1798) returns
  // `hold: "sequence:suppression_stale"` from the very first read, before
  // `send.run`'s own inline refresh (step 3) even runs. That refresh then
  // sees `hold !== null`, attempts the one Attio GET
  // (`refreshSuppressionIfStale`, suppression.ts), which `installFetchStub`
  // refuses like any other cross-host call — converted, by
  // `refreshSuppressionIfStale`'s own step 6, into `holdOnFailure("network")`
  // exactly as a genuine network failure would be. That write inserts an
  // explicit "unknown" row (`control.recordSuppression`'s `!existing +
  // lastRefreshError` branch), so `beginSend`'s OWN re-check
  // (`readSuppressionVerdict`, the "explicit state unknown on a row that
  // does exist" branch) holds with the SAME code, and `evaluateStopRules`
  // rule 6 turns it into the `detail` decisions.md names.
  test("b4 SUPPRESSION STALE (FINDING: send-stage row carries sequence:suppression_stale — the SAME writeSendRun mislabelling this unit's (b1) and (c) findings already report, now proven on gate condition 1's other half too) — EXPECTED TO FAIL assertLedgerBalanced: no suppression row exists for this person, the refresh's own GET failing leaves it unknown, and beginSend refuses with detail sequence:suppression_stale", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    await seedCampaign(t, seatId, "camp-1");
    // Deliberately NO seedSuppressionClear — see this test's own header.
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "ACoAAprovider1" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    // The refresh itself: proof the network attempt happened and was
    // converted, never silently swallowed or skipped.
    const suppressionRow = await t.run((ctx) =>
      ctx.db.query("suppressions").withIndex("by_personId", (q) => q.eq("personId", "person-1")).unique(),
    );
    expect(suppressionRow?.state).toBe("unknown");
    expect(suppressionRow?.lastRefreshError).toBe("network");

    const inviteCalls = fake.calls.filter((c) => c.method === "POST" && c.url.includes("/users/invite"));
    expect(inviteCalls).toHaveLength(0);
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.outbox?.state).toBe("released");
    expect(snap.outbox?.reason).toBe("send:begin_refused");
    expect(snap.outbox?.disposition).toBe("retry_once");
    expect(snap.enrollment?.state).toBe("planned");
    expect(snap.seat.activeAttemptId).toBeUndefined();
    expect(snap.event?.outcome).toBe("failed");

    const sendRun = snap.runs.find((run) => run.kind === "send");
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "sequence:suppression_stale" }]);
    // FINDING (reported, not fixed; same defect as (b1)/(c) above, now
    // proven on gate condition 1's suppression half too): `writeSendRun`
    // always files a beginSend refusal's stop under stage "send", even
    // when the refusal's own reason is SEQUENCE_STOPS vocabulary
    // ("sequence:suppression_stale", not a member of SEND_STOPS in
    // reasons.ts). Left red and reported, not patched — see (b1)'s own
    // comment for the full account of why this is not weakened away.
    assertLedgerBalanced(snap.runs);
  }, 20_000);
});

// ===========================================================================
// (c) HALT_CAMPAIGN (gate condition 2)
// ===========================================================================

describe("sendpath (c) halt_campaign (gate condition 2)", () => {
  test("a halt_campaign record pauses the campaign in the same mutation; the next enrollment on it is refused at beginSend; another campaign proceeds (FINDING: send-stage row carries sequence:copy_invalid) — EXPECTED TO FAIL assertLedgerBalanced", async () => {
    const t = newT();
    await seedControl(t);

    const s1 = await seedSeat(t, { seatId: "seat-1", unipileAccountId: "acc-1" });
    const s2 = await seedSeat(t, { seatId: "seat-2", unipileAccountId: "acc-2", slots: 2 });

    await seedCampaign(t, s1.seatId, "camp-a");
    // camp-a is also live on seat-1; seat-2 also enrolls in camp-a (same
    // campaignId row is shared across seats via `campaignId`, matching
    // send.test.ts's own halt_campaign precedent where the campaign doc is
    // looked up by `campaignId` alone, never scoped to one seat).
    await seedCampaign(t, s2.seatId, "camp-b");

    await seedSuppressionClear(t, "person-1");
    await seedSuppressionClear(t, "person-2");
    await seedSuppressionClear(t, "person-3");

    const p1 = await seedEnrollment(t, s1.seatId, { campaignId: "camp-a", personId: "person-1", providerId: "ACoAAprovider1" });
    const p2 = await seedEnrollment(t, s2.seatId, { campaignId: "camp-a", personId: "person-2", providerId: "ACoAAprovider2" });
    const p3 = await seedEnrollment(t, s2.seatId, { campaignId: "camp-b", personId: "person-3", providerId: "ACoAAprovider3" });

    // 1. reserveOne(S2 slot 0) for p2 -> reserved, in flight, beginSend NOT
    // yet called.
    const r2 = await reserveOne(t, s2.slotIds[0]);
    expect(r2.reserved).toBe(true);

    // 2. reserveOne(S1 slot 0) + runSend for p1, a 422 invalid_message.
    const r1 = await reserveOne(t, s1.slotIds[0]);
    expect(r1.reserved).toBe(true);
    fake.enqueue("invite_422_invalid_message.json");
    await runSend(t, { eventId: r1.eventId!, attemptId: r1.attemptId!, fence: r1.fence! });

    const campaignA = await t.run((ctx) => ctx.db.query("campaigns").withIndex("by_campaignId", (q) => q.eq("campaignId", "camp-a")).unique());
    expect(campaignA?.live).toBe(false);
    expect(campaignA?.updatedBy).toBe("send:halt_campaign");

    const p1ActionKey = await actionKeyOf(t, p1, "invite");
    const snap1 = await snapshot(t, { seatId: s1.seatId, enrollmentId: p1, actionKey: p1ActionKey, eventId: r1.eventId! });
    expect(snap1.outbox?.state).toBe("needs_human");
    expect(snap1.outbox?.disposition).toBe("halt_campaign");
    expect(snap1.outbox?.noRetry).toBe(true);
    expect(snap1.enrollment?.state).toBe("planned");
    expect(snap1.seat.activeAttemptId).toBeUndefined();
    expect(snap1.event?.outcome).toBe("failed");
    expect(snap1.event?.errorType).toBe("content_invalid");
    expect(snap1.event?.resolvedAt).toBeDefined();

    // 3. runSend for p2's STANDING reserve -> beginSend refuses, campaign
    // now not-live.
    await runSend(t, { eventId: r2.eventId!, attemptId: r2.attemptId!, fence: r2.fence! });

    const p2ActionKey = await actionKeyOf(t, p2, "invite");
    const snap2 = await snapshot(t, { seatId: s2.seatId, enrollmentId: p2, actionKey: p2ActionKey, eventId: r2.eventId! });
    expect(snap2.outbox?.state).toBe("released");
    expect(snap2.outbox?.reason).toBe("send:begin_refused");
    expect(snap2.enrollment?.state).toBe("planned");
    expect(snap2.seat.activeAttemptId).toBeUndefined();
    const p2SendRun = snap2.runs.find((run) => run.runId === `send:${r2.eventId}:${r2.attemptId}`);
    expect(p2SendRun?.stages[0]?.stops).toEqual([{ id: String(r2.eventId), reason: "sequence:copy_invalid" }]);

    // 4. Advance 10 minutes (clears the 90s min-gap floor, stays inside the
    // campaign window) and reserveOne(S2 slot 1) + runSend for p3 on camp-b.
    await vi.advanceTimersByTimeAsync(10 * MIN);
    const r3 = await reserveOne(t, s2.slotIds[1]);
    expect(r3.reserved).toBe(true);
    await runSend(t, { eventId: r3.eventId!, attemptId: r3.attemptId!, fence: r3.fence! });

    const p3ActionKey = await actionKeyOf(t, p3, "invite");
    const snap3 = await snapshot(t, { seatId: s2.seatId, enrollmentId: p3, actionKey: p3ActionKey, eventId: r3.eventId! });
    expect(snap3.outbox?.state).toBe("sent");
    expect(snap3.enrollment?.state).toBe("invite_sent");

    const campaignB = await t.run((ctx) => ctx.db.query("campaigns").withIndex("by_campaignId", (q) => q.eq("campaignId", "camp-b")).unique());
    expect(campaignB?.live).toBe(true);

    // FIXED (review finding on attio:mirror — see (a)'s own comment). p3's
    // send is the one "sent" outcome in this scenario, so it is the one
    // that scheduled a mirror job.
    const mirror = await driveAttioMirror(t, r3.eventId!);
    expect(mirror.scheduled).toBe(true);
    expect(mirror.log).toMatchObject({ outcome: "failed", code: "enrollment_query_network" });

    noNetworkLeaked();

    // FINDING (reported, not fixed; same defect as (b1) above): p2's
    // beginSend refusal above carries `sequence:copy_invalid` — SEQUENCE_STOPS
    // vocabulary — on a stage named "send" (`writeSendRun` always names a
    // beginSend-refusal stop "send", never the stage the reason actually
    // belongs to). tools/CLAUDE.md's per-stage law makes that unlawful, so
    // this whole-suite `assertLedgerBalanced` call correctly fails on p2's
    // run. Left red and reported, not patched; not weakened to the union
    // check that would hide it (see (b1)'s own comment for the full account,
    // including the apparent conflict with send.test.ts:836).
    const allRuns = await t.run((ctx) => ctx.db.query("runs").collect());
    assertLedgerBalanced(allRuns);
  }, 30_000);
});

// ===========================================================================
// (d) UNKNOWN DELIVERY (gate condition 3) + the reconcile leg
// ===========================================================================

describe("sendpath (d) unknown delivery (gate condition 3)", () => {
  test("a request timeout keeps the lane held, parks needs_human, refuses the next reserve, and reconcile resolves it once past the horizon (WPU4f item 2's third leg)", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t, { slots: 2 });
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "<ours:nairon-luka>" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    fake.enqueue("gateway_request_timeout.json");
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.seat.activeAttemptId).toBe(r.attemptId); // UNCHANGED
    expect(snap.seat.activeAttemptState).toBe("uncertain");
    expect(snap.outbox?.state).toBe("needs_human");
    expect(snap.enrollment?.state).toBe("invite_indeterminate");
    expect(snap.enrollment?.indeterminateStep).toBe("invite");
    expect(snap.enrollment?.indeterminateSince).toBeDefined();
    expect(snap.enrollment?.nextStepId).toBeUndefined();
    expect(snap.enrollment?.nextDueAt).toBeUndefined();
    expect(snap.event?.outcome).toBe("indeterminate");
    expect(snap.event?.resolvedAt).toBeUndefined(); // STILL UNDEFINED
    expect(snap.scheduled.some((s) => s.name === "alerts:slack" && s.args.kind === "indeterminate")).toBe(true);
    assertLedgerBalanced(snap.runs);

    // A REAL follow-on reserve on a second open slot of the same seat.
    const r2 = await reserveOne(t, slotIds[1]);
    expect(r2.reserved).toBe(false);
    expect(r2.stop).toBe("govern:seat_locked");

    const seatAfterSecondReserve = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seatAfterSecondReserve?.activeAttemptId).toBe(r.attemptId);
    expect(seatAfterSecondReserve?.activeAttemptState).toBe("uncertain");

    // driveReconcile — WAS EXPECTED TO FAIL on the pre-WPU4f-item-2 code
    // (decisions.md 2026-09-18 18:07's U2 pre-audit), for TWO independent
    // reasons: (1) reconcile.selectAttempts only selected outbox rows in
    // state "sending" or actionEvents with outcome "reserved"; send.record
    // had already moved this row to needs_human/indeterminate, so
    // reconcilePass never saw it by STATE. (2) independently of state,
    // selectAttempts requires `sendingAt`/`chargeAt` older than
    // `now - horizonMs`; `driveReconcile` here passes the real 30-minute
    // horizon, and this row is only a couple of seconds old, so it was ALSO
    // excluded by AGE. The clock advance immediately below clears (2) on
    // purpose, so this scenario probes (1) alone. WPU4f item 2 landed
    // selectAttempts' third leg (an unresolved `indeterminate` actionEvent
    // past the horizon, joined back to its outbox row) exactly for this
    // case — this scenario is now GREEN without any edit to the
    // assertions below, the promise decisions.md's WPU4f item 2 made.
    await vi.advanceTimersByTimeAsync(31 * MIN);
    const report = await driveReconcile(t);
    expect(report.attempts.arrived).toBeGreaterThanOrEqual(1);

    const snapAfterReconcile = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snapAfterReconcile.outbox?.state).toBe("sent");
    expect(snapAfterReconcile.outbox?.providerId).toBe("7506655919657693184");
    expect(snapAfterReconcile.event?.outcome).toBe("sent");
    expect(snapAfterReconcile.event?.chargeBasis).toBe("observed");
    expect(snapAfterReconcile.event?.resolvedAt).toBeDefined();
    expect(snapAfterReconcile.enrollment?.state).toBe("invite_sent");
    expect(snapAfterReconcile.seat.activeAttemptId).toBeUndefined();

    noNetworkLeaked();
  }, 20_000);

  // FIXED (WPU4f follow-up, review finding "closed-vocabulary drift:
  // reasons.ts adds a select stop that reasons.py does not have, and the
  // mirror gate test fails"): a SEPARATE test, deliberately not folded
  // into the scenario above, so this row gets checked on its own rather
  // than riding along behind — and getting masked by — that scenario's own
  // finding-2 reconcile assertions (both fail the moment either check
  // throws; vitest never runs the code after a failed `expect`).
  //
  // tick.ts's `writeSlotRun` used to file the seat-in-flight refusal as a
  // SELECT-stage stop reading `{id: String(seat._id), reason:
  // "outbox:seat_attempt_in_flight"}` — SEND_STOPS vocabulary
  // (reasons.ts), which SELECT_STOPS never admitted; `reasons.ts` had
  // papered over the gap with a TS-only addition `reasons.py` (the
  // source of truth) never carried, and `tools.linkedin.test_reasons`
  // failed on the divergence. The check now cites `govern:seat_locked`
  // under the `govern` stage — a code both sides already declared for
  // exactly this fact — so this row is a genuine GOVERN_STOPS member on
  // both sides of the Python/TypeScript mirror. The row's `id` is still
  // the SEAT id, never the slot or enrollment actually refused, so two
  // independent refusals on the same seat in one day still file the
  // IDENTICAL id under the IDENTICAL stage — that part is unchanged
  // (tick.ts's own comment explains why: no enrollment is in scope yet
  // at this point in `runSlot`) and proven directly below, not merely
  // asserted.
  test("a second AND third refused reserve on the same held seat both write a slot run row this suite never checked before (govern-stage row carries govern:seat_locked, keyed by seat id)", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t, { slots: 3 });
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "<ours:nairon-luka>" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    fake.enqueue("gateway_request_timeout.json");
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });
    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.seat.activeAttemptId).toBe(r.attemptId); // lane held, same setup as (d)'s own test

    const r2 = await reserveOne(t, slotIds[1]);
    expect(r2.reserved).toBe(false);
    expect(r2.stop).toBe("govern:seat_locked");
    const r3 = await reserveOne(t, slotIds[2]);
    expect(r3.reserved).toBe(false);
    expect(r3.stop).toBe("govern:seat_locked");

    const allRuns = await t.run((ctx) => ctx.db.query("runs").collect());
    const r2Run = allRuns.find((run) => run.runId === `slot:${slotIds[1]}:-`);
    const r3Run = allRuns.find((run) => run.runId === `slot:${slotIds[2]}:-`);
    const r2Stop = r2Run?.stages.find((s) => s.name === "govern")?.stops[0];
    const r3Stop = r3Run?.stages.find((s) => s.name === "govern")?.stops[0];

    // The row exists, on the GOVERN stage, reading exactly the shape named
    // above.
    expect(r2Run?.kind).toBe("slot");
    expect(r2Stop).toEqual({ id: String(seatId), reason: "govern:seat_locked" });

    // Two DIFFERENT refused slots (different runId, different attempt),
    // filed under the SAME id — the collision named in the finding, proven
    // rather than asserted away.
    expect(r2Run?.runId).not.toBe(r3Run?.runId);
    expect(r3Stop?.id).toBe(r2Stop?.id);

    noNetworkLeaked();

    // Now genuinely balanced and lawful under the closed vocabulary — the
    // fix, not a workaround.
    assertLedgerBalanced(allRuns);
  }, 20_000);
});

// ===========================================================================
// (e) FENCE MISMATCH
// ===========================================================================

describe("sendpath (e) fence mismatch", () => {
  test("a wrong fence and a wrong attemptId both refuse beginSend and write nothing domain-side; a wrong-fence record is a noop", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "ACoAAprovider1" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    const wrongFenceGate = await t.mutation(BEGIN_SEND_REF, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! + 1 });
    expect(wrongFenceGate.authorized).toBe(false);
    expect(wrongFenceGate.reason).toBe("send:begin_refused");
    expect(wrongFenceGate.detail).toBe("attempt_or_fence_mismatch");

    const wrongAttemptGate = await t.mutation(BEGIN_SEND_REF, { eventId: r.eventId!, attemptId: "some-other-attempt", fence: r.fence! });
    expect(wrongAttemptGate.authorized).toBe(false);
    expect(wrongAttemptGate.reason).toBe("send:begin_refused");
    expect(wrongAttemptGate.detail).toBe("attempt_or_fence_mismatch");

    expect(fake.calls).toHaveLength(0);

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.outbox?.state).toBe("claimed");
    expect(snap.outbox?.attemptId).toBe(r.attemptId);
    expect(snap.event?.outcome).toBe("reserved");
    expect(snap.event?.chargeBasis).toBe("reserved");
    expect(snap.enrollment?.state).toBe("invite_sending");
    expect(snap.seat.activeAttemptId).toBe(r.attemptId);

    // beginSend DOES insert exactly two `runs` rows carrying the
    // send:begin_refused stop (one per refused call) — asserted, not
    // asserted away as "zero runs rows".
    const sendRuns = snap.runs.filter((run) => run.kind === "send");
    expect(sendRuns).toHaveLength(2);
    for (const run of sendRuns) {
      expect(run.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "send:begin_refused" }]);
    }
    assertLedgerBalanced(snap.runs);

    const recordResult = await t.mutation(RECORD_REF, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! + 1, outcome: "failed" });
    expect(recordResult.applied).toBe(false);
    expect(recordResult.mode).toBe("noop");

    const snapAfterRecord = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snapAfterRecord.outbox?.state).toBe("claimed");
    expect(snapAfterRecord.event?.outcome).toBe("reserved");
    expect(snapAfterRecord.enrollment?.state).toBe("invite_sending");
    expect(snapAfterRecord.seat.activeAttemptId).toBe(r.attemptId);

    noNetworkLeaked();
  }, 20_000);
});

// ===========================================================================
// (f) MAYBE-SENT: THE FETCH THREW AFTER THE REQUEST WAS WRITTEN
// ===========================================================================

describe("sendpath (f) maybe-sent — the fetch threw after the request was written", () => {
  test("send.run's outer catch records an indeterminate maybe-sent, a second runSend is a no-op, and reconcile's resolution leg resolves it once past the horizon (WPU4f item 2's third leg)", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "<ours:nairon-luka>" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    fake.throwNext(new Error("socket hang up"));
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    // FakeUnipile recorded the call BEFORE it threw — the request was
    // written.
    const inviteCalls = fake.calls.filter((c) => c.method === "POST" && c.url.includes("/users/invite"));
    expect(inviteCalls).toHaveLength(1);

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.seat.activeAttemptId).toBe(r.attemptId); // lane held
    expect(snap.seat.activeAttemptState).toBe("uncertain");
    expect(snap.outbox?.state).toBe("needs_human");
    expect(snap.event?.outcome).toBe("indeterminate");
    expect(snap.event?.errorType).toBe("connection_dropped");
    expect(snap.outbox?.delivered).toBe("unknown");
    // FINDING (reported, not fixed): the unit brief names this
    // "send.run's outer catch" (its hardcoded `reason: "send:rejected"`,
    // send.ts ~line 700). It is not reached here: unipile.ts's `request()`
    // already wraps the whole `fetchImpl` call in its own try/catch (~line
    // 540-581) and converts a thrown network error into a normal
    // `UnipileResult` via `classifyNetworkError` before it ever returns —
    // so `performOneFetch` never throws for this case, and the classified
    // result's own `reason` ("record:maybe_sent", from
    // `UNIPILE_NETWORK_TABLE.connection_dropped`) is what `record` actually
    // receives. Every other field of the shape matches the brief exactly
    // (outcome/errorType/delivered/disposition); only `reason` differs from
    // the PRD's own description of this path.
    expect(snap.outbox?.reason).toBe("record:maybe_sent");
    expect(snap.event?.resolvedAt).toBeUndefined();
    assertLedgerBalanced(snap.runs);

    // A second runSend with the SAME {eventId, attemptId, fence} is a
    // no-op: order.outcome is no longer "reserved" — never a retry.
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });
    const inviteCallsAfterRetryAttempt = fake.calls.filter((c) => c.method === "POST" && c.url.includes("/users/invite"));
    expect(inviteCallsAfterRetryAttempt).toHaveLength(1);

    noNetworkLeaked();

    // driveReconcile — same TWO independent facts as (d), see that
    // scenario's own comment for the full account: send.record has already
    // moved this row out of "sending"/"reserved" (selectAttempts' third
    // leg, WPU4f item 2, is what still finds it), and separately the row
    // is still well inside the 30-minute horizon by AGE until the clock
    // advance below. Now green for the same reason as (d).
    await vi.advanceTimersByTimeAsync(31 * MIN);
    const report = await driveReconcile(t);
    expect(report.attempts.arrived).toBeGreaterThanOrEqual(1);

    const snapAfterReconcile = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snapAfterReconcile.outbox?.state).toBe("sent");
    expect(snapAfterReconcile.event?.outcome).toBe("sent");
    expect(snapAfterReconcile.event?.resolvedAt).toBeDefined();
    expect(snapAfterReconcile.seat.activeAttemptId).toBeUndefined();

    noNetworkLeaked();
  }, 20_000);

  // FINDING (reported, not fixed): a SEPARATE test, deliberately not folded
  // into the scenario above, so this check runs on its own rather than
  // riding along behind — and getting masked by — that scenario's own
  // finding-2 reconcile assertions (vitest stops a test at its first failed
  // `expect`, so code after one never runs).
  //
  // `ctx.db.insert("runs", …)` appears exactly once in send.ts, inside
  // `writeSendRun` (send.ts:377), which `beginSend` calls only on a
  // refusal. `record` (send.ts:726-960) never inserts a runs row at all,
  // for ANY outcome — this maybe-sent one included. PRD §3.8's per-run
  // stages (select, govern, send, record — reasons.ts:18-24's
  // LINKEDIN_STAGES) require a "record" stage row to exist for every run;
  // none has ever existed anywhere in this package.
  // `assertLedgerBalanced` cannot catch this on its own: a stage that was
  // never written is not an unbalanced one, so the scenario above passing
  // it (this maybe-sent run's lone "slot" row IS internally balanced) is
  // proof the ledger under-reports, not proof it is complete — exactly
  // the concrete failure this unit's findings report names. Asserted
  // directly here instead.
  test("send.record's maybe-sent outcome should leave a 'record' stage row behind, and does not (FINDING: no runs row is ever written for the record stage) — EXPECTED TO FAIL", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t);
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, { campaignId: "camp-1", personId: "person-1", providerId: "<ours:nairon-luka>" });
    const actionKey = await actionKeyOf(t, enrollmentId, "invite");

    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    fake.throwNext(new Error("socket hang up"));
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.outbox?.reason).toBe("record:maybe_sent"); // same setup as (f)'s own test
    assertLedgerBalanced(snap.runs); // passes: the only row present ("slot", from tick's reserve) IS internally balanced

    const recordStageRuns = snap.runs.filter((run) => run.stages.some((s) => s.name === "record"));
    // EXPECTED TO FAIL on the committed code: this maybe_sent outcome
    // should leave a "record" stage row behind and does not — `snap.runs`
    // holds only the one "slot" row from the reserve.
    expect(recordStageRuns.length).toBeGreaterThan(0);

    noNetworkLeaked();
  }, 20_000);
});

// ===========================================================================
// (g) A REPLY THAT ARRIVES BY WEBHOOK BETWEEN STEP 1 AND STEP 2 (WPU15b)
// ===========================================================================
//
// m1 is sent; the m2 claim is reserved by the real tick.runSlot; the
// prospect's reply lands by webhook (v1 message_received: no message_type,
// so events.ts can only store it "unresolved"), and the next messages poll
// reads the same message. The poll is the source of truth (invariant I16):
// it must stop the enrollment even though the webhook stored the row first,
// so the real send.run's beginSend re-check (PRD §5.6) refuses m2 on the
// reply stop and nothing is POSTed. Before WPU15b the poll skipped the
// already-stored message, the enrollment stayed in its sending state, and
// m2 went out to someone who had already replied.

const RECEIVE_REF = makeFunctionReference<
  "mutation",
  { eventId: string; type: string; accountId: string; raw: string; receivedAt: number },
  { fresh: boolean; receiptId: Id<"webhookReceipts"> | null }
>("events:receive");
const PROCESS_REF = makeFunctionReference<"mutation", { receiptId: Id<"webhookReceipts"> }, { outcome: string; stop: string | null }>(
  "events:process",
);
const POLL_RUN_REF = makeFunctionReference<"action", { now?: number; skipReconcile?: boolean }, null>("poll:run");

describe("sendpath (g) a reply by webhook between step 1 and step 2 (WPU15b)", () => {
  test("the webhook stores the reply first, the next poll stops the enrollment, and the reserved m2 is refused at beginSend", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t, { unipileAccountId: "acc-g" });
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, {
      campaignId: "camp-1",
      personId: "person-1",
      providerId: "ACoAAprovider1",
      overrides: {
        state: "m1_sent",
        orderAcceptedAt: T0 - 20 * DAY, // before m1 (2026-10-19 D2 ignores replies older than the order)
        m1SentAt: T0 - 10 * DAY,
        chatId: "chat-1",
        nextStepId: undefined,
        nextDueAt: T0 - 1000,
        replyStateAsOf: T0 - 4 * MIN, // inside the 5-minute budget: send.run makes no refresh GET
        steps: [
          { stepId: "invite", text: "", bodyHash: "hash-invite" },
          { stepId: "m1", text: "thanks for connecting", bodyHash: "hash-m1" },
          { stepId: "m2", text: "Following up on this", bodyHash: "hash-m2" },
        ],
      },
    });
    const actionKey = await actionKeyOf(t, enrollmentId, "m2");

    // Step 2 is claimed.
    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    // The reply lands by webhook, through the real receive -> process pair
    // (the scheduled process copy is cancelled and driven here, once, the
    // same way reserveOne owns the scheduled send:run).
    const replyAt = T0 - MIN;
    const body = {
      event: "message_received",
      account_id: "acc-g",
      account_type: "LINKEDIN",
      account_info: { type: "LINKEDIN", feature: "classic", user_id: "ACoAAseat-g" },
      chat_id: "chat-1",
      timestamp: new Date(replyAt).toISOString(),
      webhook_name: "test-ingress",
      message_id: "msg-g-reply",
      message: "not interested, thanks",
      sender: { attendee_id: "att-prospect", attendee_provider_id: "ACoAAprovider1" },
      attendees: [],
      attachments: [],
    };
    const receipt = await t.mutation(RECEIVE_REF, {
      eventId: `message_received:acc-g:msg-g-reply`,
      type: "message.new",
      accountId: "acc-g",
      raw: JSON.stringify(body),
      receivedAt: T0,
    });
    expect(receipt.fresh).toBe(true);
    await t.run(async (ctx) => {
      for (const job of await ctx.db.system.query("_scheduled_functions").collect()) {
        if (job.name === "events:process" && job.state.kind === "pending") await ctx.scheduler.cancel(job._id);
      }
    });
    expect((await t.mutation(PROCESS_REF, { receiptId: receipt.receiptId! })).outcome).toBe("processed");

    // The next messages poll reads the same message, against its own
    // synthetic transport (one chat, one inbound message).
    const pollFake = new FakeUnipile({
      "g_invites_empty.json": { status: 200, headers: {}, body: { object: "InvitationList", items: [], cursor: null }, _source: "synthetic" },
      "g_relations_empty.json": { status: 200, headers: {}, body: { object: "UserRelationsList", items: [], cursor: null }, _source: "synthetic" },
      "g_chats_one.json": {
        status: 200,
        headers: {},
        body: { object: "ChatList", items: [{ object: "Chat", id: "chat-1", account_id: "acc-g", attendee_provider_id: "ACoAAprovider1", timestamp: new Date(replyAt).toISOString() }], cursor: null },
        _source: "synthetic",
      },
      "g_chat1_reply.json": {
        status: 200,
        headers: {},
        body: {
          object: "MessageList",
          items: [{ object: "Message", id: "msg-g-reply", chat_id: "chat-1", is_sender: 0, message_type: "MESSAGE", text: "not interested, thanks", timestamp: new Date(replyAt).toISOString() }],
          cursor: null,
        },
        _source: "synthetic",
      },
    } as FixtureTable);
    pollFake.on("GET", /\/api\/v1\/chats\/chat-1\/messages/, "g_chat1_reply.json");
    pollFake.on("GET", "/api/v1/chats", "g_chats_one.json");
    pollFake.on("GET", "/api/v1/users/invite/sent", "g_invites_empty.json");
    pollFake.on("GET", "/api/v1/users/relations", "g_relations_empty.json");
    installFetchStub(pollFake);
    await t.action(POLL_RUN_REF, { now: Date.now(), skipReconcile: true });
    installFetchStub(fake);

    const afterPoll = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(afterPoll.enrollment?.state).toBe("replied");
    expect(afterPoll.enrollment?.stopReason).toBe("sequence:replied");
    expect(afterPoll.enrollment?.replyMessageId).toBe("msg-g-reply");
    const mirrorJobs = await t.run(async (ctx) =>
      (await ctx.db.system.query("_scheduled_functions").collect()).filter((s) => s.name === "attio:mirrorEvent" && s.state.kind === "pending"),
    );
    expect(mirrorJobs).toHaveLength(1); // one reply, one mirror
    // Owned here, like reserveOne's send:run, so it never fires into runSend's timer advance.
    await t.run(async (ctx) => {
      for (const job of mirrorJobs) await ctx.scheduler.cancel(job._id);
    });

    // Step 2 runs: beginSend re-checks the stop rules and refuses.
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const postMessages = fake.calls.filter((c) => c.method === "POST" && /\/chats\/[^/]+\/messages/.test(c.url));
    expect(postMessages).toHaveLength(0);
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.outbox?.state).toBe("released");
    expect(snap.outbox?.reason).toBe("send:begin_refused");
    expect(snap.enrollment?.state).toBe("replied"); // the release never resurrects the sequence
    expect(snap.seat.activeAttemptId).toBeUndefined();
    const sendRun = snap.runs.find((run) => run.kind === "send");
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "sequence:replied" }]);
    assertLedgerBalanced(snap.runs);
  }, 20_000);
});

// ===========================================================================
// (h) A REPLY IN THE CHAT, NOT BY WEBHOOK AND NOT YET POLLED (WPU15c)
// ===========================================================================
//
// The webhook never delivered it and the hourly poll has not run since. The
// only thing between the prospect's reply and m2 is send.run's own pre-send
// refresh, which must read the conversation and resolve what it finds, not
// just prove the chat is reachable.

describe("sendpath (h) a reply lands in the chat between m2's reservation and its send (WPU15c)", () => {
  test("the pre-send refresh reads the reply, the enrollment stops, and beginSend refuses sequence:replied with zero sends", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t, { unipileAccountId: "acc-h" });
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const enrollmentId = await seedEnrollment(t, seatId, {
      campaignId: "camp-1",
      personId: "person-1",
      providerId: "ACoAAprovider1",
      overrides: {
        state: "m1_sent",
        orderAcceptedAt: T0 - 10 * DAY,
        m1SentAt: T0 - 3 * DAY,
        chatId: "chat-1",
        nextStepId: undefined,
        nextDueAt: T0 - 1000,
        replyStateAsOf: T0 - 60 * MIN, // the last poll, an hour ago: outside the 5-minute budget
        steps: [
          { stepId: "invite", text: "", bodyHash: "hash-invite" },
          { stepId: "m1", text: "thanks for connecting", bodyHash: "hash-m1" },
          { stepId: "m2", text: "Following up on this", bodyHash: "hash-m2" },
        ],
      },
    });
    const actionKey = await actionKeyOf(t, enrollmentId, "m2");

    // Step 2 is claimed.
    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);

    // Then the prospect replies. Nothing stores it: no webhook, no poll. It
    // exists only in the conversation Unipile serves.
    const replyAt = T0 + 100;
    const chatFake = new FakeUnipile({
      ...RAW_FIXTURES,
      ...SYNTHETIC,
      "h_chat1_reply.json": {
        status: 200,
        headers: {},
        body: {
          object: "MessageList",
          items: [{ object: "Message", id: "msg-h-reply", chat_id: "chat-1", is_sender: 0, message_type: "MESSAGE", text: "not interested, thanks", timestamp: new Date(replyAt).toISOString() }],
          cursor: null,
        },
        _source: "synthetic",
      },
    } as FixtureTable);
    chatFake.on("GET", /\/api\/v1\/chats\/chat-1\/messages/, "h_chat1_reply.json");
    armBaseRoutes(chatFake);
    installFetchStub(chatFake);

    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    const getMessages = chatFake.calls.filter((c) => c.method === "GET" && /\/chats\/[^/]+\/messages/.test(c.url));
    const postMessages = chatFake.calls.filter((c) => c.method === "POST" && /\/chats\/[^/]+\/messages/.test(c.url));
    expect(getMessages).toHaveLength(1); // the refresh read the conversation
    expect(postMessages).toHaveLength(0); // and m2 never went out
    noNetworkLeaked();

    const snap = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(snap.enrollment?.state).toBe("replied");
    expect(snap.enrollment?.stopReason).toBe("sequence:replied");
    expect(snap.enrollment?.replyMessageId).toBe("msg-h-reply");
    expect(snap.outbox?.state).toBe("released");
    expect(snap.outbox?.reason).toBe("send:begin_refused");
    expect(snap.seat.activeAttemptId).toBeUndefined();
    expect(snap.event?.outcome).toBe("failed");
    const sendRun = snap.runs.find((run) => run.kind === "send");
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "sequence:replied" }]);
    assertLedgerBalanced(snap.runs);

    const mirrorJobs = await t.run(async (ctx) =>
      (await ctx.db.system.query("_scheduled_functions").collect()).filter((s) => s.name === "attio:mirrorEvent"),
    );
    expect(mirrorJobs).toHaveLength(1); // one reply, one mirror
    await t.run(async (ctx) => {
      for (const job of mirrorJobs) if (job.state.kind === "pending") await ctx.scheduler.cancel(job._id);
    });
  }, 20_000);
});

// ===========================================================================
// (i) LUKA TYPES A MESSAGE BY HAND BETWEEN m1 AND m2 (WPU15d)
// ===========================================================================
//
// Unipile cannot tell our API send from Luka typing in the LinkedIn app
// (PRD §6.7): both are is_sender 1. The only test is a negative match
// against our own outbox, and while our m2 claim is in flight the answer is
// "unresolved", not yet human (F4). So the enrollment is held, beginSend
// refuses, and the next reconcile pass, with nothing of ours in flight,
// classifies the message as Luka's and ends the sequence. m2 never goes out
// over a conversation a human has taken over.

describe("sendpath (i) Luka types a manual message between m1 and m2 (WPU15d)", () => {
  test("the pre-send read holds the enrollment on the unmatched message, beginSend refuses, the next reconcile pass classifies it human, and m2 is never sent", async () => {
    const t = newT();
    await seedControl(t);
    const { seatId, slotIds } = await seedSeat(t, { unipileAccountId: "acc-i", slots: 2 });
    await seedCampaign(t, seatId, "camp-1");
    await seedSuppressionClear(t, "person-1");
    const M1_ID = "msg-i-m1";
    const LUKA_ID = "msg-i-typed-by-luka";
    const enrollmentId = await seedEnrollment(t, seatId, {
      campaignId: "camp-1",
      personId: "person-1",
      providerId: "ACoAAprovider1",
      overrides: {
        state: "m1_sent",
        orderAcceptedAt: T0 - 10 * DAY,
        acceptDetectedAt: T0 - 6 * DAY,
        m1SentAt: T0 - 3 * DAY,
        m1MessageId: M1_ID,
        chatId: "chat-1",
        nextStepId: undefined,
        nextDueAt: T0 - 1000,
        replyStateAsOf: T0 - 60 * MIN, // the last poll, an hour ago
        steps: [
          { stepId: "invite", text: "", bodyHash: "hash-invite" },
          { stepId: "m1", text: "thanks for connecting", bodyHash: "hash-m1" },
          { stepId: "m2", text: "Following up on this", bodyHash: "hash-m2" },
        ],
      },
    });
    // m1's outbox row, exactly as record left it: the provider's own id.
    await t.run((ctx) =>
      ctx.db.insert("outbox", {
        actionKey: "camp-1#person-1#m1",
        seatId,
        actionType: "message",
        stepId: "m1",
        state: "sent",
        attemptId: "camp-1#person-1#m1#1#0",
        fence: 0,
        claimedAt: T0 - 3 * DAY,
        sentAt: T0 - 3 * DAY,
        providerId: M1_ID,
        retriesUsed: 0,
        noRetry: false,
        attemptHistory: [],
        bodyHash: "hash-m1",
      }),
    );
    const actionKey = await actionKeyOf(t, enrollmentId, "m2");

    // Luka typed this in the LinkedIn app half an hour ago. No webhook, no
    // poll has stored it: it exists only in the conversation Unipile serves.
    const wire = (id: string, atMs: number, text: string) => ({
      object: "Message",
      id,
      chat_id: "chat-1",
      is_sender: 1,
      message_type: "MESSAGE",
      text,
      timestamp: new Date(atMs).toISOString(),
    });
    const chatFake = new FakeUnipile({
      ...RAW_FIXTURES,
      ...SYNTHETIC,
      "i_chat1.json": {
        status: 200,
        headers: {},
        body: {
          object: "MessageList",
          items: [wire(LUKA_ID, T0 - 30 * MIN, "saw your post on turnover, free for a quick call this week?"), wire(M1_ID, T0 - 3 * DAY, "thanks for connecting")],
          cursor: null,
        },
        _source: "synthetic",
      },
    } as FixtureTable);
    chatFake.on("GET", /\/api\/v1\/chats\/chat-1\/messages/, "i_chat1.json");
    armBaseRoutes(chatFake);
    installFetchStub(chatFake);
    const postMessages = () => chatFake.calls.filter((c) => c.method === "POST" && /\/chats\/[^/]+\/messages/.test(c.url));

    // m2's slot: the real reserve, then the real send action.
    const r = await reserveOne(t, slotIds[0]);
    expect(r.reserved).toBe(true);
    await runSend(t, { eventId: r.eventId!, attemptId: r.attemptId!, fence: r.fence! });

    expect(postMessages()).toHaveLength(0); // m2 never went out
    const held = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(held.enrollment?.attributionHold?.messageId).toBe(LUKA_ID);
    expect(held.enrollment?.state).toBe("m1_sent"); // released back, held
    expect(held.outbox?.state).toBe("released");
    expect(held.outbox?.reason).toBe("send:begin_refused");
    expect(held.seat.activeAttemptId).toBeUndefined();
    const sendRun = held.runs.find((run) => run.kind === "send");
    expect(sendRun?.stages[0]?.stops).toEqual([{ id: String(r.eventId), reason: "sequence:attribution_hold" }]);
    assertLedgerBalanced(held.runs);

    // The next reconcile pass, past the 5-minute budget. Nothing of ours is
    // in flight on this enrollment any more, so the message is Luka's.
    vi.setSystemTime(T0 + 10 * MIN);
    const report = await driveReconcile(t);
    expect(report.freshness.stops).toEqual([]);

    const after = await snapshot(t, { seatId, enrollmentId, actionKey, eventId: r.eventId! });
    expect(after.enrollment?.state).toBe("replied"); // human takeover, treated exactly like a reply
    expect(after.enrollment?.stopReason).toBe("sequence:replied");
    expect(after.enrollment?.attributionHold).toBeUndefined();
    expect(after.enrollment?.nextDueAt).toBeUndefined();
    const luka = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", LUKA_ID)).unique());
    expect(luka?.source).toBe("human");

    // The next slot finds nothing to send.
    const again = await reserveOne(t, slotIds[1]);
    expect(again.reserved).toBe(false);
    expect(postMessages()).toHaveLength(0);
    noNetworkLeaked();
    assertLedgerBalanced(after.runs);
  }, 20_000);
});
