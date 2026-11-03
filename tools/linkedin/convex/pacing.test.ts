// convex/pacing.test.ts — WPU1-U3. Proves the rolling sums (no day
// buckets, chargeAt not the reservation instant, an unresolved row never
// ages out), the seeded day-plan draw (byte-identical replay, the min-gap
// sweep, spring-forward/fall-back), the minute-stepped window walk, the
// accept-rate floor (withdrawal never lifts it), and the monotonic
// observed-invitation merge. Ground truth: PRD §2.2, §2.3, §6.7, §10.2
// WPU1; research note 02 §(c), §(d), §(e); round two F4, F6.
//
// Every fixture below builds the smallest valid value pacing.ts's own
// types require; ./timezones's CampaignWindow/SanityRange are opaque to
// pacing.ts, so fixtures here pass them straight through to the real,
// landed ./timezones implementation rather than a stub.

import { describe, expect, test } from "vitest";
import {
  ACCEPT_MATURITY_DAYS,
  DAY_MS,
  INVITE_DAY_CEILING,
  MIN_GAP_SECONDS,
  PENALTY_SPACING_BONUS_SEC,
  WEEK_MS,
  acceptRate,
  countsAgainstBudget,
  drawDayPlan,
  effectiveDayCap,
  isReadAction,
  isUnresolved,
  lastCompletionAt,
  makeRng,
  mergeObservedInvitations,
  nextOpenAfter,
  nextOpenSlot,
  oldestAgeOutAt,
  rampCap,
  rollingCost,
  rollingCostBySource,
  spacingFloorMs,
  uniformInt,
  validateSeat,
  type ActionRow,
  type DayPlan,
  type InvitationRow,
  type ObservedInvitation,
  type SeatDescriptor,
} from "./pacing";
import { DEFAULT_CAMPAIGN_WINDOW, SEAT_SANITY, type CampaignWindow } from "./timezones";

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

// `dayMax` is a convenience shorthand accepted alongside `Partial<SeatDescriptor>`:
// almost every fixture override in this file is "the invite day max", and
// `drawDayPlan` only ever reads `seat.caps.invite.dayMax` (§(2) of its own
// comment) — so this helper routes the shorthand into the nested caps
// record rather than making every call site spell that path out.
type SeatOverrides = Partial<SeatDescriptor> & { dayMax?: number };

function seat(overrides: SeatOverrides = {}): SeatDescriptor {
  const { dayMax, caps, ...rest } = overrides;
  const base: SeatDescriptor = {
    seatId: "seat-1",
    timezone: "America/Los_Angeles",
    state: "active",
    rampStage: 4,
    caps: {
      invite: { dayMax: 16, weekMax: 80, hardStopDay: 20, hardStopWeek: 90 },
      message: { dayMax: 25, hardStopDay: 30 },
      profile_view: { dayMax: 30, hardStopDay: 50 },
    },
    totalDayMax: 100,
    totalHardStopDay: 150,
    humanReserve: 8,
    activeDays: [1, 2, 3, 4, 5],
    holidays: [],
    sanity: SEAT_SANITY,
  };
  const merged: SeatDescriptor = { ...base, ...rest, caps: { ...base.caps, ...caps } };
  if (dayMax !== undefined) {
    // Widen hardStopDay too, if needed, so a fixture that only cares about
    // the draw mechanics (e.g. a deliberately oversized dayMax to force
    // slot pushes/drops) doesn't also have to think about the hard stop —
    // validateSeat requires hardStopDay >= dayMax.
    merged.caps = {
      ...merged.caps,
      invite: { ...merged.caps.invite, dayMax, hardStopDay: Math.max(merged.caps.invite.hardStopDay, dayMax) },
    };
  }
  return merged;
}

function actionRow(overrides: Partial<ActionRow> = {}): ActionRow {
  return {
    eventId: "evt-1",
    actionType: "invite",
    source: "machine",
    cost: 1,
    outcome: "sent",
    chargeAt: 0,
    completedAt: 0,
    ...overrides,
  };
}

function invitationRow(overrides: Partial<InvitationRow> = {}): InvitationRow {
  return {
    invitationId: "inv-1",
    sentAt: 0,
    acceptedAt: null,
    withdrawnAt: null,
    ...overrides,
  };
}

function observed(overrides: Partial<ObservedInvitation> = {}): ObservedInvitation {
  return {
    invitedUserId: "user-1",
    firstSeenAt: 0,
    lastSeenAt: 0,
    resolution: "pending",
    ...overrides,
  };
}

const WEEKDAY_WINDOW: CampaignWindow = DEFAULT_CAMPAIGN_WINDOW; // 09:00-17:00 Mon-Fri, recipient-local

// ---------------------------------------------------------------------------
// makeRng / uniformInt
// ---------------------------------------------------------------------------

describe("makeRng / uniformInt", () => {
  test("the same seed draws the identical sequence", () => {
    const a = makeRng("seed-x");
    const b = makeRng("seed-x");
    const seqA = Array.from({ length: 20 }, () => a());
    const seqB = Array.from({ length: 20 }, () => b());
    expect(seqA).toEqual(seqB);
  });

  test("a different seed draws a different sequence", () => {
    const a = makeRng("seed-x");
    const b = makeRng("seed-y");
    const seqA = Array.from({ length: 10 }, () => a());
    const seqB = Array.from({ length: 10 }, () => b());
    expect(seqA).not.toEqual(seqB);
  });

  test("every draw lands in [0, 1)", () => {
    const rng = makeRng("bounds-check");
    for (let i = 0; i < 1000; i++) {
      const v = rng();
      expect(v).toBeGreaterThanOrEqual(0);
      expect(v).toBeLessThan(1);
    }
  });

  test("uniformInt is inclusive of both endpoints and never escapes them", () => {
    const rng = makeRng("uniform-int");
    const seen = new Set<number>();
    for (let i = 0; i < 500; i++) {
      const v = uniformInt(rng, 80, 100);
      expect(v).toBeGreaterThanOrEqual(80);
      expect(v).toBeLessThanOrEqual(100);
      seen.add(v);
    }
    // Over 500 draws across a 21-value range, both endpoints should show up.
    expect(seen.has(80)).toBe(true);
    expect(seen.has(100)).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// validateSeat — 'UTC+2' throws, 'Europe/Paris' does not
// ---------------------------------------------------------------------------

describe("validateSeat", () => {
  test("a seat built with timezone 'UTC+2' throws", () => {
    expect(() => validateSeat(seat({ timezone: "UTC+2" }))).toThrow();
  });

  test("'Europe/Paris' does not throw", () => {
    expect(() => validateSeat(seat({ timezone: "Europe/Paris" }))).not.toThrow();
  });

  test("rampStage outside 1..4 throws", () => {
    expect(() => validateSeat(seat({ rampStage: 5 as never }))).toThrow();
    expect(() => validateSeat(seat({ rampStage: 0 as never }))).toThrow();
  });

  test("invite dayMax is a whole number >= 0 (0 = the planner's no-invitations day); message and profile_view stay > 0", () => {
    expect(() => validateSeat(seat({ dayMax: 0 }))).not.toThrow();
    expect(() => validateSeat(seat({ dayMax: -1 }))).toThrow();
    expect(() => validateSeat(seat({ dayMax: 2.5 }))).toThrow();
    const base = seat();
    expect(() => validateSeat({ ...base, caps: { ...base.caps, message: { ...base.caps.message, dayMax: 0 } } })).toThrow();
    expect(() => validateSeat({ ...base, caps: { ...base.caps, profile_view: { ...base.caps.profile_view, dayMax: 0 } } })).toThrow();
  });

  test("a planner number of 0 draws an empty plan: drawnCap 0, no slot, so no invitation can be reserved", () => {
    const plan = drawDayPlan(drawInput({ seat: seat({ dayMax: 0 }) }));
    expect(plan.drawnCap).toBe(0);
    expect(plan.slots).toEqual([]);
    // A positive number still floors at 1 (unchanged).
    expect(drawDayPlan(drawInput({ seat: seat({ dayMax: 1 }) })).drawnCap).toBe(1);
  });

  test("2026-10-19 C4: the drawn cap rounds to nearest — a planner number of 6 draws 5 or 6, never 4", () => {
    const caps = new Set<number>();
    for (let i = 0; i < 200; i++) {
      caps.add(drawDayPlan(drawInput({ seat: seat({ dayMax: 6 }), seed: `c4-${i}` })).drawnCap);
    }
    expect([...caps].sort()).toEqual([5, 6]);
  });

  test("humanReserve must be >= 0", () => {
    expect(() => validateSeat(seat({ humanReserve: -1 }))).toThrow();
    expect(() => validateSeat(seat({ humanReserve: 0 }))).not.toThrow();
  });
});

// ---------------------------------------------------------------------------
// isReadAction / countsAgainstBudget / isUnresolved
// ---------------------------------------------------------------------------

describe("isReadAction", () => {
  test("the three poll types are reads; profile_view is a write", () => {
    expect(isReadAction("poll_relations")).toBe(true);
    expect(isReadAction("poll_invites")).toBe(true);
    expect(isReadAction("poll_messages")).toBe(true);
    expect(isReadAction("profile_view")).toBe(false);
    expect(isReadAction("invite")).toBe(false);
    expect(isReadAction("message")).toBe(false);
    expect(isReadAction("withdraw")).toBe(false);
  });
});

describe("countsAgainstBudget / isUnresolved", () => {
  test("reserved, sent and indeterminate count; an ordinary failed does not", () => {
    expect(countsAgainstBudget(actionRow({ outcome: "reserved" }))).toBe(true);
    expect(countsAgainstBudget(actionRow({ outcome: "sent" }))).toBe(true);
    expect(countsAgainstBudget(actionRow({ outcome: "indeterminate" }))).toBe(true);
    expect(countsAgainstBudget(actionRow({ outcome: "failed", source: "machine" }))).toBe(false);
  });

  test("a penalty row counts even though its outcome is 'failed'", () => {
    expect(countsAgainstBudget(actionRow({ outcome: "failed", source: "penalty", cost: 5 }))).toBe(
      true,
    );
  });

  test("isUnresolved is exactly reserved or indeterminate", () => {
    expect(isUnresolved(actionRow({ outcome: "reserved" }))).toBe(true);
    expect(isUnresolved(actionRow({ outcome: "indeterminate" }))).toBe(true);
    expect(isUnresolved(actionRow({ outcome: "sent" }))).toBe(false);
    expect(isUnresolved(actionRow({ outcome: "failed" }))).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// Rolling sums — no day buckets, chargeAt is the budget timestamp, an
// unresolved row never ages out (round two F4).
// ---------------------------------------------------------------------------

describe("rollingCost — no day buckets", () => {
  test("evaluating at 23:59 and 00:01 UTC on the same seat-local day gives an identical 7-day rolling sum", () => {
    // A UTC seat so "seat-local day" and UTC agree; the point of this test
    // is that rollingCost has no day-bucket boundary at all, UTC midnight
    // included, unlike openclaw's bug.
    const base = Date.UTC(2026, 5, 10, 0, 0, 0); // some Wednesday, UTC
    const rows: ActionRow[] = [];
    for (let i = 0; i < 5; i++) {
      rows.push(
        actionRow({
          eventId: `e${i}`,
          chargeAt: base - i * 3600_000, // spread over the last few hours before base
          completedAt: base - i * 3600_000,
        }),
      );
    }
    const at2359 = base - 60_000; // 23:59 the day before `base`'s midnight, in UTC terms
    const at0001 = base + 60_000; // 00:01 UTC the next calendar day
    const sum2359 = rollingCost(rows, { at: at2359, windowMs: WEEK_MS });
    const sum0001 = rollingCost(rows, { at: at0001, windowMs: WEEK_MS });
    expect(sum2359).toBe(sum0001);
    expect(sum2359).toBe(5);
  });

  test("a seat in America/Los_Angeles with 16 sends evaluated at 17:01 Pacific still reads 16", () => {
    // openclaw's bug: a UTC day-bucket reset lands at 17:00 Pacific, inside
    // the working day, and a bucketed sum would under-count. A true rolling
    // sum must not: all 16 charges are recent, so all 16 must still count.
    const evalAt = Date.UTC(2026, 5, 10, 17 + 7, 1, 0); // 17:01 Pacific (UTC-7 in June)
    const rows: ActionRow[] = [];
    for (let i = 0; i < 16; i++) {
      rows.push(
        actionRow({
          eventId: `pdt-${i}`,
          chargeAt: evalAt - i * 60_000, // all within the last 16 minutes
          completedAt: evalAt - i * 60_000,
        }),
      );
    }
    expect(rollingCost(rows, { at: evalAt, windowMs: DAY_MS })).toBe(16);
  });
});

describe("I7 — an unresolved row never ages out; the same row resolved does", () => {
  test("a 40-day-old unresolved row still counts in both the 24h and 7-day windows", () => {
    const at = Date.UTC(2026, 5, 10);
    const oldUnresolved = actionRow({
      eventId: "old-unresolved",
      outcome: "reserved",
      chargeAt: at - 40 * DAY_MS,
      completedAt: null,
    });
    expect(rollingCost([oldUnresolved], { at, windowMs: DAY_MS })).toBe(1);
    expect(rollingCost([oldUnresolved], { at, windowMs: WEEK_MS })).toBe(1);
  });

  test("the same row resolved to 'sent' with the same chargeAt does not count 40 days later", () => {
    const at = Date.UTC(2026, 5, 10);
    const resolved = actionRow({
      eventId: "old-resolved",
      outcome: "sent",
      chargeAt: at - 40 * DAY_MS,
      completedAt: at - 40 * DAY_MS,
    });
    expect(rollingCost([resolved], { at, windowMs: DAY_MS })).toBe(0);
    expect(rollingCost([resolved], { at, windowMs: WEEK_MS })).toBe(0);
  });
});

describe("penalty rows, spacingFloorMs, and ordinary failures", () => {
  test("a penalty row costs 5 against the 24-hour window; an ordinary failed row costs 0", () => {
    const at = Date.UTC(2026, 5, 10);
    const penalty = actionRow({
      eventId: "pen-1",
      source: "penalty",
      outcome: "failed",
      cost: 5,
      chargeAt: at - 60_000,
      completedAt: at - 60_000,
    });
    const ordinaryFailed = actionRow({
      eventId: "fail-1",
      source: "machine",
      outcome: "failed",
      cost: 1,
      chargeAt: at - 60_000,
      completedAt: at - 60_000,
    });
    expect(rollingCost([penalty], { at, windowMs: DAY_MS })).toBe(5);
    expect(rollingCost([ordinaryFailed], { at, windowMs: DAY_MS })).toBe(0);
  });

  test("spacingFloorMs returns 120_000 when the most recently completed row is a penalty, else 90_000", () => {
    const at = Date.UTC(2026, 5, 10);
    const penalty = actionRow({
      eventId: "pen-2",
      source: "penalty",
      outcome: "failed",
      cost: 5,
      chargeAt: at,
      completedAt: at,
    });
    expect(spacingFloorMs([penalty])).toBe(PENALTY_SPACING_BONUS_SEC * 1000);

    const ordinary = actionRow({
      eventId: "sent-2",
      source: "machine",
      outcome: "sent",
      cost: 1,
      chargeAt: at,
      completedAt: at,
    });
    expect(spacingFloorMs([ordinary])).toBe(MIN_GAP_SECONDS * 1000);

    expect(spacingFloorMs([])).toBe(MIN_GAP_SECONDS * 1000);
  });
});

describe("chargeAt, not the reservation instant, decides the window edge", () => {
  test("two rows with identical reservedAt-style times but chargeAt 20 minutes apart straddle the window edge differently", () => {
    // A reservation instant that both rows share (modelled here only as a
    // comment, since ActionRow carries no reservedAt field of its own —
    // chargeAt IS the only budget-relevant timestamp this module reads).
    const at = Date.UTC(2026, 5, 10, 12, 0, 0);
    const windowMs = DAY_MS;
    const edge = at - windowMs; // exactly the window's far edge

    const chargedEarly = actionRow({
      eventId: "early",
      outcome: "sent",
      chargeAt: edge - 1, // just outside
      completedAt: edge - 1,
    });
    const chargedLate = actionRow({
      eventId: "late",
      outcome: "sent",
      // 20 minutes later than `chargedEarly`, straddling the same edge from
      // the inside — this is exactly the "reservation executed 20 minutes
      // late must not age its charge out 20 minutes early" case (F4).
      chargeAt: edge - 1 + 20 * 60_000,
      completedAt: edge - 1 + 20 * 60_000,
    });

    expect(rollingCost([chargedEarly], { at, windowMs })).toBe(0);
    expect(rollingCost([chargedLate], { at, windowMs })).toBe(1);
  });
});

describe("rollingCostBySource", () => {
  test("splits total by machine, human and penalty while counting exactly like rollingCost", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: ActionRow[] = [
      actionRow({ eventId: "m1", source: "machine", outcome: "sent", cost: 1, chargeAt: at - 1000, completedAt: at - 1000 }),
      actionRow({ eventId: "h1", source: "human", outcome: "sent", cost: 1, chargeAt: at - 1000, completedAt: at - 1000 }),
      actionRow({ eventId: "p1", source: "penalty", outcome: "failed", cost: 5, chargeAt: at - 1000, completedAt: at - 1000 }),
      actionRow({ eventId: "f1", source: "machine", outcome: "failed", cost: 1, chargeAt: at - 1000, completedAt: at - 1000 }),
    ];
    const result = rollingCostBySource(rows, { at, windowMs: DAY_MS });
    expect(result).toEqual({ total: 7, machine: 1, human: 1, penalty: 5 });
  });

  test("actionType filters both rollingCost and rollingCostBySource identically", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: ActionRow[] = [
      actionRow({ eventId: "i1", actionType: "invite", outcome: "sent", chargeAt: at - 1000, completedAt: at - 1000 }),
      actionRow({ eventId: "m1", actionType: "message", outcome: "sent", chargeAt: at - 1000, completedAt: at - 1000 }),
    ];
    expect(rollingCost(rows, { at, windowMs: DAY_MS, actionType: "invite" })).toBe(1);
    expect(rollingCostBySource(rows, { at, windowMs: DAY_MS, actionType: "invite" }).total).toBe(1);
  });
});

describe("oldestAgeOutAt", () => {
  test("returns chargeAt + windowMs for the oldest counted resolved row", () => {
    const at = Date.UTC(2026, 5, 10);
    const windowMs = DAY_MS;
    const rows: ActionRow[] = [
      actionRow({ eventId: "r1", outcome: "sent", chargeAt: at - 20 * 60_000, completedAt: at - 20 * 60_000 }),
      actionRow({ eventId: "r2", outcome: "sent", chargeAt: at - 5 * 60_000, completedAt: at - 5 * 60_000 }),
    ];
    expect(oldestAgeOutAt(rows, { at, windowMs })).toBe(at - 20 * 60_000 + windowMs);
  });

  test("returns null when every counted row is unresolved", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: ActionRow[] = [
      actionRow({ eventId: "u1", outcome: "reserved", chargeAt: at - 100, completedAt: null }),
      actionRow({ eventId: "u2", outcome: "indeterminate", chargeAt: at - 200, completedAt: null }),
    ];
    expect(oldestAgeOutAt(rows, { at, windowMs: DAY_MS })).toBeNull();
  });
});

describe("lastCompletionAt", () => {
  test("is the maximum completedAt, never a reservation instant", () => {
    const rows: ActionRow[] = [
      actionRow({ eventId: "c1", completedAt: 100 }),
      actionRow({ eventId: "c2", completedAt: 300 }),
      actionRow({ eventId: "c3", completedAt: null }),
    ];
    expect(lastCompletionAt(rows)).toBe(300);
  });

  test("null when nothing has completed", () => {
    expect(lastCompletionAt([actionRow({ completedAt: null })])).toBeNull();
    expect(lastCompletionAt([])).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// drawDayPlan — I8 determinism, the min-gap sweep, DST edges.
// ---------------------------------------------------------------------------

function drawInput(overrides: Partial<Parameters<typeof drawDayPlan>[0]> = {}) {
  return {
    seat: seat(),
    localDate: "2026-06-10",
    planRecipientZone: "America/Los_Angeles",
    planCampaignWindow: WEEKDAY_WINDOW,
    seed: "week1-day1",
    drawnAt: Date.UTC(2026, 5, 10, 0, 0, 0),
    ...overrides,
  };
}

describe("I8 — drawDayPlan determinism and structure", () => {
  test("the same seed and date produce a byte-identical plan", () => {
    const a = drawDayPlan(drawInput());
    const b = drawDayPlan(drawInput());
    expect(JSON.stringify(a)).toBe(JSON.stringify(b));
  });

  test("a different seed produces a different plan", () => {
    const a = drawDayPlan(drawInput({ seed: "seed-a" }));
    const b = drawDayPlan(drawInput({ seed: "seed-b" }));
    expect(JSON.stringify(a)).not.toBe(JSON.stringify(b));
  });

  test("the drawn cap is always within 80-100% of dayMax across many seeds", () => {
    for (let i = 0; i < 40; i++) {
      const plan = drawDayPlan(drawInput({ seed: `cap-${i}`, seat: seat({ dayMax: 16 }) }));
      expect(plan.drawnCap).toBeGreaterThanOrEqual(Math.floor(16 * 0.8));
      expect(plan.drawnCap).toBeLessThanOrEqual(16);
    }
  });

  test("every slot lies inside the jittered windows", () => {
    const plan = drawDayPlan(drawInput({ seed: "containment-check" }));
    expect(plan.windows.length).toBeGreaterThan(0);
    for (const slot of plan.slots) {
      const inside = plan.windows.some((w) => slot.atMs >= w.openMs && slot.atMs < w.closeMs);
      expect(inside).toBe(true);
    }
  });

  test("slots are strictly increasing with every gap >= 90s", () => {
    const plan = drawDayPlan(drawInput({ seed: "gap-check", seat: seat({ dayMax: 16 }) }));
    for (let i = 1; i < plan.slots.length; i++) {
      const gap = plan.slots[i].atMs - plan.slots[i - 1].atMs;
      expect(gap).toBeGreaterThanOrEqual(MIN_GAP_SECONDS * 1000);
    }
  });

  test("pushedByMinGap and droppedPastClose are reported, and can be nonzero under a tight window", () => {
    // A large dayMax against a short (but jitter-survivable) 2-hour window
    // forces pushes and drops: 200 instants at a 90s floor need 5 hours to
    // fit without collision, and this window has at most 2.
    const tightSeat = seat({ dayMax: 200 });
    const plan = drawDayPlan(
      drawInput({
        seed: "tight-window",
        seat: tightSeat,
        planCampaignWindow: { startMinute: 9 * 60, endMinute: 11 * 60, days: [1, 2, 3, 4, 5] },
      }),
    );
    expect(plan.drawnCap).toBeGreaterThan(100);
    expect(plan.windows.length).toBeGreaterThan(0); // survives jitter (up to 90 min off a 120-min span)
    expect(plan.pushedByMinGap + plan.droppedPastClose).toBeGreaterThan(0);
    expect(typeof plan.pushedByMinGap).toBe("number");
    expect(typeof plan.droppedPastClose).toBe("number");
  });

  test("seed is recorded on the plan", () => {
    const plan = drawDayPlan(drawInput({ seed: "record-me" }));
    expect(plan.seed).toBe("record-me");
  });

  test("an empty base intersection returns windows [] and slots []", () => {
    // No active days at all: intersectWindows must return [] for every date.
    const plan = drawDayPlan(drawInput({ seat: seat({ activeDays: [] }) }));
    expect(plan.windows).toEqual([]);
    expect(plan.slots).toEqual([]);
  });
});

describe("DST edges: spring forward and fall back each produce exactly one full day plan", () => {
  test("America/New_York spring-forward day (2026-03-08)", () => {
    // 2026-03-08 is a Sunday (the US spring-forward transition day) —
    // both the seat and the campaign window must be open on Sundays for
    // this test to exercise the DST arithmetic rather than a weekday hold.
    const nySeat = seat({
      timezone: "America/New_York",
      dayMax: 12,
      activeDays: [0, 1, 2, 3, 4, 5, 6],
    });
    const sundayWindow: CampaignWindow = { startMinute: 9 * 60, endMinute: 17 * 60, days: [0, 1, 2, 3, 4, 5, 6] };
    const plan: DayPlan = drawDayPlan({
      seat: nySeat,
      localDate: "2026-03-08",
      planRecipientZone: "America/New_York",
      planCampaignWindow: sundayWindow,
      seed: "spring-forward",
      drawnAt: Date.UTC(2026, 2, 8),
    });
    expect(plan.slots.length).toBe(plan.drawnCap);
    for (const slot of plan.slots) {
      const local = new Intl.DateTimeFormat("en-US", {
        timeZone: "America/New_York",
        hour: "2-digit",
        hourCycle: "h23",
      }).format(new Date(slot.atMs));
      const hour = Number(local);
      expect(hour).toBeGreaterThanOrEqual(0);
      expect(hour).toBeLessThan(24);
    }
  });

  test("America/New_York fall-back day (2026-11-01)", () => {
    // 2026-11-01 is likewise a Sunday (the US fall-back transition day).
    const nySeat = seat({
      timezone: "America/New_York",
      dayMax: 12,
      activeDays: [0, 1, 2, 3, 4, 5, 6],
    });
    const plan: DayPlan = drawDayPlan({
      seat: nySeat,
      localDate: "2026-11-01",
      planRecipientZone: "America/New_York",
      planCampaignWindow: { startMinute: 9 * 60, endMinute: 17 * 60, days: [0, 1, 2, 3, 4, 5, 6] },
      seed: "fall-back",
      drawnAt: Date.UTC(2026, 10, 1),
    });
    expect(plan.slots.length).toBe(plan.drawnCap);
    for (const slot of plan.slots) {
      const local = new Intl.DateTimeFormat("en-US", {
        timeZone: "America/New_York",
        hour: "2-digit",
        hourCycle: "h23",
      }).format(new Date(slot.atMs));
      const hour = Number(local);
      expect(hour).toBeGreaterThanOrEqual(0);
      expect(hour).toBeLessThan(24);
    }
  });
});

// ---------------------------------------------------------------------------
// I9 — nextOpenSlot never returns a consumed slot
// ---------------------------------------------------------------------------

describe("I9 — nextOpenSlot", () => {
  test("skips consumed and expired slots and returns the earliest open one", () => {
    const plan = drawDayPlan(drawInput({ seed: "slot-scan", seat: seat({ dayMax: 5 }) }));
    expect(plan.slots.length).toBeGreaterThan(1);
    const mutableSlots = plan.slots.map((s) => ({ ...s }));
    mutableSlots[0].state = "consumed";
    mutableSlots[0].consumedByEventId = "evt-x";
    const patched: DayPlan = { ...plan, slots: mutableSlots };

    const next = nextOpenSlot(patched, patched.drawnAt);
    expect(next).not.toBeNull();
    expect(next?.state).toBe("open");
    expect(next?.index).toBe(mutableSlots[1].index);
  });

  test("consuming a slot twice is impossible through this read-only API: the caller marks state, nextOpenSlot never mutates", () => {
    const plan = drawDayPlan(drawInput({ seed: "immutable-check" }));
    const before = JSON.stringify(plan);
    nextOpenSlot(plan, plan.drawnAt);
    nextOpenSlot(plan, plan.drawnAt);
    expect(JSON.stringify(plan)).toBe(before);
  });

  test("null when every slot is consumed or expired", () => {
    const plan = drawDayPlan(drawInput({ seed: "all-consumed", seat: seat({ dayMax: 2 }) }));
    const consumed: DayPlan = {
      ...plan,
      slots: plan.slots.map((s) => ({ ...s, state: "consumed" as const, consumedByEventId: "x" })),
    };
    expect(nextOpenSlot(consumed, consumed.drawnAt)).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// nextOpenAfter — the minute-stepped horizon walk
// ---------------------------------------------------------------------------

describe("nextOpenAfter", () => {
  test("from inside the window it returns a time inside today", () => {
    const s = seat({ timezone: "America/New_York" });
    // 2026-06-10 is a Wednesday. 14:00 UTC is 10:00 America/New_York (EDT, UTC-4).
    const at = Date.UTC(2026, 5, 10, 14, 0, 0);
    const result = nextOpenAfter({
      seat: s,
      recipientZone: "America/New_York",
      campaignWindow: WEEKDAY_WINDOW,
      at,
    });
    expect(result).not.toBeNull();
    expect(result).toBeGreaterThanOrEqual(at);
    expect(result! - at).toBeLessThan(DAY_MS);
  });

  test("from after today's close it returns tomorrow's intersected open", () => {
    const s = seat({ timezone: "America/New_York" });
    // 2026-06-10 22:00 UTC = 18:00 EDT, after the 17:00 close.
    const at = Date.UTC(2026, 5, 10, 22, 0, 0);
    const result = nextOpenAfter({
      seat: s,
      recipientZone: "America/New_York",
      campaignWindow: WEEKDAY_WINDOW,
      at,
    });
    expect(result).not.toBeNull();
    expect(result! - at).toBeGreaterThan(0);
    expect(result! - at).toBeLessThan(2 * DAY_MS);
  });

  test("across a seat holiday and a weekend it skips them", () => {
    // 2026-06-11 is Thursday, 2026-06-12 Friday: mark Friday a holiday, so
    // from Thursday evening (after close) the next open must skip both
    // Friday (holiday) and the weekend, landing on Monday 2026-06-15.
    const s = seat({ timezone: "America/New_York", holidays: ["2026-06-12"] });
    const at = Date.UTC(2026, 5, 11, 22, 0, 0); // Thursday, after close
    const result = nextOpenAfter({
      seat: s,
      recipientZone: "America/New_York",
      campaignWindow: WEEKDAY_WINDOW,
      at,
      horizonDays: 8,
    });
    expect(result).not.toBeNull();
    const key = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(
      new Date(result!),
    );
    expect(key).toBe("2026-06-15");
  });

  test("with a campaign window that intersects nothing on any day it returns null", () => {
    const s = seat({ timezone: "America/New_York", activeDays: [] }); // never a send day
    const at = Date.UTC(2026, 5, 10, 14, 0, 0);
    const result = nextOpenAfter({
      seat: s,
      recipientZone: "America/New_York",
      campaignWindow: WEEKDAY_WINDOW,
      at,
      horizonDays: 8,
    });
    expect(result).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// rampCap / effectiveDayCap
// ---------------------------------------------------------------------------

describe("rampCap / effectiveDayCap", () => {
  test("the four ramp stages", () => {
    expect(rampCap(1)).toBe(5);
    expect(rampCap(2)).toBe(8);
    expect(rampCap(3)).toBe(12);
    expect(rampCap(4)).toBe(16);
  });

  test("an out-of-range stage throws", () => {
    expect(() => rampCap(0)).toThrow();
    expect(() => rampCap(5)).toThrow();
  });

  // 2026-10-08: no ramp. The drawn cap (80-100% of the planner's number)
  // governs in both sending states, never above the 16 ceiling.
  test("the drawn cap governs in both sending states; the ramp stage no longer caps", () => {
    const plan = drawDayPlan(drawInput({ seed: "cap-source", seat: seat({ dayMax: 16 }) }));
    expect(effectiveDayCap(seat({ state: "active" }), plan)).toBe(plan.drawnCap);
    expect(effectiveDayCap(seat({ state: "ramping", rampStage: 1 }), plan)).toBe(plan.drawnCap);
    expect(effectiveDayCap(seat({ state: "ramping", rampStage: 2 }), plan)).toBe(plan.drawnCap);
  });

  test("2026-11-03: a seat floor of 100 draws exactly dayMax, every seed", () => {
    for (const seed of ["a", "b", "c", "d", "e", "f"]) {
      const s = seat({ dayMax: 30 });
      const pinned = { ...s, caps: { ...s.caps, invite: { ...s.caps.invite, randomisationFloorPct: 100 } } };
      expect(drawDayPlan(drawInput({ seed, seat: pinned })).drawnCap).toBe(30);
    }
  });

  test("the planner's smaller number draws a smaller cap; nothing ever passes the 30 ceiling", () => {
    const five = drawDayPlan(drawInput({ seed: "planner-5", seat: seat({ dayMax: 5 }) }));
    expect(five.drawnCap).toBeGreaterThanOrEqual(4);
    expect(five.drawnCap).toBeLessThanOrEqual(5);
    expect(effectiveDayCap(seat({ state: "active", dayMax: 5 }), five)).toBe(five.drawnCap);

    const over = { ...five, drawnCap: 40 };
    expect(effectiveDayCap(seat({ state: "active" }), over)).toBe(INVITE_DAY_CEILING);
    expect(INVITE_DAY_CEILING).toBe(30);
  });
});

// ---------------------------------------------------------------------------
// acceptRate (round two F6)
// ---------------------------------------------------------------------------

describe("acceptRate", () => {
  test("40 mature invitations with 12 accepts reads 0.30", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: InvitationRow[] = [];
    for (let i = 0; i < 40; i++) {
      rows.push(
        invitationRow({
          invitationId: `inv-${i}`,
          sentAt: at - 10 * DAY_MS, // mature: sent 10 days ago
          acceptedAt: i < 12 ? at - 5 * DAY_MS : null,
        }),
      );
    }
    const result = acceptRate(rows, at);
    expect(result.denominator).toBe(40);
    expect(result.numerator).toBe(12);
    expect(result.value).toBeCloseTo(0.3);
  });

  test("withdrawing 20 of the unaccepted ones leaves the rate at 0.30 and does not authorise a ramp increase", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: InvitationRow[] = [];
    for (let i = 0; i < 40; i++) {
      const accepted = i < 12;
      rows.push(
        invitationRow({
          invitationId: `inv-${i}`,
          sentAt: at - 10 * DAY_MS,
          acceptedAt: accepted ? at - 5 * DAY_MS : null,
          // withdraw 20 of the 28 unaccepted rows
          withdrawnAt: !accepted && i < 32 ? at - 2 * DAY_MS : null,
        }),
      );
    }
    const result = acceptRate(rows, at);
    expect(result.denominator).toBe(40); // withdrawn rows are NOT removed
    expect(result.numerator).toBe(12); // withdrawal grants no accept
    expect(result.value).toBeCloseTo(0.3);
    expect(result.withdrawnInDenominator).toBe(20);
  });

  test("5 invitations sent 3 days ago are excluded as immature", () => {
    const at = Date.UTC(2026, 5, 10);
    const matureRows: InvitationRow[] = Array.from({ length: 30 }, (_, i) =>
      invitationRow({ invitationId: `mature-${i}`, sentAt: at - 10 * DAY_MS, acceptedAt: null }),
    );
    const immatureRows: InvitationRow[] = Array.from({ length: 5 }, (_, i) =>
      invitationRow({ invitationId: `fresh-${i}`, sentAt: at - 3 * DAY_MS, acceptedAt: null }),
    );
    const result = acceptRate([...matureRows, ...immatureRows], at);
    expect(result.immatureExcluded).toBe(5);
    expect(result.denominator).toBe(30);
  });

  test("an invitation sent immaturely but already accepted joins the cohort early", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: InvitationRow[] = Array.from({ length: 30 }, (_, i) =>
      invitationRow({ invitationId: `r-${i}`, sentAt: at - 10 * DAY_MS, acceptedAt: null }),
    );
    rows.push(
      invitationRow({
        invitationId: "early-accept",
        sentAt: at - (ACCEPT_MATURITY_DAYS - 1) * DAY_MS, // younger than the maturity window
        acceptedAt: at - DAY_MS,
      }),
    );
    const result = acceptRate(rows, at);
    expect(result.immatureExcluded).toBe(0);
    expect(result.denominator).toBe(31);
    expect(result.numerator).toBe(1);
  });

  test("a denominator of 29 returns value null", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: InvitationRow[] = Array.from({ length: 29 }, (_, i) =>
      invitationRow({ invitationId: `only29-${i}`, sentAt: at - 10 * DAY_MS, acceptedAt: null }),
    );
    const result = acceptRate(rows, at);
    expect(result.denominator).toBe(29);
    expect(result.value).toBeNull();
  });

  test("invitations sent more than 30 days ago fall outside the cohort window entirely", () => {
    const at = Date.UTC(2026, 5, 10);
    const rows: InvitationRow[] = Array.from({ length: 30 }, (_, i) =>
      invitationRow({ invitationId: `stale-${i}`, sentAt: at - 40 * DAY_MS, acceptedAt: null }),
    );
    const result = acceptRate(rows, at);
    expect(result.denominator).toBe(0);
    expect(result.immatureExcluded).toBe(0);
    expect(result.value).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// I11 — mergeObservedInvitations
// ---------------------------------------------------------------------------

describe("I11 — mergeObservedInvitations", () => {
  test("a second identical poll writes zero new rows", () => {
    const first = [observed({ invitedUserId: "u1" }), observed({ invitedUserId: "u2" })];
    const merged1 = mergeObservedInvitations([], first, 1000);
    const merged2 = mergeObservedInvitations(merged1, first, 2000);
    expect(merged2.length).toBe(merged1.length);
    expect(merged2.length).toBe(2);
  });

  test("a row that vanishes does not reduce the count but gains resolution 'vanished'", () => {
    const prev = [
      observed({ invitedUserId: "u1", resolution: "pending" }),
      observed({ invitedUserId: "u2", resolution: "pending" }),
    ];
    const incoming = [observed({ invitedUserId: "u1", resolution: "pending" })]; // u2 vanished
    const merged = mergeObservedInvitations(prev, incoming, 5000);
    expect(merged.length).toBe(2);
    const u2 = merged.find((r) => r.invitedUserId === "u2");
    expect(u2?.resolution).toBe("vanished");
  });

  test("firstSeenAt is never rewritten after insert", () => {
    const prev = [observed({ invitedUserId: "u1", firstSeenAt: 100, lastSeenAt: 100 })];
    const incoming = [observed({ invitedUserId: "u1", firstSeenAt: 999_999, lastSeenAt: 500 })];
    const merged = mergeObservedInvitations(prev, incoming, 600);
    const u1 = merged.find((r) => r.invitedUserId === "u1");
    expect(u1?.firstSeenAt).toBe(100);
    expect(u1?.lastSeenAt).toBe(500);
  });

  test("no delete: every row from prev is still present after a merge with empty incoming", () => {
    const prev = [
      observed({ invitedUserId: "u1", resolution: "accepted" }),
      observed({ invitedUserId: "u2", resolution: "withdrawn" }),
    ];
    const merged = mergeObservedInvitations(prev, [], 1000);
    expect(merged.length).toBe(2);
    // Non-pending resolutions are untouched by a vanish, per the spec's
    // literal "pending -> vanished" rule.
    expect(merged.find((r) => r.invitedUserId === "u1")?.resolution).toBe("accepted");
    expect(merged.find((r) => r.invitedUserId === "u2")?.resolution).toBe("withdrawn");
  });

  test("a brand-new incoming row is added with its own firstSeenAt", () => {
    const merged = mergeObservedInvitations(
      [],
      [observed({ invitedUserId: "new-1", firstSeenAt: 42, lastSeenAt: 42 })],
      100,
    );
    expect(merged.length).toBe(1);
    expect(merged[0].firstSeenAt).toBe(42);
  });
});
