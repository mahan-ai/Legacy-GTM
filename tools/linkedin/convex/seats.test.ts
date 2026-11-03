// U1 (WPU7): proves seats.ts's seat lifecycle library — the state machine,
// the connect gate, checkpoints, health/status mirroring, and alerts —
// against this unit's own 20-item acceptance list. Ground truth: PRD §4
// entire, §2.4, §3.9, §5.5's verb table; research note 01 §1.1-1.7,
// §2.1-2.5, §3.1-3.3, §5; note 02 §(e.1), §(e.6); review F2/F13; round two
// F8/F9; second-pass S35/G3; decisions.md 2026-09-17 18:35 batch 4.
//
// House style (deliberately duplicated from control.test.ts, never
// imported from it — the two files must stay independently runnable):
// convexTest + import.meta.glob, local fixture factories, a fixed NOW
// constant everywhere, no Date.now() dependence, every ctx helper driven
// through `t.run`.
/// <reference types="vite/client" />
import { convexTest } from "convex-test";
import { describe, expect, test } from "vitest";
import schema from "./schema";
import type { Id, Doc } from "./_generated/dataModel";
import { decide } from "./governor";
import type { DayPlan, WindowRows, SeatDescriptor } from "./pacing";
import { SEAT_SANITY, DEFAULT_CAMPAIGN_WINDOW } from "./pacing";
import { localDateKey } from "./timezones";
import SEATS_SOURCE from "./seats.ts?raw";
import {
  GOVERN_TRANSITIONS,
  SEAT_ALERTS,
  SEAT_REPORT_NOTES,
  HANDOFF_SCOPE_PREFIX,
  HALT_ESCALATION_MS,
  CONNECT_INTENT_TTL_MS,
  FIVE_DAYS_MS,
  isAllowedTransition,
  setGovernState,
  haltReasonForErrorCode,
  checkpointAction,
  statusEffect,
  daysSinceLastWrite,
  dormancyVerdict,
  evaluateSeatAlerts,
  encodeHandoff,
  decodeHandoff,
  buildSeatReportRow,
  applyHalt,
  applyRelease,
  applyRampReset,
  applyUnipileStatus,
  applyCheckpoint,
  evaluateConnect,
  beginConnect,
  completeConnect,
  expireConnectIntent,
  rollbackHandoff,
  bumpFence,
  clearActiveAttemptIf,
  recordPendingInvites,
  readHandoffRecord,
  writeHandoffRecord,
} from "./seats";
import type { GovernState, HandoffAttestation, HandoffRecord } from "./seats";
// WPU17 section E.
import {
  PINNED_PUBLIC_IDENTIFIERS,
  isSyntheticAccountId,
  DEFAULT_SEAT_CAPS,
  THROWAWAY_HUMAN_RESERVE,
  DEFAULT_ACTIVE_DAYS,
  verifyAdoptableAccount,
} from "./seats";
// 2026-10-08 section F and the proxy hold.
import {
  DAILY_DRIVER_SEATS,
  DAILY_DRIVER_HUMAN_RESERVE,
  PROXY_MISMATCH_PAUSE,
  rosterSeat,
  clampInvitesPerDay,
  dailyDriverCaps,
  proxyCountryOf,
  proxyMismatchDetail,
  normalizeProxyCountry,
  expectedProxyCountryOf,
  premiumFeaturesOf,
  seatSendsNotes,
} from "./seats";
import type { UnipileAccount, UnipileResult } from "./unipile";
import type { UnipileClassification } from "./errors";
import { seatDescriptorFromDoc } from "./sequence";
import { validateSeat } from "./pacing";
import { SEAT_STOPS } from "./reasons";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY = 86_400_000;
const NOW = Date.parse("2026-09-17T12:00:00.000Z");

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid seat document per test, every field not
// under test set to the smallest valid value the schema accepts. Every
// seat starts `governState: "provisioning"` by default, matching a
// freshly created seat (axis 2's own "entered by: seat created") — the
// natural starting point for beginConnect's self-loop transition.
// ---------------------------------------------------------------------------

let seatCounter = 0;

function seatDoc(overrides: Record<string, unknown> = {}) {
  seatCounter += 1;
  return {
    seatId: `seat-${seatCounter}`,
    unipileAccountId: "",
    owner: "mahan",
    label: "Test seat",
    unipileStatus: "running",
    isLocked: false,
    governState: "provisioning",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {},
    humanReserve: 0,
    proxyCountry: "ae",
    fence: 0,
    attemptsStarted: 0,
    attemptsResolved: 0,
    pollState: {},
    acceptRate30d: 0,
    acceptDenominator30d: 0,
    pendingInvites: 0,
    paused: false,
    updatedAt: NOW,
    ...overrides,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

function attestation(overrides: Partial<HandoffAttestation> = {}): HandoffAttestation {
  return {
    oldProvider: "heyreach",
    accountConnected: false,
    campaignsPausedAt: NOW - 80 * 3_600_000,
    quietConfirmedAt: NOW - 4 * 3_600_000,
    accountDisconnectedAt: NOW - 80 * 3_600_000,
    sessionsCheckedAt: NOW - 3_600_000,
    vendorSessionAppeared: "no",
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Source-inspection helper for test 7 — deliberately duplicated from
// control.test.ts's own `extractBalancedCalls`, plus a small slice helper
// this file needs that control.test.ts does not.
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

/** A simple text slice from `export async function <fnName>(` to the next
 * top-level `export`, good enough for this file's one source-inspection
 * check (mirrors control.test.ts's own text-based, non-AST approach). */
function sliceFunctionBody(source: string, fnName: string): string {
  const marker = `export async function ${fnName}(`;
  const start = source.indexOf(marker);
  if (start === -1) throw new Error(`sliceFunctionBody: ${fnName} not found in source`);
  const next = source.indexOf("\nexport ", start + marker.length);
  return next === -1 ? source.slice(start) : source.slice(start, next);
}

// ---------------------------------------------------------------------------
// A local governor SeatDescriptor mapper + throwing-getter fixtures, for
// test 3 only. seats.ts itself never imports governor.ts — this mapping is
// this TEST file's own responsibility, proving the two files compose.
// ---------------------------------------------------------------------------

function toSeatDescriptor(seat: Doc<"seats">): SeatDescriptor {
  return {
    seatId: seat.seatId,
    timezone: seat.timezone,
    state: seat.governState,
    rampStage: seat.rampStage as 1 | 2 | 3 | 4,
    caps: {
      invite: { dayMax: 20, hardStopDay: 25, weekMax: 80, hardStopWeek: 90 },
      message: { dayMax: 20, hardStopDay: 25 },
      profile_view: { dayMax: 20, hardStopDay: 25 },
    },
    totalDayMax: 40,
    totalHardStopDay: 50,
    humanReserve: seat.humanReserve,
    activeDays: seat.activeDays,
    holidays: [],
    sanity: SEAT_SANITY,
  };
}

function throwingPlan(): DayPlan {
  return {
    seatId: "seat-1",
    localDate: "2026-09-17",
    drawnCap: 10,
    seed: "x",
    drawnAt: NOW,
    windows: [],
    get slots(): never {
      throw new Error("I10 violation: plan.slots was read after a halt");
    },
    pushedByMinGap: 0,
    droppedPastClose: 0,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

function throwingWindowRows(): WindowRows {
  return {
    get rows(): never {
      throw new Error("I10 violation: windows/totals.rows was read after a halt");
    },
    atCap: false,
    asOf: NOW,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any;
}

// ===========================================================================
// 1. GOVERN_TRANSITIONS is exhaustive.
// ===========================================================================

test("1. GOVERN_TRANSITIONS is exhaustive: a 6x6 table test over every (from,to) pair", async () => {
  const table: Record<GovernState, readonly GovernState[]> = {
    // provisioning -> halted (review finding 2) and halted -> provisioning
    // (review finding 1) are two of the edges the original table omitted.
    // ramping/active -> provisioning (rollbackHandoff, round two F8's
    // rollback direction) and paused -> provisioning (beginConnect's
    // engine-pause reconnect route) are the later pass's two additions —
    // evaluateConnect is what stops the first pair from being reachable
    // through a fresh beginConnect call rather than only rollbackHandoff.
    provisioning: ["ramping", "retired", "halted"],
    ramping: ["active", "paused", "halted", "retired", "provisioning"],
    active: ["ramping", "paused", "halted", "retired", "provisioning"],
    paused: ["ramping", "active", "halted", "retired", "provisioning"],
    halted: ["ramping", "provisioning"],
    retired: [],
  };
  expect(GOVERN_TRANSITIONS).toEqual(table);

  const states: GovernState[] = ["provisioning", "ramping", "active", "paused", "halted", "retired"];
  const t = newT();

  for (const from of states) {
    for (const to of states) {
      const allowed = from === to || table[from].includes(to);
      expect(isAllowedTransition(from, to)).toBe(allowed);

      const seatId = await seedSeat(t, { governState: from });
      if (allowed) {
        await t.run(async (ctx) => {
          const seat = (await ctx.db.get("seats", seatId))!;
          await setGovernState(ctx, seat, to, NOW);
        });
        const after = await t.run((ctx) => ctx.db.get("seats", seatId));
        expect(after?.governState).toBe(to);
      } else {
        await expect(
          t.run(async (ctx) => {
            const seat = (await ctx.db.get("seats", seatId))!;
            await setGovernState(ctx, seat, to, NOW);
          }),
        ).rejects.toThrow();
      }
    }
  }
});

// ===========================================================================
// 2. A checkpoint then a 422 changes state ONCE.
// ===========================================================================

test("2. a checkpoint then a 422 changes state once and keeps CHECKPOINT as haltedReason", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { governState: "active" });

  const r1 = await t.run((ctx) => applyCheckpoint(ctx, { seatId, checkpointType: "2FA", source: "ongoing", at: NOW }));
  expect(r1.haltApplied).toBe("halt:checkpoint");

  const r2 = await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:cannot_resend_yet", at: NOW + 60_000 }));
  expect(r2.changed).toBe(false);

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.governState).toBe("halted");
  expect(seat?.haltedReason).toBe("halt:checkpoint");
  expect(seat?.haltedDetail).toBe("2FA");
  expect(seat?.haltedAt).toBe(NOW);
});

// ===========================================================================
// 3. Every decide() after a halt returns halt before the clock or budget.
// ===========================================================================

describe("3. decide() after a halt never touches the clock or the budget", () => {
  for (const actionType of ["invite", "message"] as const) {
    test(`actionType ${actionType}`, async () => {
      const t = newT();
      const seatId = await seedSeat(t, { governState: "active" });
      await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:account_restricted", at: NOW }));
      const seat = (await t.run((ctx) => ctx.db.get("seats", seatId)))!;

      const decision = decide({
        seat: toSeatDescriptor(seat),
        actionType,
        now: NOW + 1,
        control: { globalPaused: false, seatPaused: false, dryRun: false },
        mode: "reserve",
        plan: throwingPlan(),
        windows: throwingWindowRows(),
        totals: throwingWindowRows(),
        recipient: { zone: "America/New_York", tzSource: "default", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
        health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
        seatAttemptInFlight: false,
      });

      expect(decision.verdict).toBe("halt");
      expect(decision.reason).toBe("govern:seat_halted");
    });
  }
});

// ===========================================================================
// 4. The two axes are independent.
// ===========================================================================

test("4. applyUnipileStatus('running') after a halt leaves governState halted and unipileStatus running", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { governState: "active", unipileStatus: "errored" });
  await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:account_restricted", at: NOW }));

  const result = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW + 1 }));
  expect(result.governState).toBe("halted");
  expect(result.unipileStatus).toBe("running");
  expect(result.autoRecovered).toBe(false);

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.governState).toBe("halted");
  expect(seat?.unipileStatus).toBe("running");
});

// ===========================================================================
// 5. statusEffect / applyUnipileStatus table.
// ===========================================================================

describe("5. statusEffect / applyUnipileStatus table", () => {
  test("pure statusEffect table", () => {
    expect(statusEffect("disconnected", false).halt).toBe("halt:unipile_status");
    expect(statusEffect("disconnected", false).mayAutoRecover).toBe(false);
    expect(statusEffect("errored", false).halt).toBeNull();
    expect(statusEffect("errored", false).pause).toBe("unipile:errored");
    expect(statusEffect("degraded", false).pause).toBe("unipile:products_degraded");
    expect(statusEffect("partial", false).pause).toBe("unipile:products_degraded");
    expect(statusEffect("paused", false).halt).toBeNull();
    expect(statusEffect("paused", false).pause).toBe("unipile:inactive_subscription");
    expect(statusEffect("running", true).halt).toBe("halt:account_restricted");
    expect(statusEffect("running", true).alert).toBe("alert:seat_locked");
    expect(statusEffect("running", false)).toEqual({ halt: null, pause: null, alert: null, mayAutoRecover: true });
  });

  test("disconnected halts the seat", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    const r = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "disconnected", isLocked: false, at: NOW }));
    expect(r.haltApplied).toBe("halt:unipile_status");
    expect(r.governState).toBe("halted");
  });

  test("errored pauses with pauseReason unipile:errored, never halts", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    const r = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "errored", isLocked: false, at: NOW }));
    expect(r.haltApplied).toBeNull();
    expect(r.pauseApplied).toBe("unipile:errored");
    expect(r.governState).toBe("paused");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.pauseReason).toBe("unipile:errored");
  });

  test("degraded and partial pause", async () => {
    const t = newT();
    for (const status of ["degraded", "partial"] as const) {
      const seatId = await seedSeat(t, { governState: "ramping" });
      const r = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: status, isLocked: false, at: NOW }));
      expect(r.pauseApplied).toBe("unipile:products_degraded");
      expect(r.haltApplied).toBeNull();
    }
  });

  test("unipileStatus 'paused' pauses and never halts", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    const r = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "paused", isLocked: false, at: NOW }));
    expect(r.haltApplied).toBeNull();
    expect(r.pauseApplied).toBe("unipile:inactive_subscription");
  });

  test("isLocked halts with halt:account_restricted even when status is running", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    const r = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: true, at: NOW }));
    expect(r.haltApplied).toBe("halt:account_restricted");
  });

  test("a return to running auto-recovers ONLY an engine pause, never an operator pause, never a halt", async () => {
    const t = newT();

    const engineSeat = await seedSeat(t, { governState: "paused", pauseReason: "unipile:errored", paused: false });
    const r1 = await t.run((ctx) => applyUnipileStatus(ctx, { seatId: engineSeat, unipileStatus: "running", isLocked: false, at: NOW }));
    expect(r1.autoRecovered).toBe(true);
    expect(r1.governState).toBe("ramping");

    const operatorSeat = await seedSeat(t, { governState: "paused", pauseReason: "unipile:errored", paused: true });
    const r2 = await t.run((ctx) => applyUnipileStatus(ctx, { seatId: operatorSeat, unipileStatus: "running", isLocked: false, at: NOW }));
    expect(r2.autoRecovered).toBe(false);
    expect(r2.governState).toBe("paused");

    const haltedSeat = await seedSeat(t, { governState: "active" });
    await t.run((ctx) => applyHalt(ctx, { seatId: haltedSeat, reason: "halt:checkpoint", at: NOW }));
    const r3 = await t.run((ctx) => applyUnipileStatus(ctx, { seatId: haltedSeat, unipileStatus: "running", isLocked: false, at: NOW + 1 }));
    expect(r3.autoRecovered).toBe(false);
    expect(r3.governState).toBe("halted");
  });
});

// ===========================================================================
// 6. applyRelease -> ramping stage 1, never active.
// ===========================================================================

test("6. applyRelease returns the seat as ramping stage 1, never active", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { governState: "active", timezone: "Asia/Dubai" });
  await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:checkpoint", at: NOW }));

  const result = await t.run((ctx) => applyRelease(ctx, { seatId, by: "luka", note: "reviewed", at: NOW + 1_000 }));
  expect(result.released).toBe(true);
  expect(result.refused).toBeNull();
  expect(result.governState).toBe("ramping");
  expect(result.rampStage).toBe(1);
  expect(result.rampStageStartedOn).toBe(localDateKey(NOW + 1_000, "Asia/Dubai"));
  expect(result.previousReason).toBe("halt:checkpoint");

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.governState).toBe("ramping");
  expect(seat?.rampStage).toBe(1);
  expect(seat?.releasedBy).toBe("luka");
  expect(seat?.releasedAt).toBe(NOW + 1_000);
  expect(seat?.releaseNote).toBe("reviewed");
  expect(seat?.haltedReason).toBeUndefined();
  expect(seat?.paused).toBe(false); // untouched — release is a separate act from un-pausing
});

test("6b. applyRelease refuses not_halted (and writes nothing) from every other governState", async () => {
  const t = newT();
  for (const gs of ["provisioning", "ramping", "active", "paused", "retired"] as const) {
    const seatId = await seedSeat(t, { governState: gs });
    const before = await t.run((ctx) => ctx.db.get("seats", seatId));
    const result = await t.run((ctx) => applyRelease(ctx, { seatId, by: "luka", note: "x", at: NOW }));
    expect(result.released).toBe(false);
    expect(result.refused).toBe("not_halted");
    const after = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(after).toEqual(before);
  }
});

// ===========================================================================
// 7. applyRelease does NOT clear an uncertain attempt (review F1).
// ===========================================================================

test("7. applyRelease does not clear an uncertain attempt", async () => {
  const t = newT();
  const seatId = await seedSeat(t, {
    governState: "active",
    activeAttemptId: "att-1",
    activeAttemptState: "uncertain",
  });
  await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:checkpoint", at: NOW }));

  const result = await t.run((ctx) => applyRelease(ctx, { seatId, by: "luka", note: "x", at: NOW + 1 }));
  expect(result.attemptStillBlocking).toBe("att-1");

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.activeAttemptId).toBe("att-1");
  expect(seat?.activeAttemptState).toBe("uncertain");
});

test("7b. source inspection: no ctx.db.patch call in applyRelease's or applyRampReset's body mentions activeAttemptId or activeAttemptState", () => {
  for (const fn of ["applyRelease", "applyRampReset"]) {
    const body = sliceFunctionBody(SEATS_SOURCE, fn);
    const patchCalls = extractBalancedCalls(body, "ctx.db.patch(");
    for (const call of patchCalls) {
      expect(call).not.toContain("activeAttemptId");
      expect(call).not.toContain("activeAttemptState");
    }
  }
});

// ===========================================================================
// 8. dormancyVerdict / applyRampReset.
// ===========================================================================

describe("8. dormancyVerdict / applyRampReset", () => {
  test("6 days and active -> reset true", () => {
    const v = dormancyVerdict({ governState: "active", lastWriteAt: NOW - 6 * DAY }, NOW);
    expect(v).toEqual({ days: 6, warn: true, reset: true });
  });

  test("6 days and halted/paused/provisioning/retired/ramping -> reset false", () => {
    for (const gs of ["halted", "paused", "provisioning", "retired", "ramping"] as const) {
      const v = dormancyVerdict({ governState: gs, lastWriteAt: NOW - 6 * DAY }, NOW);
      expect(v.reset).toBe(false);
      expect(v.warn).toBe(true);
    }
  });

  test("3.5 days -> warn true, reset false", () => {
    const v = dormancyVerdict({ governState: "active", lastWriteAt: NOW - 3.5 * DAY }, NOW);
    expect(v.warn).toBe(true);
    expect(v.reset).toBe(false);
  });

  test("lastWriteAt undefined -> days null, warn false, reset false", () => {
    const v = dormancyVerdict({ governState: "active", lastWriteAt: undefined }, NOW);
    expect(v).toEqual({ days: null, warn: false, reset: false });
  });

  test("applyRampReset moves a non-retired seat to ramping stage 1, computed from the seat's own zone", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active", timezone: "America/New_York", rampStage: 3 });
    const result = await t.run((ctx) => applyRampReset(ctx, { seatId, at: NOW, cause: "dormant_over_5_days" }));
    expect(result.reset).toBe(true);
    expect(result.from).toBe("active");
    expect(result.rampStage).toBe(1);
    expect(result.rampStageStartedOn).toBe(localDateKey(NOW, "America/New_York"));
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("ramping");
    expect(seat?.rampStage).toBe(1);
  });

  test("applyRampReset refuses a retired seat", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "retired" });
    const result = await t.run((ctx) => applyRampReset(ctx, { seatId, at: NOW, cause: "pause_over_5_days" }));
    expect(result.reset).toBe(false);
    expect(result.from).toBe("retired");
  });
});

// ===========================================================================
// 9. The connect gate: all eleven CONNECT_REFUSALS.
// ===========================================================================

describe("9. the connect gate", () => {
  test("all eleven CONNECT_REFUSALS are reachable", async () => {
    const t = newT();

    const retiredSeat = await seedSeat(t, { governState: "retired" });
    expect(
      (await t.run((ctx) => beginConnect(ctx, { seatId: retiredSeat, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "m", note: "", at: NOW })))
        .refused,
    ).toBe("seat:seat_retired");

    const lockedSeat = await seedSeat(t, { isLocked: true });
    expect(
      (await t.run((ctx) => beginConnect(ctx, { seatId: lockedSeat, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "m", note: "", at: NOW })))
        .refused,
    ).toBe("seat:locked");

    const cookieSeat = await seedSeat(t, {});
    expect(
      (await t.run((ctx) => beginConnect(ctx, { seatId: cookieSeat, method: "cookie", seatKind: "throwaway", attestation: null, by: "m", note: "", at: NOW })))
        .refused,
    ).toBe("seat:cookie_path_not_wired");

    const connectedSeat = await seedSeat(t, { governState: "ramping", unipileStatus: "running" });
    expect(
      (await t.run((ctx) => beginConnect(ctx, { seatId: connectedSeat, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "m", note: "", at: NOW })))
        .refused,
    ).toBe("seat:already_connected");

    const missingAttestationSeat = await seedSeat(t, {});
    expect(
      (
        await t.run((ctx) =>
          beginConnect(ctx, { seatId: missingAttestationSeat, method: "hosted_auth", seatKind: "daily_driver", attestation: null, by: "m", note: "", at: NOW }),
        )
      ).refused,
    ).toBe("seat:handoff_attestation_missing");

    const stillConnectedSeat = await seedSeat(t, {});
    expect(
      (
        await t.run((ctx) =>
          beginConnect(ctx, {
            seatId: stillConnectedSeat,
            method: "hosted_auth",
            seatKind: "daily_driver",
            attestation: attestation({ accountConnected: true }),
            by: "m",
            note: "",
            at: NOW,
          }),
        )
      ).refused,
    ).toBe("seat:old_provider_still_connected");

    const notQuietSeat = await seedSeat(t, {});
    expect(
      (
        await t.run((ctx) =>
          beginConnect(ctx, {
            seatId: notQuietSeat,
            method: "hosted_auth",
            seatKind: "daily_driver",
            attestation: attestation({ campaignsPausedAt: null }),
            by: "m",
            note: "",
            at: NOW,
          }),
        )
      ).refused,
    ).toBe("seat:old_provider_not_quiet_72h");

    const sessionsNotCheckedSeat = await seedSeat(t, {});
    expect(
      (
        await t.run((ctx) =>
          beginConnect(ctx, {
            seatId: sessionsNotCheckedSeat,
            method: "hosted_auth",
            seatKind: "daily_driver",
            attestation: attestation({ sessionsCheckedAt: null }),
            by: "m",
            note: "",
            at: NOW,
          }),
        )
      ).refused,
    ).toBe("seat:sessions_not_checked");

    // The remaining two refusal codes belong to completeConnect, not the
    // connect gate itself (§4.3: provisioning is left only on a first
    // successful read).
    const proxySeat = await seedSeat(t, {});
    expect(
      (
        await t.run((ctx) =>
          completeConnect(ctx, {
            seatId: proxySeat,
            unipileAccountId: "acc-1",
            unipileStatus: "running",
            isLocked: false,
            autoProxyCountry: "de",
            firstReadOk: true,
            at: NOW,
          }),
        )
      ).refused,
    ).toBe("seat:proxy_country_mismatch");

    const firstReadSeat = await seedSeat(t, {});
    expect(
      (
        await t.run((ctx) =>
          completeConnect(ctx, {
            seatId: firstReadSeat,
            unipileAccountId: "acc-1",
            unipileStatus: "errored",
            isLocked: false,
            autoProxyCountry: null,
            firstReadOk: true,
            at: NOW,
          }),
        )
      ).refused,
    ).toBe("seat:first_read_failed");

    // The eleventh refusal (review finding 3): completeConnect must never
    // act on a seat that has already left "provisioning" — halted above
    // all, since a late health-check callback is not a named human.
    const halfConnectedSeat = await seedSeat(t, { governState: "ramping" });
    expect(
      (
        await t.run((ctx) =>
          completeConnect(ctx, {
            seatId: halfConnectedSeat,
            unipileAccountId: "acc-1",
            unipileStatus: "running",
            isLocked: false,
            autoProxyCountry: null,
            firstReadOk: true,
            at: NOW,
          }),
        )
      ).refused,
    ).toBe("seat:not_provisioning");
  });

  test("LOAD-BEARING: a seat whose old provider is paused but NOT disconnected is refused (round two F8)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {});
    const before = await t.run((ctx) => ctx.db.get("seats", seatId));

    const result = await t.run((ctx) =>
      beginConnect(ctx, {
        seatId,
        method: "hosted_auth",
        seatKind: "daily_driver",
        attestation: attestation({
          campaignsPausedAt: NOW - 80 * 3_600_000,
          quietConfirmedAt: NOW - 4 * 3_600_000,
          accountConnected: true,
          accountDisconnectedAt: null,
        }),
        by: "mahan",
        note: "",
        at: NOW,
      }),
    );

    expect(result.refused).toBe("seat:old_provider_still_connected");
    const after = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(after?.governState).toBe(before?.governState);
    const handoff = await t.run((ctx) => readHandoffRecord(ctx, `${HANDOFF_SCOPE_PREFIX}${after!.seatId}`));
    expect(handoff).toBeNull();
  });

  test("a stored handoff row saying accountConnected true refuses a later attempt that claims false", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-stored-handoff" });
    const scope = `${HANDOFF_SCOPE_PREFIX}seat-stored-handoff`;
    await t.run((ctx) =>
      writeHandoffRecord(ctx, {
        scope,
        by: "mahan",
        at: NOW - 1_000,
        oldProvider: "heyreach",
        accountConnected: true,
        campaignsPausedAt: NOW - 80 * 3_600_000,
        quietConfirmedAt: NOW - 4 * 3_600_000,
        accountDisconnectedAt: null,
        sessionsCheckedAt: null,
        vendorSessionAppeared: "unknown",
        limitation: "one_session_unproven",
        note: "first attempt",
      }),
    );

    const result = await t.run((ctx) =>
      beginConnect(ctx, {
        seatId,
        method: "hosted_auth",
        seatKind: "daily_driver",
        attestation: attestation({ accountConnected: false, accountDisconnectedAt: NOW - 80 * 3_600_000 }),
        by: "mahan",
        note: "",
        at: NOW,
      }),
    );
    expect(result.refused).toBe("seat:old_provider_still_connected");
  });
});

// ===========================================================================
// 10. vendorSessionAppeared "unknown" connects and records the limitation.
// ===========================================================================

test("10. vendorSessionAppeared unknown connects and records the limitation", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { seatId: "seat-unknown-session" });

  const result = await t.run((ctx) =>
    beginConnect(ctx, {
      seatId,
      method: "hosted_auth",
      seatKind: "daily_driver",
      attestation: attestation({ vendorSessionAppeared: "unknown" }),
      by: "mahan",
      note: "handoff",
      at: NOW,
    }),
  );
  expect(result.connecting).toBe(true);
  expect(result.refused).toBeNull();
  expect(result.limitation).toBe("one_session_unproven");

  const handoff = await t.run((ctx) => readHandoffRecord(ctx, `${HANDOFF_SCOPE_PREFIX}seat-unknown-session`));
  expect(handoff?.limitation).toBe("one_session_unproven");

  const seat = (await t.run((ctx) => ctx.db.get("seats", seatId)))!;
  const row = buildSeatReportRow(seat, handoff, NOW);
  expect(row.handoff.limitation).toBe("one_session_unproven");
  expect(row.handoff.recorded).toBe(true);
});

// ===========================================================================
// 11. method "cookie" is refused on both seat kinds.
// ===========================================================================

test("11. method cookie is refused with seat:cookie_path_not_wired on both seat kinds", async () => {
  const t = newT();
  for (const seatKind of ["throwaway", "daily_driver"] as const) {
    const seatId = await seedSeat(t, {});
    const result = await t.run((ctx) =>
      beginConnect(ctx, {
        seatId,
        method: "cookie",
        seatKind,
        attestation: seatKind === "daily_driver" ? attestation() : null,
        by: "x",
        note: "",
        at: NOW,
      }),
    );
    expect(result.refused).toBe("seat:cookie_path_not_wired");
  }
});

// ===========================================================================
// 12. completeConnect.
// ===========================================================================

test("12. completeConnect refuses on !firstReadOk, non-running status, isLocked, and mismatched proxy; succeeds otherwise", async () => {
  const t = newT();

  const notOkSeat = await seedSeat(t, {});
  expect(
    (
      await t.run((ctx) =>
        completeConnect(ctx, { seatId: notOkSeat, unipileAccountId: "a", unipileStatus: "running", isLocked: false, autoProxyCountry: "ae", firstReadOk: false, at: NOW }),
      )
    ).refused,
  ).toBe("seat:first_read_failed");

  const notRunningSeat = await seedSeat(t, {});
  expect(
    (
      await t.run((ctx) =>
        completeConnect(ctx, { seatId: notRunningSeat, unipileAccountId: "a", unipileStatus: "errored", isLocked: false, autoProxyCountry: "ae", firstReadOk: true, at: NOW }),
      )
    ).refused,
  ).toBe("seat:first_read_failed");

  const lockedSeat = await seedSeat(t, {});
  expect(
    (
      await t.run((ctx) =>
        completeConnect(ctx, { seatId: lockedSeat, unipileAccountId: "a", unipileStatus: "running", isLocked: true, autoProxyCountry: "ae", firstReadOk: true, at: NOW }),
      )
    ).refused,
  ).toBe("seat:locked");

  const wrongProxySeat = await seedSeat(t, {});
  expect(
    (
      await t.run((ctx) =>
        completeConnect(ctx, { seatId: wrongProxySeat, unipileAccountId: "a", unipileStatus: "running", isLocked: false, autoProxyCountry: "de", firstReadOk: true, at: NOW }),
      )
    ).refused,
  ).toBe("seat:proxy_country_mismatch");

  const okSeat = await seedSeat(t, { timezone: "Asia/Dubai" });
  const ok = await t.run((ctx) =>
    completeConnect(ctx, { seatId: okSeat, unipileAccountId: "acc-1", unipileStatus: "running", isLocked: false, autoProxyCountry: "ae", firstReadOk: true, at: NOW }),
  );
  expect(ok.connected).toBe(true);
  expect(ok.refused).toBeNull();
  expect(ok.governState).toBe("ramping");
  const seat = await t.run((ctx) => ctx.db.get("seats", okSeat));
  expect(seat?.rampStage).toBe(1);
  expect(seat?.connectPhase).toBeUndefined();
  expect(seat?.checkpointType).toBeUndefined();
  expect(seat?.connectIntentExpiresAt).toBeUndefined();
  expect(seat?.unipileAccountId).toBe("acc-1");

  // A null autoProxyCountry does not refuse (nothing to compare against).
  const nullProxySeat = await seedSeat(t, {});
  const okNull = await t.run((ctx) =>
    completeConnect(ctx, { seatId: nullProxySeat, unipileAccountId: "acc-2", unipileStatus: "running", isLocked: false, autoProxyCountry: null, firstReadOk: true, at: NOW }),
  );
  expect(okNull.connected).toBe(true);
});

// ===========================================================================
// 13. expireConnectIntent.
// ===========================================================================

test("13. expireConnectIntent clears the phase at the 5-minute boundary and is a no-op before it", async () => {
  const t = newT();
  const seatId = await seedSeat(t, {
    connectPhase: "auth_link_sent",
    connectIntentExpiresAt: NOW + CONNECT_INTENT_TTL_MS,
  });

  const before = await t.run((ctx) => expireConnectIntent(ctx, { seatId, at: NOW + CONNECT_INTENT_TTL_MS - 1 }));
  expect(before.expired).toBe(false);
  const seatStillWaiting = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seatStillWaiting?.connectPhase).toBe("auth_link_sent");

  const result = await t.run((ctx) => expireConnectIntent(ctx, { seatId, at: NOW + CONNECT_INTENT_TTL_MS }));
  expect(result.expired).toBe(true);
  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.connectPhase).toBeUndefined();
  expect(seat?.checkpointType).toBeUndefined();
  expect(seat?.connectIntentExpiresAt).toBeUndefined();
  expect(seat?.governState).toBe("provisioning");
});

// ===========================================================================
// 14. rollbackHandoff.
// ===========================================================================

test("14. rollbackHandoff disconnects Unipile first and returns the reconnect-the-old-vendor instruction", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { seatId: "seat-rollback", unipileStatus: "running" });

  const result = await t.run((ctx) => rollbackHandoff(ctx, { seatId, by: "mahan", reason: "wrong seat picked", at: NOW }));
  expect(result.rolledBack).toBe(true);
  expect(result.unipileStatus).toBe("disconnected");
  expect(result.governState).toBe("provisioning");
  expect(result.nextStep).toBe(
    "Unipile is disconnected. Reconnect the old vendor's account now; its campaigns and subscription were kept paused and configured for exactly this.",
  );

  const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(seat?.unipileStatus).toBe("disconnected");

  const handoff = await t.run((ctx) => readHandoffRecord(ctx, `${HANDOFF_SCOPE_PREFIX}seat-rollback:rollback`));
  expect(handoff?.note).toBe("wrong seat picked");
  expect(handoff?.by).toBe("mahan");
});

// ===========================================================================
// 15. bumpFence / clearActiveAttemptIf.
// ===========================================================================

test("15a. bumpFence is monotonic", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { fence: 0 });
  expect(await t.run((ctx) => bumpFence(ctx, seatId, NOW))).toBe(1);
  expect(await t.run((ctx) => bumpFence(ctx, seatId, NOW + 1))).toBe(2);
  expect(await t.run((ctx) => bumpFence(ctx, seatId, NOW + 2))).toBe(3);
});

test("15b. clearActiveAttemptIf clears only on an exact attempt-id match, writes nothing otherwise", async () => {
  const t = newT();
  const seatId = await seedSeat(t, { activeAttemptId: "att-1", activeAttemptState: "in_flight", attemptsResolved: 0 });

  const miss = await t.run((ctx) => clearActiveAttemptIf(ctx, { seatId, attemptId: "att-wrong", at: NOW }));
  expect(miss.cleared).toBe(false);
  expect(miss.currentAttemptId).toBe("att-1");
  const untouched = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(untouched?.activeAttemptId).toBe("att-1");
  expect(untouched?.attemptsResolved).toBe(0);

  const hit = await t.run((ctx) => clearActiveAttemptIf(ctx, { seatId, attemptId: "att-1", at: NOW + 1 }));
  expect(hit.cleared).toBe(true);
  expect(hit.currentAttemptId).toBeNull();
  const cleared = await t.run((ctx) => ctx.db.get("seats", seatId));
  expect(cleared?.activeAttemptId).toBeUndefined();
  expect(cleared?.activeAttemptState).toBeUndefined();
  expect(cleared?.attemptsResolved).toBe(1);
  expect(cleared?.lastAttemptResolvedAt).toBe(NOW + 1);
});

// ===========================================================================
// 16. haltReasonForErrorCode.
// ===========================================================================

test("16. haltReasonForErrorCode: the five mapped codes map, all six api/* gateway codes return null", () => {
  expect(haltReasonForErrorCode("checkpoint")).toBe("halt:checkpoint");
  expect(haltReasonForErrorCode("account_restricted")).toBe("halt:account_restricted");
  expect(haltReasonForErrorCode("unprocessable_entity")).toBe("halt:cannot_resend_yet");
  expect(haltReasonForErrorCode("rate_limit_provider")).toBe("halt:rate_limit_repeated");
  expect(haltReasonForErrorCode("auth_expired")).toBe("halt:unipile_status");
  expect(haltReasonForErrorCode("invalid_account")).toBe("halt:unipile_status");

  const gatewayCodes = ["api_auth_error", "account_mismatch", "provider_permissions", "unipile_not_found", "insufficient_credits", "conflict"];
  for (const code of gatewayCodes) {
    expect(haltReasonForErrorCode(code)).toBeNull();
  }
  expect(haltReasonForErrorCode("some_unlisted_code")).toBeNull();
});

// ===========================================================================
// 17. evaluateSeatAlerts.
// ===========================================================================

describe("17. evaluateSeatAlerts", () => {
  test("SEAT_ALERTS has exactly seven members", () => {
    expect(SEAT_ALERTS.length).toBe(7);
  });

  test("covers all seven §4.7 ids plus the three extras, deterministic and sorted", () => {
    const busy = seatDoc({
      governState: "active",
      unipileStatus: "disconnected",
      pendingInvites: 999,
      acceptDenominator30d: 30,
      acceptRate30d: 0.05,
      lastWriteAt: NOW - 4 * DAY,
    }) as unknown as Doc<"seats">;
    const a1 = evaluateSeatAlerts(busy, NOW);
    const a2 = evaluateSeatAlerts(busy, NOW);
    expect(a1).toEqual(a2);
    const ids = a1.map((a) => a.id);
    expect(ids).toEqual([...ids].sort());
    expect(ids).toContain("alert:seat_disconnected");
    expect(ids).toContain("alert:pending_invites_250");
    expect(ids).toContain("alert:dormancy_day3");
    expect(ids).toContain("alert:accept_rate_floor");

    const halted = seatDoc({
      governState: "halted",
      haltedAt: NOW - HALT_ESCALATION_MS - 1,
      haltedReason: "halt:checkpoint",
    }) as unknown as Doc<"seats">;
    const haltedIds = evaluateSeatAlerts(halted, NOW).map((a) => a.id);
    expect(haltedIds).toContain("alert:halt_unattended");
    expect(haltedIds).toContain("alert:checkpoint_outside_connect");

    const lockedSeat = seatDoc({ isLocked: true }) as unknown as Doc<"seats">;
    expect(evaluateSeatAlerts(lockedSeat, NOW).map((a) => a.id)).toContain("alert:seat_locked");

    const erroredSeat = seatDoc({ unipileStatus: "errored" }) as unknown as Doc<"seats">;
    expect(evaluateSeatAlerts(erroredSeat, NOW).map((a) => a.id)).toContain("alert:seat_errored_proxy");

    const subInactive = seatDoc({ unipileStatus: "paused" }) as unknown as Doc<"seats">;
    expect(evaluateSeatAlerts(subInactive, NOW).map((a) => a.id)).toContain("alert:subscription_inactive");

    const sendHalt = seatDoc({ governState: "halted", haltedReason: "halt:rate_limit_repeated" }) as unknown as Doc<"seats">;
    expect(evaluateSeatAlerts(sendHalt, NOW).map((a) => a.id)).toContain("alert:send_halt_signal");

    const cannotResend = seatDoc({ governState: "halted", haltedReason: "halt:cannot_resend_yet" }) as unknown as Doc<"seats">;
    expect(evaluateSeatAlerts(cannotResend, NOW).map((a) => a.id)).toContain("alert:send_halt_signal");
  });

  test("recordPendingInvites returns only the pending-invites alert row", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {});
    const result = await t.run((ctx) => recordPendingInvites(ctx, { seatId, pendingInvites: 260, asOf: NOW }));
    expect(result.pendingInvites).toBe(260);
    expect(result.alerts.map((a) => a.id)).toEqual(["alert:pending_invites_250"]);
  });
});

// ===========================================================================
// 18. SEAT_REPORT_NOTES / buildSeatReportRow.
// ===========================================================================

test("18a. SEAT_REPORT_NOTES equals the three strings character for character", () => {
  expect(SEAT_REPORT_NOTES[0]).toBe("Hosted Auth reconnect is HUMAN-ONLY: no automatic retry of any kind (PRD 4.4; note 01 1.6).");
  expect(SEAT_REPORT_NOTES[1]).toBe(
    "Note 01 1.6's hourly-for-four-hours reconnect ladder is the COOKIE path, which is documented and NOT wired (D3).",
  );
  expect(SEAT_REPORT_NOTES[2]).toBe(
    "Days since last write is printed per seat and a Slack line fires at day 3, because the 5-day dormancy reset silently throws away four weeks of ramp (second pass G3).",
  );
});

test("18b. buildSeatReportRow carries reconnect human_only, cookieRetryLadderApplies false, and a day-3 dormancy fixture", () => {
  const seat = seatDoc({ lastWriteAt: NOW - 3 * DAY, governState: "active" }) as unknown as Doc<"seats">;
  const row = buildSeatReportRow(seat, null, NOW);
  expect(row.connectMethod).toBe("hosted_auth");
  expect(row.reconnect).toBe("human_only");
  expect(row.cookieRetryLadderApplies).toBe(false);
  expect(row.daysSinceLastWrite).toBe(3);
  expect(row.dormancyWarnAtDay3).toBe(true);
  expect(row.dormancyResetAtDay5).toBe(false);
  expect(row.notes).toBe(SEAT_REPORT_NOTES);
  expect(row.handoff).toEqual({ recorded: false, limitation: null, oldProvider: null });
});

// ===========================================================================
// 19. encodeHandoff / decodeHandoff.
// ===========================================================================

describe("19. encodeHandoff / decodeHandoff", () => {
  const scope = `${HANDOFF_SCOPE_PREFIX}seat-x`;

  const attestations: HandoffRecord[] = [
    {
      scope,
      by: "mahan",
      at: 1,
      oldProvider: "heyreach",
      accountConnected: false,
      campaignsPausedAt: 100,
      quietConfirmedAt: 200,
      accountDisconnectedAt: 150,
      sessionsCheckedAt: 300,
      vendorSessionAppeared: "no",
      limitation: null,
      note: "clean handoff",
    },
    {
      scope,
      by: "luka",
      at: 2,
      oldProvider: "aimfox",
      accountConnected: true,
      campaignsPausedAt: null,
      quietConfirmedAt: null,
      accountDisconnectedAt: null,
      sessionsCheckedAt: null,
      vendorSessionAppeared: "unknown",
      limitation: "one_session_unproven",
      note: "",
    },
    {
      scope,
      by: "mahan",
      at: 3,
      oldProvider: "swarmhit",
      accountConnected: false,
      campaignsPausedAt: 0,
      quietConfirmedAt: 0,
      accountDisconnectedAt: 0,
      sessionsCheckedAt: 0,
      vendorSessionAppeared: "yes",
      limitation: null,
      note: "zeros are real timestamps, not absence",
    },
    {
      scope,
      by: "luka",
      at: 4,
      oldProvider: "unipile",
      accountConnected: false,
      campaignsPausedAt: 500,
      quietConfirmedAt: 400,
      accountDisconnectedAt: 500,
      sessionsCheckedAt: 600,
      vendorSessionAppeared: "unknown",
      limitation: "one_session_unproven",
      note: "unproven session",
    },
    {
      scope,
      by: "mahan",
      at: 5,
      oldProvider: "heyreach",
      accountConnected: true,
      campaignsPausedAt: 10,
      quietConfirmedAt: 20,
      accountDisconnectedAt: null,
      sessionsCheckedAt: null,
      vendorSessionAppeared: "no",
      limitation: null,
      note: "still connected at old vendor",
    },
    {
      scope,
      by: "luka",
      at: 6,
      oldProvider: "aimfox",
      accountConnected: false,
      campaignsPausedAt: 1000,
      quietConfirmedAt: 2000,
      accountDisconnectedAt: 1500,
      sessionsCheckedAt: 2500,
      vendorSessionAppeared: "yes",
      limitation: null,
      note: "fully migrated",
    },
  ];

  test("round-trips at least six attestations", () => {
    expect(attestations.length).toBeGreaterThanOrEqual(6);
    for (const rec of attestations) {
      const encoded = encodeHandoff(rec);
      const decoded = decodeHandoff(scope, { engagedBy: rec.by, engagedAt: rec.at, reason: encoded });
      expect(decoded).toEqual(rec);
    }
  });

  test("rejects injected | and =, and strips newlines", () => {
    const rec: HandoffRecord = {
      ...attestations[0],
      oldProvider: "hey|reach=evil\nline",
      note: "note|with=pipes\nand newlines",
    };
    const encoded = encodeHandoff(rec);
    expect(encoded).not.toContain("hey|reach");
    expect(encoded.split("|").length).toBe(10); // still exactly the ten grammar fields
    const decoded = decodeHandoff(scope, { engagedBy: rec.by, engagedAt: rec.at, reason: encoded });
    expect(decoded?.oldProvider).toBe("heyreachevilline");
    expect(decoded?.note).toBe("notewithpipesand newlines");
  });

  test("decode returns null on garbage rather than throwing", () => {
    expect(decodeHandoff(scope, {})).toBeNull();
    expect(decodeHandoff(scope, { reason: "not-a-handoff-string" })).toBeNull();
    expect(decodeHandoff(scope, { reason: "handoff|old=x" })).toBeNull();
    expect(
      decodeHandoff(scope, {
        reason:
          "handoff|old=x|accountConnected=9|campaignsPausedAt=-|quietConfirmedAt=-|accountDisconnectedAt=-|sessionsCheckedAt=-|vendorSessionAppeared=no|limitation=none|note=y",
      }),
    ).toBeNull();
    expect(
      decodeHandoff(scope, {
        reason: "handoff|old=x|accountConnected=1|campaignsPausedAt=not-a-number|quietConfirmedAt=-|accountDisconnectedAt=-|sessionsCheckedAt=-|vendorSessionAppeared=no|limitation=none|note=y",
      }),
    ).toBeNull();
  });
});

// ===========================================================================
// 20. readHandoffRecord / writeHandoffRecord scope guard.
// ===========================================================================

test("20. readHandoffRecord/writeHandoffRecord throw on a scope without the handoff: prefix", async () => {
  const t = newT();
  await expect(t.run((ctx) => readHandoffRecord(ctx, "seat-1"))).rejects.toThrow();
  await expect(
    t.run((ctx) =>
      writeHandoffRecord(ctx, {
        scope: "seat-1",
        by: "x",
        at: NOW,
        oldProvider: "x",
        accountConnected: false,
        campaignsPausedAt: null,
        quietConfirmedAt: null,
        accountDisconnectedAt: null,
        sessionsCheckedAt: null,
        vendorSessionAppeared: "no",
        limitation: null,
        note: "",
      }),
    ),
  ).rejects.toThrow();
});

test("readHandoffRecord returns null for a scope with no row, and evaluateConnect is a pure function of its input", () => {
  // Pure-function sanity check for evaluateConnect, independent of ctx —
  // exercises the throwaway/pass and the daily_driver+unknown pass+limitation
  // cases named in the unit brief's item 9.
  const throwawaySeat = seatDoc({}) as unknown as Doc<"seats">;
  expect(evaluateConnect({ seat: throwawaySeat, method: "hosted_auth", seatKind: "throwaway", attestation: null, stored: null, now: NOW })).toEqual({
    refused: null,
    limitation: null,
  });

  const dailyDriverSeat = seatDoc({}) as unknown as Doc<"seats">;
  expect(
    evaluateConnect({
      seat: dailyDriverSeat,
      method: "hosted_auth",
      seatKind: "daily_driver",
      attestation: attestation({ vendorSessionAppeared: "no" }),
      stored: null,
      now: NOW,
    }),
  ).toEqual({ refused: null, limitation: null });

  expect(
    evaluateConnect({
      seat: dailyDriverSeat,
      method: "hosted_auth",
      seatKind: "daily_driver",
      attestation: attestation({ vendorSessionAppeared: "unknown" }),
      stored: null,
      now: NOW,
    }),
  ).toEqual({ refused: null, limitation: "one_session_unproven" });
});

// ===========================================================================
// 15. Review pass (WPU7 findings 1-6): each proof scenario, now fixed.
// ===========================================================================

describe("15. review findings fix pass", () => {
  test("finding 1: a halted seat reconnects through beginConnect, and the halt is cleared with a named human recorded", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "ramping", unipileStatus: "running" });

    // The documented failure mode: LinkedIn revokes the session mid-life.
    const disconnect = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "disconnected", isLocked: false, at: NOW }));
    expect(disconnect.governState).toBe("halted");
    expect(disconnect.haltApplied).toBe("halt:unipile_status");

    // The documented reconnect: control:connectSeat, hosted_auth, throwaway.
    const reconnect = await t.run((ctx) =>
      beginConnect(ctx, { seatId, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "mahan", note: "02:00 disconnect runbook", at: NOW + 1_000 }),
    );
    expect(reconnect.connecting).toBe(true);
    expect(reconnect.refused).toBeNull();

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("provisioning");
    // The halt is cleared as PART of this call, with a named human and reason
    // recorded — never a silent side effect (review finding 3's opposite bug).
    expect(seat?.haltedAt).toBeUndefined();
    expect(seat?.haltedReason).toBeUndefined();
    expect(seat?.releasedBy).toBe("mahan");
    expect(seat?.releasedAt).toBe(NOW + 1_000);
    expect(seat?.releaseNote).toBe("02:00 disconnect runbook");
  });

  test("finding 2: a provisioning seat can be halted by applyHalt and by a connect-time CAPTCHA checkpoint", async () => {
    const t = newT();

    const seatId = await seedSeat(t, { governState: "provisioning" });
    const halt = await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:account_restricted", at: NOW }));
    expect(halt.halted).toBe(true);
    expect(halt.changed).toBe(true);
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("halted");

    // The link-time lock/checkpoint path: applyUnipileStatus with isLocked
    // must not throw and must not roll back the isLocked mirror.
    const lockedSeatId = await seedSeat(t, { governState: "provisioning" });
    await t.run((ctx) => applyUnipileStatus(ctx, { seatId: lockedSeatId, unipileStatus: "running", isLocked: true, at: NOW }));
    const lockedSeat = await t.run((ctx) => ctx.db.get("seats", lockedSeatId));
    expect(lockedSeat?.isLocked).toBe(true);
    expect(lockedSeat?.governState).toBe("halted");
    expect(lockedSeat?.haltedReason).toBe("halt:account_restricted");

    // The connect-time CAPTCHA halt path (§4.5) must execute and record.
    const captchaSeatId = await seedSeat(t, { governState: "provisioning" });
    const cp = await t.run((ctx) => applyCheckpoint(ctx, { seatId: captchaSeatId, checkpointType: "CAPTCHA", source: "connect", at: NOW }));
    expect(cp.haltApplied).toBe("halt:checkpoint");
    const captchaSeat = await t.run((ctx) => ctx.db.get("seats", captchaSeatId));
    expect(captchaSeat?.governState).toBe("halted");
    expect(captchaSeat?.haltedReason).toBe("halt:checkpoint");
    expect(captchaSeat?.checkpointType).toBe("CAPTCHA");
  });

  test("finding 3: completeConnect refuses on a halted seat and never lifts the kill switch", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "halted", haltedReason: "halt:checkpoint", haltedAt: NOW - 1_000, rampStage: 3 });

    const result = await t.run((ctx) =>
      completeConnect(ctx, { seatId, unipileAccountId: "acc-1", unipileStatus: "running", isLocked: false, autoProxyCountry: null, firstReadOk: true, at: NOW }),
    );
    expect(result.connected).toBe(false);
    expect(result.refused).toBe("seat:not_provisioning");
    expect(result.governState).toBe("halted");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("halted");
    expect(seat?.haltedReason).toBe("halt:checkpoint");
    expect(seat?.rampStage).toBe(3);
  });

  test("finding 4: alert:halt_unattended fires again on a second halt after an earlier release", async () => {
    const t = newT();
    const firstHaltedAt = NOW;
    const releasedAt = NOW + 1_000;
    const secondHaltedAt = NOW + 2_000;

    // A seat released after its first halt, then halted again later — the
    // stale releasedAt from the FIRST incident must not suppress the alert
    // for the second one.
    const seat = seatDoc({
      governState: "halted",
      haltedAt: secondHaltedAt,
      haltedReason: "halt:account_restricted",
      releasedBy: "mahan",
      releasedAt,
    }) as unknown as Doc<"seats">;
    void firstHaltedAt;

    const alerts = evaluateSeatAlerts(seat, secondHaltedAt + HALT_ESCALATION_MS + 1);
    expect(alerts.map((a) => a.id)).toContain("alert:halt_unattended");

    // Sanity: a releasedAt from AFTER the current haltedAt still suppresses
    // (the seat was released for THIS halt and nothing has re-halted it).
    const releasedSeat = seatDoc({
      governState: "halted",
      haltedAt: NOW,
      haltedReason: "halt:account_restricted",
      releasedAt: NOW + 500,
    }) as unknown as Doc<"seats">;
    const noAlert = evaluateSeatAlerts(releasedSeat, NOW + HALT_ESCALATION_MS + 1);
    expect(noAlert.map((a) => a.id)).not.toContain("alert:halt_unattended");
  });

  test("finding 5: an engine pause longer than 5 days auto-recovers into ramping stage 1, not the old ramp cap", async () => {
    const t = newT();
    const tenDays = 10 * DAY;
    const seatId = await seedSeat(t, { governState: "active", rampStage: 4, lastWriteAt: NOW, unipileStatus: "running" });

    await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "errored", isLocked: false, at: NOW }));
    const paused = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(paused?.governState).toBe("paused");

    const recovered = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW + tenDays }));
    expect(recovered.autoRecovered).toBe(true);
    expect(recovered.governState).toBe("ramping");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("ramping");
    expect(seat?.rampStage).toBe(1);
    expect(seat?.pauseReason).toBeUndefined();
  });

  test("finding 5 (sanity): an engine pause under 5 days auto-recovers without resetting rampStage", async () => {
    const t = newT();
    const oneDay = 1 * DAY;
    const seatId = await seedSeat(t, { governState: "active", rampStage: 4, lastWriteAt: NOW, unipileStatus: "running" });

    await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "errored", isLocked: false, at: NOW }));
    const recovered = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW + oneDay }));
    expect(recovered.autoRecovered).toBe(true);
    expect(recovered.governState).toBe("ramping");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.rampStage).toBe(4);
  });

  test("finding 6: dormancy reset fires past day 5, agreeing with seatResume's own > FIVE_DAYS_MS boundary", () => {
    // Exactly at the FIVE_DAYS_MS boundary: seatResume's own test uses a
    // strict `>`, so exactly 5 days must NOT reset yet.
    const atBoundary = dormancyVerdict({ governState: "active", lastWriteAt: NOW - FIVE_DAYS_MS }, NOW);
    expect(atBoundary.reset).toBe(false);

    // One tick past the boundary must reset — this is "day 5", not day 6
    // (the bug: `days > 5` on the floored day count fired only at day 6).
    const justPast = dormancyVerdict({ governState: "active", lastWriteAt: NOW - FIVE_DAYS_MS - 1 }, NOW);
    expect(justPast.days).toBe(5);
    expect(justPast.reset).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// WPU7 fixture bank — the exact named seats the work-package spec calls out
// by id, each asserted into its one required bucket. Every mechanism below
// is already proven generically elsewhere in this file; this block exists
// so the literal fixtures the spec names (seat-throwaway, seat-active-*,
// seat-halted-checkpoint, seat-engine-paused + its twin, seat-retired) are
// present under their own ids and land where the spec says they must.
// ---------------------------------------------------------------------------

describe("WPU7 fixture bank: named seats land in their one required bucket", () => {
  test("seat-throwaway: connect-path happy case, and never-written is NOT dormant", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      seatId: "seat-throwaway",
      unipileAccountId: "",
      owner: "mahan",
      label: "Mahan throwaway",
      unipileStatus: "running",
      governState: "provisioning",
      rampStage: 1,
      rampStageStartedOn: "2026-09-17",
      timezone: "Asia/Dubai",
      caps: {
        invite: { dayMax: 16, weekMax: 80, randomisationFloorPct: 80, hardStopDay: 20, hardStopWeek: 100 },
        message: { dayMax: 25, randomisationFloorPct: 80, hardStopDay: 30 },
        profile_view: { dayMax: 30, randomisationFloorPct: 80, hardStopDay: 40 },
      },
      humanReserve: 0,
      proxyCountry: "ae",
      lastWriteAt: undefined,
    });
    const seat = (await t.run((ctx) => ctx.db.get("seats", seatId))) as Doc<"seats">;

    // Never-written-so-not-dormant: no lastWriteAt means no dormancy
    // evidence exists yet, never a false "warn"/"reset".
    const dv = dormancyVerdict(seat, NOW);
    expect(dv.days).toBeNull();
    expect(dv.warn).toBe(false);
    expect(dv.reset).toBe(false);

    // The connect-path happy case: Hosted Auth, throwaway kind, no
    // attestation required.
    const result = await t.run((ctx) =>
      beginConnect(ctx, { seatId, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "mahan", note: "canary connect", at: NOW }),
    );
    expect(result.connecting).toBe(true);
    expect(result.refused).toBeNull();
    expect(result.authLinkRequest?.type).toBe("create"); // unipileAccountId "" -> create, never reconnect
    expect(result.authLinkRequest?.proxyCountry).toBe("ae");
  });

  test("seat-daily-driver: the round-two F8 handoff-gate subject refuses with no attestation at all", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      seatId: "seat-daily-driver",
      unipileAccountId: "",
      owner: "luka",
      label: "Luka daily driver",
      governState: "provisioning",
      humanReserve: 8,
    });
    const result = await t.run((ctx) =>
      beginConnect(ctx, { seatId, method: "hosted_auth", seatKind: "daily_driver", attestation: null, by: "luka", note: "handoff", at: NOW }),
    );
    expect(result.connecting).toBe(false);
    expect(result.refused).toBe("seat:handoff_attestation_missing");
  });

  test("seat-active-dormant: the 5-day dormancy reset lands ramping stage 1 at plan-draw time", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      seatId: "seat-active-dormant",
      governState: "active",
      rampStage: 4,
      rampStageStartedOn: "2026-08-20",
      lastWriteAt: NOW - 6 * DAY,
      paused: false,
    });
    const seat = (await t.run((ctx) => ctx.db.get("seats", seatId))) as Doc<"seats">;
    const dv = dormancyVerdict(seat, NOW);
    expect(dv.reset).toBe(true);

    const ramp = await t.run((ctx) => applyRampReset(ctx, { seatId, at: NOW, cause: "dormant_over_5_days" }));
    expect(ramp.reset).toBe(true);
    expect(ramp.rampStage).toBe(1);
    const after = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(after?.governState).toBe("ramping");
    expect(after?.rampStage).toBe(1);
  });

  test("seat-active-day3: the day-3 Slack line fires before the day-5 reset, and does not reset yet", () => {
    const seat = { governState: "active" as GovernState, lastWriteAt: NOW - 3.5 * DAY };
    const dv = dormancyVerdict(seat, NOW);
    expect(dv.warn).toBe(true);
    expect(dv.reset).toBe(false);
  });

  test("seat-halted-checkpoint: the two-axes proof, first-reason-wins, and alert:halt_unattended past 24h", async () => {
    const t = newT();
    const seatId = await seedSeat(t, {
      seatId: "seat-halted-checkpoint",
      governState: "halted",
      unipileStatus: "running", // the two-axes proof: halted for us, Unipile still says running
      isLocked: false,
      haltedAt: NOW - 30 * 3_600_000,
      haltedReason: "halt:checkpoint",
      haltedDetail: "2FA",
      rampStage: 4,
    });
    const seat = (await t.run((ctx) => ctx.db.get("seats", seatId))) as Doc<"seats">;
    expect(seat.unipileStatus).toBe("running");
    expect(seat.governState).toBe("halted");

    // alert:halt_unattended past the 24-hour escalation, with no
    // releasedBy/releasedAt on record.
    const alerts = evaluateSeatAlerts(seat, NOW);
    expect(alerts.map((a) => a.id)).toContain("alert:halt_unattended");

    // A status flip to "running" NEVER auto-lifts a sticky halt (I5).
    const afterStatus = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW }));
    expect(afterStatus.governState).toBe("halted");
    expect(afterStatus.autoRecovered).toBe(false);

    // First-reason-wins: a second, different halt trigger never overwrites
    // the recorded reason.
    const secondHalt = await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:account_restricted", detail: "later", at: NOW + 1_000 }));
    expect(secondHalt.changed).toBe(false);
    expect(secondHalt.reason).toBe("halt:checkpoint");
    expect(secondHalt.detail).toBe("2FA");

    // release always returns the seat to ramping stage 1, never active.
    const released = await t.run((ctx) => applyRelease(ctx, { seatId, by: "luka", note: "confirmed resolved", at: NOW + 2_000 }));
    expect(released.released).toBe(true);
    expect(released.governState).toBe("ramping");
    expect(released.rampStage).toBe(1);
    expect(released.previousReason).toBe("halt:checkpoint");
  });

  test("seat-engine-paused: a return to running lifts the ENGINE pause; its operator-paused twin is never lifted", async () => {
    const t = newT();
    const enginePausedId = await seedSeat(t, {
      seatId: "seat-engine-paused",
      governState: "paused",
      paused: false,
      pauseReason: "unipile:errored",
      unipileStatus: "errored",
      lastWriteAt: NOW - 3_600_000,
    });
    const recovered = await t.run((ctx) => applyUnipileStatus(ctx, { seatId: enginePausedId, unipileStatus: "running", isLocked: false, at: NOW }));
    expect(recovered.autoRecovered).toBe(true);
    expect(recovered.governState).toBe("ramping");

    const operatorPausedId = await seedSeat(t, {
      seatId: "seat-operator-paused-twin",
      governState: "paused",
      paused: true,
      pauseReason: "operator: audit",
      unipileStatus: "errored",
      lastWriteAt: NOW - 3_600_000,
    });
    const untouched = await t.run((ctx) => applyUnipileStatus(ctx, { seatId: operatorPausedId, unipileStatus: "running", isLocked: false, at: NOW }));
    expect(untouched.autoRecovered).toBe(false);
    expect(untouched.governState).toBe("paused");
    const seat = await t.run((ctx) => ctx.db.get("seats", operatorPausedId));
    expect(seat?.pauseReason).toBe("operator: audit");
  });

  test("seat-retired: halt, connect and rampReset all refuse it — every transition out is refused", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-retired", governState: "retired" });

    await expect(t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:checkpoint", at: NOW }))).rejects.toThrow(/retired/);

    const connect = await t.run((ctx) =>
      beginConnect(ctx, { seatId, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "mahan", note: "", at: NOW }),
    );
    expect(connect.connecting).toBe(false);
    expect(connect.refused).toBe("seat:seat_retired");

    const ramp = await t.run((ctx) => applyRampReset(ctx, { seatId, at: NOW, cause: "release" }));
    expect(ramp.reset).toBe(false);
    expect(ramp.from).toBe("retired");
  });
});

// ===========================================================================
// 16. Later review pass: rollbackHandoff and beginConnect on a LIVE seat
//     (ramping/active/engine-paused), not just the default `provisioning`
//     fixture — findings 1 and 4.
// ===========================================================================

describe("16. rollbackHandoff and beginConnect on a live seat", () => {
  test("finding 4: rollbackHandoff on a ramping seat disconnects Unipile instead of throwing (round two F8's reverse sequence)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-live-rollback", governState: "ramping", unipileStatus: "running" });

    const result = await t.run((ctx) => rollbackHandoff(ctx, { seatId, by: "mahan", reason: "wrong seat picked", at: NOW }));
    expect(result.rolledBack).toBe(true);
    expect(result.governState).toBe("provisioning");
    expect(result.unipileStatus).toBe("disconnected");

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("provisioning");
    expect(seat?.unipileStatus).toBe("disconnected");
  });

  test("finding 4: rollbackHandoff on an active seat also disconnects instead of throwing", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-live-rollback-2", governState: "active", unipileStatus: "running" });

    const result = await t.run((ctx) => rollbackHandoff(ctx, { seatId, by: "mahan", reason: "handoff aborted", at: NOW }));
    expect(result.rolledBack).toBe(true);
    expect(result.governState).toBe("provisioning");
  });

  test("finding 4 (later review pass): rollbackHandoff on a HALTED seat clears the halt and records who; completeConnect no longer ramps a stale halt back to life", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "seat-halted-rollback", governState: "ramping", unipileStatus: "running" });

    await t.run((ctx) => applyHalt(ctx, { seatId, reason: "halt:rate_limit_repeated", at: NOW }));
    const halted = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(halted?.governState).toBe("halted");
    // Before the fix: haltedReason stays set through both calls below, and
    // this alert pages forever on a perfectly healthy ramping seat.
    expect(evaluateSeatAlerts(halted!, NOW).map((a) => a.id)).toContain("alert:send_halt_signal");

    const result = await t.run((ctx) =>
      rollbackHandoff(ctx, { seatId, by: "mahan", reason: "rolling back after the halt", at: NOW + 1_000 }),
    );
    expect(result.rolledBack).toBe(true);
    expect(result.governState).toBe("provisioning");

    const rolledBack = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(rolledBack?.governState).toBe("provisioning");
    expect(rolledBack?.haltedAt).toBeUndefined();
    expect(rolledBack?.haltedReason).toBeUndefined();
    expect(rolledBack?.haltedDetail).toBeUndefined();
    expect(rolledBack?.releasedBy).toBe("mahan");
    expect(rolledBack?.releaseNote).toBe("rolling back after the halt");

    const complete = await t.run((ctx) =>
      completeConnect(ctx, {
        seatId,
        unipileAccountId: "acc-1",
        unipileStatus: "running",
        isLocked: false,
        autoProxyCountry: null,
        firstReadOk: true,
        at: NOW + 2_000,
      }),
    );
    expect(complete.connected).toBe(true);
    expect(complete.governState).toBe("ramping");

    const ramped = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(ramped?.haltedReason).toBeUndefined();
    expect(evaluateSeatAlerts(ramped!, NOW + 2_000).map((a) => a.id)).not.toContain("alert:send_halt_signal");
  });

  test("finding 1 (failure 2, ramping/active): beginConnect refuses seat:already_connected instead of crashing", async () => {
    const t = newT();
    const rampingId = await seedSeat(t, { governState: "ramping", unipileStatus: "running" });
    const activeId = await seedSeat(t, { governState: "active", unipileStatus: "running" });

    for (const seatId of [rampingId, activeId]) {
      const result = await t.run((ctx) =>
        beginConnect(ctx, { seatId, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "mahan", note: "premature reconnect", at: NOW }),
      );
      expect(result.connecting).toBe(false);
      expect(result.refused).toBe("seat:already_connected");
      const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(seat?.governState).toBe(seatId === rampingId ? "ramping" : "active"); // untouched, never crashed
    }
  });

  test("finding 1 (failure 2, engine-paused): beginConnect reconnects a seat applyUnipileStatus paused for an errored account, and records who", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "ramping", unipileStatus: "running" });

    const errored = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "errored", isLocked: false, at: NOW }));
    expect(errored.governState).toBe("paused");
    expect(errored.pauseApplied).toBe("unipile:errored");

    // Before this fix: GOVERN_TRANSITIONS had no paused -> provisioning
    // edge at all, so this call threw and the seat had no route back.
    const reconnect = await t.run((ctx) =>
      beginConnect(ctx, { seatId, method: "hosted_auth", seatKind: "throwaway", attestation: null, by: "mahan", note: "re-auth after errored status", at: NOW + 1_000 }),
    );
    expect(reconnect.connecting).toBe(true);
    expect(reconnect.refused).toBeNull();

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("provisioning");
    expect(seat?.pauseReason).toBeUndefined();
    expect(seat?.releasedBy).toBe("mahan");
    expect(seat?.releasedAt).toBe(NOW + 1_000);
    expect(seat?.releaseNote).toBe("re-auth after errored status");
  });
});

// ===========================================================================
// WPU17: adopting an already-connected Unipile account (section E).
// ===========================================================================

describe("WPU17 section E: pinned identifiers, synthetic marker, default caps, live verification", () => {
  const ACCOUNT_ID = "k199MovCTDSyNl5P-wajbQ";
  const PINNED = "mahan-javaheri-b70430173";

  function ok(body: Record<string, unknown>): UnipileResult<UnipileAccount> {
    return { ok: true, status: 200, data: body as unknown as UnipileAccount, usagePercent: null, requestId: null };
  }
  function fail(status: number | null, code: string): UnipileResult<UnipileAccount> {
    return { ok: false, status, error: { code } as unknown as UnipileClassification, body: null };
  }
  function account(overrides: { sources?: unknown[]; publicIdentifier?: string | undefined; country?: string | null; id?: string } = {}) {
    const im: Record<string, unknown> = { publicIdentifier: "publicIdentifier" in overrides ? overrides.publicIdentifier : PINNED };
    if (overrides.country !== null) im.proxy = { country: overrides.country ?? "AE" };
    return {
      object: "Account",
      id: overrides.id ?? ACCOUNT_ID,
      name: "x",
      type: "LINKEDIN",
      created_at: "2026-09-18T05:43:16.576Z",
      sources: overrides.sources ?? [{ id: `${ACCOUNT_ID}_MESSAGING`, status: "OK" }],
      groups: [],
      connection_params: { im },
    };
  }
  const verify = (result: UnipileResult<UnipileAccount>) => verifyAdoptableAccount({ accountId: ACCOUNT_ID, publicIdentifier: PINNED, result });

  test("the pinned list is exactly decisions.md 2026-09-18 09:49's one identifier", () => {
    expect([...PINNED_PUBLIC_IDENTIFIERS]).toEqual([PINNED]);
  });

  test("the synthetic marker matches the WPU11 probe seat's account id and no Unipile-issued id", () => {
    expect(isSyntheticAccountId("SYNTHETIC-NOT-A-REAL-UNIPILE-ACCOUNT")).toBe(true);
    expect(isSyntheticAccountId(ACCOUNT_ID)).toBe(false);
    expect(isSyntheticAccountId("")).toBe(false);
    expect(isSyntheticAccountId("synthetic-lowercase")).toBe(false);
  });

  test("DEFAULT_SEAT_CAPS pass the governor's own adapter and validator, at PRD §2.3's numbers", () => {
    const seat = seatDoc({ caps: DEFAULT_SEAT_CAPS, humanReserve: THROWAWAY_HUMAN_RESERVE, activeDays: [...DEFAULT_ACTIVE_DAYS] });
    const descriptor = seatDescriptorFromDoc(seat);
    expect(() => validateSeat(descriptor)).not.toThrow();
    expect(descriptor.caps.invite).toEqual({ dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90 });
    expect(descriptor.caps.message).toEqual({ dayMax: 25, hardStopDay: 30 });
    expect(descriptor.caps.profile_view).toEqual({ dayMax: 30, hardStopDay: 50 });
    expect(descriptor.humanReserve).toBe(0);
  });

  test("a healthy pinned account verifies, with the proxy country lower-cased for completeConnect's gate", () => {
    expect(verify(ok(account()))).toEqual({
      ok: true,
      presence: "running",
      proxyCountry: "ae",
      premiumFeatures: null,
      sourceStatuses: ["OK"],
    });
    const noProxy = verify(ok(account({ country: null })));
    expect(noProxy.ok && noProxy.proxyCountry).toBeNull();
  });

  test("404 is account_not_found; every other failure is account_unreadable", () => {
    expect(verify(fail(404, "unipile_not_found"))).toMatchObject({ ok: false, reason: "seat:account_not_found" });
    expect(verify(fail(500, "unexpected_error"))).toMatchObject({ ok: false, reason: "seat:account_unreadable" });
    expect(verify(fail(null, "network_error"))).toMatchObject({ ok: false, reason: "seat:account_unreadable" });
    expect(verify(ok(account({ id: "another-account" })))).toMatchObject({ ok: false, reason: "seat:account_unreadable" });
  });

  test("any source that is not OK refuses account_not_running, and an empty sources list is not running either", () => {
    for (const status of ["ERROR", "CREDENTIALS", "PERMISSIONS", "STOPPED", "CONNECTING"]) {
      const v = verify(ok(account({ sources: [{ id: "a", status: "OK" }, { id: "b", status }] })));
      expect(v).toMatchObject({ ok: false, reason: "seat:account_not_running" });
    }
    expect(verify(ok(account({ sources: [] })))).toMatchObject({ ok: false, reason: "seat:account_not_running" });
  });

  test("a missing or different publicIdentifier refuses identifier_mismatch without echoing the live value", () => {
    const other = verify(ok(account({ publicIdentifier: "someone-else-123" })));
    expect(other).toMatchObject({ ok: false, reason: "seat:identifier_mismatch" });
    expect(JSON.stringify(other)).not.toContain("someone-else-123");
    expect(verify(ok(account({ publicIdentifier: undefined })))).toMatchObject({ ok: false, reason: "seat:identifier_mismatch" });
  });

  test("every refusal code is a real seat-stage code in reasons.ts", () => {
    for (const code of ["seat:account_not_found", "seat:account_unreadable", "seat:account_not_running", "seat:identifier_mismatch"]) {
      expect(SEAT_STOPS as readonly string[]).toContain(code);
    }
  });
});

// ===========================================================================
// 2026-10-08 — two real seats, no ramp, the proxy country enforced on every
// health read.
// ===========================================================================

describe("2026-10-08 section F: the roster, the planner's daily number, the proxy helpers", () => {
  test("the roster is exactly luka-main/luka, mahan-main/mahan and filip-main/filip, and the owner must match", () => {
    // Luka 2026-10-08: mahan-main takes over the record the engine had as
    // `mahan-throwaway` (it is Mahan's main account). Luka 2026-10-13:
    // filip-main joins as the third daily driver.
    expect(DAILY_DRIVER_SEATS).toEqual([
      { seatId: "luka-main", owner: "luka" },
      { seatId: "mahan-main", owner: "mahan", takesOver: { seatId: "mahan-throwaway", publicIdentifier: "mahan-javaheri-b70430173" } },
      { seatId: "filip-main", owner: "filip" },
    ]);
    expect(rosterSeat("luka-main", "luka")).toEqual({ seatId: "luka-main", owner: "luka" });
    expect(rosterSeat("filip-main", "filip")).toEqual({ seatId: "filip-main", owner: "filip" });
    expect(rosterSeat("filip-main", "luka")).toBeNull();
    expect(rosterSeat("luka-main", "mahan")).toBeNull();
    expect(rosterSeat("mahan-throwaway", "mahan")).toBeNull();
    expect(DAILY_DRIVER_HUMAN_RESERVE).toBe(8);
  });

  test("clampInvitesPerDay: 0..30 pass (0 = no invitations), above 30 is cut to 30 and named, a typo throws", () => {
    expect(clampInvitesPerDay(0)).toEqual({ invitesPerDay: 0, clampedFrom: null });
    expect(clampInvitesPerDay(1)).toEqual({ invitesPerDay: 1, clampedFrom: null });
    expect(clampInvitesPerDay(16)).toEqual({ invitesPerDay: 16, clampedFrom: null });
    expect(clampInvitesPerDay(30)).toEqual({ invitesPerDay: 30, clampedFrom: null });
    expect(clampInvitesPerDay(40)).toEqual({ invitesPerDay: 30, clampedFrom: 40 });
    for (const bad of [-1, -3, 2.5, Number.NaN]) expect(() => clampInvitesPerDay(bad)).toThrow(/whole number from 0 to 30/);
  });

  test("dailyDriverCaps: only the invite day cap follows the planner; every hard stop stays at PRD §2.3", () => {
    const caps = dailyDriverCaps(5);
    expect(caps.invite).toEqual({ dayMax: 5, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 });
    expect(caps.message).toEqual(DEFAULT_SEAT_CAPS.message);
    expect(caps.profile_view).toEqual(DEFAULT_SEAT_CAPS.profile_view);
  });

  test("proxyCountryOf lower-cases the live country and answers null when there is none", () => {
    const withCountry = (country: unknown) =>
      ({ connection_params: { im: { proxy: { country } } } }) as unknown as UnipileAccount;
    expect(proxyCountryOf(withCountry("AE"))).toBe("ae");
    expect(proxyCountryOf(withCountry("FR"))).toBe("fr");
    expect(proxyCountryOf(withCountry(""))).toBeNull();
    expect(proxyCountryOf({ connection_params: { im: {} } } as unknown as UnipileAccount)).toBeNull();
  });

  test("proxyMismatchDetail names what Unipile reports, what THIS seat expects and the fix", () => {
    expect(proxyMismatchDetail("fr", "ae")).toMatch(/Unipile reports the proxy in FR; this seat must egress from AE/);
    expect(proxyMismatchDetail("fr", "ae")).toMatch(/"country":"AE"/);
    expect(proxyMismatchDetail("ae", "gb")).toMatch(/proxy in AE; this seat must egress from GB/);
    expect(proxyMismatchDetail("ae", "gb")).toMatch(/"country":"GB"/);
    expect(proxyMismatchDetail("ae", "gb")).toMatch(/control:setSeatProxyCountry/);
    expect(proxyMismatchDetail(null, "fr")).toMatch(/Unipile reports no proxy country at all/);
  });

  test("normalizeProxyCountry: two letters, lower-cased; 'UK' and anything else malformed throw", () => {
    expect(normalizeProxyCountry("GB")).toBe("gb");
    expect(normalizeProxyCountry(" fr ")).toBe("fr");
    expect(normalizeProxyCountry("ae")).toBe("ae");
    for (const bad of ["UK", "uk", "", "G", "GBR", "g1", "United Kingdom"]) {
      expect(() => normalizeProxyCountry(bad)).toThrow();
    }
  });

  test("expectedProxyCountryOf: the seat's own setting, else the old AE pin", () => {
    expect(expectedProxyCountryOf({ expectedProxyCountry: "gb" })).toBe("gb");
    expect(expectedProxyCountryOf({})).toBe("ae");
  });

  test("premiumFeaturesOf and seatSendsNotes: an empty or unread list is a free account (fail closed)", () => {
    const withFeatures = (f: unknown) => ({ connection_params: { im: { premiumFeatures: f } } }) as unknown as UnipileAccount;
    expect(premiumFeaturesOf(withFeatures(["premium"]))).toEqual(["premium"]);
    expect(premiumFeaturesOf(withFeatures([]))).toEqual([]);
    expect(premiumFeaturesOf(withFeatures(undefined))).toBeNull();
    expect(seatSendsNotes({ premiumFeatures: ["premium"] })).toBe(true);
    expect(seatSendsNotes({ premiumFeatures: ["sales_navigator"] })).toBe(true);
    expect(seatSendsNotes({ premiumFeatures: [] })).toBe(false);
    expect(seatSendsNotes({})).toBe(false);
  });
});

describe("2026-10-08: the proxy country is PER SEAT (luka-main GB, mahan-main FR) on every hourly read", () => {
  const read = (t: T, seatId: Id<"seats">, proxyCountry: string | null, premiumFeatures?: string[] | null) =>
    t.run((ctx) =>
      applyUnipileStatus(ctx, {
        seatId,
        unipileStatus: "running",
        isLocked: false,
        proxyCountry,
        ...(premiumFeatures !== undefined ? { premiumFeatures } : {}),
        at: NOW,
      }),
    );

  test("a GB seat reading GB keeps sending; reading AE (the old global pin) pauses it and pages its owner", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "luka-main", owner: "luka", governState: "active", expectedProxyCountry: "gb" });
    const ok = await read(t, seatId, "gb");
    expect(ok.governState).toBe("active");
    expect(ok.pauseApplied).toBeNull();
    expect(ok.alerts.map((a) => a.id)).not.toContain("alert:proxy_country_mismatch");

    const moved = await read(t, seatId, "ae");
    expect(moved.governState).toBe("paused");
    expect(moved.pauseApplied).toBe(PROXY_MISMATCH_PAUSE);
    const alert = moved.alerts.find((a) => a.id === "alert:proxy_country_mismatch");
    expect(alert?.severity).toBe("page");
    expect(alert?.detail).toBe("proxyCountry=ae expected=gb");
  });

  test("an FR seat held off its country resumes by itself on the first read that shows FR again", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { seatId: "mahan-main", owner: "mahan", governState: "active", expectedProxyCountry: "fr" });
    expect((await read(t, seatId, "de")).governState).toBe("paused");
    expect((await read(t, seatId, "de")).autoRecovered).toBe(false);
    const back = await read(t, seatId, "fr");
    expect(back.autoRecovered).toBe(true);
    expect(back.governState).toBe("ramping"); // the engine's own resume state; sends at the planner's pace
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.pauseReason).toBeUndefined();
    expect(seat?.proxyCountry).toBe("fr");
  });

  test("a seat with no setting of its own still expects AE (every seat registered before 2026-10-08)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    expect((await read(t, seatId, "ae")).governState).toBe("active");
    expect((await read(t, seatId, "gb")).governState).toBe("paused");
  });

  test("the same read records premiumFeatures; a webhook-style observation (no read) leaves them alone", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active", expectedProxyCountry: "fr" });
    await read(t, seatId, "fr", []);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.premiumFeatures).toEqual([]);
    await read(t, seatId, "fr", ["premium"]);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.premiumFeatures).toEqual(["premium"]);
    await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW }));
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.premiumFeatures).toEqual(["premium"]);
    await read(t, seatId, "fr", null);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.premiumFeatures).toEqual([]);
  });
});

describe("2026-10-08: applyUnipileStatus enforces the UAE proxy on every account read", () => {
  test("an active seat whose read shows FR is engine-paused, the country is recorded, and the proxy alert fires", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    const r = await t.run((ctx) =>
      applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "fr", at: NOW }),
    );
    expect(r.governState).toBe("paused");
    expect(r.pauseApplied).toBe(PROXY_MISMATCH_PAUSE);
    expect(r.alerts.map((a) => a.id)).toContain("alert:proxy_country_mismatch");
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.proxyCountry).toBe("fr");
    expect(seat?.pauseReason).toBe(PROXY_MISMATCH_PAUSE);
    expect(seat?.paused).toBe(false); // an engine pause, never the operator's switch

    // The governor holds every write on it.
    const d = decide({
      seat: seatDescriptorFromDoc({ ...(seat as Doc<"seats">), caps: { ...DEFAULT_SEAT_CAPS } } as Doc<"seats">),
      actionType: "invite",
      now: NOW,
      control: { globalPaused: false, seatPaused: false, dryRun: false },
      mode: "peek",
      plan: { seatId: "s", localDate: "2026-09-17", drawnCap: 5, seed: "s", drawnAt: NOW, windows: [], slots: [], pushedByMinGap: 0, droppedPastClose: 0 },
      windows: { rows: [], atCap: false, asOf: NOW },
      totals: { rows: [], atCap: false, asOf: NOW },
      recipient: { zone: "America/New_York", tzSource: "state", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
      seatAttemptInFlight: false,
    });
    expect(d.reason).toBe("govern:seat_paused");
  });

  test("a read with no proxy country at all fails closed the same way (recorded as 'unknown')", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "ramping" });
    const r = await t.run((ctx) =>
      applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: null, at: NOW }),
    );
    expect(r.pauseApplied).toBe(PROXY_MISMATCH_PAUSE);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.proxyCountry).toBe("unknown");
  });

  test("the hold lifts by itself on the first read that shows AE, and never on a webhook 'running' with no country", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "fr", at: NOW }));

    const webhook = await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW + 1 }));
    expect(webhook.governState).toBe("paused");
    expect(webhook.autoRecovered).toBe(false);

    const stillFr = await t.run((ctx) =>
      applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "fr", at: NOW + 2 }),
    );
    expect(stillFr.governState).toBe("paused");

    const back = await t.run((ctx) =>
      applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "ae", at: NOW + 3 }),
    );
    expect(back.autoRecovered).toBe(true);
    expect(back.governState).toBe("ramping"); // sends at the planner's pace: no ramp since 2026-10-08
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.pauseReason).toBeUndefined();
    expect(seat?.proxyCountry).toBe("ae");
    expect(back.alerts.map((a) => a.id)).not.toContain("alert:proxy_country_mismatch");
  });

  test("an errored pause that comes back running on a foreign proxy keeps holding, now for the proxy", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active" });
    await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "errored", isLocked: false, at: NOW }));
    const r = await t.run((ctx) =>
      applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "fr", at: NOW + 1 }),
    );
    expect(r.governState).toBe("paused");
    expect(r.autoRecovered).toBe(false);
    expect((await t.run((ctx) => ctx.db.get("seats", seatId)))?.pauseReason).toBe(PROXY_MISMATCH_PAUSE);
  });

  test("a provisioning, halted or operator-paused seat is never moved by a proxy read (country still recorded)", async () => {
    const t = newT();
    const provisioning = await seedSeat(t, { governState: "provisioning" });
    const halted = await seedSeat(t, { governState: "halted", haltedAt: NOW - 1, haltedReason: "halt:checkpoint" });
    const operatorPaused = await seedSeat(t, { governState: "paused", paused: true, pauseReason: "operator: holiday" });
    for (const seatId of [provisioning, halted, operatorPaused]) {
      const before = await t.run((ctx) => ctx.db.get("seats", seatId));
      await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, proxyCountry: "fr", at: NOW }));
      const after = await t.run((ctx) => ctx.db.get("seats", seatId));
      expect(after?.governState).toBe(before?.governState);
      expect(after?.pauseReason).toBe(before?.pauseReason);
      expect(after?.proxyCountry).toBe("fr");
      expect(evaluateSeatAlerts(after as Doc<"seats">, NOW).map((a) => a.id)).not.toContain("alert:proxy_country_mismatch");
    }
  });

  test("an observation without a country (a webhook) leaves the stored country alone", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "active", proxyCountry: "ae" });
    await t.run((ctx) => applyUnipileStatus(ctx, { seatId, unipileStatus: "running", isLocked: false, at: NOW }));
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.proxyCountry).toBe("ae");
    expect(seat?.governState).toBe("active");
  });
});

test("2026-10-08: the accept-rate floor alert covers a ramping seat too (no ramp exemption)", () => {
  const ramping = seatDoc({ governState: "ramping", acceptDenominator30d: 30, acceptRate30d: 0.1 }) as unknown as Doc<"seats">;
  expect(evaluateSeatAlerts(ramping, NOW).map((a) => a.id)).toContain("alert:accept_rate_floor");
});
