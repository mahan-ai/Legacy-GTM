// The governor — the LinkedIn engine's root of trust (PRD §2.3; note 02 §(e)).
//
// Attribution. The pacing model here descends from two MIT-licensed prior-art
// projects studied in note 02: **openclaw-unipile** (the slot-draw idea, the
// per-call jitter, the penalty-cost-and-spacing-bonus constants, the
// insert-if-absent day plan) and **YALC** (the conditional atomic-decrement
// shape for a reserve, and its reply-blocklist module as a *counter*-example —
// see below). Both MIT. Nothing here is a line-for-line port of either; this
// is a from-scratch re-implementation to PRD §2.3 and note 02 §(e), reasoned
// from their designs and their documented failures.
//
// Four things named in note 02 that are DELIBERATELY NOT ported, because they
// are the specific bugs the two failure write-ups are about:
//   1. YALC's UTC `isToday` (`tracker.ts:985-989`) — its own daily counter
//      compares UTC date strings, so it disagrees with the token bucket and
//      with the seat's actual local day. This governor has exactly one
//      concept of "today": the seat day, `seatDayKey(now, seat.timezone,
//      seat.sanity)` (the seat-local date, or the day before while the clock
//      is still inside last night's 00:00-02:00 tail, 2026-10-19).
//   2. YALC's fail-open reply blocklist (`blocklist.ts:104-111`) — a store
//      error on the reply/suppression check there returns `false` and lets
//      the send through ("so a transient outage can't freeze the tracker").
//      Freezing is exactly the right answer (PRD §2.5); this governor has no
//      path that turns "I don't know" into "allow".
//   3. YALC's constant pace delay (`tracker.ts:154-156`, `:991-993`,
//      `secondsBetweenSends` defaulting to 180) — a fixed gap is the
//      diagnosed tell in the one instrumented public failure (note 02 §b.2).
//      This governor's spacing floor is a minimum, not a target, and the day
//      plan's slots (pacing.ts) are drawn with randomised jitter.
//   4. YALC's catch-block revert on timeout (`tracker.ts:628-635`) — it
//      reverts `Connect_Pending` back to `Queued` on ANY exception, including
//      a timeout, which reintroduces the double-send its own write-ordering
//      was built to prevent. This governor has no "revert on failure" path:
//      an indeterminate write stays charged and blocked until the reconciler
//      (WPU5) resolves it against Unipile's own read side (PRD §2.5, I1).
//
// Why this is deliberately NOT `@convex-dev/rate-limiter`, against the
// Convex guidelines' own default advice (PRD §3.4, §10.2 constraints). The
// component is built for per-key token quotas and cooldowns, and this is not
// that problem: it cannot express a cap that is *drawn* fresh per seat-local
// day (80-100% of a configured max, seeded and replayable); seat-local
// business hours intersected per enrollment against a per-campaign window,
// walked across a holiday calendar; human-sent invitations folded into the
// SAME rolling window a machine reservation is charged against; a
// three-verdict answer (allow / defer / halt) carrying a concrete
// `nextEligibleAt`; a durable audit row for every refusal, not only every
// grant; a ramp with stage caps and reset rules; or an accept-rate floor
// gated on a minimum denominator that exempts a seat still ramping. The
// governor **is** the product this build exists to make (PRD §2). This
// reasoning must not be quietly reversed — a future pass that swaps this
// file for the component without re-deriving how it would express the list
// above has removed the governor, not simplified it.
//
// What invariant I1 actually is, and what it is not (review F7). This file
// enforces exactly one thing: a new MACHINE reservation is refused whenever
// KNOWN consumption (every `reserved`/`sent`/`indeterminate` row this
// governor can see, including rows with `source: "human"` and
// `source: "penalty"`) plus that reservation's own cost would exceed the
// seat's current allowance. That is what "no overshoot" can mean for
// software that does not control LinkedIn's own UI. An invitation a human
// sends and gets accepted inside one poll cycle is never observed by this
// governor at all — §6.7 sizes that blind window and `humanReserve` is the
// POLICY allowance that absorbs it. The unseen remainder is residual risk,
// carried on purpose, never a claim that the 80-a-week ceiling cannot be
// crossed by hand. Do not read a passing test in this file as evidence
// against that residual risk; it is evidence only that the machine did not
// add to it.
//
// Purity (PRD §10.2 constraint, note 08 §6.1, §6.10). This file imports
// nothing from `./_generated`, touches no `ctx`, reads no `Date.now()`, no
// `Math.random()`, no `env` and makes no `fetch`. `now`, every row the
// budget is computed over, the seat-local day's plan and the four control
// flags are ALL arguments. That is what turns a simulated business week into
// a loop over timestamps instead of something that needs a running clock —
// see the whole-week test in governor.test.ts.
//
// ---------------------------------------------------------------------------
// THE ./pacing CONTRACT THIS FILE IS WRITTEN AGAINST
// ---------------------------------------------------------------------------
// pacing.ts (WPU1-U3, wrapping ./timezones, WPU1-U2) landed after this file
// was first drafted against an assumed contract; this section was reconciled
// against the actual landed exports (`git log` shows pacing.ts and
// timezones.ts committed the same session). Kept here, updated, as the map
// from PRD prose to concrete call sites below.
//
// Re-exported through ./pacing (from ./timezones): `CampaignWindow`,
// `SanityRange`, `Interval`, `DEFAULT_CAMPAIGN_WINDOW`, `SEAT_SANITY`,
// `applyWindowDefaults`, `intersectWindows`, `assertIanaZone` (used inside
// `validateSeat`), `localDateKey`, `instantFromLocal`, `usableHours`,
// `isOpenAt`. This file imports all of it from `./pacing`, never
// `./timezones` directly, per the unit brief's "imports ONLY ./pacing and
// ./reasons".
//
// Load-bearing facts about the landed contract that shaped the rewrite below:
//
//   - `intersectWindows({ seatZone, seatLocalDate, seatSanity, seatActiveDays,
//     seatHolidays, recipientZone, campaignWindow })` ALREADY returns `[]`
//     when the date is a seat holiday or an inactive seat weekday — but this
//     file still checks both itself, BEFORE calling it, because the PRD
//     requires `govern:holiday` and `govern:not_a_send_day` as reasons
//     distinct from `govern:no_window_today`, and a bare empty array can't
//     tell those three apart. By the time this file's own two checks have
//     passed, intersectWindows's internal holiday/weekday checks are
//     necessarily also true and contribute nothing further — this is
//     intentional overlap, not redundant logic to be trimmed.
//   - `nextOpenAfter({ seat, recipientZone, campaignWindow, at, horizonDays?
//     })` walks forward from `at` — there is no `excludeToday` flag. Group
//     2's clock defers pass `at: now` directly (today already disqualified
//     itself, so the walk naturally lands on a later day). The budget-cap
//     defers (week/day/total/ramp/no_slots_left) need "the next seat-local
//     day's open" even though `now` is itself inside an open window right
//     now — for those this file passes the next SEAT day's start
//     (`nextSeatDayStart`, 2026-10-19: 02:00 seat-local under the 07:00-26:00
//     range, no longer the calendar midnight) as `at`.
//   - `rollingCost` carries no `source` filter; `rollingCostBySource` returns
//     `{ total, machine, human, penalty }` in one pass, which is what this
//     file uses for `weekUsed` (`.total`) and `humanWeekUsed` (`.human`)
//     together.
//   - `acceptRate(rows, at, opts?)` already applies the denominator floor
//     itself: `value` is `null` when `denominator < ACCEPT_MIN_DENOMINATOR`
//     (imported, 30), so this file's own gate is `rate.value !== null &&
//     seat.state === 'active'` rather than re-deriving the threshold.
//   - `WindowRows` carries its own `asOf: number` — this file reports that
//     as `snapshot.windowsAsOf` once the window has actually been read,
//     rather than reusing `now` (the decision instant is not the same fact
//     as when the window was read).
//   - `SeatDescriptor.sanity: SanityRange` (not two loose minute fields) and
//     `DayPlan` carries `windows: readonly Interval[]` (the plan's own
//     jittered reference window, drawn against whichever recipient/campaign
//     WPU2's `plan.ts` passed to `drawDayPlan` at draw time) plus `drawnAt`
//     and `droppedPastClose`. This file never reads `plan.windows` — the
//     live per-row `intersectWindows` call is what gates each decision, and
//     `plan` otherwise contributes only `drawnCap` (via `effectiveDayCap`),
//     `pushedByMinGap`, `seed` and the slot list (via `nextOpenSlot`) — see
//     the "NOT the plan's window" note at group 2 below.
//   - Numeric constants (`PENALTY_MULTIPLIER`, `DAY_MS`, `WEEK_MS`,
//     `PENDING_STOP`) are imported from `./pacing` rather than re-declared
//     here, so there is exactly one definition of each in the whole
//     package. `ACCEPT_MIN_DENOMINATOR` is pacing's own constant too, but
//     this file never reads it directly — `acceptRate()` already applies it
//     internally (see below).

import type { ActionCap, ActionType, CampaignWindow, DayPlan, InvitationRow, SeatDescriptor, WindowRows } from "./pacing";
import {
  DAY_MS,
  PENALTY_MULTIPLIER,
  PENDING_STOP,
  WEEK_MS,
  acceptRate,
  effectiveDayCap,
  intersectWindows,
  isOpenAt,
  isReadAction,
  lastCompletionAt,
  nextOpenAfter,
  nextSeatDayStart,
  seatDayKey,
  nextOpenSlot,
  oldestAgeOutAt,
  rollingCostBySource,
  spacingFloorMs,
  validateSeat,
} from "./pacing";
import { GOVERN_DEFERS_WITHOUT_TIME } from "./reasons";
import type { GovernFlag, GovernStop } from "./reasons";

// ---------------------------------------------------------------------------
// Constants this file owns (not pacing's — these are governor.ts's own
// gating thresholds on numbers pacing.ts computes, not part of the pacing
// contract itself).
// ---------------------------------------------------------------------------

const ACCEPT_RATE_HALT = 0.15;
const ACCEPT_RATE_HALVE = 0.2;
const ACCEPT_RATE_FLAG_ONLY = 0.25;
// THE ACCEPT-RATE ENFORCEMENT SWITCH (2026-10-19 S3, Luka's call 2 is open).
// The cohort is now wired (tick.ts feeds observedInvitations), so the floor
// can actually fire. While this is false a below-floor rate only flags
// `govern:cap_held_low_accept`, and seats.ts raises alert:accept_rate_floor
// to Slack; nothing halves or halts. Set it true (one line, then deploy) to
// enforce the PRD row: halve the day cap below 20%, halt below 15%.
export const ACCEPT_RATE_ENFORCED = false;
// Luka 2026-10-19 on call 2: "no need for now. need to let 300 requests since
// then". Until a seat has sent ACCEPT_RATE_REVIEW_AFTER_INVITES engine invites
// (actionEvents: invite, machine, sent) since ACCEPT_RATE_REVIEW_FROM, the
// standing sweep (alerts.ts) posts no accept_rate_collapse to Slack for it.
// The rate is still computed, flagged on decisions and shown in
// control:status; at 300 the alert resumes and the brake is Luka's call again.
export const ACCEPT_RATE_REVIEW_FROM = Date.UTC(2026, 9, 19); // 2026-10-19 00:00 UTC
export const ACCEPT_RATE_REVIEW_AFTER_INVITES = 300;
const SEAT_LOCK_RETRY_MS = 5000; // I6's own gate, group 6(a)
const NEAR_WEEK_LIMIT_MARGIN = 5;

// ---------------------------------------------------------------------------
// Public types
// ---------------------------------------------------------------------------

export type Verdict = "allow" | "defer" | "halt";
export type Mode = "peek" | "reserve";

export type ControlFlags = {
  globalPaused: boolean;
  seatPaused: boolean;
  dryRun: boolean;
};

/** Thrown at the entry gate for a malformed call — never a verdict. A write
 * action with no recipient or no plan is a caller bug, not a governed
 * outcome: a recipient timezone is a field, never an inference (PRD §2.3),
 * so there is no safe default to fall back to. */
export class GovernorInputError extends Error {}

export type GovernorInput = {
  seat: SeatDescriptor;
  actionType: ActionType;
  now: number;
  control: ControlFlags;
  mode: Mode;
  /** Defaults to 1; pass 5 for a penalty charge. */
  cost?: number;
  ourActionId?: string | null;
  /** The seat-local day's plan. Required for a write action; a read action
   * never consults it, whatever is passed (invariant I10). */
  plan: DayPlan | null;
  /** Rows for THIS action type (all three sources) plus the human and
   * penalty rows folded into the same window (PRD I1). */
  windows: WindowRows;
  /** Rows for every action type, for the total-actions cap. */
  totals: WindowRows;
  recipient: {
    zone: string;
    tzSource: "state" | "default";
    campaignWindow: CampaignWindow;
  } | null;
  health: {
    pendingInvites: number;
    invitations: readonly InvitationRow[];
    checkpointCooldownUntil: number | null;
    pollCooldownUntil: number | null;
    /** Overrides ACCEPT_RATE_ENFORCED (tests only). */
    acceptRateEnforced?: boolean;
  };
  /** The seat's activeAttemptId is set (PRD §2.2 I6). */
  seatAttemptInFlight: boolean;
};

export type Decision = {
  decisionId: string;
  at: number;
  seatId: string;
  actionType: ActionType;
  ourActionId: string | null;
  mode: Mode;
  verdict: Verdict;
  reason: GovernStop | null;
  nextEligibleAt: number | null;
  flags: readonly GovernFlag[];
  slotIndex: number | null;
  cost: number;
  snapshot: {
    dayUsed: number;
    dayCap: number;
    weekUsed: number;
    weekCeiling: number;
    humanWeekUsed: number;
    totalUsed: number;
    totalCap: number;
    pendingInvites: number;
    acceptRate: number | null;
    acceptDenominator: number;
    windowsAsOf: number;
    rowsCounted: number;
    seed: string | null;
    recipientTzSource: "state" | "default" | null;
    dryRun: boolean;
  };
};

// ---------------------------------------------------------------------------
// decide() — the one body
// ---------------------------------------------------------------------------

function weekdayOf(dateKey: string): number {
  // A plain calendar computation over an already-resolved "YYYY-MM-DD" —
  // this needs no timezone knowledge of its own (the zone was already
  // consumed to produce dateKey), so it is not a pacing.ts concern. Weekday
  // of a calendar date is timezone-independent, so this agrees with
  // pacing/timezones's own zone-aware weekday helper for the same date key.
  const [y, m, d] = dateKey.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

/** "Next day's open": every budget-cap defer (week/day/total/ramp/
 * no_slots_left) and the outside-business-hours "nothing left today"
 * branch need the seat's NEXT seat-local day, never today's own remaining
 * open interval — `now` can currently sit inside an open window when it is
 * the CAP, not the clock, that refuses. `nextOpenAfter` has no
 * "exclude today" flag of its own, so this gets the same effect by
 * starting its walk at the next seat-local midnight instead of at `now`. */
function nextSeatDayOpen(seat: SeatDescriptor, recipientZone: string, campaignWindow: CampaignWindow, now: number): number | null {
  return nextOpenAfter({
    seat,
    recipientZone,
    campaignWindow,
    // The next SEAT day's start (02:00 under 07:00-26:00), never the next
    // calendar midnight: 00:00-02:00 still belongs to today's seat day, so a
    // walk from midnight could land back inside today's capped window.
    at: nextSeatDayStart(now, seat.timezone, seat.sanity),
  });
}

function emptySnapshot(input: GovernorInput): Decision["snapshot"] {
  return {
    dayUsed: 0,
    dayCap: 0,
    weekUsed: 0,
    weekCeiling: 0,
    humanWeekUsed: 0,
    totalUsed: 0,
    totalCap: 0,
    pendingInvites: 0,
    acceptRate: null,
    acceptDenominator: 0,
    windowsAsOf: input.now,
    rowsCounted: 0,
    seed: null,
    recipientTzSource: input.recipient?.tzSource ?? null,
    dryRun: input.control.dryRun,
  };
}

type GateOutcome =
  | {
      kind: "stop";
      verdict: "defer" | "halt";
      reason: GovernStop;
      nextEligibleAt: number | null;
      snapshot: Decision["snapshot"];
      /** Whatever flags had already been computed on the way to this stop
       * (review finding: these used to be thrown away on every stop, so
       * e.g. `govern:human_activity_observed` never reached the ledger on
       * the exact decisions it matters most for). */
      flags: GovernFlag[];
    }
  | {
      kind: "pass";
      flags: GovernFlag[];
      slot: { index: number; atMs: number } | null;
      snapshot: Decision["snapshot"];
    };

/** The soft/hard day caps this action type gates against in group 3, or
 * `null` for a type with none of its own — `withdraw` (it competes for
 * `invite`'s day slots instead, group 5 below) and the three read types
 * (which never reach this function at all). */
function capsFor(seat: SeatDescriptor, actionType: ActionType): ActionCap | null {
  if (actionType === "invite") return seat.caps.invite;
  if (actionType === "message") return seat.caps.message;
  if (actionType === "profile_view") return seat.caps.profile_view;
  return null;
}

/** Groups 3, 4 and 5 (budget, health, rhythm) — the part of the body group 6
 * re-runs verbatim for a reserve. Written as its own pure sub-evaluation so
 * that re-running it a second time inside the same `decide()` call is
 * trivially idempotent: same arguments in, same `GateOutcome` out, every
 * time, by construction (no hidden state, no clock read, nothing mutated
 * between the two calls a `reserve` makes). See the CONTRACT note at the top
 * of this file for the staleness guarantee this does NOT provide on its
 * own — that is WPU4's job, calling `reserveDecision` with fresh arguments. */
function runBudgetHealthRhythm(
  seat: SeatDescriptor,
  actionType: ActionType,
  now: number,
  cost: number,
  plan: DayPlan,
  windows: WindowRows,
  totals: WindowRows,
  recipientZone: string,
  campaignWindow: CampaignWindow,
  recipientTzSource: "state" | "default",
  health: GovernorInput["health"],
): GateOutcome {
  const flags: GovernFlag[] = [];

  // A snapshot built up progressively as each number becomes known, so a
  // decision row records exactly the counts it was actually made on —
  // "the window counts the decision was made on" (note 02 §e.2) applies to
  // every verdict, not only `allow`. Only the very first field group below
  // (before `windows.atCap` is even checked) is answerable with nothing
  // read yet; every stop from here down carries whatever was computed on
  // the way to it.
  let snap: Decision["snapshot"] = {
    dayUsed: 0,
    dayCap: 0,
    weekUsed: 0,
    // Only invite carries a rolling weekly ceiling (PRD §2.3) — 0 for
    // every other write type, same as the rest of this snapshot's zeroed
    // fields before anything is read.
    weekCeiling: actionType === "invite" ? seat.caps.invite.weekMax - seat.humanReserve : 0,
    humanWeekUsed: 0,
    totalUsed: 0,
    totalCap: seat.totalDayMax,
    pendingInvites: health.pendingInvites,
    acceptRate: null,
    acceptDenominator: 0,
    windowsAsOf: now,
    rowsCounted: 0,
    seed: plan.seed,
    recipientTzSource,
    dryRun: false, // overwritten by the caller, which knows control.dryRun
  };

  // ---- Group 3: the budget. ----

  // (a) fail closed before any sum is computed — a truncated read must never
  // produce a truncated sum (WINDOW_ROW_CAP 2000). `snap` above is built
  // from nothing but `seat`/`health`/`plan`, never `windows.rows` or
  // `totals.rows`, so this stop is safe even when either `.rows` getter
  // throws. `totals.atCap` is checked here too because group 5 below now
  // reads `totals.rows` for the spacing floor as well as the total-actions
  // sum — a truncated all-types window must fail closed for both.
  if (windows.atCap || totals.atCap) {
    return { kind: "stop", verdict: "defer", reason: "govern:window_unreadable", nextEligibleAt: null, snapshot: snap, flags };
  }

  const rows = windows.rows;
  snap = { ...snap, rowsCounted: rows.length, windowsAsOf: windows.asOf };

  if (cost === PENALTY_MULTIPLIER) {
    flags.push("govern:penalty_charged");
  }

  // The cap this action type gates its DAY usage against — null for
  // `withdraw`, which has none of its own (see `capsFor`). Only `invite`
  // has a weekly number at all (PRD §2.3), so the week block below is
  // skipped entirely for every other type rather than measured against a
  // cap that does not exist for it.
  const cap = capsFor(seat, actionType);
  const hasWeekCeiling = actionType === "invite";

  let weekUsed = 0;
  let weekCeiling = 0;
  let humanWeekUsed = 0;
  if (hasWeekCeiling) {
    const weekBySource = rollingCostBySource(rows, { at: now, windowMs: WEEK_MS, actionType });
    weekUsed = weekBySource.total;
    weekCeiling = seat.caps.invite.weekMax - seat.humanReserve;
    humanWeekUsed = weekBySource.human;
  }

  const dayUsedRaw = rollingCostBySource(rows, { at: now, windowMs: DAY_MS, actionType }).total;
  // Invite's day cap is the plan's own drawn cap (80-100% of the planner's
  // per-seat number), never above the 16 ceiling, in either sending state:
  // the ramp table stopped capping on 2026-10-08 (pacing.ts
  // `effectiveDayCap`). A ramping seat that spends it still stops
  // `govern:ramp_cap_spent`, kept only as the label for "day cap spent while
  // the seat's lifecycle says ramping" so the closed vocabulary and every
  // past record stay valid. message and profile_view have no draw of their own, so their
  // configured `dayMax` applies directly. `withdraw` has no per-type day
  // cap to check at all (`cap` is null): Number.POSITIVE_INFINITY is a
  // sentinel for "not gated here", never compared against below.
  let dayCap = actionType === "invite" ? effectiveDayCap(seat, plan) : (cap?.dayMax ?? Number.POSITIVE_INFINITY);

  snap = { ...snap, weekUsed, weekCeiling, humanWeekUsed, dayUsed: dayUsedRaw, dayCap };

  if (cap !== null && dayUsedRaw + cost >= dayCap) flags.push("govern:near_day_limit");
  if (hasWeekCeiling && weekUsed + cost >= weekCeiling - NEAR_WEEK_LIMIT_MARGIN) flags.push("govern:near_week_limit");
  if (hasWeekCeiling && humanWeekUsed > 0) flags.push("govern:human_activity_observed");

  const nextDayOpenAt = () => nextSeatDayOpen(seat, recipientZone, campaignWindow, now);
  const dayCapReason = (): GovernStop =>
    actionType === "invite" && seat.state === "ramping" ? "govern:ramp_cap_spent" : "govern:day_cap_spent";

  if (hasWeekCeiling) {
    // The week HARD stop (PRD §2.3's numbers table): breaching this, not
    // merely the soft `weekCeiling` below, means the soft gate was already
    // bypassed somehow (a human-sent burst recorded straight into `rows`,
    // never seen by a machine reservation) — halt for a human to look at
    // rather than quietly waiting out the week like an ordinary defer.
    if (weekUsed + cost > seat.caps.invite.hardStopWeek) {
      return { kind: "stop", verdict: "halt", reason: "govern:week_budget_spent", nextEligibleAt: null, snapshot: snap, flags };
    }

    if (weekUsed + cost > weekCeiling) {
      // Group2 already proved this cohort has usable hours on some future
      // day (a truly dead cohort would already have stopped at
      // govern:no_window_today) — and `finish()` (below, in `decide()`)
      // asserts invariant I4 on whatever `nextDayOpenAt()` returns, so a
      // holiday calendar that genuinely exhausts the 8-day horizon raises
      // rather than silently persisting a null here.
      if (humanWeekUsed > 0 && weekUsed - humanWeekUsed + cost <= weekCeiling) {
        return {
          kind: "stop",
          verdict: "defer",
          reason: "govern:human_reserve_exhausted",
          nextEligibleAt: null,
          snapshot: snap,
          flags,
        };
      }
      const nextAt = oldestAgeOutAt(rows, { at: now, windowMs: WEEK_MS, actionType }) ?? nextDayOpenAt();
      return { kind: "stop", verdict: "defer", reason: "govern:week_budget_spent", nextEligibleAt: nextAt, snapshot: snap, flags };
    }
  }

  // The day HARD stop, for every type that has one (invite/message/
  // profile_view — `cap` is null for withdraw, so this never fires for it).
  if (cap !== null && dayUsedRaw + cost > cap.hardStopDay) {
    return { kind: "stop", verdict: "halt", reason: dayCapReason(), nextEligibleAt: null, snapshot: snap, flags };
  }

  let dayUsed = dayUsedRaw;
  if (cap !== null && dayUsed + cost > dayCap) {
    return { kind: "stop", verdict: "defer", reason: dayCapReason(), nextEligibleAt: nextDayOpenAt(), snapshot: snap, flags };
  }

  const totalUsed = rollingCostBySource(totals.rows, { at: now, windowMs: DAY_MS }).total;
  snap = { ...snap, totalUsed };
  // The all-types HARD stop (PRD §2.3's numbers table): the same
  // defense-in-depth reasoning as the per-type hard stops above — this is
  // never expected to bind ahead of the soft `totalDayMax` below under
  // normal single-writer operation, so reaching it halts rather than defers.
  if (totalUsed + cost > seat.totalHardStopDay) {
    return { kind: "stop", verdict: "halt", reason: "govern:total_actions_cap", nextEligibleAt: null, snapshot: snap, flags };
  }
  if (totalUsed + cost > seat.totalDayMax) {
    return {
      kind: "stop",
      verdict: "defer",
      reason: "govern:total_actions_cap",
      nextEligibleAt: nextDayOpenAt(),
      snapshot: snap,
      flags,
    };
  }

  // ---- Group 4: health. ----

  if (health.checkpointCooldownUntil !== null && health.checkpointCooldownUntil > now) {
    return {
      kind: "stop",
      verdict: "defer",
      reason: "govern:checkpoint_cooldown",
      nextEligibleAt: health.checkpointCooldownUntil,
      snapshot: snap,
      flags,
    };
  }

  if (actionType === "invite") {
    if (health.pendingInvites >= PENDING_STOP) {
      return {
        kind: "stop",
        verdict: "defer",
        reason: "govern:pending_invites_ceiling",
        nextEligibleAt: null,
        snapshot: snap,
        flags,
      };
    }

    // acceptRate() already applies the ACCEPT_MIN_DENOMINATOR floor itself:
    // `value` is null below that floor, which is this file's own gate
    // rather than re-deriving the threshold against `denominator` directly
    // (both stay in lockstep with pacing.ts's constant this way).
    const rate = acceptRate(health.invitations, now);
    snap = { ...snap, acceptRate: rate.value, acceptDenominator: rate.denominator };

    // Both sending states are gated (2026-10-08). The ramp exemption existed
    // because a ramping seat sent at most 5 to 12 a day under its own stage
    // gate; with the ramp retired a `ramping` seat sends at the planner's
    // pace like an `active` one, so exempting it would let a seat released
    // from an accept-rate halt keep inviting with no floor at all. The
    // 30-invitation denominator (acceptRate's own floor) still protects a
    // brand-new seat from gating on noise.
    const enforced = health.acceptRateEnforced ?? ACCEPT_RATE_ENFORCED;
    if (rate.value !== null && (seat.state === "active" || seat.state === "ramping")) {
      if (enforced && rate.value < ACCEPT_RATE_HALT) {
        return { kind: "stop", verdict: "halt", reason: "govern:accept_rate_floor", nextEligibleAt: null, snapshot: snap, flags };
      }
      if (enforced && rate.value < ACCEPT_RATE_HALVE) {
        dayCap = Math.floor(dayCap / 2);
        snap = { ...snap, dayCap };
        if (dayUsed + cost > dayCap) {
          return {
            kind: "stop",
            verdict: "defer",
            reason: "govern:day_cap_spent",
            nextEligibleAt: nextDayOpenAt(),
            snapshot: snap,
            flags,
          };
        }
      }
      if (rate.value < ACCEPT_RATE_FLAG_ONLY) {
        flags.push("govern:cap_held_low_accept");
      }
    }
  }

  // ---- Group 5: rhythm (the write half — reads never reach this function). ----

  // The 90s floor (and its penalty bonus) is measured from the previous
  // action's actual COMPLETION of ANY type on this seat (PRD §2.3: "measured
  // from the previous action's actual completion" — one LinkedIn account
  // makes every call, so the account-level rhythm is what a detector sees).
  // `totals.rows` is the all-types window, already read above for the
  // total-actions cap and already covered by this function's own
  // fail-closed atCap check — `windows.rows` (this action type only) would
  // let an invite follow a message by one second (review finding).
  const last = lastCompletionAt(totals.rows);
  const floor = spacingFloorMs(totals.rows);
  if (last !== null && now - last < floor) {
    return { kind: "stop", verdict: "defer", reason: "govern:min_gap", nextEligibleAt: last + floor, snapshot: snap, flags };
  }

  let slot: { index: number; atMs: number } | null = null;
  // A withdrawal is an ordinary due step, not a job of its own (PRD §2.3):
  // it competes for the SAME pre-drawn slots as an invite, which is what
  // makes "5 to 10 withdrawals a session" fall out of slot scarcity rather
  // than needing a cap of its own (review finding — this used to be
  // `actionType === "invite"` only, so a withdraw sweep was bounded by
  // nothing but the 90s floor).
  if (actionType === "invite" || actionType === "withdraw") {
    const found = nextOpenSlot(plan, now);
    if (found === null) {
      return {
        kind: "stop",
        verdict: "defer",
        reason: "govern:no_slots_left",
        nextEligibleAt: nextDayOpenAt(),
        snapshot: snap,
        flags,
      };
    }
    if (found.atMs > now) {
      return { kind: "stop", verdict: "defer", reason: "govern:no_slot_yet", nextEligibleAt: found.atMs, snapshot: snap, flags };
    }
    slot = found;
    if (plan.pushedByMinGap > 0) {
      flags.push("govern:slot_pushed_by_min_gap");
    }
  }

  return { kind: "pass", flags, slot, snapshot: snap };
}

export function decide(input: GovernorInput): Decision {
  const { seat, actionType, now, control, mode } = input;
  const cost = input.cost ?? 1;
  const ourActionId = input.ourActionId ?? null;

  // ---- Entry. ----
  validateSeat(seat);
  const isWrite = !isReadAction(actionType);
  if (isWrite && (input.plan === null || input.recipient === null)) {
    throw new GovernorInputError(
      `decide(): a write action (${actionType}) requires both plan and recipient — a recipient ` +
        "timezone is a field, never an inference, and there is no safe fallback to the seat's own zone.",
    );
  }

  const decisionId = `${seat.seatId}|${actionType}|${now}|${ourActionId ?? "-"}|${mode}`;

  const finish = (
    verdict: Verdict,
    reason: GovernStop | null,
    nextEligibleAt: number | null,
    flags: readonly GovernFlag[],
    slotIndex: number | null,
    snapshot: Decision["snapshot"],
  ): Decision => {
    // Invariant I4 (PRD §2.2, second-pass S15): a defer always names a
    // time, or names one of the five reasons where no time is knowable.
    // This used to live only in the `defer()` helper below, which group 1
    // and group 2 alone called — every budget/health/rhythm stop returned
    // by `runBudgetHealthRhythm` came back through `finish()` directly
    // (below) and could carry a null `nextEligibleAt` with no reason on the
    // exempt list with nothing to catch it (review finding). Checking it
    // HERE instead covers every stop, from every group, by construction.
    if (
      verdict === "defer" &&
      nextEligibleAt === null &&
      reason !== null &&
      !GOVERN_DEFERS_WITHOUT_TIME.includes(reason as (typeof GOVERN_DEFERS_WITHOUT_TIME)[number])
    ) {
      throw new Error(`decide(): govern:${reason} may not carry a null nextEligibleAt (invariant I4)`);
    }
    return {
      decisionId,
      at: now,
      seatId: seat.seatId,
      actionType,
      ourActionId,
      mode,
      verdict,
      reason,
      nextEligibleAt,
      flags,
      slotIndex,
      cost,
      snapshot: { ...snapshot, dryRun: control.dryRun },
    };
  };

  const halt = (reason: GovernStop): Decision =>
    finish("halt", reason, null, [], null, emptySnapshot(input));

  const defer = (nextEligibleAt: number | null, reason: GovernStop): Decision =>
    finish("defer", reason, nextEligibleAt, [], null, emptySnapshot(input));

  // ---- Group 1: kill switches and seat state. Final and free. ----
  if (seat.state === "retired" || seat.state === "provisioning") {
    return halt("govern:seat_not_live");
  }

  if (isReadAction(actionType)) {
    // Reads keep running under a pause and under a halt (PRD §2.4): jump
    // straight to group 5's poll cooldown, never touching control, the
    // clock, the budget, the plan or group 6's commit lock. This is what
    // invariant I10 asks a test to prove with a throwing `plan.slots` getter.
    const cd = input.health.pollCooldownUntil;
    if (cd !== null && cd > now) {
      return defer(cd, "govern:poll_cooldown");
    }
    return finish("allow", null, null, [], null, emptySnapshot(input));
  }

  if (control.globalPaused) return halt("govern:kill_switch_global");
  if (control.seatPaused) return halt("govern:kill_switch_seat");
  if (seat.state === "halted") return halt("govern:seat_halted");
  if (seat.state === "paused") return defer(null, "govern:seat_paused");

  // From here down this is a write action with plan and recipient both set
  // (entry validation above proved it).
  const plan = input.plan as DayPlan;
  const recipient = input.recipient as NonNullable<GovernorInput["recipient"]>;

  // ---- Group 2: the clock. Cheap, and it sets a real next-eligible instant. ----
  const seatLocalDate = seatDayKey(now, seat.timezone, seat.sanity);

  // Group 2's own next-open: walking forward from `now` itself is correct
  // here because today has already disqualified itself by the time any of
  // these three call it (holiday, inactive weekday, or an empty/closed
  // intersection) — the walk naturally lands on the next day that opens.
  const nextOpenFromNow = () =>
    nextOpenAfter({ seat, recipientZone: recipient.zone, campaignWindow: recipient.campaignWindow, at: now });

  if (seat.holidays.includes(seatLocalDate)) {
    return defer(nextOpenFromNow(), "govern:holiday");
  }
  if (!seat.activeDays.includes(weekdayOf(seatLocalDate))) {
    return defer(nextOpenFromNow(), "govern:not_a_send_day");
  }

  // Computed live for THIS recipient and THIS seat-local date — NOT the
  // plan's own window, because the plan is drawn per seat-day while the
  // window is per enrollment (unit brief). intersectWindows also re-checks
  // holiday/activeDays internally; harmless, since the two checks above
  // already proved both true by the time this runs.
  const intervals = intersectWindows({
    seatZone: seat.timezone,
    seatLocalDate,
    seatSanity: seat.sanity,
    seatActiveDays: seat.activeDays,
    seatHolidays: seat.holidays,
    recipientZone: recipient.zone,
    campaignWindow: recipient.campaignWindow,
  });

  if (intervals.length === 0) {
    // Legal to be null here, and only here among these three (plus the two
    // budget-adjacent no-time reasons already in GOVERN_DEFERS_WITHOUT_TIME):
    // a genuinely dead cohort has zero usable hours on any day, and §7.5
    // routes that to Luka as a decision rather than a silent hold.
    return defer(nextOpenFromNow(), "govern:no_window_today");
  }

  if (!isOpenAt(now, intervals)) {
    const laterToday = intervals
      .filter((iv) => iv.openMs > now)
      .sort((a, b) => a.openMs - b.openMs)[0];
    const nextAt = laterToday
      ? laterToday.openMs
      : nextSeatDayOpen(seat, recipient.zone, recipient.campaignWindow, now);
    return defer(nextAt, "govern:outside_business_hours");
  }

  // ---- Groups 3-5, first pass. ----
  const first = runBudgetHealthRhythm(
    seat,
    actionType,
    now,
    cost,
    plan,
    input.windows,
    input.totals,
    recipient.zone,
    recipient.campaignWindow,
    recipient.tzSource,
    input.health,
  );

  if (first.kind === "stop") {
    return finish(first.verdict, first.reason, first.nextEligibleAt, first.flags, null, first.snapshot);
  }

  if (mode === "peek") {
    return finish(
      "allow",
      null,
      null,
      first.flags,
      first.slot?.index ?? null,
      first.snapshot,
    );
  }

  // ---- Group 6: the commit. Reserve mode only. ----
  //
  // CONTRACT (see the module comment): a pure re-run of groups 3-5 against
  // the SAME arguments is idempotent by construction and cannot, on its
  // own, catch anything the first pass missed. The staleness protection
  // this group exists for comes from the caller — WPU4's tick mutation —
  // calling `reserveDecision` with FRESHLY READ arguments: a fresh `now`,
  // fresh window rows, a fresh control read, taken inside the same
  // transaction that will write the reservation. governor.test.ts proves
  // the contract the way it can be proven from inside this package: a
  // `peek` that allows, then a `reserveDecision` call at a LATER `now` with
  // one more row in `windows`, defers — two separate calls to this
  // exported function, not two internal re-runs of one call.
  if (input.seatAttemptInFlight) {
    return defer(now + SEAT_LOCK_RETRY_MS, "govern:seat_locked");
  }

  const second = runBudgetHealthRhythm(
    seat,
    actionType,
    now,
    cost,
    plan,
    input.windows,
    input.totals,
    recipient.zone,
    recipient.campaignWindow,
    recipient.tzSource,
    input.health,
  );

  if (second.kind === "stop") {
    return finish(second.verdict, second.reason, second.nextEligibleAt, second.flags, null, second.snapshot);
  }

  return finish("allow", null, null, second.flags, second.slot?.index ?? null, second.snapshot);
}

/** Read-only, takes no write path. For planning, dashboards and dry runs. */
export function peek(input: Omit<GovernorInput, "mode">): Decision {
  return decide({ ...input, mode: "peek" });
}

/** Runs inside WPU4's tick mutation and, on `allow`, is the caller's cue to
 * write the `reserved` row and consume the slot in the SAME transaction as
 * this call's own arguments were read. Nothing else may reserve. */
export function reserveDecision(input: Omit<GovernorInput, "mode">): Decision {
  return decide({ ...input, mode: "reserve" });
}
