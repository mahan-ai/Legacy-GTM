// The governor's own test suite (PRD §10.2 WPU1's acceptance list; note 02
// §(f)). This file owns the invariant registry (I1-I12) and a ledger helper
// mirroring tools/ingest/ledger.py's law: every decide() call in this suite
// arrives at the govern stage, an allow passes, a defer or halt stops with
// its reason, and arrived == passed + stopped is checked after every test.
//
// governor.ts is pure and takes `now`, every window row, the day's plan and
// the four control flags as arguments — so every test here drives a frozen,
// explicit clock rather than a wall clock, which is what makes a simulated
// business week a loop over timestamps and not a timer (PRD §3.10).
import { afterEach, describe, expect, it } from "vitest";

import { ACCEPT_RATE_ENFORCED, GovernorInputError, decide, peek, reserveDecision } from "./governor";
import type { Decision, GovernorInput } from "./governor";
import { GOVERN_DEFERS_WITHOUT_TIME, GOVERN_STOPS } from "./reasons";
import { MIN_GAP_SECONDS, drawDayPlan } from "./pacing";
import type {
  ActionRow,
  CampaignWindow,
  DayPlan,
  InvitationRow,
  SeatDescriptor,
} from "./pacing";

// ---------------------------------------------------------------------------
// Time constants and small date helpers
// ---------------------------------------------------------------------------

const MINUTE_MS = 60 * 1000;
const HOUR_MS = 60 * MINUTE_MS;
const DAY_MS = 24 * HOUR_MS;
const WEEK_MS = 7 * DAY_MS;

// Monday 2026-09-21 UTC, used as the suite's reference date throughout
// (weekday indices verified against the Gregorian calendar directly).
const MON = Date.UTC(2026, 8, 21);
const TUE = Date.UTC(2026, 8, 22);
const WED = Date.UTC(2026, 8, 23);
const THU = Date.UTC(2026, 8, 24);
const FRI = Date.UTC(2026, 8, 25);
const SAT = Date.UTC(2026, 8, 26);
const SUN = Date.UTC(2026, 8, 27);

function localDateKeyUTC(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const DEFAULT_CAMPAIGN_WINDOW: CampaignWindow = {
  startMinute: 9 * 60,
  endMinute: 17 * 60,
  days: [1, 2, 3, 4, 5], // Mon-Fri, recipient-local
};

function makeSeat(overrides: Partial<SeatDescriptor> = {}): SeatDescriptor {
  return {
    seatId: "seat-dubai-1",
    timezone: "Asia/Dubai",
    state: "active",
    rampStage: 4,
    activeDays: [1, 2, 3, 4, 5], // Mon-Fri (PRD §3.3 schema default; matches pacing.test.ts's seat())
    holidays: [],
    sanity: { startMinute: 7 * 60, endMinute: 23 * 60 },
    // PRD §2.3's numbers table: invite 16/day (drawn 13-16), hard stop 20,
    // week 80 minus the 8-invite human reserve, hard stop 90; message
    // 25/day, hard stop 30; profile_view 30/day, hard stop 50; total
    // (all types) 100/day, hard stop 150. `withdraw` has none of its own —
    // it competes for invite's day slots instead (governor.ts group 5).
    caps: {
      invite: { dayMax: 16, weekMax: 80, hardStopDay: 20, hardStopWeek: 90 },
      message: { dayMax: 25, hardStopDay: 30 },
      profile_view: { dayMax: 30, hardStopDay: 50 },
    },
    humanReserve: 8,
    totalDayMax: 100,
    totalHardStopDay: 150,
    ...overrides,
  };
}

function makePlan(seat: SeatDescriptor, localDate: string, seed = "seed-1"): DayPlan {
  // The plan's own reference recipient/campaign is WPU2's plan.ts concern
  // at real draw time; governor.ts never reads `plan.windows`, only
  // `drawnCap`, `pushedByMinGap`, `seed` and the slot list, so a fixed
  // reference pairing here is representative without being load-bearing.
  return drawDayPlan({
    seat,
    localDate,
    planRecipientZone: "America/New_York",
    planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
    seed,
    drawnAt: MON,
  });
}

/** A plan whose slots are all forced open at fixed, known instants — used
 * whenever a test needs to control slot timing directly rather than accept
 * whatever the seeded draw produces. */
function fixedPlan(seat: SeatDescriptor, localDate: string, slotAtMsList: readonly number[]): DayPlan {
  const base = makePlan(seat, localDate);
  return {
    ...base,
    drawnCap: slotAtMsList.length,
    slots: slotAtMsList.map((atMs, index) => ({ index, atMs, state: "open" as const, consumedByEventId: null })),
    pushedByMinGap: 0,
  };
}

let eventSeq = 0;
function row(overrides: Partial<ActionRow> = {}): ActionRow {
  eventSeq++;
  return {
    eventId: `evt-${eventSeq}`,
    actionType: "invite",
    source: "machine",
    cost: 1,
    outcome: "sent",
    chargeAt: MON,
    completedAt: MON,
    ...overrides,
  };
}

let invitationSeq = 0;
function invitation(overrides: Partial<InvitationRow> = {}): InvitationRow {
  invitationSeq++;
  return { invitationId: `inv-${invitationSeq}`, sentAt: MON, acceptedAt: null, withdrawnAt: null, ...overrides };
}

function makeInput(overrides: Partial<GovernorInput> = {}): Omit<GovernorInput, "mode"> {
  const seat = overrides.seat ?? makeSeat();
  const now = overrides.now ?? Date.UTC(2026, 8, 21, 18, 0, 0); // 22:00 Dubai Monday
  const seatLocalDate = localDateKeyUTC(now); // Dubai (UTC+4, no DST) shares UTC's date at this hour
  const plan = overrides.plan !== undefined ? overrides.plan : makePlan(seat, seatLocalDate);
  const base: Omit<GovernorInput, "mode"> = {
    seat,
    actionType: "invite",
    now,
    control: { globalPaused: false, seatPaused: false, dryRun: false },
    cost: 1,
    ourActionId: "action-1",
    plan,
    windows: { rows: [], atCap: false, asOf: 0 },
    totals: { rows: [], atCap: false, asOf: 0 },
    recipient: {
      zone: "America/New_York",
      tzSource: "state",
      campaignWindow: DEFAULT_CAMPAIGN_WINDOW,
    },
    health: {
      pendingInvites: 0,
      invitations: [],
      checkpointCooldownUntil: null,
      pollCooldownUntil: null,
    },
    seatAttemptInFlight: false,
  };
  return { ...base, ...overrides };
}

// ---------------------------------------------------------------------------
// The ledger helper (mirrors tools/ingest/ledger.py's law over this suite's
// own govern-stage calls: arrived == passed + stopped, every stop reason
// closed, every defer either names a time or is one of the five that may not).
// ---------------------------------------------------------------------------

let ledgerArrived = 0;
let ledgerPassed = 0;
const ledgerStopped: { reason: string; nextEligibleAt: number | null; verdict: "defer" | "halt" }[] = [];

function track(d: Decision): Decision {
  ledgerArrived++;
  if (d.verdict === "allow") {
    ledgerPassed++;
  } else {
    if (d.reason === null) throw new Error("ledger: a stop with no reason is not a reason");
    ledgerStopped.push({ reason: d.reason, nextEligibleAt: d.nextEligibleAt, verdict: d.verdict });
  }
  return d;
}

function tPeek(input: Omit<GovernorInput, "mode">): Decision {
  return track(peek(input));
}
function tReserve(input: Omit<GovernorInput, "mode">): Decision {
  return track(reserveDecision(input));
}
function tDecide(input: GovernorInput): Decision {
  return track(decide(input));
}

afterEach(() => {
  expect(ledgerArrived).toBe(ledgerPassed + ledgerStopped.length);
  for (const s of ledgerStopped) {
    expect(GOVERN_STOPS as readonly string[]).toContain(s.reason);
    if (s.verdict === "defer") {
      const legalNull = (GOVERN_DEFERS_WITHOUT_TIME as readonly string[]).includes(s.reason);
      expect(s.nextEligibleAt !== null || legalNull, `defer ${s.reason} carried a null nextEligibleAt illegally`).toBe(
        true,
      );
    }
  }
});

// ---------------------------------------------------------------------------
// The invariant registry
// ---------------------------------------------------------------------------

const invariantIds = new Set<string>();
function invariant(id: string, name: string, fn: () => void) {
  invariantIds.add(id);
  it(`${id}: ${name}`, fn);
}

// ===========================================================================
// I1 - I12
// ===========================================================================

describe("invariants", () => {
  invariant(
    "I1",
    "the day and week gates refuse when known consumption plus this cost would exceed the allowance",
    () => {
      // Week: weekMax 80, humanReserve 8 -> ceiling 72. 72 already used (all
      // machine, resolved 'sent') means one more of cost 1 overshoots.
      const seat = makeSeat();
      const rows: ActionRow[] = [row({ chargeAt: makeInput().now - HOUR_MS, cost: 72 })];
      const weekInput = makeInput({ seat, windows: { rows, atCap: false, asOf: 0 } });
      const weekDecision = tPeek(weekInput);
      expect(weekDecision.verdict).toBe("defer");
      expect(weekDecision.reason).toBe("govern:week_budget_spent");

      // Day: drawnCap 16 (pct=100 forced via a fixed plan), 16 already used.
      const now = makeInput().now;
      const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 1000));
      const dayRows: ActionRow[] = Array.from({ length: 16 }, () => row({ chargeAt: now - MINUTE_MS }));
      const dayInput = makeInput({ seat, plan, windows: { rows: dayRows, atCap: false, asOf: 0 } });
      const dayDecision = tPeek(dayInput);
      expect(dayDecision.verdict).toBe("defer");
      expect(dayDecision.reason).toBe("govern:day_cap_spent");

      // NOTE on residual risk (review F7): this governor can only refuse a
      // MACHINE reservation against consumption it can already see. An
      // invitation a human sends and LinkedIn accepts inside one poll cycle
      // is never in `windows.rows` at all — `humanReserve` (8 of the 80) is
      // the policy allowance that absorbs that blind window, not a claim
      // that this test proves the 80-a-week ceiling can never be crossed by
      // hand. See I1's own test above and the seat-tips-over-on-human-rows
      // case covered under the accept-rate/human-reserve section below.
    },
  );

  invariant("I2", "every path returns a Decision, driving every one of the 23 govern stop codes", () => {
    const seen = new Set<string>();
    const now = Date.UTC(2026, 8, 21, 18, 0, 0); // 22:00 Dubai Monday, inside every default window
    const seat = makeSeat();
    const plan = makePlan(seat, localDateKeyUTC(now));

    const scenarios: { reason: string; input: Omit<GovernorInput, "mode"> }[] = [
      { reason: "govern:kill_switch_global", input: makeInput({ now, control: { globalPaused: true, seatPaused: false, dryRun: false } }) },
      { reason: "govern:kill_switch_seat", input: makeInput({ now, control: { globalPaused: false, seatPaused: true, dryRun: false } }) },
      { reason: "govern:seat_halted", input: makeInput({ now, seat: makeSeat({ state: "halted" }) }) },
      { reason: "govern:seat_not_live", input: makeInput({ now, seat: makeSeat({ state: "provisioning" }) }) },
      { reason: "govern:seat_paused", input: makeInput({ now, seat: makeSeat({ state: "paused" }) }) },
      {
        reason: "govern:holiday",
        input: makeInput({ now, seat: makeSeat({ holidays: [localDateKeyUTC(now)] }) }),
      },
      {
        reason: "govern:not_a_send_day",
        input: makeInput({ now, seat: makeSeat({ activeDays: [2, 3] }) }), // Monday excluded
      },
      {
        // A Tuesday-only campaign viewed on Monday: no window today, but a
        // real one tomorrow, so this also exercises the named-time branch.
        reason: "govern:no_window_today",
        input: makeInput({
          now,
          recipient: {
            zone: "America/New_York",
            tzSource: "state",
            campaignWindow: { startMinute: 9 * 60, endMinute: 17 * 60, days: [2] },
          },
        }),
      },
      {
        // Same day, same recipient window, but evaluated before it opens
        // today (07:30 Dubai: sanity range is open, recipient window is not
        // yet, since 09:00 Eastern is 17:00 Dubai).
        reason: "govern:outside_business_hours",
        input: makeInput({ now: Date.UTC(2026, 8, 21, 3, 30, 0), plan: undefined }),
      },
      { reason: "govern:window_unreadable", input: makeInput({ now, windows: { rows: [], atCap: true, asOf: 0 } }) },
      {
        reason: "govern:week_budget_spent",
        input: makeInput({ now, windows: { rows: [row({ chargeAt: now - HOUR_MS, cost: 72 })], atCap: false, asOf: 0 } }),
      },
      {
        reason: "govern:human_reserve_exhausted",
        input: makeInput({
          now,
          windows: {
            rows: [row({ source: "human", chargeAt: now - HOUR_MS, cost: 72 })],
            atCap: false,
            asOf: 0,
          },
        }),
      },
      {
        reason: "govern:day_cap_spent",
        input: makeInput({
          now,
          plan: fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 1000)),
          windows: { rows: Array.from({ length: 16 }, () => row({ chargeAt: now - MINUTE_MS })), atCap: false, asOf: 0 },
        }),
      },
      {
        // Since 2026-10-08 a ramping seat's cap is the drawn cap like an
        // active one (no stage table); `ramp_cap_spent` is the label for
        // that cap spent while the lifecycle reads ramping.
        reason: "govern:ramp_cap_spent",
        input: makeInput({
          now,
          seat: makeSeat({ state: "ramping", rampStage: 1 }),
          plan: fixedPlan(makeSeat({ state: "ramping", rampStage: 1 }), localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 1000)),
          windows: { rows: [row({ chargeAt: now - MINUTE_MS, cost: 16 })], atCap: false, asOf: 0 },
        }),
      },
      {
        reason: "govern:total_actions_cap",
        input: makeInput({
          now,
          totals: { rows: [row({ actionType: "message", chargeAt: now - MINUTE_MS, cost: 100 })], atCap: false, asOf: 0 },
        }),
      },
      {
        reason: "govern:pending_invites_ceiling",
        input: makeInput({ now, health: { pendingInvites: 350, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null } }),
      },
      {
        reason: "govern:accept_rate_floor",
        input: makeInput({
          now,
          health: {
            pendingInvites: 0,
            // All 30 sentAt values sit in [8, 27] days old: comfortably
            // inside the 30-day cohort window and past the 7-day maturity
            // cutoff, so the full 30 count toward the denominator.
            invitations: [
              ...Array.from({ length: 4 }, (_, i) => invitation({ sentAt: now - (8 + i) * DAY_MS, acceptedAt: now - 7 * DAY_MS })),
              ...Array.from({ length: 26 }, (_, i) => invitation({ sentAt: now - (8 + (i % 20)) * DAY_MS })),
            ],
            checkpointCooldownUntil: null,
            pollCooldownUntil: null,
            acceptRateEnforced: true,
          },
        }),
      },
      { reason: "govern:poll_cooldown", input: makeInput({ now, actionType: "poll_invites", plan: null, recipient: null, health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: now + HOUR_MS } }) },
      {
        // The 90s floor is measured off `totals` (every action type on this
        // seat), not `windows` (this type only) — see the dedicated
        // "spacing is measured across action types" test below.
        reason: "govern:min_gap",
        input: makeInput({
          now,
          windows: { rows: [row({ chargeAt: now, completedAt: now - 1000 })], atCap: false, asOf: 0 },
          totals: { rows: [row({ chargeAt: now, completedAt: now - 1000 })], atCap: false, asOf: 0 },
        }),
      },
      {
        reason: "govern:no_slot_yet",
        input: makeInput({ now, plan: fixedPlan(seat, localDateKeyUTC(now), [now + HOUR_MS]) }),
      },
      {
        reason: "govern:no_slots_left",
        input: makeInput({
          now,
          plan: { ...fixedPlan(seat, localDateKeyUTC(now), [now - HOUR_MS]), slots: [{ index: 0, atMs: now - HOUR_MS, state: "consumed", consumedByEventId: "x" }] },
        }),
      },
      { reason: "govern:checkpoint_cooldown", input: makeInput({ now, health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: now + HOUR_MS, pollCooldownUntil: null } }) },
      {
        reason: "govern:seat_locked",
        input: makeInput({ now, seatAttemptInFlight: true }),
      },
    ];

    for (const s of scenarios) {
      const d = s.reason === "govern:seat_locked" ? tReserve(s.input) : tPeek(s.input);
      expect(d.decisionId).toBeTruthy();
      expect(d.at).toBe(s.input.now);
      expect(d.reason, `scenario ${s.reason}`).toBe(s.reason);
      seen.add(d.reason as string);
    }

    expect(seen.size).toBe(23);
    expect([...seen].sort()).toEqual([...GOVERN_STOPS].sort());
  });

  invariant("I3", "the ledger balances", () => {
    // Enforced by the module-level afterEach on every test in this file;
    // this test only proves the helper itself is wired to something real.
    const before = ledgerArrived;
    tPeek(makeInput());
    expect(ledgerArrived).toBe(before + 1);
  });

  invariant("I4", "only the five closed-list reasons may carry a null nextEligibleAt", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const seat = makeSeat();

    const cases: { input: Omit<GovernorInput, "mode">; reason: string }[] = [
      { input: makeInput({ now, seat: makeSeat({ state: "paused" }) }), reason: "govern:seat_paused" },
      {
        input: makeInput({ now, health: { pendingInvites: 350, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null } }),
        reason: "govern:pending_invites_ceiling",
      },
      {
        input: makeInput({
          now,
          windows: { rows: [row({ source: "human", chargeAt: now - HOUR_MS, cost: 72 })], atCap: false, asOf: 0 },
        }),
        reason: "govern:human_reserve_exhausted",
      },
      { input: makeInput({ now, windows: { rows: [], atCap: true, asOf: 0 } }), reason: "govern:window_unreadable" },
      {
        // A dead cohort: the campaign never runs on any weekday, so
        // nextOpenAfter's 8-day walk finds nothing.
        input: makeInput({
          now,
          recipient: { zone: "America/New_York", tzSource: "state", campaignWindow: { startMinute: 0, endMinute: 0, days: [] } },
        }),
        reason: "govern:no_window_today",
      },
    ];
    for (const c of cases) {
      const d = tPeek(c.input);
      expect(d.reason).toBe(c.reason);
      expect(d.verdict).not.toBe("allow");
      expect(d.nextEligibleAt).toBeNull();
    }

    // And the negative: every OTHER defer reason always names a time, even
    // when it is the same govern:no_window_today code on an ordinary
    // narrowed cohort (a Tuesday-only window viewed on Monday).
    const ordinary = tPeek(
      makeInput({
        now,
        recipient: {
          zone: "America/New_York",
          tzSource: "state",
          campaignWindow: { startMinute: 9 * 60, endMinute: 17 * 60, days: [2] },
        },
      }),
    );
    expect(ordinary.reason).toBe("govern:no_window_today");
    expect(ordinary.nextEligibleAt).not.toBeNull();

    const dayCapCase = tPeek(
      makeInput({
        now,
        plan: fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 1000)),
        windows: { rows: Array.from({ length: 16 }, () => row({ chargeAt: now - MINUTE_MS })), atCap: false, asOf: 0 },
      }),
    );
    expect(dayCapCase.reason).toBe("govern:day_cap_spent");
    expect(dayCapCase.nextEligibleAt).not.toBeNull();
  });

  invariant("I5", "a halted seat returns HALT govern:seat_halted regardless of every other input", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const seat = makeSeat({ state: "halted" });
    const d = tPeek(
      makeInput({
        now,
        seat,
        control: { globalPaused: false, seatPaused: false, dryRun: true },
        windows: { rows: [], atCap: true, asOf: 0 }, // even a broken window read doesn't matter
        health: { pendingInvites: 999, invitations: [], checkpointCooldownUntil: now, pollCooldownUntil: now },
      }),
    );
    expect(d.verdict).toBe("halt");
    expect(d.reason).toBe("govern:seat_halted");
    // The stored `halted_reason` staying the FIRST trigger is WPU2/WPU4's
    // job (the seat document, not this pure function); this file only
    // proves the gate itself is unconditional once state is 'halted'.
  });

  invariant("I6", "seatAttemptInFlight returns govern:seat_locked in reserve mode and never in peek mode", () => {
    const input = makeInput({ seatAttemptInFlight: true });
    const reserved = tReserve(input);
    expect(reserved.verdict).toBe("defer");
    expect(reserved.reason).toBe("govern:seat_locked");

    const peeked = tPeek(input);
    expect(peeked.reason).not.toBe("govern:seat_locked");
    expect(peeked.verdict).toBe("allow");
  });

  invariant("I7", "an unresolved row 40 days old still counts", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const rows: ActionRow[] = [row({ outcome: "reserved", chargeAt: now - 40 * DAY_MS, cost: 72, completedAt: null })];
    const d = tPeek(makeInput({ now, windows: { rows, atCap: false, asOf: 0 } }));
    expect(d.snapshot.weekUsed).toBe(72);
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:week_budget_spent");
  });

  invariant("I8", "two draws of the same seat-day with the same seed are byte-identical", () => {
    const seat = makeSeat();
    const draw = () =>
      drawDayPlan({
        seat,
        localDate: "2026-09-21",
        planRecipientZone: "America/New_York",
        planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
        seed: "fixed-seed",
        drawnAt: MON,
      });
    expect(JSON.stringify(draw())).toBe(JSON.stringify(draw()));
  });

  invariant("I9", "a consumed slot is never handed out twice", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const seat = makeSeat();
    const plan: DayPlan = {
      ...fixedPlan(seat, localDateKeyUTC(now), [now - 1000]),
      slots: [{ index: 0, atMs: now - 1000, state: "consumed", consumedByEventId: "already-used" }],
    };
    const d = tPeek(makeInput({ now, plan }));
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:no_slots_left");
    expect(d.slotIndex).toBeNull();
  });

  invariant("I10", "a read action never returns govern:seat_locked and never consults the plan", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const throwingPlan = new Proxy(
      {},
      {
        get() {
          throw new Error("plan must never be read for a poll action");
        },
      },
    ) as unknown as DayPlan;

    const input = makeInput({
      now,
      actionType: "poll_invites",
      plan: throwingPlan,
      recipient: null,
      seatAttemptInFlight: true,
      health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
    });

    const reserved = tReserve(input);
    expect(reserved.verdict).toBe("allow");
    expect(reserved.reason).not.toBe("govern:seat_locked");

    const peeked = tPeek(input);
    expect(peeked.verdict).toBe("allow");
  });

  invariant("I11", "the observed-invitation merge only grows", () => {
    // This governor never writes `observedInvitations` itself (that table
    // and its upsert-never-delete rule belong to WPU5's poll fold); what
    // this file can prove is that acceptRate's own cohort is monotonic
    // under the SAME merge property: adding more invitation rows to a
    // fixed `now` and a fixed set of prior rows never shrinks the observed
    // set the accept-rate gate reads, only grows it.
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const base = Array.from({ length: 30 }, (_, i) => invitation({ sentAt: now - (8 + i) * DAY_MS }));
    const grown = [...base, invitation({ sentAt: now - 1 * DAY_MS })];
    const before = tPeek(
      makeInput({ now, health: { pendingInvites: 0, invitations: base, checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true } }),
    );
    const after = tPeek(
      makeInput({ now, health: { pendingInvites: 0, invitations: grown, checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true } }),
    );
    expect(after.snapshot.acceptDenominator).toBeGreaterThanOrEqual(before.snapshot.acceptDenominator);
  });

  invariant("I12", "the kill switch short-circuits before touching the budget", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const throwingWindows = { atCap: false, get rows(): never {
      throw new Error("group 1 must never touch windows.rows");
    } };
    const input = makeInput({
      now,
      control: { globalPaused: true, seatPaused: false, dryRun: false },
      windows: throwingWindows as unknown as GovernorInput["windows"],
    });
    const d = tPeek(input);
    expect(d.verdict).toBe("halt");
    expect(d.reason).toBe("govern:kill_switch_global");
  });
});

// ===========================================================================
// The invariant registry check — declared LAST per the unit brief.
// ===========================================================================

it("the invariant registry covers exactly I1 through I12", () => {
  const expected = new Set(Array.from({ length: 12 }, (_, i) => `I${i + 1}`));
  expect(invariantIds).toEqual(expected);
});

// ===========================================================================
// The runaway test
// ===========================================================================

describe("runaway", () => {
  // 10,000 real decide() calls, each re-scanning a growing `rows` array
  // through real Intl-backed timezone math (assertIanaZone/localDateKey/
  // instantFromLocal), is legitimately slower than the default 5s budget —
  // the count bound this test proves has nothing to do with wall time
  // (see the assertion below), but the test harness itself still needs a
  // longer allowance to finish confirming it.
  it("10,000 calls against drawnCap 16 return allow exactly 16 times, every call a decision", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const seat = makeSeat();
    const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now - i));
    let rows: ActionRow[] = [];
    let allowCount = 0;
    let decisionCount = 0;
    const otherReasons = new Set<string>();

    for (let i = 0; i < 10000; i++) {
      const input = makeInput({ now, plan, windows: { rows, atCap: false, asOf: 0 } });
      const d = tReserve(input);
      decisionCount++;
      if (d.verdict === "allow") {
        allowCount++;
        // Unresolved reserved rows: lastCompletionAt stays null throughout,
        // so the min-gap gate cannot mask the count and the bound proven
        // here is the drawnCap, never the wall clock (`now` never moves).
        rows = [...rows, row({ outcome: "reserved", chargeAt: now, completedAt: null })];
      } else {
        expect(d.reason === "govern:day_cap_spent" || d.reason === "govern:no_slots_left").toBe(true);
        otherReasons.add(d.reason as string);
      }
    }

    expect(decisionCount).toBe(10000);
    expect(allowCount).toBe(16);
    expect(otherReasons.size).toBeGreaterThan(0);
  }, 180_000); // 10,000 decisions; timed out at 60 s under full-suite load (2026-09-18, 2026-09-24) — the invariant matters, the wall clock does not
});

// ===========================================================================
// The whole-week frozen-clock simulation (note 02 §f.9)
// ===========================================================================

// The week-simulation calendar (fixture spec): seven simulated days for
// seat-daily starting Monday 2026-07-13, day1..day7 Mon-Sun, weekend on the
// real 2026-07-18/19 (Sat/Sun) that a Mon-Fri seat already holds via
// govern:not_a_send_day.
const WK_MON = Date.UTC(2026, 6, 13);
const WK_TUE = Date.UTC(2026, 6, 14);
const WK_WED = Date.UTC(2026, 6, 15);
const WK_THU = Date.UTC(2026, 6, 16);
const WK_FRI = Date.UTC(2026, 6, 17);
const WK_SAT = Date.UTC(2026, 6, 18);
const WK_SUN = Date.UTC(2026, 6, 19);

function runWholeWeekScript(seed: string) {
  const seat0 = makeSeat();
  const decisions: Decision[] = [];
  let rows: ActionRow[] = [];
  let totalsRows: ActionRow[] = [];
  let seatState: SeatDescriptor = seat0;

  const dayStarts = [WK_MON, WK_TUE, WK_WED, WK_THU, WK_FRI, WK_SAT, WK_SUN]; // day1..day7
  const holidayDate = localDateKeyUTC(WK_FRI); // day5's own date

  for (let dayIdx = 0; dayIdx < 7; dayIdx++) {
    const dayStart = dayStarts[dayIdx];
    const seatLocalDate = localDateKeyUTC(dayStart);
    seatState =
      dayIdx === 4 // day5 (Friday) is the seat's injected holiday — an
        ? { ...seatState, holidays: [holidayDate] } // otherwise-active weekday, so this is distinguishable
        : seatState; // from the weekend that already holds days 6-7.

    const plan = makePlan(seatState, seatLocalDate, `${seed}-${seatLocalDate}`);

    // day1 (Monday)'s poll: 30 human invitations arrive at once.
    if (dayIdx === 0) {
      for (let h = 0; h < 30; h++) {
        rows = [...rows, row({ source: "human", chargeAt: dayStart + 9 * HOUR_MS, completedAt: dayStart + 9 * HOUR_MS })];
      }
    }

    // Two 429 penalty rows, day2 (Tuesday) and day4 (Thursday).
    if (dayIdx === 1 || dayIdx === 3) {
      const at = dayStart + 12 * HOUR_MS;
      rows = [...rows, row({ source: "penalty", cost: 5, outcome: "failed", chargeAt: at, completedAt: at })];
    }

    // A checkpoint cooldown on day6 (Saturday) — the seat is already closed
    // that day by govern:not_a_send_day (group 2, the clock), so this checks
    // group ordering: a live checkpoint cooldown must never surface as the
    // reason on a day the calendar has already closed.
    const checkpointCooldownUntil = dayIdx === 5 ? dayStart + 20 * HOUR_MS : null;

    // The day3/day4 restart (Wednesday -> Thursday): this loop draws day4's
    // plan fresh exactly once, the same way every day's plan is drawn once —
    // "restart passes the same day plan back in" is proven by construction
    // (this loop never calls drawDayPlan twice for the same localDate,
    // whether or not a restart happened between two days).

    // Walk a handful of decision points across the seat's business hours.
    for (let hour = 8; hour < 22; hour += 2) {
      const now = dayStart + hour * HOUR_MS;
      const input = makeInput({
        now,
        seat: seatState,
        plan,
        windows: { rows, atCap: false, asOf: 0 },
        totals: { rows: totalsRows, atCap: false, asOf: 0 },
        health: {
          pendingInvites: 0,
          invitations: [],
          checkpointCooldownUntil,
          pollCooldownUntil: null,
        },
      });
      const d = decide({ ...input, mode: "reserve" });
      decisions.push(d);
      if (d.verdict === "allow") {
        rows = [...rows, row({ chargeAt: now, completedAt: now })];
        totalsRows = [...totalsRows, row({ chargeAt: now, completedAt: now })];
      }
      if (d.verdict === "halt") {
        seatState = { ...seatState, state: "halted" };
      }
    }
  }

  return { decisions, finalState: seatState };
}

describe("whole-week frozen-clock simulation", () => {
  it("never exceeds the rolling 7-day cap, balances, records every decision, and replays byte-identically", () => {
    const { decisions } = runWholeWeekScript("week-seed-A");

    for (const d of decisions) track(d);

    // The 7-day rolling invitation count never exceeds 80 at any instant.
    // Reconstruct the rolling sum after each decision from the same rows
    // the simulation accumulated, by replaying the script's own bookkeeping:
    let rows: ActionRow[] = [];
    for (const d of decisions) {
      if (d.verdict === "allow") {
        rows = [...rows, row({ chargeAt: d.at, completedAt: d.at })];
      }
      const weekUsed = rows
        .filter((r) => r.chargeAt > d.at - WEEK_MS && r.chargeAt <= d.at)
        .reduce((a, r) => a + r.cost, 0);
      expect(weekUsed).toBeLessThanOrEqual(80);
    }

    expect(decisions.length).toBeGreaterThan(0);

    const replay = runWholeWeekScript("week-seed-A");
    expect(JSON.stringify(replay.decisions)).toBe(JSON.stringify(decisions));

    const differentSeed = runWholeWeekScript("week-seed-B");
    // Different seed is allowed to diverge (the day plans differ); this
    // just proves the harness isn't accidentally seed-invariant.
    expect(JSON.stringify(differentSeed.decisions) === JSON.stringify(decisions)).toBe(false);
  }, 180_000); // the whole-week replay; generous for the same reason as the runaway test
});

// ===========================================================================
// Clock tests
// ===========================================================================

describe("clock", () => {
  it("23:59 and 00:01 UTC on the same seat-local day give an identical 7-day rolling sum", () => {
    // Dubai is UTC+4 with no DST, so 23:59 UTC and the next day's 00:01 UTC
    // are only two minutes apart in real time but land on different UTC
    // calendar dates while remaining the SAME seat-local date (03:59 and
    // 04:01 Dubai time on what is still, in UTC terms, two different days;
    // chosen precisely so the seat-local date does not change either).
    const seat = makeSeat();
    const t1 = Date.UTC(2026, 8, 21, 23, 59, 0);
    const t2 = Date.UTC(2026, 8, 22, 0, 1, 0);
    const rows: ActionRow[] = [row({ chargeAt: t1 - 3 * DAY_MS })];
    const d1 = tPeek(makeInput({ now: t1, seat, windows: { rows, atCap: false, asOf: 0 } }));
    const d2 = tPeek(makeInput({ now: t2, seat, windows: { rows, atCap: false, asOf: 0 } }));
    expect(d1.snapshot.weekUsed).toBe(d2.snapshot.weekUsed);
  });

  it("a Los_Angeles seat with 16 sends at 17:01 Pacific still reads 16 and returns govern:day_cap_spent", () => {
    // This is openclaw's own bug, isolated: a UTC-bucketed reset lands
    // inside a Pacific seat's working day and lets a fresh quota fire in
    // the last hour. The recipient here is deliberately in the SAME zone
    // with an all-day, all-week window, so nothing about recipient
    // eligibility can interfere with what this test is actually proving —
    // that the seat's own rolling 24-hour sum is correct at a Pacific
    // clock boundary.
    const seat = makeSeat({ timezone: "America/Los_Angeles", activeDays: [0, 1, 2, 3, 4, 5, 6] });
    const now = Date.UTC(2026, 8, 22, 0, 1, 0); // 17:01 PDT on 2026-09-21
    const seatLocalDate = "2026-09-21";
    const plan = fixedPlan(seat, seatLocalDate, Array.from({ length: 16 }, (_, i) => now - (16 - i) * HOUR_MS));
    const rows: ActionRow[] = Array.from({ length: 16 }, (_, i) => row({ chargeAt: now - (i + 1) * HOUR_MS }));
    const d = tPeek(
      makeInput({
        now,
        seat,
        plan,
        windows: { rows, atCap: false, asOf: 0 },
        recipient: {
          zone: "America/Los_Angeles",
          tzSource: "state",
          campaignWindow: { startMinute: 0, endMinute: 24 * 60, days: [0, 1, 2, 3, 4, 5, 6] },
        },
      }),
    );
    expect(d.snapshot.dayUsed).toBe(16);
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:day_cap_spent");
  });

  it("2026-12-02 (UAE National Day) is a Mon-Fri weekday the holiday list must still close", () => {
    // seat-daily's own holiday fixture: an otherwise-open Wednesday that the
    // holiday list, not the weekday calendar, is what closes.
    const now = Date.UTC(2026, 11, 2, 6, 0, 0); // 10:00 Dubai on 2026-12-02
    expect(localDateKeyUTC(now)).toBe("2026-12-02");
    const seat = makeSeat({ holidays: ["2026-12-02"] });
    const d = tPeek(makeInput({ now, seat }));
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:holiday");
  });

  it("a seat with timezone UTC+2 raises, Europe/Paris does not", () => {
    expect(() => tPeek(makeInput({ seat: makeSeat({ timezone: "UTC+2" }) }))).toThrow();
    expect(() => tPeek(makeInput({ seat: makeSeat({ timezone: "Europe/Paris" }) }))).not.toThrow();
  });

  it("spring-forward and fall-back days each produce exactly one day plan with a full slot list", () => {
    const seat = makeSeat({ timezone: "America/New_York", activeDays: [0, 1, 2, 3, 4, 5, 6] });
    for (const dateKey of ["2027-03-14", "2027-11-07"]) {
      const plan = drawDayPlan({
        seat,
        localDate: dateKey,
        planRecipientZone: "America/New_York",
        planCampaignWindow: { startMinute: 0, endMinute: 24 * 60, days: [0, 1, 2, 3, 4, 5, 6] },
        seed: `dst-${dateKey}`,
        drawnAt: MON,
      });
      // A slot pushed past its interval's close by the min-gap sweep is
      // legitimately dropped (droppedPastClose), never an error — the cap
      // is a ceiling, not a target — so the full list is slots + drops.
      expect(plan.slots.length + plan.droppedPastClose).toBe(plan.drawnCap);
      expect(plan.slots.length).toBeGreaterThan(0);
      expect(plan.windows.length).toBeGreaterThan(0);
      for (const w of plan.windows) {
        expect(w.openMs).toBeLessThan(w.closeMs);
      }
      for (let i = 1; i < plan.slots.length; i++) {
        expect(plan.slots[i].atMs).toBeGreaterThanOrEqual(plan.slots[i - 1].atMs);
      }
      for (const s of plan.slots) {
        expect(plan.windows.some((w) => s.atMs >= w.openMs && s.atMs <= w.closeMs)).toBe(true);
      }
    }
  });
});

// ===========================================================================
// Window tests
// ===========================================================================

describe("windows", () => {
  it("atCap returns govern:window_unreadable with a null nextEligibleAt and never a truncated sum", () => {
    const throwingRows = {
      atCap: true,
      get rows(): never {
        throw new Error("must never sum a truncated window");
      },
    };
    const d = tPeek(makeInput({ windows: throwingRows as unknown as GovernorInput["windows"] }));
    expect(d.reason).toBe("govern:window_unreadable");
    expect(d.nextEligibleAt).toBeNull();
  });

  it("an empty intersection for one recipient never blocks the next eligible row in the same queue", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0); // 22:00 Dubai
    const seat = makeSeat();
    // Hawaii: 09:00-17:00 HST is 20:00-04:00 Dubai; against the seat's
    // 07:00-23:00 sanity range that's 20:00-23:00, which IS open at 22:00 —
    // so use a window that truly cannot land inside 07:00-23:00 Dubai at all.
    const hawaii = tPeek(
      makeInput({
        now,
        seat,
        recipient: {
          zone: "Pacific/Honolulu",
          tzSource: "state",
          campaignWindow: { startMinute: 22 * 60, endMinute: 23 * 60, days: [1] }, // 22:00-23:00 HST Mon
        },
      }),
    );
    expect(hawaii.verdict).not.toBe("allow");

    const newYork = tPeek(
      makeInput({
        now,
        seat,
        recipient: { zone: "America/New_York", tzSource: "state", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      }),
    );
    expect(newYork.verdict).toBe("allow");
  });

  it("a campaign window of 08:00-16:00 recipient-local widens a Pacific cohort by one hour without touching any other campaign", () => {
    // 19:30 Dubai in September (PDT, UTC-7): the default 09:00-17:00
    // recipient-local window opens at 20:00 Dubai (still closed here); an
    // 08:00-16:00 override opens at 19:00 Dubai (already open here) —
    // exactly the one-hour widening §7.5 describes, isolated to this one
    // campaign's own window.
    const now = Date.UTC(2026, 8, 21, 15, 30, 0);
    const seat = makeSeat();
    const narrowed = tPeek(
      makeInput({
        now,
        seat,
        recipient: { zone: "America/Los_Angeles", tzSource: "state", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      }),
    );
    expect(narrowed.verdict).not.toBe("allow");

    const widened = tPeek(
      makeInput({
        now,
        seat,
        recipient: {
          zone: "America/Los_Angeles",
          tzSource: "state",
          campaignWindow: { startMinute: 8 * 60, endMinute: 16 * 60, days: [1, 2, 3, 4, 5] },
        },
      }),
    );
    expect(widened.verdict).toBe("allow");

    // And the default 09:00-17:00 campaign on an unrelated recipient at the
    // SAME instant is untouched by the other campaign's override.
    const unrelated = tPeek(
      makeInput({
        now,
        seat,
        recipient: { zone: "America/New_York", tzSource: "state", campaignWindow: DEFAULT_CAMPAIGN_WINDOW },
      }),
    );
    expect(unrelated.verdict).toBe("allow");
  });
});

// ===========================================================================
// Per-type caps and hard stops (review round 3, F1/F2/F3/F4/F5)
// ===========================================================================

describe("per-type caps (F1)", () => {
  const now = Date.UTC(2026, 8, 21, 18, 0, 0);

  it("a ramping seat's message cap is independent of invite's ramp cap", () => {
    // Invite's ramp cap at stage 1 is 5 (RAMP_CAPS[0]) — under the bug, the
    // SAME flat dayMax/rampCap governed every action type, so a ramping
    // seat could send at most 5 messages a day too. caps.message.dayMax
    // (25) must apply instead, entirely unaffected by ramp stage.
    const seat = makeSeat({ state: "ramping", rampStage: 1 });
    const plan = makePlan(seat, localDateKeyUTC(now));
    const messageRows: ActionRow[] = Array.from({ length: 10 }, () => row({ actionType: "message", chargeAt: now - MINUTE_MS }));
    const d = tPeek(
      makeInput({ now, seat, plan, actionType: "message", windows: { rows: messageRows, atCap: false, asOf: 0 } }),
    );
    expect(d.verdict).toBe("allow");
    expect(d.snapshot.dayCap).toBe(25);
    expect(d.snapshot.dayUsed).toBe(10);
  });

  it("profile_view has its own day cap too, also unaffected by ramp", () => {
    const seat = makeSeat({ state: "ramping", rampStage: 1 });
    const plan = makePlan(seat, localDateKeyUTC(now));
    const pvRows: ActionRow[] = Array.from({ length: 10 }, () => row({ actionType: "profile_view", chargeAt: now - MINUTE_MS }));
    const d = tPeek(
      makeInput({ now, seat, plan, actionType: "profile_view", windows: { rows: pvRows, atCap: false, asOf: 0 } }),
    );
    expect(d.verdict).toBe("allow");
    expect(d.snapshot.dayCap).toBe(30);
  });

  it("message and profile_view carry no weekly ceiling at all (PRD §2.3 gives one to invite only)", () => {
    const seat = makeSeat();
    const plan = makePlan(seat, localDateKeyUTC(now));
    const d = tPeek(
      makeInput({ now, seat, plan, actionType: "profile_view", windows: { rows: [], atCap: false, asOf: 0 } }),
    );
    expect(d.verdict).toBe("allow");
    expect(d.snapshot.weekCeiling).toBe(0);
  });

  it("breaching a per-type day hard stop halts rather than deferring", () => {
    // 30 message rows already landed today — the hard stop itself, one
    // more tips it over. This can only happen if something bypassed the
    // ordinary 25/day soft cap already (e.g. a burst the governor never
    // saw as machine reservations), so it halts for a human rather than
    // waiting out the day like an ordinary govern:day_cap_spent defer.
    const seat = makeSeat();
    const plan = makePlan(seat, localDateKeyUTC(now));
    const rows: ActionRow[] = Array.from({ length: 30 }, () => row({ actionType: "message", chargeAt: now - MINUTE_MS }));
    const d = tPeek(makeInput({ now, seat, plan, actionType: "message", windows: { rows, atCap: false, asOf: 0 } }));
    expect(d.verdict).toBe("halt");
    expect(d.reason).toBe("govern:day_cap_spent");
  });

  it("breaching the all-types total hard stop halts, distinct from the ordinary total_actions_cap defer", () => {
    const seat = makeSeat();
    const plan = makePlan(seat, localDateKeyUTC(now));
    const totalsRows: ActionRow[] = Array.from({ length: 150 }, () => row({ actionType: "profile_view", chargeAt: now - MINUTE_MS }));
    const d = tPeek(
      makeInput({
        now,
        seat,
        plan,
        actionType: "profile_view",
        windows: { rows: [], atCap: false, asOf: 0 },
        totals: { rows: totalsRows, atCap: false, asOf: 0 },
      }),
    );
    expect(d.verdict).toBe("halt");
    expect(d.reason).toBe("govern:total_actions_cap");
  });
});

describe("spacing is measured across action types (F2)", () => {
  it("an invite one second after a message defers on govern:min_gap", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const seat = makeSeat();
    const plan = fixedPlan(seat, localDateKeyUTC(now), [now]);
    const messageRow = row({ actionType: "message", chargeAt: now - 2000, completedAt: now - 1000 });
    const d = tPeek(
      makeInput({
        now,
        seat,
        plan,
        actionType: "invite",
        windows: { rows: [], atCap: false, asOf: 0 }, // no invite-type row at all this window
        totals: { rows: [messageRow], atCap: false, asOf: 0 },
      }),
    );
    // Before the fix, the spacing floor read `windows.rows` (this action
    // type only), so this allowed — an invite one second after an
    // unrelated message.
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:min_gap");
    expect(d.nextEligibleAt).toBe(now - 1000 + MIN_GAP_SECONDS * 1000);
  });
});

describe("a withdrawal competes for invite's day slots (F4)", () => {
  const now = Date.UTC(2026, 8, 21, 18, 0, 0);

  it("defers on govern:no_slots_left when every slot is already consumed", () => {
    const seat = makeSeat();
    const plan: DayPlan = {
      ...fixedPlan(seat, localDateKeyUTC(now), [now - HOUR_MS]),
      slots: [{ index: 0, atMs: now - HOUR_MS, state: "consumed", consumedByEventId: "an-earlier-invite" }],
    };
    const d = tPeek(makeInput({ now, seat, plan, actionType: "withdraw", windows: { rows: [], atCap: false, asOf: 0 } }));
    // Before the fix, only `actionType === "invite"` consulted the slot
    // list, so a withdraw sweep was bounded by nothing but the 90s floor.
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:no_slots_left");
  });

  it("takes an open slot exactly like an invite does", () => {
    const seat = makeSeat();
    const plan = fixedPlan(seat, localDateKeyUTC(now), [now]);
    const d = tPeek(makeInput({ now, seat, plan, actionType: "withdraw", windows: { rows: [], atCap: false, asOf: 0 } }));
    expect(d.verdict).toBe("allow");
    expect(d.slotIndex).toBe(0);
  });
});

describe("flags survive a stop (F5)", () => {
  it("govern:human_activity_observed is still reported on a defer, not only on an allow", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0);
    const seat = makeSeat();
    const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 1000));
    // 16 already used (the day cap is spent -> defer), one of them
    // human-sent, so govern:human_activity_observed was computed on the
    // way there.
    const rows: ActionRow[] = [
      row({ source: "human", chargeAt: now - MINUTE_MS }),
      ...Array.from({ length: 15 }, () => row({ chargeAt: now - MINUTE_MS })),
    ];
    const d = tPeek(makeInput({ now, seat, plan, windows: { rows, atCap: false, asOf: 0 } }));
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:day_cap_spent");
    // Before the fix, every stop passed `[]` for flags regardless of what
    // had already been computed on the way there.
    expect(d.flags).toContain("govern:human_activity_observed");
  });
});

describe("invariant I4 covers every stop, not only group 1 and group 2 (F3)", () => {
  it("a day-cap defer with no reachable next-open day raises rather than silently persisting a null nextEligibleAt", () => {
    const now = Date.UTC(2026, 8, 21, 18, 0, 0); // 22:00 Dubai Monday — open today
    // Every day from TOMORROW through well past the 8-day horizon
    // `nextOpenAfter` walks is a holiday — today itself is open, so group
    // 2's own (already-guarded) holiday check never fires; only group 3's
    // day-cap defer, further down, ever asks `nextSeatDayOpen` for a time,
    // and there genuinely isn't one inside the horizon.
    const holidays = Array.from({ length: 15 }, (_, i) => localDateKeyUTC(now + (i + 1) * DAY_MS));
    const seat = makeSeat({ holidays });
    const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 1000));
    const rows: ActionRow[] = Array.from({ length: 16 }, () => row({ chargeAt: now - MINUTE_MS }));
    // Before the fix, `runBudgetHealthRhythm`'s stops returned through
    // `finish()` directly, bypassing the I4 guard `defer()` alone carried —
    // this would have silently returned `nextEligibleAt: null` on
    // govern:day_cap_spent, a reason not on the five-item exempt list.
    expect(() => peek(makeInput({ now, seat, plan, windows: { rows, atCap: false, asOf: 0 } }))).toThrow(/invariant I4/);
  });
});

// ===========================================================================
// Accept-rate tests
// ===========================================================================

describe("accept rate", () => {
  const now = Date.UTC(2026, 8, 21, 18, 0, 0);

  function invitationsWithRate(fraction: number, denominator: number): InvitationRow[] {
    const acceptedCount = Math.round(fraction * denominator);
    // Spread sentAt across [8, 27] days old — always inside the 30-day
    // cohort window and always past the 7-day maturity cutoff, whatever
    // the requested denominator, so every row counts.
    return Array.from({ length: denominator }, (_, i) =>
      invitation({ sentAt: now - (8 + (i % 20)) * DAY_MS, acceptedAt: i < acceptedCount ? now - 7 * DAY_MS : null }),
    );
  }

  it("below 0.15 halts", () => {
    const d = tPeek(
      makeInput({
        now,
        health: { pendingInvites: 0, invitations: invitationsWithRate(0.1, 30), checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true },
      }),
    );
    expect(d.verdict).toBe("halt");
    expect(d.reason).toBe("govern:accept_rate_floor");
  });

  it("below 0.20 halves the cap and re-checks the day gate", () => {
    const seat = makeSeat();
    const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 16 }, (_, i) => now + i * 200000));
    // dayCap effective 16, halved to 8; 8 already used -> 8+1 > 8 -> defers.
    const rows: ActionRow[] = Array.from({ length: 8 }, () => row({ chargeAt: now - MINUTE_MS }));
    const d = tPeek(
      makeInput({
        now,
        seat,
        plan,
        windows: { rows, atCap: false, asOf: 0 },
        health: { pendingInvites: 0, invitations: invitationsWithRate(0.18, 30), checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true },
      }),
    );
    expect(d.verdict).toBe("defer");
    expect(d.reason).toBe("govern:day_cap_spent");
  });

  it("2026-10-19 S3: with ACCEPT_RATE_ENFORCED at its default (false) a 10% rate only flags, never halts or halves", () => {
    expect(ACCEPT_RATE_ENFORCED).toBe(false);
    const d = tPeek(
      makeInput({
        now,
        health: { pendingInvites: 0, invitations: invitationsWithRate(0.1, 30), checkpointCooldownUntil: null, pollCooldownUntil: null },
      }),
    );
    expect(d.verdict).toBe("allow");
    expect(d.flags).toContain("govern:cap_held_low_accept");
    expect(d.snapshot.acceptRate).toBeCloseTo(0.1);
    const healthy = tPeek(makeInput({ now, health: { pendingInvites: 0, invitations: invitationsWithRate(0.4, 30), checkpointCooldownUntil: null, pollCooldownUntil: null } }));
    expect(d.snapshot.dayCap).toBe(healthy.snapshot.dayCap); // not halved
  });

  it("below 0.25 flags only, does not block the send", () => {
    const d = tPeek(
      makeInput({
        now,
        health: { pendingInvites: 0, invitations: invitationsWithRate(0.22, 30), checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true },
      }),
    );
    expect(d.verdict).toBe("allow");
    expect(d.flags).toContain("govern:cap_held_low_accept");
  });

  // 2026-10-08 (Luka: no trial, "the planner will dictate the pace"): the
  // ramp no longer caps or exempts. These two tests used to prove the
  // opposite (a ramping seat exempt from the floor, capped at the stage's
  // 5); they now pin the new rule.
  it("a ramping seat is gated by the accept-rate floor exactly like an active one (no ramp exemption)", () => {
    const seat = makeSeat({ state: "ramping", rampStage: 2 });
    const d = tPeek(
      makeInput({
        now,
        seat,
        health: { pendingInvites: 0, invitations: invitationsWithRate(0.05, 40), checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true },
      }),
    );
    expect(d.verdict).toBe("halt");
    expect(d.reason).toBe("govern:accept_rate_floor");
  });

  it("a ramping seat's invite cap is the drawn cap (the planner's number), not a ramp stage cap", () => {
    const seat = makeSeat({ state: "ramping", rampStage: 1, humanReserve: 0 });
    const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 12 }, (_, i) => now + i * 1000));
    const fiveUsed: ActionRow[] = Array.from({ length: 5 }, () => row({ chargeAt: now - MINUTE_MS }));

    // Stage 1 used to stop at 5; the 6th now passes, against a cap of 12.
    const allowed = tPeek(makeInput({ now, seat, plan, windows: { rows: fiveUsed, atCap: false, asOf: 0 } }));
    expect(allowed.verdict).toBe("allow");
    expect(allowed.snapshot.dayCap).toBe(12);

    const twelveUsed: ActionRow[] = Array.from({ length: 12 }, () => row({ chargeAt: now - MINUTE_MS }));
    const atCap = tPeek(makeInput({ now, seat, plan, windows: { rows: twelveUsed, atCap: false, asOf: 0 } }));
    expect(atCap.verdict).toBe("defer");
    expect(atCap.reason).toBe("govern:ramp_cap_spent");
  });

  it("the 30-a-day ceiling binds even when the seat's own dayMax says more", () => {
    // A seat mis-set to 40 a day (hard stop 45): the drawn plan carries 40
    // slots, the governor still stops the 31st invite in 24 hours.
    const seat = makeSeat({
      caps: {
        invite: { dayMax: 40, weekMax: 80, hardStopDay: 45, hardStopWeek: 90 },
        message: { dayMax: 25, hardStopDay: 30 },
        profile_view: { dayMax: 30, hardStopDay: 50 },
      },
    });
    const plan = fixedPlan(seat, localDateKeyUTC(now), Array.from({ length: 40 }, (_, i) => now + i * 1000));
    const fifteen: ActionRow[] = Array.from({ length: 29 }, () => row({ chargeAt: now - MINUTE_MS }));
    const sixteenth = tPeek(makeInput({ now, seat, plan, windows: { rows: fifteen, atCap: false, asOf: 0 } }));
    expect(sixteenth.verdict).toBe("allow");
    expect(sixteenth.snapshot.dayCap).toBe(30);

    const sixteen: ActionRow[] = Array.from({ length: 30 }, () => row({ chargeAt: now - MINUTE_MS }));
    const seventeenth = tPeek(makeInput({ now, seat, plan, windows: { rows: sixteen, atCap: false, asOf: 0 } }));
    expect(seventeenth.verdict).toBe("defer");
    expect(seventeenth.reason).toBe("govern:day_cap_spent");
  });

  it("a denominator of 29 never gates", () => {
    const d = tPeek(
      makeInput({
        now,
        health: { pendingInvites: 0, invitations: invitationsWithRate(0.0, 29), checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true },
      }),
    );
    expect(d.verdict).toBe("allow");
  });

  it("withdrawing invitations cannot raise the rate or authorise a ramp increase", () => {
    const base = invitationsWithRate(0.1, 30); // 3 accepted of 30, well below the halt floor
    const withdrawnBacklogCleared = base
      .slice(0, 3)
      .concat(base.slice(3).map((inv) => ({ ...inv, withdrawnAt: now - DAY_MS }))); // withdraw the 27 non-accepts
    const before = tPeek(
      makeInput({ now, health: { pendingInvites: 0, invitations: base, checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true } }),
    );
    const after = tPeek(
      makeInput({
        now,
        health: { pendingInvites: 0, invitations: withdrawnBacklogCleared, checkpointCooldownUntil: null, pollCooldownUntil: null, acceptRateEnforced: true },
      }),
    );
    // Both must still halt: marking rows withdrawn (without deleting them
    // from the cohort) must not lift the accept-rate floor.
    expect(before.verdict).toBe("halt");
    expect(after.verdict).toBe("halt");
    expect(after.snapshot.acceptDenominator).toBe(before.snapshot.acceptDenominator);
  });
});

// ===========================================================================
// The staleness test — proves group 6 is not decorative
// ===========================================================================

describe("staleness", () => {
  it("a peek that allows, then a reserveDecision at a later now with one more row, defers", () => {
    const seat = makeSeat();
    const now1 = Date.UTC(2026, 8, 21, 18, 0, 0);
    const plan = fixedPlan(seat, localDateKeyUTC(now1), Array.from({ length: 16 }, (_, i) => now1 + i * 1000));
    const rows1: ActionRow[] = Array.from({ length: 15 }, () => row({ chargeAt: now1 - MINUTE_MS }));

    const peeked = tPeek(makeInput({ now: now1, seat, plan, windows: { rows: rows1, atCap: false, asOf: 0 } }));
    expect(peeked.verdict).toBe("allow");

    // A fresh call, at a later `now`, with one more row already landed —
    // exactly WPU4's contract: reserveDecision is called with FRESHLY READ
    // arguments, never the stale ones a `peek` taken minutes earlier saw.
    const now2 = now1 + 5 * MINUTE_MS;
    const rows2: ActionRow[] = [...rows1, row({ chargeAt: now1 })];
    const reserved = tReserve(makeInput({ now: now2, seat, plan, windows: { rows: rows2, atCap: false, asOf: 0 } }));
    expect(reserved.verdict).toBe("defer");
    expect(reserved.reason).toBe("govern:day_cap_spent");
  });
});

// ===========================================================================
// Entry validation
// ===========================================================================

describe("entry", () => {
  it("throws GovernorInputError for a write action missing plan or recipient", () => {
    expect(() => decide({ ...makeInput({ recipient: null }), mode: "peek" })).toThrow(GovernorInputError);
    expect(() => decide({ ...makeInput({ plan: null }), mode: "peek" })).toThrow(GovernorInputError);
  });

  it("does not require plan or recipient for a read action", () => {
    const d = tPeek(makeInput({ actionType: "poll_invites", plan: null, recipient: null }));
    expect(d.verdict).toBe("allow");
  });

  it("decisionId is deterministic", () => {
    const input = makeInput();
    const a = peek(input);
    const b = peek(input);
    expect(a.decisionId).toBe(b.decisionId);
    expect(a.decisionId).toBe(`${input.seat.seatId}|${input.actionType}|${input.now}|${input.ourActionId}|peek`);
  });
});
