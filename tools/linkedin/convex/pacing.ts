// convex/pacing.ts — WPU1-U3, "the seeded day-plan draw, the slot sweep, the
// rolling sums and the window walk" (PRD §2.3, §10.2 WPU1; research note 02
// §(d), §(e.4), §(e.5), §(e.9); round two F4, F6).
//
// WHAT THIS FILE IS. Pure TypeScript, offline, no Convex. It owns three
// families of pure function: (1) the rolling budget sums the governor reads
// out of timestamped `ActionRow`s — no day buckets, no midnight reset,
// never; (2) the seeded day-plan draw — the drawn cap, the jittered window,
// the slot sweep — and the minute-stepped window walk that answers "when
// does this seat-and-recipient pair next open"; (3) the accept-rate floor
// and the monotonic observed-invitation merge. `governor.ts` (a later unit)
// calls into these; this file never calls back into it.
//
// WHAT THIS FILE IS NOT. It imports nothing from `_generated`, touches no
// `ctx`, reads no `Date.now()` and reads no `env`. `now` is always an
// argument. That is what makes a simulated week a loop over timestamps
// rather than a race against a timer, and it is what makes a whole-week
// replay under a fixed seed byte-identical (research note 02 §(f.9)).
//
// ATTRIBUTION. Two MIT-licensed repos are prior art here and named per
// their own terms: openclaw-unipile (the category table, the day-bucket
// bug this file fixes by keying only the *plan* to the seat-local date
// while the rolling sums stay pure epoch-ms arithmetic, the 80/100-band cap
// draw, the drawn-slot architecture, the 5x/120s penalty constants, the
// minute-stepped `nextWorkingHoursStart` this file's `nextOpenAfter`
// mirrors) and YALC (the conditional, atomic token-bucket decrement this
// file's callers build the reserve mutation around). printing-press's
// budget.go supplies an IDEA ONLY — count human sends against the same
// rolling ledger as the machine's — and it is Apache-2.0 code that nothing
// in this file imports, ports or otherwise attaches to; the idea is
// reimplemented from scratch as `rollingCostBySource`'s `source` field.
//
// FOUR THINGS DELIBERATELY NOT PORTED FROM YALC, on the record so nobody
// reintroduces them later: (1) its UTC `isToday()`, which buckets by the
// server's calendar day rather than the seat's, and this file has no day
// buckets of any kind to carry that bug into; (2) its reply-blocklist
// catch-block that fails OPEN on a lookup error ("so a transient outage
// can't freeze the whole tracker") — a store error must fail closed,
// elsewhere in this engine, never here; (3) its constant `paceDelayMs`
// pace delay — every gap here is drawn from `makeRng`, never a constant;
// (4) its catch-block that reverts a lead from `Connect_Pending` back to
// `Queued` on ANY exception including a timeout, which reintroduces the
// double-send its own write-ordering existed to prevent — an indeterminate
// write here is charged and held, never quietly reverted for a retry.
//
// NO CROSS-SEAT SLOT DE-COLLISION (review F14), one line because that is
// what it deserves: spacing scheduled start times bounds neither an
// action's real duration nor a webhook's arrival, so it never established
// the concurrency guarantee it was written for, and the mechanisms that
// actually hold that guarantee are per-seat ownership of the write lane
// (`activeAttemptId`, PRD §2.2 I6), the fresh execution-time re-check
// immediately before every write (PRD §2.2 I16, round two F1), and bounded
// polling — none of which this file, or any file in WPU1, implements or
// should.
//
// This file imports ONLY ./timezones (the state-to-IANA lookup and the
// window-intersection primitives, U2's file) and ./reasons (the closed
// vocabulary, U1's file) — in fact it never needed anything from
// ./reasons, since a pure day-plan draw and a set of rolling sums carry no
// govern-stage verdict of their own; that is governor.ts's job. The
// re-export line below is verbatim against the PRD so `governor.ts` has
// one import site. `CampaignWindow` and `SanityRange` are opaque to this
// file — it never reads a field off either, only threads them through to
// `intersectWindows` — so the one load-bearing shape this file actually
// consumes is `Interval` (`{ openMs, closeMs }`, absolute epoch ms),
// confirmed against the landed ./timezones.

export type { CampaignWindow, SanityRange, Interval } from "./timezones";
export {
  DEFAULT_CAMPAIGN_WINDOW,
  SEAT_SANITY,
  applyWindowDefaults,
  intersectWindows,
  assertIanaZone,
  localDateKey,
  seatDayKey,
  nextSeatDayStart,
  instantFromLocal,
  usableHours,
  isOpenAt,
} from "./timezones";

import type { CampaignWindow, SanityRange, Interval } from "./timezones";
import { assertIanaZone, assertSanityRange, intersectWindows, isOpenAt, seatDayKey } from "./timezones";

// ---------------------------------------------------------------------------
// Constants (PRD §2.3's numbers table; note 02 §(d), §(e.4), §(e.6)).
// ---------------------------------------------------------------------------

export const MIN_GAP_SECONDS = 90;
export const PENALTY_MULTIPLIER = 5;
export const PENALTY_SPACING_BONUS_SEC = 120;
export const CAP_FLOOR_PCT = 80;
export const CAP_CEIL_PCT = 100;
export const JITTER_MIN_MINUTES = 30;
export const JITTER_MAX_MINUTES = 45;
export const RAMP_CAPS = [5, 8, 12, 16] as const;
export const ACCEPT_WINDOW_DAYS = 30;
export const ACCEPT_MIN_DENOMINATOR = 30;
export const ACCEPT_MATURITY_DAYS = 7;
export const PENDING_ALARM = 250;
export const PENDING_STOP = 350;
export const WINDOW_ROW_CAP = 2000;
export const NEXT_OPEN_HORIZON_DAYS = 8;
export const DAY_MS = 24 * 60 * 60 * 1000;
export const WEEK_MS = 7 * DAY_MS;

const MINUTE_MS = 60_000;

// ---------------------------------------------------------------------------
// Types (the U4 contract — field names below are load-bearing; do not rename).
// ---------------------------------------------------------------------------

export type ActionType =
  | "invite"
  | "message"
  | "profile_view"
  | "withdraw"
  | "poll_relations"
  | "poll_invites"
  | "poll_messages";

// profile_view is a WRITE: it hits LinkedIn as the seat and has its own
// daily cap (PRD §2.3's numbers table). Only these three are reads.
export const READ_ACTION_TYPES = [
  "poll_relations",
  "poll_invites",
  "poll_messages",
] as const;

export function isReadAction(t: ActionType): boolean {
  return (READ_ACTION_TYPES as readonly string[]).includes(t);
}

export type ActionRow = {
  eventId: string;
  actionType: ActionType;
  source: "machine" | "human" | "penalty";
  cost: number;
  outcome: "reserved" | "sent" | "indeterminate" | "failed";
  chargeAt: number;
  completedAt: number | null;
};

export type WindowRows = {
  rows: readonly ActionRow[];
  atCap: boolean;
  asOf: number;
};

/** A per-action-type day ceiling and its hard stop (PRD §2.3's numbers
 * table). The hard stop is the emergency ceiling: breaching it, not merely
 * the soft `dayMax`, means the soft gate was already bypassed somehow
 * (governor.ts escalates that to a halt, never a defer). */
export type ActionCap = {
  dayMax: number;
  hardStopDay: number;
};

/** `invite` is the only action type PRD §2.3 gives a rolling weekly number
 * (the 80-a-week ceiling and its 90 hard stop) — messages and profile
 * views have day numbers only. */
export type InviteCap = ActionCap & {
  weekMax: number;
  hardStopWeek: number;
  /** The day draw's floor, 80..100 (absent = 80). 2026-11-03. */
  randomisationFloorPct?: number;
};

export type SeatDescriptor = {
  seatId: string;
  timezone: string;
  state: "provisioning" | "ramping" | "active" | "paused" | "halted" | "retired";
  rampStage: 1 | 2 | 3 | 4;
  /** Per-action-type caps (schema.ts's `seats.caps`, PRD §2.3's numbers
   * table). Only the three write types that carry their own number:
   * `invite` (the only one with a weekly ceiling), `message`,
   * `profile_view`. `withdraw` has none of its own — PRD §2.3 makes it an
   * ordinary due step that competes for the SAME day slots as `invite`
   * (governor.ts group 5), bounded only by that slot pool and the
   * all-types total cap below. */
  caps: Readonly<{
    invite: InviteCap;
    message: ActionCap;
    profile_view: ActionCap;
  }>;
  /** All-types daily ceiling and its hard stop (PRD §2.3's numbers table's
   * "Total actions per day, all types" row) — not a per-type number, so it
   * lives here rather than in `caps`. */
  totalDayMax: number;
  totalHardStopDay: number;
  humanReserve: number;
  activeDays: readonly number[];
  holidays: readonly string[];
  sanity: SanityRange;
};

export type Slot = {
  index: number;
  atMs: number;
  state: "open" | "consumed" | "expired";
  consumedByEventId: string | null;
};

export type DayPlan = {
  seatId: string;
  localDate: string;
  drawnCap: number;
  seed: string;
  drawnAt: number;
  windows: readonly Interval[];
  slots: readonly Slot[];
  pushedByMinGap: number;
  droppedPastClose: number;
};

export type InvitationRow = {
  invitationId: string;
  sentAt: number;
  acceptedAt: number | null;
  withdrawnAt: number | null;
};

export type ObservedInvitation = {
  invitedUserId: string;
  firstSeenAt: number;
  lastSeenAt: number;
  resolution: "pending" | "accepted" | "withdrawn" | "vanished";
};

// ---------------------------------------------------------------------------
// The seeded generator. FNV-1a folds the seed string into a 32-bit integer;
// mulberry32 turns that integer into a uniform [0,1) stream. Both are small,
// dependency-free and deterministic byte-for-byte across runs and machines,
// which is the whole requirement (note 02 §(f.9)): the same seed must draw
// the same sequence forever, so an incident can be replayed.
// ---------------------------------------------------------------------------

function fnv1aHash(seed: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < seed.length; i++) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

function mulberry32(seedInt: number): () => number {
  let a = seedInt >>> 0;
  return function nextUniform(): number {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Uniform [0,1) generator seeded by an FNV-1a hash of `seed`. */
export function makeRng(seed: string): () => number {
  return mulberry32(fnv1aHash(seed));
}

/** Uniform integer draw, inclusive of both `lo` and `hi`. */
export function uniformInt(rng: () => number, lo: number, hi: number): number {
  if (hi < lo) {
    throw new Error(`uniformInt: hi (${hi}) is less than lo (${lo})`);
  }
  return lo + Math.floor(rng() * (hi - lo + 1));
}

// ---------------------------------------------------------------------------
// Seat validation.
// ---------------------------------------------------------------------------

export function validateSeat(seat: SeatDescriptor): void {
  assertIanaZone(seat.timezone);
  assertSanityRange(seat.sanity);
  if (seat.rampStage !== 1 && seat.rampStage !== 2 && seat.rampStage !== 3 && seat.rampStage !== 4) {
    throw new Error(`validateSeat: rampStage must be 1..4, got ${String(seat.rampStage)}`);
  }
  for (const type of ["invite", "message", "profile_view"] as const) {
    const cap = seat.caps[type];
    // 2026-10-08: invite may be 0, the planner's "no invitations today"
    // (drawDayPlan draws no slot for it). Messages and profile views stay > 0.
    const ok = type === "invite" ? Number.isInteger(cap.dayMax) && cap.dayMax >= 0 : cap.dayMax > 0;
    if (!ok) {
      throw new Error(`validateSeat: caps.${type}.dayMax must be ${type === "invite" ? "a whole number >= 0" : "> 0"}, got ${cap.dayMax}`);
    }
    if (!(cap.hardStopDay >= cap.dayMax)) {
      throw new Error(`validateSeat: caps.${type}.hardStopDay (${cap.hardStopDay}) must be >= dayMax (${cap.dayMax})`);
    }
  }
  if (!(seat.caps.invite.hardStopWeek >= seat.caps.invite.weekMax)) {
    throw new Error(
      `validateSeat: caps.invite.hardStopWeek (${seat.caps.invite.hardStopWeek}) must be >= weekMax (${seat.caps.invite.weekMax})`,
    );
  }
  if (!(seat.totalHardStopDay >= seat.totalDayMax)) {
    throw new Error(
      `validateSeat: totalHardStopDay (${seat.totalHardStopDay}) must be >= totalDayMax (${seat.totalDayMax})`,
    );
  }
  if (!(seat.humanReserve >= 0)) {
    throw new Error(`validateSeat: humanReserve must be >= 0, got ${seat.humanReserve}`);
  }
}

// ---------------------------------------------------------------------------
// Rolling sums (PRD §2.2 I1, round two F4). No day buckets anywhere. Every
// window is a true rolling sum in epoch ms, keyed off `chargeAt` — the
// EFFECTIVE budget timestamp, set to the reservation instant when a row is
// inserted and re-anchored forward (never backward) when an attempt
// resolves — never off `reservedAt`, and never reset at any midnight.
// ---------------------------------------------------------------------------

/**
 * A row counts against the budget when it is unresolved (`reserved` or
 * `indeterminate` — an outcome we do not yet know) or when it resolved to
 * `sent`, or when it is a `penalty` row (which always carries
 * `outcome: 'failed'` and `cost: 5`, and is exactly how the 5x cost lands
 * in the ledger). An ordinary `failed` row — the send provably never
 * happened — never counts, at any age.
 */
export function countsAgainstBudget(row: ActionRow): boolean {
  if (row.outcome === "reserved" || row.outcome === "sent" || row.outcome === "indeterminate") {
    return true;
  }
  return row.source === "penalty";
}

/** `reserved` or `indeterminate`: an outcome we do not yet know. */
export function isUnresolved(row: ActionRow): boolean {
  return row.outcome === "reserved" || row.outcome === "indeterminate";
}

function inRollingWindow(row: ActionRow, at: number, windowMs: number): boolean {
  // An unresolved row never ages out of a window at all, whatever its
  // chargeAt — a charge whose outcome we do not know is the one charge
  // that must not expire (round two F4). A resolved row ages out exactly
  // at chargeAt + windowMs.
  if (isUnresolved(row)) return true;
  return row.chargeAt > at - windowMs;
}

function matchesType(row: ActionRow, actionType: ActionType | undefined): boolean {
  return actionType === undefined || row.actionType === actionType;
}

export function rollingCost(
  rows: readonly ActionRow[],
  spec: { at: number; windowMs: number; actionType?: ActionType },
): number {
  let total = 0;
  for (const row of rows) {
    if (!matchesType(row, spec.actionType)) continue;
    if (!countsAgainstBudget(row)) continue;
    if (!inRollingWindow(row, spec.at, spec.windowMs)) continue;
    total += row.cost;
  }
  return total;
}

export function rollingCostBySource(
  rows: readonly ActionRow[],
  spec: { at: number; windowMs: number; actionType?: ActionType },
): { total: number; machine: number; human: number; penalty: number } {
  let total = 0;
  let machine = 0;
  let human = 0;
  let penalty = 0;
  for (const row of rows) {
    if (!matchesType(row, spec.actionType)) continue;
    if (!countsAgainstBudget(row)) continue;
    if (!inRollingWindow(row, spec.at, spec.windowMs)) continue;
    total += row.cost;
    if (row.source === "machine") machine += row.cost;
    else if (row.source === "human") human += row.cost;
    else penalty += row.cost;
  }
  return { total, machine, human, penalty };
}

/**
 * `chargeAt + windowMs` for the oldest counted, RESOLVED row currently
 * inside the window, or `null` when every counted row is unresolved (in
 * which case no age-out time is knowable — the governor turns that null
 * into "wait for the next window open" rather than a fixed instant,
 * because `govern:week_budget_spent` is not one of I4's five no-time
 * defer reasons).
 */
export function oldestAgeOutAt(
  rows: readonly ActionRow[],
  spec: { at: number; windowMs: number; actionType?: ActionType },
): number | null {
  let oldestChargeAt: number | null = null;
  for (const row of rows) {
    if (!matchesType(row, spec.actionType)) continue;
    if (!countsAgainstBudget(row)) continue;
    if (isUnresolved(row)) continue; // resolved rows only
    if (!(row.chargeAt > spec.at - spec.windowMs)) continue; // currently in-window only
    if (oldestChargeAt === null || row.chargeAt < oldestChargeAt) {
      oldestChargeAt = row.chargeAt;
    }
  }
  return oldestChargeAt === null ? null : oldestChargeAt + spec.windowMs;
}

/**
 * The maximum `completedAt` over every row that has one — the previous
 * action's actual COMPLETION, never its reservation. `null` when no row
 * has completed yet.
 */
export function lastCompletionAt(rows: readonly ActionRow[]): number | null {
  let max: number | null = null;
  for (const row of rows) {
    if (row.completedAt === null) continue;
    if (max === null || row.completedAt > max) max = row.completedAt;
  }
  return max;
}

/**
 * The 90-second absolute floor, or the 120-second penalty-spacing bonus
 * when the most recently COMPLETED row was a penalty row (openclaw's
 * `PENALTY_SPACING_BONUS_SEC`, note 02 §(e.6)). Measured from completion,
 * never from reservation (round two F4).
 */
export function spacingFloorMs(rows: readonly ActionRow[]): number {
  let max: number | null = null;
  let maxRow: ActionRow | null = null;
  for (const row of rows) {
    if (row.completedAt === null) continue;
    if (max === null || row.completedAt > max) {
      max = row.completedAt;
      maxRow = row;
    }
  }
  if (maxRow !== null && maxRow.source === "penalty") {
    return PENALTY_SPACING_BONUS_SEC * 1000;
  }
  return MIN_GAP_SECONDS * 1000;
}

// ---------------------------------------------------------------------------
// The day-plan draw (note 02 §(e.4); PRD §2.3, §10.2 WPU1 step 4). Every
// random draw in this function comes from the ONE `makeRng(seed)` created
// at the top, in the fixed order documented at each step, which is what
// makes a replay under the same seed byte-identical.
// ---------------------------------------------------------------------------

function emptyPlan(input: {
  seat: SeatDescriptor;
  localDate: string;
  seed: string;
  drawnAt: number;
  drawnCap: number;
}): DayPlan {
  return {
    seatId: input.seat.seatId,
    localDate: input.localDate,
    drawnCap: input.drawnCap,
    seed: input.seed,
    drawnAt: input.drawnAt,
    windows: [],
    slots: [],
    pushedByMinGap: 0,
    droppedPastClose: 0,
  };
}

export function drawDayPlan(input: {
  seat: SeatDescriptor;
  localDate: string;
  planRecipientZone: string;
  planCampaignWindow: CampaignWindow;
  seed: string;
  drawnAt: number;
}): DayPlan {
  const { seat, localDate, planRecipientZone, planCampaignWindow, seed, drawnAt } = input;

  // (1) validate.
  validateSeat(seat);

  const rng = makeRng(seed);

  // (2) the drawn cap: 80 to 100% of dayMax, rounded, floor 1. This draw is
  // invite-specific (PRD §2.3's "daily quota randomisation" row and the
  // cold-seat ramp are both about invites; message and profile_view use
  // their configured dayMax directly, with no draw of their own — see
  // governor.ts's `effectiveDayCap` call site).
  // A planner number of 0 (2026-10-08) draws 0 and an empty plan: the floor
  // of 1 below is only for a positive number. The pct draw still happens, so
  // the rng sequence under a seed is the same whatever the number.
  // The seat's own floor when set (control:setSeatDailyInvites, 2026-11-03:
  // 100 pins the day to exactly dayMax); 80 otherwise. An unchanged floor of
  // 80 keeps the rng sequence identical to before.
  const floorPct = Math.min(CAP_CEIL_PCT, Math.max(CAP_FLOOR_PCT, seat.caps.invite.randomisationFloorPct ?? CAP_FLOOR_PCT));
  const pct = uniformInt(rng, floorPct, CAP_CEIL_PCT);
  if (seat.caps.invite.dayMax === 0) {
    return emptyPlan({ seat, localDate, seed, drawnAt, drawnCap: 0 });
  }
  // Rounded to nearest, not floored (2026-10-19 C4): floored, 6 x 80-100%
  // gave 6 only 1 day in 21 and averaged 81% of the planner's number.
  const drawnCap = Math.max(1, Math.round((seat.caps.invite.dayMax * pct) / 100));

  // (3) the base intersection: seat zone/date/sanity/activeDays/holidays x
  // recipient zone x campaign window. An empty result is a real answer,
  // not a bug — the governor reads it as govern:no_window_today.
  const base = intersectWindows({
    seatZone: seat.timezone,
    seatLocalDate: localDate,
    seatSanity: seat.sanity,
    seatActiveDays: seat.activeDays,
    seatHolidays: seat.holidays,
    recipientZone: planRecipientZone,
    campaignWindow: planCampaignWindow,
  });

  if (base.length === 0) {
    return emptyPlan({ seat, localDate, seed, drawnAt, drawnCap });
  }

  // (4) jitter: 30 to 45 minutes added to the FIRST interval's open, 30 to
  // 45 minutes subtracted from the LAST interval's close. Any interval the
  // jitter collapses (close <= open afterward) is dropped.
  const openJitterMs = uniformInt(rng, JITTER_MIN_MINUTES, JITTER_MAX_MINUTES) * MINUTE_MS;
  const closeJitterMs = uniformInt(rng, JITTER_MIN_MINUTES, JITTER_MAX_MINUTES) * MINUTE_MS;

  const jittered: Interval[] = [];
  for (let i = 0; i < base.length; i++) {
    let openMs = base[i].openMs;
    let closeMs = base[i].closeMs;
    if (i === 0) openMs += openJitterMs;
    if (i === base.length - 1) closeMs -= closeJitterMs;
    if (closeMs > openMs) jittered.push({ openMs, closeMs });
  }

  if (jittered.length === 0) {
    return emptyPlan({ seat, localDate, seed, drawnAt, drawnCap });
  }

  // (5) draw drawnCap uniform instants across the total jittered duration,
  // distributed across the intervals in proportion to their lengths: pick
  // an interval with probability proportional to its span, then draw
  // uniformly inside it. Two rng() draws per instant, always in this
  // order, so the sequence is reproducible under the same seed.
  const totalDurationMs = jittered.reduce((sum, iv) => sum + (iv.closeMs - iv.openMs), 0);
  const rawInstants: number[] = [];
  for (let i = 0; i < drawnCap; i++) {
    const pick = rng() * totalDurationMs;
    let acc = 0;
    let chosen = jittered[jittered.length - 1];
    for (const iv of jittered) {
      acc += iv.closeMs - iv.openMs;
      if (pick < acc) {
        chosen = iv;
        break;
      }
    }
    const span = chosen.closeMs - chosen.openMs;
    const offset = uniformInt(rng, 0, Math.max(0, span - 1));
    rawInstants.push(chosen.openMs + offset);
  }
  rawInstants.sort((a, b) => a - b);

  // (6) sweep forward: any slot closer than 90s to its immediate
  // predecessor in the sorted sequence is pushed to predecessor + 90s,
  // counted in pushedByMinGap. This runs over every raw instant, whether
  // or not it later survives step (7) — a slot that gets dropped must not
  // silently shrink the floor its successor was measured against.
  const minGapMs = MIN_GAP_SECONDS * 1000;
  const swept: number[] = [];
  let pushedByMinGap = 0;
  for (let i = 0; i < rawInstants.length; i++) {
    if (i === 0) {
      swept.push(rawInstants[i]);
      continue;
    }
    const prev = swept[i - 1];
    let t = rawInstants[i];
    if (t - prev < minGapMs) {
      t = prev + minGapMs;
      pushedByMinGap++;
    }
    swept.push(t);
  }

  // (7) drop any slot that no longer lies inside a jittered interval — in
  // the common case (one interval) this is exactly "pushed past the final
  // close"; the same check also covers the rarer case where intersectWindows
  // hands back more than one disjoint interval for the date and a push
  // lands a slot in the gap between them. The cap is a ceiling, not a
  // target, so a drop here is a real outcome, not an error.
  let droppedPastClose = 0;
  const kept: number[] = [];
  for (const t of swept) {
    if (isOpenAt(t, jittered)) {
      kept.push(t);
    } else {
      droppedPastClose++;
    }
  }

  const slots: Slot[] = kept.map((atMs, index) => ({
    index,
    atMs,
    state: "open",
    consumedByEventId: null,
  }));

  // (8) the seed is recorded on the plan, above, as part of the returned
  // object — this is what makes a whole-week replay reproducible.
  return {
    seatId: seat.seatId,
    localDate,
    drawnCap,
    seed,
    drawnAt,
    windows: jittered,
    slots,
    pushedByMinGap,
    droppedPastClose,
  };
}

/** Earliest slot with state 'open', ignoring consumed/expired. */
export function nextOpenSlot(plan: DayPlan, at: number): Slot | null {
  void at; // the caller compares the returned slot's atMs against `at` itself
  for (const slot of plan.slots) {
    if (slot.state === "open") return slot;
  }
  return null;
}

/**
 * Walks an eight-day horizon one minute at a time over a pure predicate,
 * evaluated in both the seat's zone and the recipient's zone via
 * `intersectWindows` (seat active day, not a seat holiday, inside the seat
 * sanity range, recipient-local weekday in the campaign days, inside the
 * recipient window). Each candidate seat-local date's intervals are
 * memoised so the walk calls `intersectWindows` at most once per distinct
 * date in the horizon rather than once per minute, keeping the worst case
 * at `horizonDays * 1440` cheap containment checks (note 02 §(e.5);
 * openclaw `pacing.ts:176-179`). Returns `null` when nothing opens in the
 * horizon, which the CALLER treats as a broken configuration and raises on
 * — this function only ever reports, never raises.
 */
export function nextOpenAfter(input: {
  seat: SeatDescriptor;
  recipientZone: string;
  campaignWindow: CampaignWindow;
  at: number;
  horizonDays?: number;
}): number | null {
  const horizonDays = input.horizonDays ?? NEXT_OPEN_HORIZON_DAYS;
  const endAt = input.at + horizonDays * DAY_MS;

  const cache = new Map<string, readonly Interval[]>();
  function intervalsFor(atMs: number): readonly Interval[] {
    // The SEAT DAY, not the calendar date: 00:30 Dubai Saturday is inside
    // Friday's 07:00-26:00 range (2026-10-19 window widening).
    const key = seatDayKey(atMs, input.seat.timezone, input.seat.sanity);
    let ivs = cache.get(key);
    if (ivs === undefined) {
      ivs = intersectWindows({
        seatZone: input.seat.timezone,
        seatLocalDate: key,
        seatSanity: input.seat.sanity,
        seatActiveDays: input.seat.activeDays,
        seatHolidays: input.seat.holidays,
        recipientZone: input.recipientZone,
        campaignWindow: input.campaignWindow,
      });
      cache.set(key, ivs);
    }
    return ivs;
  }

  for (let t = input.at; t <= endAt; t += MINUTE_MS) {
    if (isOpenAt(t, intervalsFor(t))) return t;
  }
  return null;
}

// ---------------------------------------------------------------------------
// The ramp (PRD §2.3's cold-seat ramp table): RETIRED as a cap on 2026-10-08.
// Luka: no trial, two real seats from day one, "the planner will dictate the
// pace". `RAMP_CAPS`/`rampCap` stay for the record and for the `rampStage`
// field the schema still carries; no governor decision reads them.
// ---------------------------------------------------------------------------

/** The one hard per-seat safety ceiling on invitations per day (PRD §2.3's
 * "16 configured max"). Whatever `caps.invite.dayMax` says (the planner's
 * per-seat number, set by `control:setSeatDailyInvites`), the governor
 * never lets more than this many invites through in a rolling 24 hours.
 * 16 until 2026-11-03; Luka raised it to 30 for the UAE launch ("make sure
 * that 30 contacts PER person go out today", "do it safely though"). */
export const INVITE_DAY_CEILING = 30;

export function rampCap(stage: number): number {
  const idx = stage - 1;
  if (idx < 0 || idx >= RAMP_CAPS.length) {
    throw new Error(`rampCap: stage out of range 1..${RAMP_CAPS.length}, got ${stage}`);
  }
  return RAMP_CAPS[idx];
}

/** The invite day cap the governor gates on: the day's drawn cap (80 to
 * 100% of `caps.invite.dayMax`, the planner's per-seat number), never above
 * INVITE_DAY_CEILING. Since 2026-10-08 there is no ramp: a `ramping` seat
 * (one back from a halt release, a long pause or 5 dormant days) is capped
 * exactly like an `active` one. Slowing a seat down after an incident is
 * the human's lever (the planner number), not a stage table. */
export function effectiveDayCap(seat: SeatDescriptor, plan: DayPlan): number {
  void seat;
  return Math.min(plan.drawnCap, INVITE_DAY_CEILING);
}

// ---------------------------------------------------------------------------
// Accept rate (PRD §6.7, round two F6). The denominator keeps every mature
// invitation whatever happened to it afterward, withdrawn ones included —
// the only exclusion is the fixed 7-day maturity rule, which knows nothing
// about withdrawal. The numerator is positive accept evidence only.
// ---------------------------------------------------------------------------

export function acceptRate(
  rows: readonly InvitationRow[],
  at: number,
  opts?: { windowDays?: number; maturityDays?: number },
): {
  numerator: number;
  denominator: number;
  value: number | null;
  withdrawnInDenominator: number;
  immatureExcluded: number;
} {
  const windowMs = (opts?.windowDays ?? ACCEPT_WINDOW_DAYS) * DAY_MS;
  const maturityMs = (opts?.maturityDays ?? ACCEPT_MATURITY_DAYS) * DAY_MS;

  let numerator = 0;
  let denominator = 0;
  let withdrawnInDenominator = 0;
  let immatureExcluded = 0;

  for (const row of rows) {
    if (!(row.sentAt > at - windowMs)) continue; // outside the 30-day cohort window entirely

    // An invitation joins the cohort once it is 7 days old OR once it has
    // been accepted, whichever comes first. Withdrawal plays no part in
    // this test, by design (round two F6).
    const mature = row.sentAt <= at - maturityMs || row.acceptedAt !== null;
    if (!mature) {
      immatureExcluded++;
      continue;
    }

    denominator++;
    if (row.withdrawnAt !== null) withdrawnInDenominator++;
    if (row.acceptedAt !== null) numerator++;
  }

  const value = denominator < ACCEPT_MIN_DENOMINATOR ? null : numerator / denominator;

  return { numerator, denominator, value, withdrawnInDenominator, immatureExcluded };
}

// ---------------------------------------------------------------------------
// The observed-invitation merge (PRD §2.2 I11 / note 02 §(c.2), §(e.9)11).
// Monotonic: union by invitedUserId, no delete, firstSeenAt never updated
// after insert. A row absent from `incoming` is kept, and a `pending` one
// moves to `vanished` — disappearance is never proof of an accept or a
// withdrawal on its own (PRD §6.1).
// ---------------------------------------------------------------------------

export function mergeObservedInvitations(
  prev: readonly ObservedInvitation[],
  incoming: readonly ObservedInvitation[],
  at: number,
): ObservedInvitation[] {
  void at; // no field on ObservedInvitation records the merge instant itself

  const byId = new Map<string, ObservedInvitation>();
  for (const row of prev) byId.set(row.invitedUserId, row);

  const seenNow = new Set<string>();
  for (const row of incoming) {
    seenNow.add(row.invitedUserId);
    const existing = byId.get(row.invitedUserId);
    byId.set(row.invitedUserId, {
      invitedUserId: row.invitedUserId,
      firstSeenAt: existing !== undefined ? existing.firstSeenAt : row.firstSeenAt,
      lastSeenAt: row.lastSeenAt,
      resolution: row.resolution,
    });
  }

  for (const [id, row] of byId) {
    if (!seenNow.has(id) && row.resolution === "pending") {
      byId.set(id, { ...row, resolution: "vanished" });
    }
  }

  return Array.from(byId.values());
}
