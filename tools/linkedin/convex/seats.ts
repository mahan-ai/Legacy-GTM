// seats.ts — the seat lifecycle library (WPU7 unit U1).
//
// HARD RULE: this file registers NO Convex functions. It is a pure + ctx-
// helper library, exactly like governor.ts / pacing.ts / errors.ts /
// timezones.ts. `convex/_generated/api.d.ts` is committed, does not list a
// `seats` module, and is outside this package's files_allowed — so an
// `internal.seats.*` reference would fail `tsc`. Every Convex verb for
// WPU7 (control:halt, control:release, control:status, ...) lives in
// control.ts (U2), which imports from here. IMPORT DIRECTION IS ONE-WAY:
// this file MUST NOT import control.ts.
//
// ---------------------------------------------------------------------------
// The two axes, and why conflating them is a real bug.
// ---------------------------------------------------------------------------
// A seat carries two independent state machines (PRD §4.3; note 01; note 02
// §e.1):
//   - `unipileStatus` (axis 1) mirrors what Unipile reports about the
//     LinkedIn connection itself: running / errored / disconnected /
//     degraded / partial / paused (paused here means OUR Unipile
//     subscription lapsed — "not a LinkedIn signal at all").
//   - `governState` (axis 2) is OURS: whether we are willing to let this
//     seat write. provisioning / ramping / active / paused / halted /
//     retired.
// A seat can be `running` on Unipile and `halted` for us AT THE SAME TIME —
// note 01's `halted_by_governor` describes exactly this: our own pacer or
// checkpoint handler stopped the seat for a safety reason independent of
// what Unipile reports. applyUnipileStatus proves this is possible by
// construction: a status flip to "running" never lifts a halt (I5, sticky).
//
// S35: `connecting` and `needs_checkpoint` are axis-1 rows with nowhere to
// live — neither six-value union has a seventh member for them. They fold
// onto axis 2 instead: a connecting seat is `governState: "provisioning"`
// carrying `connectPhase` (`auth_link_sent` | `needs_checkpoint`),
// `checkpointType` and `connectIntentExpiresAt`. The state count stays at
// six on both axes.
//
// ---------------------------------------------------------------------------
// §4.6 Health reads, verbatim, and what they do not tell us.
// ---------------------------------------------------------------------------
// | Signal                     | Endpoint                                                          |
// |-----------------------------|-------------------------------------------------------------------|
// | Connection health           | GET /v2/accounts/{account_id}                                     |
// | Bulk health across seats    | GET /v2/accounts/                                                  |
// | Pending invitation count    | GET /v2/{account_id}/users/me/relation-requests?type=sent — THE   |
// |                             | FIELD TO ALARM ON (`total_count`)                                  |
// | Connection count            | GET /v2/{account_id}/users/me/relations                           |
// | SSI                         | No dedicated endpoint. Only the raw escape hatch                  |
// |                             | (`POST /v2/{account_id}/linkedin/` with a `sales-api/salesApiSsi`  |
// |                             | request_url) — unparsed, NOT a stable documented field             |
// | Restriction, pushed         | `account.locked` / `account.unlocked` webhooks                    |
// | Restriction, pulled         | `is_locked` on the Account object — boolean only, NO reason code   |
// All of the above are read-only; none costs a write (note 01 §5). The
// honest limit, stated plainly rather than avoided: NOTHING ANYWHERE
// reports LinkedIn's own restriction level, warning count or trust score.
//
// ---------------------------------------------------------------------------
// Connection method, the cookie path, and the UAE proxy pin.
// ---------------------------------------------------------------------------
// The throwaway canary seat connects via Hosted Auth (PRD §4.1): Unipile
// hosts the login page and our backend never sees a password. A daily-
// driver seat's cookie method is DOCUMENTED BUT NOT WIRED (D3) until one
// exists — `beginConnect` refuses `method: "cookie"` unconditionally with
// `seat:cookie_path_not_wired`. The reason cookie auth is the eventual
// target for a daily driver: credentials-based Custom Auth CREATES a
// second, LinkedIn-visible session (it shows up under "Where you're signed
// in" and the human can end it, which disconnects the engine); cookie-based
// Custom Auth reuses the human's own session and creates no new one at all
// (note 01 §1.1, §2.2). That is the whole reason the two-live-session risk
// this file's connect gate cares about is smaller on cookies than on
// credentials — a distinction that matters once the cookie path is wired,
// not before.
//
// PROXY_COUNTRY is pinned to "ae" on EVERY seat, never inferred from the
// connecting IP, because both seat owners are physically in the UAE
// (decisions.md 2026-09-17 18:35, batch 4). Pinning rather than inferring
// is what lets `completeConnect` catch a misconfigured egress with
// `seat:proxy_country_mismatch` instead of silently trusting whatever
// Unipile auto-detected.
//
// ---------------------------------------------------------------------------
// Reads continue while paused and halted; only writes stop.
// ---------------------------------------------------------------------------
// `applyUnipileStatus` is a RECORD, not a cause — it must work while a seat
// is paused and while it is halted, because reconciliation is not outreach
// (PRD §2.4). This file never reads a `control` row anywhere: nothing in it
// CAUSES an effect (every function here either observes state or moves a
// seat's own lifecycle fields), so nothing in it needs the kill switch.
// `control.ts` (U2) is the one file that gates causing an effect, and it
// calls into this file's ctx helpers to do so.
//
// ---------------------------------------------------------------------------
// The seven §4.7 alerts, and their latency targets.
// ---------------------------------------------------------------------------
// | Alert                              | Latency target              |
// |-------------------------------------|------------------------------|
// | alert:seat_disconnected             | within minutes              |
// | alert:seat_errored_proxy            | same business day           |
// | alert:seat_locked                   | immediate                   |
// | alert:checkpoint_outside_connect    | immediate, 5-minute clock   |
// | alert:send_halt_signal              | immediate                   |
// | alert:pending_invites_250           | same business day           |
// | alert:halt_unattended               | daily digest until cleared  |
// Three more (SEAT_ALERTS_EXTRA) are NOT part of that closed seven:
// accept-rate-floor (§9.4), dormancy-day-3 (second-pass G3) and the
// api/inactive_subscription billing line. `evaluateSeatAlerts` emits all
// ten from one deterministic, sorted pass over a seat document.
//
// A checkpoint is NEVER solved automatically anywhere in this file, and it
// exposes no solve-checkpoint function and no call to
// `POST /accounts/checkpoint` (mentioned here only as prose, never as code)
// — the TOTP / Infinite-Login auto-reconnect path is not built (D4: the
// throwaway seat's own credentials-based path only, never a daily driver).
//
// ---------------------------------------------------------------------------
// The sequential provider handoff (review F13, round two F8).
// ---------------------------------------------------------------------------
// A real (daily-driver) seat's migration off its old vendor is FOUR ordered
// steps, spelled out again at `beginConnect`'s definition: pause the old
// vendor's campaigns and confirm 72 hours quiet; DISCONNECT THE OLD
// VENDOR'S ACCOUNT CONNECTION (not merely its campaigns — round two F8's
// whole point is that a paused campaign is not evidence of a terminated
// session); the seat owner ends stray sessions from LinkedIn's own "Where
// you're signed in" page and RECORDS WHETHER THE VENDOR'S SESSION APPEARED
// THERE AT ALL; only then does Unipile connect. When session termination
// cannot be established, `beginConnect` still proceeds but stamps the
// `one_session_unproven` limitation rather than letting the report claim
// the one-live-session invariant unconditionally holds. No restriction-
// provoking experiment is required to graduate any seat state (review
// F13).

import type { MutationCtx, QueryCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";
import { localDateKey, assertIanaZone } from "./timezones";
import { PENDING_ALARM, PENDING_STOP, INVITE_DAY_CEILING, ACCEPT_WINDOW_DAYS, DAY_MS, acceptRate } from "./pacing";
import type { InvitationRow } from "./pacing";
import type { UnipileErrorCode } from "./errors";
import { seatPresenceOf } from "./unipile";
import type { SeatPresence, UnipileAccount, UnipileResult } from "./unipile";
import type { SeatStop } from "./reasons";

// Referenced only for documentation: the governor's own hard stop (350,
// distinct from this file's 250 alarm) lives entirely in governor.ts /
// pacing.ts territory, never enforced here.
void PENDING_STOP;

// ---------------------------------------------------------------------------
// A. Constants
// ---------------------------------------------------------------------------

/** The expected proxy country of a seat that carries no setting of its own
 * (every seat registered before 2026-10-08, when both owners were in the
 * UAE). Since 2026-10-08 the expected country is PER SEAT
 * (`seats.expectedProxyCountry`, `expectedProxyCountryOf`): Luka is in the
 * UK for now (luka-main "gb") and Mahan's main account keeps its French
 * proxy (mahan-main "fr"). */
export const PROXY_COUNTRY = "ae";
/** The engine pause a seat takes when its own health read shows Unipile's
 * proxy egressing anywhere but that seat's expected country (2026-10-08).
 * Unipile moved the throwaway's automatic proxy from AE to FR silently
 * between 09-18 and 09-24 (its automatic proxy may fall back to another
 * country when none is available in the requested one), so the country is
 * checked on every hourly health read, not only at registration. The
 * `unipile:` prefix makes it an engine pause: `applyUnipileStatus` lifts it
 * by itself on the first read that shows the expected country again, and
 * never lifts an operator pause. */
export const PROXY_MISMATCH_PAUSE = "unipile:proxy_country_mismatch";
/** note 01 §1.2: the Hosted Auth / Custom Auth checkpoint intent lasts 5
 * minutes before a 408, then a 400 once it self-destructs. */
export const CONNECT_INTENT_TTL_MS = 5 * 60_000;
export const FIVE_DAYS_MS = 5 * 86_400_000;
/** second-pass G3: the Slack line fires again at day 3, naming the day-5
 * reset before it happens, so a ramp reset is never discovered from the
 * cap. */
export const DORMANCY_WARN_MS = 3 * 86_400_000;
/** §4.7's hourly backstop: "do not rely on the webhook alone". */
export const HEALTH_READ_MAX_AGE_MS = 60 * 60_000;
/** decisions.md batch 3: Mahan is paged for the throwaway seat, Luka is the
 * escalation after 24 hours. */
export const HALT_ESCALATION_MS = 24 * 60 * 60_000;
/** The old vendor's campaigns must be paused and confirmed quiet for this
 * long before a daily-driver seat may connect (round two F8). */
export const HANDOFF_QUIET_MS = 72 * 60 * 60_000;
/** The one control-table scope namespace this file owns. seatIds never
 * contain a colon, so this namespace can never collide with a bare-seatId
 * or `global` scope (control.ts's `upsertControlRow` owns those). */
export const HANDOFF_SCOPE_PREFIX = "handoff:";
export const HEALTHY_UNIPILE_STATUSES = ["running"] as const;

// PRD §4.3's seven triggers plus §9.5's two-seat rule.
export const HALT_REASONS = [
  "halt:accept_rate_floor",
  "halt:account_restricted",
  "halt:cannot_resend_yet",
  "halt:checkpoint",
  "halt:rate_limit_repeated",
  "halt:reconcile_overshoot",
  "halt:two_seat_incident",
  "halt:unipile_status",
] as const;

export const CHECKPOINT_TYPES = [
  "2FA",
  "CAPTCHA",
  "IN_APP_VALIDATION",
  "OTP",
  "PHONE_REGISTER",
] as const;

export const CONNECT_REFUSALS = [
  "seat:already_connected",
  "seat:cookie_path_not_wired",
  "seat:first_read_failed",
  "seat:handoff_attestation_missing",
  "seat:locked",
  "seat:not_provisioning",
  "seat:old_provider_not_quiet_72h",
  "seat:old_provider_still_connected",
  "seat:proxy_country_mismatch",
  "seat:seat_retired",
  "seat:sessions_not_checked",
] as const;

// EXACTLY PRD §4.7's seven rows, in order: disconnected webhook; errored
// reason proxy; is_locked/account_restricted; any checkpoint beyond
// 2FA/OTP outside the initial connect flow; 422 or repeated 429 provider
// on sends; pending total_count crosses 250; halted longer than the
// cool-down with no human action.
export const SEAT_ALERTS = [
  "alert:checkpoint_outside_connect",
  "alert:halt_unattended",
  "alert:pending_invites_250",
  "alert:seat_disconnected",
  "alert:seat_errored_proxy",
  "alert:seat_locked",
  "alert:send_halt_signal",
] as const;

// NOT §4.7's seven — §9.4's accept-rate text, second-pass G3's day-3 line,
// and the api/inactive_subscription billing line. Comment must say so.
// 2026-10-08 adds a fourth: a sending seat held because Unipile's proxy is
// not in the UAE (PROXY_MISMATCH_PAUSE).
export const SEAT_ALERTS_EXTRA = [
  "alert:accept_rate_floor",
  "alert:dormancy_day3",
  "alert:proxy_country_mismatch",
  "alert:subscription_inactive",
] as const;

// the subset of schema.ts's enrollments.state that abandonAttempt /
// resolveEnrollment (control.ts, U2) may write.
export const TERMINAL_ENROLLMENT_OUTCOMES = [
  "completed_no_reply",
  "never_sent",
  "unreachable",
  "unsubscribed",
  "withdrawn",
] as const;

export type GovernState = "provisioning" | "ramping" | "active" | "paused" | "halted" | "retired";

/** PRD §4.3 axis 2, the governor lifecycle table, exactly, PLUS the edges
 * PRD §4.4 requires that the original table omitted (review findings 1/2,
 * plus the round-two F8 rollback direction and the engine-pause reconnect
 * route found in a later pass):
 *   - `provisioning -> halted`: a seat can be locked, restricted, or hit a
 *     CAPTCHA/checkpoint halt (checkpointAction's `halt: true` case) WHILE
 *     it is still provisioning (link-time, before its first successful
 *     read) — §4.5's LINK-TIME hard stop and §4.3 halt trigger 1 both fire
 *     exactly here. Without this edge `applyHalt`/`applyCheckpoint` throw
 *     for every seat still mid-connect and the halt is never recorded.
 *   - `halted -> provisioning`: PRD §4.4's row `disconnected -> connecting
 *     (reconnect)` and its 02:00-disconnect runbook both drive a halted
 *     seat back through `beginConnect` (Hosted Auth is human-only, PRD
 *     §4.4) — the only way OUT of `halted` otherwise on this table is
 *     `release`'s own edge into `ramping`. Without this edge a halted seat
 *     can never be reconnected through the only verb WPU7 exposes for it.
 *     `beginConnect` treats this edge as itself clearing the halt (a named
 *     human, `by`/`note`, is the caller of `control:connectSeat`, which is
 *     this table's only path in) — it is not a second, silent way to lift
 *     a kill switch.
 *   - `ramping -> provisioning` and `active -> provisioning`: `rollbackHandoff`
 *     is round-two F8's REVERSE sequence — disconnect Unipile on a seat that
 *     just finished (or is mid-) a live handoff, then reconnect the old
 *     vendor. That seat is `ramping` or `active` by definition; without
 *     these edges the rollback itself throws and the operator is left with
 *     Unipile still connected and no recorded rollback. `evaluateConnect`
 *     is what stops these two edges from becoming a silent bypass of the
 *     sequential-handoff gate: it refuses `beginConnect` outright for any
 *     ramping/active seat (`seat:already_connected`), so this mechanical
 *     edge is reachable only through `rollbackHandoff`, never through a
 *     fresh connect attempt on a seat that never actually disconnected.
 *   - `paused -> provisioning`: the ONLY caller that ever sets governState
 *     `"paused"` is `applyUnipileStatus`'s own engine branch (errored /
 *     degraded / partial / inactive_subscription — `seatPause` mirrors the
 *     operator kill switch onto `seats.paused`/`pauseReason` and never
 *     touches this axis at all). A Hosted Auth reconnect is the only human
 *     recovery action for an errored Unipile connection, so an
 *     engine-paused seat needs a door back into `provisioning` exactly like
 *     a halted one does — without this edge `beginConnect` crashes instead
 *     of reconnecting it, and there is no other route out at all. */
export const GOVERN_TRANSITIONS: Readonly<Record<GovernState, readonly GovernState[]>> = {
  provisioning: ["ramping", "retired", "halted"],
  ramping: ["active", "paused", "halted", "retired", "provisioning"], // provisioning: rollbackHandoff only (round two F8)
  active: ["ramping", "paused", "halted", "retired", "provisioning"], // ramping is the dormancy/ramp reset; provisioning: rollbackHandoff only (round two F8)
  paused: ["ramping", "active", "halted", "retired", "provisioning"], // provisioning: beginConnect's engine-pause reconnect route
  halted: ["ramping", "provisioning"], // human release (ramping) OR human reconnect via beginConnect (provisioning)
  retired: [], // never left
};

// ---------------------------------------------------------------------------
// B. Types
// ---------------------------------------------------------------------------

/** Unipile's own six-value account-status union (schema.ts's `seats.unipileStatus`).
 * Includes "paused", the Unipile SUBSCRIPTION state — NOT the governor's own
 * `paused`, which is `GovernState`'s member above. */
export type UnipileStatus = "running" | "errored" | "disconnected" | "degraded" | "partial" | "paused";

export type HaltReason = (typeof HALT_REASONS)[number];
export type CheckpointType = (typeof CHECKPOINT_TYPES)[number];
export type ConnectRefusal = (typeof CONNECT_REFUSALS)[number];
export type SeatAlertId = (typeof SEAT_ALERTS)[number] | (typeof SEAT_ALERTS_EXTRA)[number];
export type TerminalEnrollmentOutcome = (typeof TERMINAL_ENROLLMENT_OUTCOMES)[number];

/** S35: the two axis-1 rows with no member of their own. */
export type ConnectPhase = "auth_link_sent" | "needs_checkpoint";
export type ConnectMethod = "hosted_auth" | "cookie";
export type SeatKind = "throwaway" | "daily_driver";

/** applyRampReset's closed cause list. "first_connect" is this unit's own
 * addition (completeConnect: PRD §4.3 leaves `provisioning` only when
 * Unipile status reaches `running` AND a first successful read lands —
 * that landing is semantically distinct from a human `release`). */
export type RampResetCause = "release" | "pause_over_5_days" | "dormant_over_5_days" | "first_connect";

export type SeatAlert = {
  id: SeatAlertId;
  severity: "page" | "notify" | "escalate";
  seatId: string;
  detail: string;
  latency: "immediate" | "minutes" | "same_business_day" | "daily_digest";
};

export type HandoffAttestation = {
  oldProvider: string;
  accountConnected: boolean;
  campaignsPausedAt: number | null;
  quietConfirmedAt: number | null;
  accountDisconnectedAt: number | null;
  sessionsCheckedAt: number | null;
  vendorSessionAppeared: "yes" | "no" | "unknown";
};

export type HandoffRecord = HandoffAttestation & {
  scope: string;
  by: string;
  at: number;
  limitation: "one_session_unproven" | null;
  note: string;
};

export type SeatReportRow = {
  seatId: string;
  owner: string;
  connectMethod: ConnectMethod;
  reconnect: "human_only";
  cookieRetryLadderApplies: boolean;
  unipileStatus: UnipileStatus;
  governState: GovernState;
  rampStage: number;
  rampStageStartedOn: string;
  proxyCountry: string;
  daysSinceLastWrite: number | null;
  dormancyWarnAtDay3: boolean;
  dormancyResetAtDay5: boolean;
  pendingInvites: number;
  acceptRate30d: number;
  acceptDenominator30d: number;
  haltedAt: number | null;
  haltedReason: string | null;
  releasedBy: string | null;
  blockedOnAttempt: string | null;
  handoff: { recorded: boolean; limitation: "one_session_unproven" | null; oldProvider: string | null };
  alerts: SeatAlert[];
  notes: readonly string[];
};

// ---------------------------------------------------------------------------
// C. Pure functions — no ctx, no Date.now(), no fetch.
// ---------------------------------------------------------------------------

/** Table lookup against GOVERN_TRANSITIONS. `from === to` is always allowed
 * — an idempotent re-assertion of the seat's current state, which is what
 * lets beginConnect and rollbackHandoff call setGovernState "provisioning"
 * on a seat that is already provisioning without that being a special case
 * the caller has to detect first. */
export function isAllowedTransition(from: GovernState, to: GovernState): boolean {
  if (from === to) return true;
  return GOVERN_TRANSITIONS[from].includes(to);
}

/** errors.ts's UnipileErrorCode -> this file's HaltReason. EVERY code not
 * listed below returns null — in particular all six `api/*` gateway codes
 * (api_auth_error, account_mismatch, provider_permissions,
 * unipile_not_found, insufficient_credits, conflict) return null, because
 * errors.ts's own round-two comment establishes that a Unipile-gateway /
 * credentials / billing problem is an integration fault, never a per-seat
 * halt — halting every seat over one expired API key or lapsed invoice
 * would be actively harmful and contributes nothing to LinkedIn account
 * safety. */
export function haltReasonForErrorCode(code: string): HaltReason | null {
  const c = code as UnipileErrorCode;
  switch (c) {
    case "checkpoint":
      return "halt:checkpoint";
    case "account_restricted":
      return "halt:account_restricted";
    case "unprocessable_entity":
      return "halt:cannot_resend_yet";
    case "rate_limit_provider":
      return "halt:rate_limit_repeated";
    case "auth_expired":
    case "invalid_account":
      return "halt:unipile_status";
    default:
      return null;
  }
}

const CHECKPOINT_NOTE =
  "A checkpoint is NEVER solved automatically by this engine, and the TOTP / " +
  "Infinite-Login auto-reconnect path is not built (D4: the throwaway seat's " +
  "own credentials-based path only, never a daily driver). A human solves it " +
  "by hand.";

/** PRD §4.5's checkpoint-to-action table, folded through source. */
export function checkpointAction(
  type: CheckpointType,
  source: "connect" | "ongoing",
): { halt: boolean; phase: ConnectPhase | null; alert: SeatAlertId | null; automaticSolve: false; note: string } {
  if (source === "ongoing") {
    // Every checkpoint type, mid-session, halts and pages — §4.7 row 4 is
    // scoped to exactly this: "outside the initial connect flow".
    return { halt: true, phase: null, alert: "alert:checkpoint_outside_connect", automaticSolve: false, note: CHECKPOINT_NOTE };
  }
  if (type === "CAPTCHA") {
    // §4.7 row 4's alert is scoped to checkpoints OUTSIDE the connect flow.
    // A connect-time CAPTCHA is already visible to the human who is inside
    // the wizard right now, so no alert id fires here — the halt itself
    // (and the wizard's own screen) is the signal. No automatic solve
    // exists in Unipile's docs for CAPTCHA at any point.
    return { halt: true, phase: "needs_checkpoint", alert: null, automaticSolve: false, note: CHECKPOINT_NOTE };
  }
  // 2FA / OTP / IN_APP_VALIDATION / PHONE_REGISTER at connect: the seat is
  // `provisioning`, which already forbids writes, and the human solves it
  // by hand inside the 5-minute intent (applyCheckpoint / beginConnect).
  return { halt: false, phase: "needs_checkpoint", alert: null, automaticSolve: false, note: CHECKPOINT_NOTE };
}

/** PRD §4.3's axis-1-to-axis-2 table. `isLocked` takes precedence over
 * everything, whatever `status` says. */
export function statusEffect(
  status: UnipileStatus,
  isLocked: boolean,
): { halt: HaltReason | null; pause: string | null; alert: SeatAlertId | null; mayAutoRecover: boolean } {
  if (isLocked) {
    return { halt: "halt:account_restricted", pause: null, alert: "alert:seat_locked", mayAutoRecover: false };
  }
  switch (status) {
    case "running":
      return { halt: null, pause: null, alert: null, mayAutoRecover: true };
    case "disconnected":
      // LinkedIn revoked the session. I14: nothing on the halt list ever
      // retries. Hosted Auth reconnect is human-only (beginConnect).
      return { halt: "halt:unipile_status", pause: null, alert: "alert:seat_disconnected", mayAutoRecover: false };
    case "errored":
      // Unipile auto-retries errored -> running on its own (note 01 §1.5);
      // this is NOT a sticky halt, just a pause while it clears.
      return { halt: null, pause: "unipile:errored", alert: "alert:seat_errored_proxy", mayAutoRecover: true };
    case "degraded":
    case "partial":
      return { halt: null, pause: "unipile:products_degraded", alert: "alert:seat_errored_proxy", mayAutoRecover: true };
    case "paused":
      // NOT a halt, and NOT a LinkedIn signal at all (PRD §4.3 axis 1):
      // this is OUR Unipile subscription lapsing. errors.ts's round-two
      // correction is explicit that halting every seat over a lapsed
      // invoice is actively harmful. OPEN ISSUE: PRD §4.3 halt trigger 1's
      // literal wording ("Unipile account status reports anything other
      // than the healthy set") says otherwise — see this unit's open
      // issues.
      return { halt: null, pause: "unipile:inactive_subscription", alert: "alert:subscription_inactive", mayAutoRecover: true };
    default: {
      const exhaustive: never = status;
      throw new Error(`statusEffect: unknown unipileStatus ${String(exhaustive)}`);
    }
  }
}

/** null when the seat has never completed a write — no dormancy evidence
 * exists yet (mirrors control.ts's existing seatResume comment). */
export function daysSinceLastWrite(lastWriteAt: number | undefined, now: number): number | null {
  if (lastWriteAt === undefined) return null;
  return Math.floor((now - lastWriteAt) / 86_400_000);
}

/** warn at day 3 (second-pass G3's Slack line); reset only past day 5 AND
 * only for a seat that is currently `active` — never a halted, paused,
 * provisioning, retired or already-ramping seat (PRD: "a seat with no
 * writes for more than 5 days moves from active to ramping stage 1 at
 * plan-draw time"). */
export function dormancyVerdict(
  seat: Pick<Doc<"seats">, "governState" | "lastWriteAt">,
  now: number,
): { days: number | null; warn: boolean; reset: boolean } {
  const days = daysSinceLastWrite(seat.lastWriteAt, now);
  if (days === null) return { days: null, warn: false, reset: false };
  // Review finding 6: `reset` must fire on the SAME boundary as
  // control.seatResume's own 5-day test (`now - lastWriteAt > FIVE_DAYS_MS`)
  // — comparing the FLOORED day count with `> 5` fires a whole day late
  // (day 6, not day 5), disagreeing with the raw-ms comparison seatResume
  // already uses for the identical rule. Compare the same raw ms delta
  // against the same FIVE_DAYS_MS constant here, and keep `days` (floored)
  // for display/warn only.
  const elapsedMs = now - (seat.lastWriteAt as number);
  return { days, warn: days >= 3, reset: elapsedMs > FIVE_DAYS_MS && seat.governState === "active" };
}

const ALERT_META: Readonly<Record<SeatAlertId, Pick<SeatAlert, "severity" | "latency">>> = {
  "alert:seat_disconnected": { severity: "page", latency: "minutes" },
  "alert:seat_errored_proxy": { severity: "notify", latency: "same_business_day" },
  "alert:seat_locked": { severity: "page", latency: "immediate" },
  "alert:checkpoint_outside_connect": { severity: "page", latency: "immediate" },
  "alert:send_halt_signal": { severity: "page", latency: "immediate" },
  "alert:pending_invites_250": { severity: "notify", latency: "same_business_day" },
  "alert:halt_unattended": { severity: "escalate", latency: "daily_digest" },
  "alert:accept_rate_floor": { severity: "notify", latency: "same_business_day" },
  "alert:dormancy_day3": { severity: "notify", latency: "same_business_day" },
  "alert:proxy_country_mismatch": { severity: "page", latency: "immediate" },
  "alert:subscription_inactive": { severity: "notify", latency: "same_business_day" },
};

function makeAlert(id: SeatAlertId, seatId: string, detail: string): SeatAlert {
  return { id, seatId, detail, ...ALERT_META[id] };
}

/** Deterministic, sorted by id. The ten SEAT_ALERTS + SEAT_ALERTS_EXTRA
 * ids, evaluated fresh from the seat document every time — never cached,
 * never incremental. */
export function evaluateSeatAlerts(seat: Doc<"seats">, now: number): SeatAlert[] {
  const alerts: SeatAlert[] = [];

  const eff = statusEffect(seat.unipileStatus, seat.isLocked);
  if (eff.alert !== null) {
    alerts.push(makeAlert(eff.alert, seat.seatId, `unipileStatus=${seat.unipileStatus} isLocked=${String(seat.isLocked)}`));
  }

  if (seat.pendingInvites >= PENDING_ALARM) {
    alerts.push(makeAlert("alert:pending_invites_250", seat.seatId, `pendingInvites=${seat.pendingInvites}`));
  }

  if (
    seat.governState === "halted" &&
    seat.haltedAt !== undefined &&
    now - seat.haltedAt > HALT_ESCALATION_MS &&
    // Review finding 4: compare against the CURRENT haltedAt, never just
    // test releasedAt for absence. applyRelease sets releasedAt and
    // applyHalt never clears it, so an absence check reads as "never
    // released" only until the seat's FIRST release ever, then stays true
    // forever — PRD §4.7 row 7 must escalate every unattended halt, not
    // only a seat's first one. A releasedAt from BEFORE this halt began
    // (or no release at all) means the current halt is still unattended.
    (seat.releasedAt === undefined || seat.releasedAt < seat.haltedAt)
  ) {
    alerts.push(makeAlert("alert:halt_unattended", seat.seatId, `haltedAt=${seat.haltedAt}`));
  }

  const dv = dormancyVerdict(seat, now);
  if (dv.warn) {
    alerts.push(makeAlert("alert:dormancy_day3", seat.seatId, `daysSinceLastWrite=${dv.days}`));
  }

  // Both sending states (2026-10-08): with the ramp retired, a ramping seat
  // sends at the planner's pace and is gated like an active one.
  if (
    (seat.governState === "active" || seat.governState === "ramping") &&
    seat.acceptDenominator30d >= 30 &&
    seat.acceptRate30d < 0.2
  ) {
    alerts.push(makeAlert("alert:accept_rate_floor", seat.seatId, `acceptRate30d=${seat.acceptRate30d}`));
  }

  if (seat.governState === "paused" && seat.pauseReason === PROXY_MISMATCH_PAUSE) {
    alerts.push(
      makeAlert("alert:proxy_country_mismatch", seat.seatId, `proxyCountry=${seat.proxyCountry} expected=${expectedProxyCountryOf(seat)}`),
    );
  }

  if (seat.governState === "halted" && seat.haltedReason === "halt:checkpoint") {
    alerts.push(makeAlert("alert:checkpoint_outside_connect", seat.seatId, "haltedReason=halt:checkpoint"));
  }

  if (seat.haltedReason === "halt:cannot_resend_yet" || seat.haltedReason === "halt:rate_limit_repeated") {
    alerts.push(makeAlert("alert:send_halt_signal", seat.seatId, `haltedReason=${seat.haltedReason}`));
  }

  alerts.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return alerts;
}

function sanitizeHandoffField(s: string): string {
  return s.replace(/[|=\r\n]/g, "");
}

/** A single-line, pipe-delimited, round-trippable grammar for the
 * `control` row's `reason` field. `by`/`at`/`scope` are NOT encoded here —
 * they live directly on the control row (`engagedBy`/`engagedAt`/`scope`)
 * and decodeHandoff reads them from there. */
export function encodeHandoff(rec: HandoffRecord): string {
  const ms = (n: number | null): string => (n === null ? "-" : String(n));
  const fields = [
    "handoff",
    `old=${sanitizeHandoffField(rec.oldProvider)}`,
    `accountConnected=${rec.accountConnected ? "1" : "0"}`,
    `campaignsPausedAt=${ms(rec.campaignsPausedAt)}`,
    `quietConfirmedAt=${ms(rec.quietConfirmedAt)}`,
    `accountDisconnectedAt=${ms(rec.accountDisconnectedAt)}`,
    `sessionsCheckedAt=${ms(rec.sessionsCheckedAt)}`,
    `vendorSessionAppeared=${rec.vendorSessionAppeared}`,
    `limitation=${rec.limitation ?? "none"}`,
    `note=${sanitizeHandoffField(rec.note).slice(0, 200)}`,
  ];
  return fields.join("|").slice(0, 1000);
}

/** Returns null on any unparseable row rather than throwing (garbage in,
 * null out — never a crash on a hand-edited or corrupted control row). */
export function decodeHandoff(
  scope: string,
  row: { engagedBy?: string; engagedAt?: number; reason?: string },
): HandoffRecord | null {
  if (row.reason === undefined) return null;
  const parts = row.reason.split("|");
  if (parts.length !== 10 || parts[0] !== "handoff") return null;

  const map: Record<string, string> = {};
  for (let i = 1; i < parts.length; i++) {
    const eq = parts[i].indexOf("=");
    if (eq === -1) return null;
    map[parts[i].slice(0, eq)] = parts[i].slice(eq + 1);
  }
  const requiredKeys = [
    "old",
    "accountConnected",
    "campaignsPausedAt",
    "quietConfirmedAt",
    "accountDisconnectedAt",
    "sessionsCheckedAt",
    "vendorSessionAppeared",
    "limitation",
    "note",
  ];
  for (const k of requiredKeys) {
    if (!(k in map)) return null;
  }

  const parseMsOrNull = (v: string): { ok: boolean; value: number | null } => {
    if (v === "-") return { ok: true, value: null };
    const n = Number(v);
    return Number.isFinite(n) ? { ok: true, value: n } : { ok: false, value: null };
  };
  const campaignsPausedAt = parseMsOrNull(map.campaignsPausedAt);
  const quietConfirmedAt = parseMsOrNull(map.quietConfirmedAt);
  const accountDisconnectedAt = parseMsOrNull(map.accountDisconnectedAt);
  const sessionsCheckedAt = parseMsOrNull(map.sessionsCheckedAt);
  if (!campaignsPausedAt.ok || !quietConfirmedAt.ok || !accountDisconnectedAt.ok || !sessionsCheckedAt.ok) {
    return null;
  }
  if (map.accountConnected !== "0" && map.accountConnected !== "1") return null;
  if (map.vendorSessionAppeared !== "yes" && map.vendorSessionAppeared !== "no" && map.vendorSessionAppeared !== "unknown") {
    return null;
  }
  if (map.limitation !== "none" && map.limitation !== "one_session_unproven") return null;

  return {
    scope,
    by: row.engagedBy ?? "",
    at: row.engagedAt ?? 0,
    oldProvider: map.old,
    accountConnected: map.accountConnected === "1",
    campaignsPausedAt: campaignsPausedAt.value,
    quietConfirmedAt: quietConfirmedAt.value,
    accountDisconnectedAt: accountDisconnectedAt.value,
    sessionsCheckedAt: sessionsCheckedAt.value,
    vendorSessionAppeared: map.vendorSessionAppeared,
    limitation: map.limitation === "none" ? null : "one_session_unproven",
    note: map.note,
  };
}

/** These three strings are asserted character for character by a test
 * (second-pass G3 asks the report itself to say them). */
export const SEAT_REPORT_NOTES: readonly [string, string, string] = [
  "Hosted Auth reconnect is HUMAN-ONLY: no automatic retry of any kind (PRD 4.4; note 01 1.6).",
  "Note 01 1.6's hourly-for-four-hours reconnect ladder is the COOKIE path, which is documented and NOT wired (D3).",
  "Days since last write is printed per seat and a Slack line fires at day 3, because the 5-day dormancy reset silently throws away four weeks of ramp (second pass G3).",
];

export function buildSeatReportRow(seat: Doc<"seats">, handoff: HandoffRecord | null, now: number): SeatReportRow {
  const dv = dormancyVerdict(seat, now);
  return {
    seatId: seat.seatId,
    owner: seat.owner,
    connectMethod: "hosted_auth",
    reconnect: "human_only",
    cookieRetryLadderApplies: false,
    unipileStatus: seat.unipileStatus,
    governState: seat.governState,
    rampStage: seat.rampStage,
    rampStageStartedOn: seat.rampStageStartedOn,
    proxyCountry: seat.proxyCountry,
    daysSinceLastWrite: dv.days,
    dormancyWarnAtDay3: dv.warn,
    dormancyResetAtDay5: dv.reset,
    pendingInvites: seat.pendingInvites,
    acceptRate30d: seat.acceptRate30d,
    acceptDenominator30d: seat.acceptDenominator30d,
    haltedAt: seat.haltedAt ?? null,
    haltedReason: seat.haltedReason ?? null,
    releasedBy: seat.releasedBy ?? null,
    blockedOnAttempt: seat.activeAttemptId ?? null,
    handoff: {
      recorded: handoff !== null,
      limitation: handoff?.limitation ?? null,
      oldProvider: handoff?.oldProvider ?? null,
    },
    alerts: evaluateSeatAlerts(seat, now),
    notes: SEAT_REPORT_NOTES,
  };
}

// ---------------------------------------------------------------------------
// D. ctx helpers over MutationCtx / QueryCtx — NOT Convex functions.
//
// Every one takes its clock as an explicit `at: number` — never
// `Date.now()` inside this file — so the whole file is testable as a loop
// rather than a timer (the governor.ts / pacing.ts house rule). Every
// helper below reads its own seat fresh via `ctx.db.get("seats", seatId)`
// (a single bounded read, never `.collect()`); `setGovernState` is the one
// exception, taking an already-fetched `Doc<"seats">` because every other
// helper here is its sole caller and has already paid for that read once.
// ---------------------------------------------------------------------------

/** The ONLY place in this file that writes `governState`. Throws naming
 * from/to when the move is not on GOVERN_TRANSITIONS. `extra` merges into
 * the same patch so a transition and its bookkeeping commit together. */
export async function setGovernState(
  ctx: MutationCtx,
  seat: Doc<"seats">,
  to: GovernState,
  at: number,
  extra?: Record<string, unknown>,
): Promise<void> {
  if (!isAllowedTransition(seat.governState, to)) {
    throw new Error(`setGovernState: ${seat.governState} -> ${to} is not an allowed transition (seat ${seat.seatId})`);
  }
  await ctx.db.patch("seats", seat._id, { governState: to, updatedAt: at, ...extra });
}

/** Invariant I5: idempotent and FIRST-REASON-WINS. Never touches `paused`,
 * `pauseReason`, `activeAttempt*`, `fence` or `rampStage` — a halt is a
 * stop, never a cause, so this helper never reads a control row.
 *
 * It does NOT cancel open slot jobs: the import direction forbids reaching
 * control.ts's `cancelOpenSlotsForSeat`, and it is unnecessary — a slot
 * firing on a halted seat is refused by governor.decide()'s group 1 with
 * `govern:seat_halted` before it ever touches the clock or the budget.
 * Only `control:halt` (U2) cancels slots. */
export async function applyHalt(
  ctx: MutationCtx,
  { seatId, reason, detail, at }: { seatId: Id<"seats">; reason: HaltReason; detail?: string; at: number },
): Promise<{ halted: true; changed: boolean; reason: HaltReason; detail: string | null; haltedAt: number; alerts: SeatAlert[] }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`applyHalt: no seat ${seatId}`);

  if (seat.governState === "halted") {
    // First-reason-wins: never patch haltedReason/haltedDetail/haltedAt.
    // Touching updatedAt is allowed and harmless.
    await ctx.db.patch("seats", seat._id, { updatedAt: at });
    return {
      halted: true,
      changed: false,
      reason: seat.haltedReason as HaltReason,
      detail: seat.haltedDetail ?? null,
      haltedAt: seat.haltedAt as number,
      alerts: evaluateSeatAlerts(seat, at),
    };
  }
  if (seat.governState === "retired") {
    throw new Error(`applyHalt: seat ${seat.seatId} is retired and can never be halted`);
  }

  await setGovernState(ctx, seat, "halted", at, {
    haltedAt: at,
    haltedReason: reason,
    haltedDetail: detail ?? undefined,
  });
  const updated: Doc<"seats"> = {
    ...seat,
    governState: "halted",
    haltedAt: at,
    haltedReason: reason,
    haltedDetail: detail,
    updatedAt: at,
  };
  return { halted: true, changed: true, reason, detail: detail ?? null, haltedAt: at, alerts: evaluateSeatAlerts(updated, at) };
}

/** Human-only un-halt. `paused` is untouched (release is a separate act
 * from un-pausing) and every activeAttempt* field is untouched (I6; review
 * F1) — `attemptStillBlocking` reports the still-held attempt id so the
 * operator sees the lane is still blocked. */
export async function applyRelease(
  ctx: MutationCtx,
  { seatId, by, note, at }: { seatId: Id<"seats">; by: string; note: string; at: number },
): Promise<{
  released: boolean;
  refused: "not_halted" | null;
  governState: GovernState;
  rampStage: number;
  rampStageStartedOn: string;
  previousReason: string | null;
  attemptStillBlocking: string | null;
}> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`applyRelease: no seat ${seatId}`);

  if (seat.governState !== "halted") {
    return {
      released: false,
      refused: "not_halted",
      governState: seat.governState,
      rampStage: seat.rampStage,
      rampStageStartedOn: seat.rampStageStartedOn,
      previousReason: null,
      attemptStillBlocking: seat.activeAttemptId ?? null,
    };
  }

  const previousReason = seat.haltedReason ?? null;
  await ctx.db.patch("seats", seat._id, {
    haltedAt: undefined,
    haltedReason: undefined,
    haltedDetail: undefined,
    releasedBy: by,
    releasedAt: at,
    releaseNote: note,
    updatedAt: at,
  });
  const ramp = await applyRampReset(ctx, { seatId, at, cause: "release" });

  return {
    released: true,
    refused: null,
    governState: "ramping",
    rampStage: ramp.rampStage,
    rampStageStartedOn: ramp.rampStageStartedOn,
    previousReason,
    attemptStillBlocking: seat.activeAttemptId ?? null,
  };
}

/** The one place the "always comes back at ramping stage 1" rule lives.
 * Never touches paused, pauseReason, halted-fields or activeAttempt-fields. */
export async function applyRampReset(
  ctx: MutationCtx,
  { seatId, at, cause, localDate }: { seatId: Id<"seats">; at: number; cause: RampResetCause; localDate?: string },
): Promise<{ reset: boolean; from: GovernState; rampStage: number; rampStageStartedOn: string }> {
  void cause; // recorded by the caller's own bookkeeping; this helper's own job is only the state move.
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`applyRampReset: no seat ${seatId}`);

  if (seat.governState === "retired") {
    return { reset: false, from: "retired", rampStage: seat.rampStage, rampStageStartedOn: seat.rampStageStartedOn };
  }

  const rampStageStartedOn = localDate ?? localDateKey(at, seat.timezone);
  await setGovernState(ctx, seat, "ramping", at, { rampStage: 1, rampStageStartedOn });
  return { reset: true, from: seat.governState, rampStage: 1, rampStageStartedOn };
}

/** Axis 1, mirrored from Unipile verbatim, plus healthCheckedAt. This is a
 * RECORD, not a cause — it must work while paused and while halted, and it
 * never reads a control row (review F2). A halted seat is NEVER
 * auto-recovered by a status flip (I5, sticky): this must demonstrably
 * leave governState "halted" while unipileStatus says "running", which is
 * the two-axes proof. */
export async function applyUnipileStatus(
  ctx: MutationCtx,
  {
    seatId,
    unipileStatus,
    isLocked,
    detail,
    productsConnectionStatus,
    proxyCountry,
    premiumFeatures,
    at,
  }: {
    seatId: Id<"seats">;
    unipileStatus: UnipileStatus;
    isLocked: boolean;
    detail?: string;
    productsConnectionStatus?: string;
    /** The proxy country the account read reported, lower-case, or null
     * when the read carried none. `undefined` means this observation did
     * not include an account read (a webhook status event), so the stored
     * country is left alone and no proxy rule runs. */
    proxyCountry?: string | null;
    /** The account read's `premiumFeatures` (null when the body carried
     * none, which is stored as [] = free). `undefined`: no account read, the
     * stored value is left alone. */
    premiumFeatures?: string[] | null;
    at: number;
  },
): Promise<{
  unipileStatus: UnipileStatus;
  governState: GovernState;
  haltApplied: HaltReason | null;
  pauseApplied: string | null;
  autoRecovered: boolean;
  alerts: SeatAlert[];
}> {
  // Reserved for future degraded/partial product-level inspection (§4.3's
  // "until metadata.products_connection_status is inspected"); not
  // consulted this wave, kept as a named parameter so callers already pass
  // it through without a signature break later.
  void productsConnectionStatus;

  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`applyUnipileStatus: no seat ${seatId}`);

  // 2026-10-08: the stored proxyCountry is the last OBSERVED country once a
  // read carries one (it was only ever the "ae" pin before). "unknown" when
  // the read came back without a country: fail closed, same as a mismatch.
  // It is compared with THIS seat's own expected country (per seat since
  // 2026-10-08: luka-main gb, mahan-main fr), never one global pin.
  const observedProxy = proxyCountry === undefined ? undefined : (proxyCountry ?? "unknown");
  await ctx.db.patch("seats", seat._id, {
    unipileStatus,
    isLocked,
    healthCheckedAt: at,
    updatedAt: at,
    ...(observedProxy !== undefined ? { proxyCountry: observedProxy } : {}),
    ...(premiumFeatures !== undefined ? { premiumFeatures: premiumFeatures ?? [] } : {}),
  });
  const proxyMismatch = observedProxy !== undefined && observedProxy !== expectedProxyCountryOf(seat);

  const eff = statusEffect(unipileStatus, isLocked);
  let haltApplied: HaltReason | null = null;
  let pauseApplied: string | null = null;
  let autoRecovered = false;

  if (eff.halt !== null) {
    const result = await applyHalt(ctx, { seatId, reason: eff.halt, detail, at });
    haltApplied = result.reason;
  } else if (eff.pause !== null) {
    if (seat.governState === "ramping" || seat.governState === "active") {
      await setGovernState(ctx, seat, "paused", at, { pauseReason: eff.pause });
      pauseApplied = eff.pause;
    }
  } else if (proxyMismatch) {
    // Unipile says running, but the account egresses outside the seat's
    // expected country: hold every write on this seat (an engine pause,
    // reads continue) until a read shows the expected country again. A seat already engine-paused for another Unipile
    // reason takes this reason instead, so a later "running" read cannot
    // lift it while the proxy is still wrong. Never moves a halted,
    // provisioning or retired seat; the operator's own switch
    // (`seats.paused`) is never cleared here, exactly as the errored
    // branch above treats it.
    if (seat.governState === "ramping" || seat.governState === "active") {
      await setGovernState(ctx, seat, "paused", at, { pauseReason: PROXY_MISMATCH_PAUSE });
      pauseApplied = PROXY_MISMATCH_PAUSE;
    } else if (
      seat.governState === "paused" &&
      seat.paused === false &&
      (seat.pauseReason ?? "").startsWith("unipile:") &&
      seat.pauseReason !== PROXY_MISMATCH_PAUSE
    ) {
      await ctx.db.patch("seats", seat._id, { pauseReason: PROXY_MISMATCH_PAUSE });
      pauseApplied = PROXY_MISMATCH_PAUSE;
    }
  } else {
    // running: auto-recovery lifts ONLY an engine pause — pauseReason
    // prefixed "unipile:" AND seats.paused === false (an operator/control
    // pause is mirrored on seats.paused by control.ts's seatPause and must
    // never be lifted by the engine). A proxy-country hold lifts only on a
    // read that actually showed the seat's expected country: a "running"
    // webhook carries no country, so it never clears one.
    const proxyHoldUnproven = seat.pauseReason === PROXY_MISMATCH_PAUSE && observedProxy === undefined;
    if (
      seat.governState === "paused" &&
      (seat.pauseReason ?? "").startsWith("unipile:") &&
      seat.paused === false &&
      !proxyHoldUnproven
    ) {
      // Review finding 5: the 5-day rule is write-based, never pause-based
      // (control.seatResume's own comment, mirrored here) — the same
      // `seat.lastWriteAt` check that gates seatResume's manual path must
      // also gate THIS automatic one, because a night-time proxy outage
      // takes this path, not seatResume. Skipping it here silently keeps
      // four weeks of ramp on a seat that just came back from ten dark
      // days.
      const dormantOver5Days = seat.lastWriteAt !== undefined && at - seat.lastWriteAt > FIVE_DAYS_MS;
      if (dormantOver5Days) {
        await applyRampReset(ctx, { seatId, at, cause: "pause_over_5_days" });
      } else {
        await setGovernState(ctx, seat, "ramping", at, {});
      }
      await ctx.db.patch("seats", seat._id, { pauseReason: undefined });
      autoRecovered = true;
    }
  }

  const finalSeat = await ctx.db.get("seats", seatId);
  if (!finalSeat) throw new Error(`applyUnipileStatus: seat ${seatId} vanished mid-transaction`);
  return {
    unipileStatus: finalSeat.unipileStatus,
    governState: finalSeat.governState,
    haltApplied,
    pauseApplied,
    autoRecovered,
    alerts: evaluateSeatAlerts(finalSeat, at),
  };
}

/** Reads checkpointAction. On `phase !== null` patches connectPhase and
 * checkpointType (connectIntentExpiresAt is left alone — beginConnect set
 * that clock). On halt, calls applyHalt(reason: "halt:checkpoint",
 * detail: checkpointType). */
export async function applyCheckpoint(
  ctx: MutationCtx,
  { seatId, checkpointType, source, at }: { seatId: Id<"seats">; checkpointType: CheckpointType; source: "connect" | "ongoing"; at: number },
): Promise<{ phase: ConnectPhase | null; haltApplied: HaltReason | null; alerts: SeatAlert[] }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`applyCheckpoint: no seat ${seatId}`);

  const action = checkpointAction(checkpointType, source);
  if (action.phase !== null) {
    await ctx.db.patch("seats", seat._id, { connectPhase: action.phase, checkpointType, updatedAt: at });
  }

  let haltApplied: HaltReason | null = null;
  if (action.halt) {
    const result = await applyHalt(ctx, { seatId, reason: "halt:checkpoint", detail: checkpointType, at });
    haltApplied = result.reason;
  }

  const finalSeat = await ctx.db.get("seats", seatId);
  if (!finalSeat) throw new Error(`applyCheckpoint: seat ${seatId} vanished mid-transaction`);
  return { phase: action.phase, haltApplied, alerts: evaluateSeatAlerts(finalSeat, at) };
}

/** Pure; beginConnect is its only caller. Refusal order, first match wins:
 * seat:seat_retired; seat:locked; seat:cookie_path_not_wired;
 * seat:already_connected; then, daily_driver only, round-two F8's gate. */
export function evaluateConnect(input: {
  seat: Doc<"seats">;
  method: ConnectMethod;
  seatKind: SeatKind;
  attestation: HandoffAttestation | null;
  stored: HandoffRecord | null;
  now: number;
}): { refused: ConnectRefusal | null; limitation: "one_session_unproven" | null } {
  const { seat, method, seatKind, attestation, stored } = input;

  if (seat.governState === "retired") return { refused: "seat:seat_retired", limitation: null };
  if (seat.isLocked) return { refused: "seat:locked", limitation: null };
  if (method === "cookie") return { refused: "seat:cookie_path_not_wired", limitation: null };
  // Review finding: this used to also require `unipileStatus === "running"`,
  // which left a crash-not-refuse hole for the one case that actually
  // matters — a human running Hosted Auth reconnect on a ramping/active
  // seat BEFORE the old vendor's disconnect has been recorded. In steady
  // state ramping/active already implies "running" (any other Unipile
  // status demotes the seat to `paused` or `halted` the moment
  // applyUnipileStatus sees it), so dropping the extra condition changes no
  // real seat's behaviour — it only turns the crash into the refusal this
  // was always meant to be, and it is what keeps the new
  // `ramping -> provisioning` / `active -> provisioning` GOVERN_TRANSITIONS
  // edges (added for rollbackHandoff) from becoming a second, silent way
  // into `provisioning` for a seat that never actually disconnected.
  if (seat.governState === "ramping" || seat.governState === "active") {
    return { refused: "seat:already_connected", limitation: null };
  }

  if (seatKind !== "daily_driver") {
    return { refused: null, limitation: null };
  }

  // Round-two F8's whole point: a paused campaign is not a disconnected
  // account. Every gate below checks the ACCOUNT connection, never
  // campaign-execution state.
  if (attestation === null) {
    return { refused: "seat:handoff_attestation_missing", limitation: null };
  }
  const storedStillConnected = stored !== null && stored.accountConnected === true;
  if (attestation.accountConnected === true || attestation.accountDisconnectedAt === null || storedStillConnected) {
    return { refused: "seat:old_provider_still_connected", limitation: null };
  }
  if (
    attestation.campaignsPausedAt === null ||
    attestation.quietConfirmedAt === null ||
    attestation.quietConfirmedAt - attestation.campaignsPausedAt < HANDOFF_QUIET_MS
  ) {
    return { refused: "seat:old_provider_not_quiet_72h", limitation: null };
  }
  if (attestation.sessionsCheckedAt === null) {
    return { refused: "seat:sessions_not_checked", limitation: null };
  }
  if (attestation.vendorSessionAppeared === "unknown") {
    // F8's literal instruction: unproven does not refuse. The run report
    // records the limitation instead of the plan claiming the invariant
    // holds.
    return { refused: null, limitation: "one_session_unproven" };
  }
  return { refused: null, limitation: null };
}

/**
 * Makes NO network call. unipile.ts has no Hosted Auth method and this
 * package may not add one — beginConnect validates, records and returns
 * the exact request the human/operator submits.
 *
 * The sequential provider handoff (tools/linkedin/CLAUDE.md; review F13;
 * round two F8), spelled out because this function is the one gate that
 * enforces it for a daily-driver seat:
 *   1. Pause every campaign on the OLD vendor and confirm 72 hours quiet.
 *   2. DISCONNECT THE OLD VENDOR'S ACCOUNT CONNECTION — not just its
 *      campaigns. A paused campaign is not evidence the vendor released
 *      its authenticated session (round two F8's whole point).
 *   3. The seat owner ends stray sessions from LinkedIn's own "Where
 *      you're signed in" page and RECORDS WHETHER THE VENDOR'S SESSION
 *      APPEARED THERE AT ALL. When that cannot be established
 *      (`vendorSessionAppeared: "unknown"`), this function still proceeds
 *      but stamps the `one_session_unproven` limitation rather than
 *      letting the report claim the invariant unconditionally holds.
 *   4. Only THEN: connect to Unipile (this call).
 * Never two live provider sessions on one account. No restriction-
 * provoking experiment is required to graduate any seat state (review
 * F13).
 *
 * Reconnecting a halted seat (review finding 1): GOVERN_TRANSITIONS carries
 * a `halted -> provisioning` edge for exactly this call. `control:
 * connectSeat` is the only path a caller has into that edge, and its own
 * comment records why that satisfies "a named human, through a control
 * verb, clears the kill switch": the human is `by`, the reason is `note`.
 * So when the seat being connected is currently `halted`, this function
 * clears `haltedAt`/`haltedReason`/`haltedDetail` and stamps
 * `releasedBy`/`releasedAt`/`releaseNote` in the SAME patch as the
 * `provisioning` transition — the halt and the reconnect are one recorded
 * act, never a silent side effect of a later `completeConnect` (review
 * finding 3 is the engine doing exactly that, which this function must
 * not).
 *
 * Reconnecting an engine-paused seat (later review pass): the same
 * treatment applies when the seat is `governState: "paused"`. That axis
 * value is set ONLY by `applyUnipileStatus`'s own engine branch (errored /
 * degraded / partial / inactive_subscription — never by the operator kill
 * switch, which mirrors onto `seats.paused`/`pauseReason` without ever
 * touching `governState`), so a Hosted Auth reconnect is exactly the human
 * recovery action PRD §4.4 expects here too. `pauseReason` is cleared in
 * the same patch as the transition, both because it is now stale and
 * because `applyUnipileStatus`'s own auto-recovery reads that exact field
 * to decide whether a later "running" report may lift a pause — leaving it
 * behind would let a stale reason drive a decision this reconnect already
 * overtook.
 */
export async function beginConnect(
  ctx: MutationCtx,
  {
    seatId,
    method,
    seatKind,
    attestation,
    by,
    note,
    at,
  }: {
    seatId: Id<"seats">;
    method: ConnectMethod;
    seatKind: SeatKind;
    attestation: HandoffAttestation | null;
    by: string;
    note: string;
    at: number;
  },
): Promise<{
  connecting: boolean;
  refused: ConnectRefusal | null;
  limitation: "one_session_unproven" | null;
  connectIntentExpiresAt: number | null;
  handoffScope: string | null;
  authLinkRequest: { type: "create" | "reconnect"; accountId: string | null; proxyCountry: string; notice: string } | null;
}> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`beginConnect: no seat ${seatId}`);

  const scope = `${HANDOFF_SCOPE_PREFIX}${seat.seatId}`;
  const stored = seatKind === "daily_driver" ? await readHandoffRecord(ctx, scope) : null;

  const { refused, limitation } = evaluateConnect({ seat, method, seatKind, attestation, stored, now: at });
  if (refused !== null) {
    return { connecting: false, refused, limitation, connectIntentExpiresAt: null, handoffScope: null, authLinkRequest: null };
  }

  if (seatKind === "daily_driver") {
    const attested = attestation as HandoffAttestation; // non-null: evaluateConnect would have refused otherwise
    const rec: HandoffRecord = {
      scope,
      by,
      at,
      oldProvider: attested.oldProvider,
      accountConnected: attested.accountConnected,
      campaignsPausedAt: attested.campaignsPausedAt,
      quietConfirmedAt: attested.quietConfirmedAt,
      accountDisconnectedAt: attested.accountDisconnectedAt,
      sessionsCheckedAt: attested.sessionsCheckedAt,
      vendorSessionAppeared: attested.vendorSessionAppeared,
      limitation,
      note,
    };
    await writeHandoffRecord(ctx, rec);
  }

  const connectIntentExpiresAt = at + CONNECT_INTENT_TTL_MS;
  const wasHalted = seat.governState === "halted";
  // governState "paused" is set ONLY by applyUnipileStatus's own engine
  // branch (see this function's own doc comment above) — never by the
  // operator kill switch — so this is unambiguously an engine pause, not a
  // second read of the operator's `seats.paused` mirror.
  const wasEnginePaused = seat.governState === "paused";
  await setGovernState(ctx, seat, "provisioning", at, {
    connectPhase: "auth_link_sent",
    connectIntentExpiresAt,
    proxyCountry: PROXY_COUNTRY,
    checkpointType: undefined,
    // This IS the human-only block-clearing act for a halted OR
    // engine-paused seat reconnecting (review finding 1 and its later
    // pass): `by`/`note` came in on this same call, so the release is
    // recorded in the same patch as the transition, never left for a
    // later, unattributed clear (contrast review finding 3).
    ...(wasHalted || wasEnginePaused
      ? {
          haltedAt: undefined,
          haltedReason: undefined,
          haltedDetail: undefined,
          pauseReason: undefined,
          releasedBy: by,
          releasedAt: at,
          releaseNote: note,
        }
      : {}),
  });

  // account.status.running is a recovery signal, never an initial-connect
  // signal (PRD §4.4) — `type` is decided purely on whether we already
  // hold an accountId, never on Unipile's own status.
  const hasAccountId = seat.unipileAccountId !== "";
  return {
    connecting: true,
    refused: null,
    limitation,
    connectIntentExpiresAt,
    handoffScope: seatKind === "daily_driver" ? scope : null,
    authLinkRequest: {
      type: hasAccountId ? "reconnect" : "create",
      accountId: hasAccountId ? seat.unipileAccountId : null,
      proxyCountry: PROXY_COUNTRY,
      notice: "Hosted Auth reconnect is human-only: no automatic retry of any kind.",
    },
  };
}

/** PRD §4.3: provisioning is left only when Unipile status reaches
 * `running` AND a first successful read lands. */
export async function completeConnect(
  ctx: MutationCtx,
  {
    seatId,
    unipileAccountId,
    unipileStatus,
    isLocked,
    autoProxyCountry,
    firstReadOk,
    at,
  }: {
    seatId: Id<"seats">;
    unipileAccountId: string;
    unipileStatus: UnipileStatus;
    isLocked: boolean;
    autoProxyCountry: string | null;
    firstReadOk: boolean;
    at: number;
  },
): Promise<{ connected: boolean; refused: ConnectRefusal | "seat:first_read_failed" | null; governState: GovernState }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`completeConnect: no seat ${seatId}`);

  // Review finding 3: this function's whole job (PRD §4.3) is leaving
  // "provisioning" — never lifting any OTHER governState, halted above all.
  // `applyRampReset` has no halted guard (it is `release`'s own helper too),
  // so without this check a late health-check callback reporting "running"
  // on a seat the connect flow already halted (a connect-time CAPTCHA,
  // finding 2's fix) would silently clear the halt with no named human, no
  // `releasedBy`, and no recorded reason — exactly the bug finding 3 proves.
  // The only door back INTO "provisioning" from "halted" is `beginConnect`
  // (finding 1's fix), which records the human and reason as part of the
  // same transition; this function must never re-derive that state on its
  // own.
  if (seat.governState !== "provisioning") {
    return { connected: false, refused: "seat:not_provisioning", governState: seat.governState };
  }

  if (isLocked) {
    return { connected: false, refused: "seat:locked", governState: seat.governState };
  }
  if (!firstReadOk || unipileStatus !== "running") {
    return { connected: false, refused: "seat:first_read_failed", governState: seat.governState };
  }
  if (autoProxyCountry !== null && autoProxyCountry !== expectedProxyCountryOf(seat)) {
    return { connected: false, refused: "seat:proxy_country_mismatch", governState: seat.governState };
  }

  await ctx.db.patch("seats", seat._id, {
    unipileAccountId,
    unipileStatus,
    isLocked,
    healthCheckedAt: at,
    connectPhase: undefined,
    checkpointType: undefined,
    connectIntentExpiresAt: undefined,
  });
  const ramp = await applyRampReset(ctx, { seatId, at, cause: "first_connect" });
  return { connected: true, refused: null, governState: ramp.reset ? "ramping" : ramp.from };
}

/** note 01 §1.2: an unsolved checkpoint returns 408 then 400 once the
 * 5-minute intent self-destructs; the restart is a fresh connect. Nobody
 * acts; governState stays "provisioning". */
export async function expireConnectIntent(
  ctx: MutationCtx,
  { seatId, at }: { seatId: Id<"seats">; at: number },
): Promise<{ expired: boolean }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`expireConnectIntent: no seat ${seatId}`);

  if (seat.connectIntentExpiresAt === undefined || seat.connectIntentExpiresAt > at) {
    return { expired: false };
  }
  await ctx.db.patch("seats", seat._id, {
    connectPhase: undefined,
    checkpointType: undefined,
    connectIntentExpiresAt: undefined,
    updatedAt: at,
  });
  return { expired: true };
}

/** The other direction, and it is sequential too: step 1 (disconnect
 * Unipile) happens here; `nextStep` names step 2 (reconnect the old
 * vendor) so the order cannot be inverted by a caller. */
export async function rollbackHandoff(
  ctx: MutationCtx,
  { seatId, by, reason, at }: { seatId: Id<"seats">; by: string; reason: string; at: number },
): Promise<{ rolledBack: boolean; governState: GovernState; unipileStatus: UnipileStatus; nextStep: string }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`rollbackHandoff: no seat ${seatId}`);

  await ctx.db.patch("seats", seat._id, {
    unipileStatus: "disconnected",
    connectPhase: undefined,
    checkpointType: undefined,
    connectIntentExpiresAt: undefined,
    updatedAt: at,
  });
  // Review finding: GOVERN_TRANSITIONS.halted allows halted -> provisioning
  // for exactly this call, but a pass-through transition left
  // haltedAt/haltedReason/haltedDetail in place with no releasedBy — a
  // kill switch silently cleared (completeConnect ramps this same seat
  // right back up next) with no named human and no recorded reason, and
  // evaluateSeatAlerts kept paging on the now-stale haltedReason forever.
  // beginConnect already solved this exact problem for the OTHER door back
  // into provisioning; mirror it here, in the same patch as the
  // transition.
  const wasHalted = seat.governState === "halted";
  await setGovernState(
    ctx,
    seat,
    "provisioning",
    at,
    wasHalted
      ? {
          haltedAt: undefined,
          haltedReason: undefined,
          haltedDetail: undefined,
          releasedBy: by,
          releasedAt: at,
          releaseNote: reason,
        }
      : {},
  );

  const scope = `${HANDOFF_SCOPE_PREFIX}${seat.seatId}:rollback`;
  await writeHandoffRecord(ctx, {
    scope,
    by,
    at,
    oldProvider: "",
    accountConnected: false,
    campaignsPausedAt: null,
    quietConfirmedAt: null,
    accountDisconnectedAt: null,
    sessionsCheckedAt: null,
    vendorSessionAppeared: "unknown",
    limitation: null,
    note: reason,
  });

  return {
    rolledBack: true,
    governState: "provisioning",
    unipileStatus: "disconnected",
    nextStep:
      "Unipile is disconnected. Reconnect the old vendor's account now; its campaigns and subscription were kept paused and configured for exactly this.",
  };
}

/** Monotonic, never decremented. This is what stops a retired local
 * invocation's beginSend or record from issuing or authorising another
 * request (round two F9 step 1). `at` is explicit per this file's own
 * house rule — never Date.now() inside this file, so the caller (control.ts's
 * own mutation, which already reads Date.now() once at its start) supplies
 * it. */
export async function bumpFence(ctx: MutationCtx, seatId: Id<"seats">, at: number): Promise<number> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`bumpFence: no seat ${seatId}`);
  const next = seat.fence + 1;
  await ctx.db.patch("seats", seat._id, { fence: next, updatedAt: at });
  return next;
}

/** The ONLY function in this file that frees a lane. Clears every
 * activeAttempt* field ONLY when seat.activeAttemptId === attemptId;
 * otherwise writes nothing. */
export async function clearActiveAttemptIf(
  ctx: MutationCtx,
  { seatId, attemptId, at }: { seatId: Id<"seats">; attemptId: string; at: number },
): Promise<{ cleared: boolean; currentAttemptId: string | null }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`clearActiveAttemptIf: no seat ${seatId}`);

  if (seat.activeAttemptId !== attemptId) {
    return { cleared: false, currentAttemptId: seat.activeAttemptId ?? null };
  }
  await ctx.db.patch("seats", seat._id, {
    activeAttemptId: undefined,
    activeAttemptState: undefined,
    activeAttemptEventId: undefined,
    activeAttemptOutboxId: undefined,
    activeAttemptActionKey: undefined,
    activeAttemptStartedAt: undefined,
    attemptsResolved: seat.attemptsResolved + 1,
    lastAttemptResolvedAt: at,
    updatedAt: at,
  });
  return { cleared: true, currentAttemptId: null };
}

// 2026-10-19 S3: the accept-rate cohort, read from observedInvitations
// (every invitation the seat sent in the trailing 30 days, with its accept
// time). The governor's `health.invitations` and the seat's
// acceptRate30d/acceptDenominator30d both come from here; before this the
// governor got `[]` and the seat fields were written once at registration.
const ACCEPT_COHORT_SCAN_CAP = 2000;

export async function loadAcceptCohort(
  ctx: QueryCtx | MutationCtx,
  seatId: Id<"seats">,
  now: number,
): Promise<InvitationRow[]> {
  const rows = await ctx.db
    .query("observedInvitations")
    .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", seatId).gt("sentAt", now - ACCEPT_WINDOW_DAYS * DAY_MS))
    .take(ACCEPT_COHORT_SCAN_CAP);
  return rows.map((row) => ({
    invitationId: row.invitedUserId,
    sentAt: row.sentAt,
    acceptedAt: row.acceptConfirmedAt ?? null,
    withdrawnAt: row.resolution === "withdrawn" ? (row.resolvedAt ?? null) : null,
  }));
}

/** Refreshes the seat's acceptRate30d/acceptDenominator30d, which
 * evaluateSeatAlerts' alert:accept_rate_floor reads. */
export async function refreshAcceptRate(ctx: MutationCtx, seatId: Id<"seats">, now: number): Promise<void> {
  const rate = acceptRate(await loadAcceptCohort(ctx, seatId, now), now);
  await ctx.db.patch("seats", seatId, {
    acceptRate30d: rate.denominator > 0 ? rate.numerator / rate.denominator : 0,
    acceptDenominator30d: rate.denominator,
  });
}

/** Raises no halt — the 350 ceiling (PENDING_STOP) is the governor's
 * `govern:pending_invites_ceiling`, never a halt this file applies. */
export async function recordPendingInvites(
  ctx: MutationCtx,
  { seatId, pendingInvites, asOf }: { seatId: Id<"seats">; pendingInvites: number; asOf: number },
): Promise<{ pendingInvites: number; alerts: SeatAlert[] }> {
  const seat = await ctx.db.get("seats", seatId);
  if (!seat) throw new Error(`recordPendingInvites: no seat ${seatId}`);

  await ctx.db.patch("seats", seat._id, { pendingInvites, pendingInvitesAsOf: asOf });
  const updated: Doc<"seats"> = { ...seat, pendingInvites, pendingInvitesAsOf: asOf };
  const alerts = evaluateSeatAlerts(updated, asOf).filter((a) => a.id === "alert:pending_invites_250");
  return { pendingInvites, alerts };
}

/** Persists the attestation as a `control` table row at scope
 * `handoff:<seatId>` (and `handoff:<seatId>:rollback`) — the `seats` table
 * has no provider-handoff fields and schema.ts is outside this package's
 * files_allowed. Asserts the scope carries the `handoff:` prefix and
 * throws otherwise: control.ts's own `upsertControlRow` owns the `global`
 * and bare-seatId scopes, this file owns the `handoff:` namespace, and one
 * owner per scope namespace is the rule that keeps the two files from
 * drifting. A `handoff:` scope can never be mistaken for a seat scope
 * because seatIds never contain a colon; `readControl` only ever reads
 * `global` and bare seatIds, and `cancelOpenSlotsGlobal` iterates seats
 * rather than control rows — this namespace is invisible to every
 * control.ts code path. `control` is on schema.ts's never-swept list, so
 * an attestation survives a restore. */
export async function readHandoffRecord(ctx: MutationCtx | QueryCtx, seatIdString: string): Promise<HandoffRecord | null> {
  if (!seatIdString.startsWith(HANDOFF_SCOPE_PREFIX)) {
    throw new Error(`readHandoffRecord: scope must start with "${HANDOFF_SCOPE_PREFIX}", got "${seatIdString}"`);
  }
  const row = await ctx.db
    .query("control")
    .withIndex("by_scope", (q) => q.eq("scope", seatIdString))
    .unique();
  if (!row) return null;
  return decodeHandoff(seatIdString, row);
}

export async function writeHandoffRecord(ctx: MutationCtx, rec: HandoffRecord): Promise<string> {
  if (!rec.scope.startsWith(HANDOFF_SCOPE_PREFIX)) {
    throw new Error(`writeHandoffRecord: scope must start with "${HANDOFF_SCOPE_PREFIX}", got "${rec.scope}"`);
  }
  const existing = await ctx.db
    .query("control")
    .withIndex("by_scope", (q) => q.eq("scope", rec.scope))
    .unique();
  const patch = {
    scope: rec.scope,
    engagedBy: rec.by,
    engagedAt: rec.at,
    reason: encodeHandoff(rec),
    paused: false,
    dryRun: false,
    maxActionsPerTick: 1,
    updatedAt: rec.at,
  };
  if (existing) {
    await ctx.db.patch("control", existing._id, patch);
    return existing._id;
  }
  return await ctx.db.insert("control", patch);
}

// ---------------------------------------------------------------------------
// E. Adopting an already-connected Unipile account (WPU17).
//
// Hosted Auth (beginConnect/completeConnect) is the path for a seat the
// engine connects itself. The throwaway was connected in Unipile on
// 2026-09-18, before any seat row existed, so control.ts's `registerSeat`
// adopts it instead: verify the live account (this section, pure), insert
// the seat in `provisioning` (the lifecycle's entry state), then leave
// `provisioning` through `completeConnect` exactly as a Hosted Auth connect
// would. Nothing here reads a clock or makes a call; control.ts passes the
// `getAccount` result in.
// ---------------------------------------------------------------------------

/** decisions.md 2026-09-18 09:49: the throwaway is pinned by its LinkedIn
 * public identifier, and every stage refuses any other identifier "until
 * Luka records a new seat in this log". This list IS that log's code-side
 * copy: add an identifier only after the decisions.md entry exists. Every
 * identifier here is a throwaway (humanReserve 0). A daily driver never
 * joins this list: since 2026-10-08 it registers with `seatKind:
 * "daily_driver"` against DAILY_DRIVER_SEATS (section F), and a pinned
 * throwaway identifier is refused there. */
export const PINNED_PUBLIC_IDENTIFIERS: readonly string[] = ["mahan-javaheri-b70430173"];

/** The marker on a hand-seeded probe seat's Unipile account id (WPU11's
 * `wpu11-probe-seat` carries `SYNTHETIC-NOT-A-REAL-UNIPILE-ACCOUNT`, put in
 * with `npx convex import`). No Unipile-issued id carries it. */
export const SYNTHETIC_ACCOUNT_PREFIX = "SYNTHETIC-";

export function isSyntheticAccountId(unipileAccountId: string): boolean {
  return unipileAccountId.startsWith(SYNTHETIC_ACCOUNT_PREFIX);
}

/** PRD §2.3's numbers table, the ship values the governor is tuned for:
 * invites 16/day (hard stop 20) and 80/week (hard stop 90), messages 25/day
 * (hard stop 30), profile views 30/day (hard stop 50), each drawn from 80%
 * to 100% of the day max. The all-types total (100/150) is an engine
 * constant in sequence.ts, not a per-seat cap. */
export const DEFAULT_SEAT_CAPS = {
  invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
  message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
  profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
} as const;

/** decisions.md batch 4: no human reserve on the throwaway (8 of 80 is the
 * daily driver's number, and a daily driver is never adopted this way). */
export const THROWAWAY_HUMAN_RESERVE = 0;

/** schema.ts's own default for `seats.activeDays`: Monday to Friday. */
export const DEFAULT_ACTIVE_DAYS: readonly number[] = [1, 2, 3, 4, 5];

export type AdoptionRefusal = Extract<
  SeatStop,
  "seat:account_not_found" | "seat:account_unreadable" | "seat:account_not_running" | "seat:identifier_mismatch"
>;

export type AdoptionVerdict =
  | { ok: true; presence: SeatPresence; proxyCountry: string | null; premiumFeatures: string[] | null; sourceStatuses: string[] }
  | { ok: false; reason: AdoptionRefusal; detail: string };

/** The three live checks WPU17 names, first failure wins: the account
 * exists (a 404 is `account_not_found`, any other failure is
 * `account_unreadable`, because presence cannot be proven either way),
 * every `sources[].status` is OK (`seatPresenceOf` is the one place that
 * collapse lives), and `connection_params.im.publicIdentifier` equals the
 * pinned identifier. The live identifier is never echoed into `detail`: on
 * a mismatch it belongs to somebody else. `proxyCountry` is lower-cased
 * (the live body says "AE", `PROXY_COUNTRY` is "ae") so completeConnect's
 * own proxy gate compares like with like. */
export function verifyAdoptableAccount(input: {
  accountId: string;
  publicIdentifier: string;
  result: UnipileResult<UnipileAccount>;
}): AdoptionVerdict {
  const { accountId, publicIdentifier, result } = input;
  if (!result.ok) {
    if (result.status === 404) {
      return { ok: false, reason: "seat:account_not_found", detail: `GET /accounts/${accountId} answered 404` };
    }
    return {
      ok: false,
      reason: "seat:account_unreadable",
      detail: `GET /accounts/${accountId} failed: status=${String(result.status)} code=${result.error.code}`,
    };
  }
  const account = result.data;
  if (account.id !== accountId) {
    return { ok: false, reason: "seat:account_unreadable", detail: "the account read back carries a different id" };
  }
  const presence = seatPresenceOf(account);
  const sourceStatuses = account.sources.map((s) => String(s?.status));
  if (presence !== "running") {
    return {
      ok: false,
      reason: "seat:account_not_running",
      detail: `presence=${presence} sources=${sourceStatuses.join(",") || "none"}`,
    };
  }
  const liveIdentifier = account.connection_params?.im?.publicIdentifier;
  if (liveIdentifier !== publicIdentifier) {
    return { ok: false, reason: "seat:identifier_mismatch", detail: "connection_params.im.publicIdentifier differs from the pinned identifier" };
  }
  return {
    ok: true,
    presence,
    proxyCountry: proxyCountryOf(account),
    premiumFeatures: premiumFeaturesOf(account),
    sourceStatuses,
  };
}

/** The proxy country a live `GET /accounts/{id}` body reports
 * (`connection_params.im.proxy.country`, "AE" on the wire), lower-cased to
 * compare with PROXY_COUNTRY; null when the body carries none. The one
 * place this read lives: registration and the hourly health read
 * (reconcile.ts) both call it. */
export function proxyCountryOf(account: UnipileAccount): string | null {
  const country = account.connection_params?.im?.proxy?.country;
  return typeof country === "string" && country.trim() !== "" ? country.trim().toLowerCase() : null;
}

/** `connection_params.im.premiumFeatures` as the live body carries it
 * (["premium"], ["sales_navigator"], ...; [] on a free account), or null
 * when the body has no such list. The one place this read lives:
 * registration and the hourly health read (reconcile.ts) both call it. */
export function premiumFeaturesOf(account: UnipileAccount): string[] | null {
  const features = account.connection_params?.im?.premiumFeatures;
  if (!Array.isArray(features)) return null;
  return features.filter((f): f is string => typeof f === "string" && f.trim() !== "").map((f) => f.trim());
}

/** The operator-facing sentence for a proxy refusal: what Unipile reports,
 * what this seat expects, and the fix, so a refused registration (or a held
 * seat in the report) says why in plain words. */
export function proxyMismatchDetail(observed: string | null, expected: string): string {
  const seen = observed === null ? "no proxy country at all" : `the proxy in ${observed.toUpperCase()}`;
  const want = expected.toUpperCase();
  return (
    `Unipile reports ${seen}; this seat must egress from ${want} (its expected proxy country). ` +
    `Nothing was sent. Fix: PATCH /api/v1/accounts/{id} {"country":"${want}"} (Unipile proxy update, no LinkedIn action), ` +
    `or reconnect from the owner's normal network, check proxy.country reads ${want}, then re-run. ` +
    `If the owner has moved country, change the seat's setting instead (control:setSeatProxyCountry).`
  );
}

// ---------------------------------------------------------------------------
// F. The two real seats (Luka, 2026-10-08): no trial, no throwaway. Luka's
// main LinkedIn and Mahan's main LinkedIn are the only daily drivers the
// engine adopts. Each registers straight into `active` (there is no ramp:
// the planner's `LinkedIn total` is the pace), with its invite day cap set
// from the planner's per-seat number and never above INVITE_DAY_CEILING
// (16, PRD §2.3). The seat ids lead with the owner's first name because
// tools/ingest/unipile_provider.py `_seat_first_name` derives the sender's
// first name from it.
// ---------------------------------------------------------------------------

export type RosterSeat = {
  seatId: string;
  owner: string;
  /** Set only when this seat takes over an existing seat record on the SAME
   * Unipile account: that record's old seatId and the pinned identifier it
   * was registered under. registerSeat relabels that record in place (one
   * seat record per Unipile account, never two). */
  takesOver?: { seatId: string; publicIdentifier: string };
};

/** The roster `control:registerSeat` checks a daily driver against: the
 * seat key and its owner must match one row. Adding a seat is a decisions.md
 * entry first, then a row here.
 *
 * Luka 2026-10-08: the Unipile account the engine registered as
 * `mahan-throwaway` (k199MovCTDSyNl5P-wajbQ, mahan-javaheri-b70430173) is
 * Mahan's MAIN account. `mahan-main` takes that record over: same account,
 * same document, new seatId, daily-driver settings. */
export const DAILY_DRIVER_SEATS: readonly RosterSeat[] = [
  { seatId: "luka-main", owner: "luka" },
  {
    seatId: "mahan-main",
    owner: "mahan",
    takesOver: { seatId: "mahan-throwaway", publicIdentifier: "mahan-javaheri-b70430173" },
  },
  // Luka 2026-10-13: Filip (sales consultant, Serbia) joins as a third
  // daily driver. Unipile gave his account a French proxy at connect.
  { seatId: "filip-main", owner: "filip" },
];

/** PRD §2.3: 8 of the 80 a week are left for invitations the owner sends by
 * hand from the same account. */
export const DAILY_DRIVER_HUMAN_RESERVE = 8;

export function rosterSeat(seatId: string, owner: string): RosterSeat | null {
  return DAILY_DRIVER_SEATS.find((s) => s.seatId === seatId && s.owner === owner) ?? null;
}

/** The planner's per-seat invites a day, checked and capped. A whole number
 * from 0 (a typo throws: an operator error, not a governed outcome). 0 is the
 * planner's "no invitations today" (Luka 2026-10-08: `LinkedIn total` stays
 * 0 until he raises it): the day plan draws no slot, so no invite goes out;
 * follow-up messages and reads are untouched. To stop EVERY write on a seat
 * use `control:seatPause`. Anything above the 16 ceiling comes back as 16
 * with `clampedFrom` naming what was asked. */
export function clampInvitesPerDay(requested: number): { invitesPerDay: number; clampedFrom: number | null } {
  if (!Number.isInteger(requested) || requested < 0) {
    throw new Error(
      `invitesPerDay must be a whole number from 0 to ${INVITE_DAY_CEILING}, got ${String(requested)} ` +
        "(0 = no invitations; to stop every write on a seat, use control:seatPause)",
    );
  }
  if (requested > INVITE_DAY_CEILING) return { invitesPerDay: INVITE_DAY_CEILING, clampedFrom: requested };
  return { invitesPerDay: requested, clampedFrom: null };
}

/** A daily driver's caps: the invite day cap is the planner's number; the
 * hard stops, the 80-a-week ceiling, messages and profile views stay at
 * PRD §2.3's values. */
export function dailyDriverCaps(invitesPerDay: number) {
  return {
    // The hard stop follows a day cap above it (the ceiling is 30 since
    // 2026-11-03), so validateSeat's hardStopDay >= dayMax always holds.
    invite: {
      ...DEFAULT_SEAT_CAPS.invite,
      dayMax: invitesPerDay,
      hardStopDay: Math.max(DEFAULT_SEAT_CAPS.invite.hardStopDay, invitesPerDay),
    },
    message: { ...DEFAULT_SEAT_CAPS.message },
    profile_view: { ...DEFAULT_SEAT_CAPS.profile_view },
  };
}

// ---------------------------------------------------------------------------
// G. Per-seat proxy country and the note gate (Luka, 2026-10-08).
//
// The proxy country is a per-seat setting, not one UAE pin: luka-main "gb"
// (Luka is in the UK for now), mahan-main "fr" (Mahan's main account keeps
// its French proxy). It is set at registration and changed later with
// control:setSeatProxyCountry; the hourly health read pauses a seat whose
// proxy leaves ITS OWN country and lifts the pause when it is back.
//
// The note gate: a free LinkedIn account sends about 5 notes a month, so a
// `note` campaign's orders are refused `sequence:note_needs_premium` while its
// seat's last read shows no Premium. The seat's no-note campaigns run.
// ---------------------------------------------------------------------------

/** The `/note` hold's code (reasons.py `sequence`, an order-time refusal). */
export const NOTE_NEEDS_PREMIUM = "sequence:note_needs_premium" as const;

/** The country a seat's proxy must egress from, lower-case. A seat with no
 * setting of its own (registered before 2026-10-08) reads PROXY_COUNTRY. */
export function expectedProxyCountryOf(seat: { expectedProxyCountry?: string }): string {
  return seat.expectedProxyCountry ?? PROXY_COUNTRY;
}

/** Operator input to the stored form: two ASCII letters, lower-cased ("GB"
 * -> "gb"). Throws on anything else, an operator typo and never a governed
 * outcome. "UK" is refused by name: Unipile reports the ISO code "GB", so a
 * seat set to "uk" would be held forever. */
export function normalizeProxyCountry(input: string): string {
  const code = input.trim().toLowerCase();
  if (!/^[a-z]{2}$/.test(code)) {
    throw new Error(`proxy country must be a two-letter ISO 3166 code such as "GB", "FR" or "AE", got ${JSON.stringify(input)}`);
  }
  if (code === "uk") {
    throw new Error('proxy country "UK" is not the ISO code Unipile reports; use "GB"');
  }
  return code;
}

/** Whether a `note` campaign may take orders on this seat: its last account
 * read showed at least one Premium feature. Never read (`undefined`) or an
 * empty list is a free account: fail closed. */
export function seatSendsNotes(seat: { premiumFeatures?: string[] }): boolean {
  return Array.isArray(seat.premiumFeatures) && seat.premiumFeatures.length > 0;
}

/** The plain-words reason a note campaign's order is refused on a seat. */
export function noteNeedsPremiumDetail(seatId: string): string {
  return (
    `seat ${seatId} has no LinkedIn Premium (Unipile premiumFeatures is empty); a free account sends about 5 notes a month, ` +
    "so this note campaign takes no order until a health read shows Premium. Its no-note campaigns are unaffected."
  );
}
