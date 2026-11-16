// convex/alerts.ts — WPU10 unit U2: one-attempt Slack alerts, recorded as an
// alert run.
//
// Ground truth: PRD §3.8's Slack row and its "Why the Slack alert's repair
// sweep is gone (S31)" paragraph; PRD §9.4 (the five incident texts); PRD
// §4.7 (the seven seat alerts, reused via seats.ts's `evaluateSeatAlerts`
// rather than re-derived here); research note 08 §7.3/§7.5 (Convex has no
// native alerting; log streaming and Sentry are Professional-plan features
// we are not buying); `tools/CLAUDE.md`'s ledger law (a run is a `runs`
// document, never a log line).
//
// ===========================================================================
// A. THE TWO ENTRY POINTS, and why `slack`'s signature is frozen.
// ===========================================================================
// `send.ts` (line 100) and `attio.ts` (line ~175-179) ALREADY declare and
// schedule:
//
//   makeFunctionReference<"action", { eventId: Id<"actionEvents">; kind: string }, null>("alerts:slack")
//
// Neither file is in this package's allowed list, so `slack` below is
// EXACTLY that shape, name and module path — renaming or reshaping it
// breaks two live call sites (send.ts's penalty/indeterminate branches,
// attio.ts's mirror-failure branch). `slack` loads the actionEvent through
// an internalQuery IN THIS FILE (`loadEventFacts`) because an action has no
// `ctx.db`, builds the render facts, and delegates to the shared
// render/post/record body every entry point shares.
//
// `raise` is the general entry point: an unbalanced ledger, a stuck row and
// a two-seat incident have no `actionEvents._id` to attach — this is
// exactly attio.ts's own open issue 2, and `raise` is its answer. U1's
// `report.ts` schedules `alerts:raise` by wire name with
// `{kind: "ledger_unbalanced", at, detail}`.
//
// `_generated/api.d.ts` is committed and lists no `alerts` module yet (this
// file is brand new) — exactly like attio.ts's own SLACK_ALERT and
// LOAD_TRANSITION_REF, every call into this file's own internalQuery/
// internalMutation below goes through a local `makeFunctionReference` by
// wire name, never `internal.alerts.*`.
//
// ===========================================================================
// B. THE CLOSED ALERT VOCABULARY — module-local, NOT a ledger reason list.
// ===========================================================================
// Nothing here goes into `reasons.ts`: that file is the closed STAGE stop/
// flag vocabulary for the `select`/`govern`/`send`/`record` ledger, and an
// alert is not a stage (see E below). `penalty`, `indeterminate` and
// `attio_mirror_failed` are in ALERT_KINDS because send.ts and attio.ts
// ALREADY pass exactly those strings today — dropping one makes a live call
// site throw at `recordAlert`'s validator (it wouldn't; but it would defeat
// the point of a closed vocabulary if a live literal weren't a member of
// it). An unknown kind is NOT an error: `renderAlert` renders a generic
// line for it and `slack`/`raise` record it — an alert that refuses to fire
// is worse than an ugly one.
//
// ===========================================================================
// E. THE DURABLE OUTCOME RECORD, and the design call this file must not
//    re-litigate.
// ===========================================================================
// Second-pass S31 says the outcome is recorded as `alertedAt` on the row
// that raised it. THE SCHEMA HAS NO `alertedAt` FIELD on `seats`, `outbox`,
// `enrollments` or `actionEvents` — schema validation is on, and schema.ts
// is NOT in this package's allowed file list. So this file does not patch a
// field that does not exist and does not invent one. Instead every attempt
// is recorded as ONE `runs` document — the ledger law's own answer ("the
// per-run ledger is a runs document, never a log line", tools/CLAUDE.md).
// `applied === false` on that document is what U1's daily roll-up surfaces
// as "alerts raised with no alertedAt" (S31). `stages: []` is deliberate:
// an alert is not a ledger stage, and inventing one would smuggle a name
// outside reasons.ts's closed stage vocabulary into the runs table; an
// empty array folds to nothing in the roll-up and is vacuously balanced.
//
// ===========================================================================
// D. THE TRANSPORT (WPU16, decisions.md 2026-09-24 "Slack goes through a
//    Nairon Slack app").
// ===========================================================================
// No incoming webhook. Every alert posts through the Nairon Slack app:
// `POST https://slack.com/api/chat.postMessage`, `Authorization: Bearer
// SLACK_BOT_TOKEN`, JSON `{channel: SLACK_ALERTS_CHANNEL, text}`. Slack
// answers HTTP 200 with `{ok:false, error}` on not_in_channel,
// channel_not_found, invalid_auth and friends, so DELIVERY IS THE BODY'S
// `ok`, never the HTTP status: 27 `seat_disconnected` alerts were recorded
// delivered on 2026-09-24 against a placeholder webhook URL precisely
// because the old code trusted `res.ok`. A 429 is recorded undelivered with
// its Retry-After and never retried inside the action; within one standing
// sweep, the posts after a 429 are not attempted at all (recorded
// undelivered, same Retry-After). The bot token is never logged, never
// returned, never written to a run document; the only place it appears is
// the Authorization header of the one fetch.
//
// ===========================================================================
// OPEN ISSUES, named rather than guessed (attio.ts's own header does the
// same):
// ===========================================================================
//   1. ADDING A REAL `alertedAt` FIELD is a schema.ts change outside this
//      package's allowed files (see E above). The `runs` document is the
//      full, load-bearing substitute, not a stopgap.
//   2. RESOLVED (2026-09-19, review fix): nothing scheduled the standing
//      conditions and crons.ts is fixed by WPU2 at four crons, outside this
//      package's allowed list. Folded into the existing "poll unipile"
//      cron instead of widening the file list: `runStandingAlertsSweep` is
//      now a plain exported function (F below) that poll.ts's `run` action
//      calls directly, inline, once per full poll cycle — no new scheduled
//      job, no crons.ts change. `sweepStandingAlerts` itself stays an
//      addressable action for a future fifth cron.
//   3. `raise`'s ARGS SHAPE IS FIXED BY THE UNIT SPEC (kind, at, seatId?,
//      outboxId?, enrollmentId?, actionEventId?, runId?, detail?) and
//      cannot carry the richer named facts four of §9.4's five texts need
//      (checkpoint_type, code, pct, n, signal, seat_a, seat_b, step,
//      next_n). `raise` therefore renders best-effort from seatId/time
//      alone; a kind that needs those richer facts renders with
//      `renderAlert`'s "unknown" fallback for the missing fields rather
//      than crashing. Today's only `raise` caller (U1's `report.ts`, kind
//      `ledger_unbalanced`) uses the generic template and is unaffected.
//      `slack` and `sweepStandingAlerts` build richer facts because they
//      load real rows through their own internalQueries.
//   4. `recordAlert`'s inserted document needs `seatId` "when known" (E's
//      own wording) but the unit spec's literal args list for it is
//      `{kind, at, rowId, delivered, detail}` — no `seatId`. There is no
//      other way for the caller to supply it, so `seatId` is added as an
//      additional OPTIONAL arg. `detail` is accepted but deliberately never
//      written into the `runs` document (the schema has no field for it,
//      and it is exactly the field a caller might carry a webhook URL or a
//      credential in — the simplest guarantee against ever persisting one
//      is to never persist `detail` at all, for any kind).
//   5. `sweepStandingAlerts`' day-cap-hit detection reads `dayPlans` and
//      `slots` (owned by WPU1/WPU4, not this unit) read-only: a seat's cap
//      is "hit" when its latest non-superseded day plan for today has zero
//      `open` slots left, and `capHitAt` is the latest `consumedAt` among
//      them. If either table's shape drifts under this file, the read
//      degrades to "no day-cap conditions found" rather than throwing —
//      documented here, not silently assumed correct.
//   6. WHERE THE SLACK ERROR STRING LIVES (WPU16). The `runs` schema has no
//      free-text field and schema.ts is outside WPU16's files, so an
//      undelivered alert carries Slack's error code (and a 429's
//      Retry-After) as a suffix on the LAST segment of its runId:
//      `alert:<kind>:<rowId>:<at>#<error>[;retry_after=<n>s]`. report.ts's
//      `parseAlertRunId` takes kind from parts[1] and rowId from
//      parts[2..-1], ignoring the last segment, so the daily report still
//      names the alert correctly (alerts.test.ts pins this against the real
//      report:daily). A delivered alert's runId is unchanged. The proper
//      home is an `error` field on `runs` plus report.ts surfacing it in
//      `alerts.undelivered` — a schema.ts + report.ts change for a later
//      package.
//   7. `_generated/server.d.ts` is outside WPU16's files and is regenerated
//      only by `npx convex codegen` (deploy.sh pushes with `--codegen
//      disable`), so until that runs after the next deploy the typed `env`
//      still lists SLACK_WEBHOOK_URL and not the two new variables.
//      `slackConfigFromEnv` reads them through `env` widened to a string
//      record, which compiles before and after the regeneration.

import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalAction, internalMutation, internalQuery, env } from "./_generated/server";
import type { ActionCtx, QueryCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";
import schema from "./schema";
import { localDateKey, seatDayKey, zonedFields } from "./timezones";
import { SENDING_SWEEP_AGE_MS } from "./sequence";
import { evaluateSeatAlerts, expectedProxyCountryOf } from "./seats";
import { ACCEPT_RATE_ENFORCED, ACCEPT_RATE_REVIEW_AFTER_INVITES, ACCEPT_RATE_REVIEW_FROM } from "./governor";
import { ATTIO_BASE } from "./suppression";

// ---------------------------------------------------------------------------
// Bounded-read caps (guidelines.md: withIndex + .take(CAP), never .collect()).
// ---------------------------------------------------------------------------
export const ALERTS_SEAT_SCAN_CAP = 50;
export const ALERTS_OUTBOX_SCAN_CAP = 200;
export const ALERTS_ENROLLMENT_SCAN_CAP = 200;
export const ALERTS_DAY_PLAN_SCAN_CAP = 5;
export const ALERTS_SLOT_SCAN_CAP = 50;
// 2026-10-19 A1: a poll on one seat that failed this many times in a row.
export const POLL_FAILING_RUN = 3;
// 2026-10-19 A1/A2: the sweep runs every 30 minutes and has no memory, so a
// standing condition re-posts every pass (261 seat_disconnected posts so
// far). The kinds below post at most once per row per 24h.
export const ALERT_REPEAT_MS = 24 * 60 * 60 * 1000;
export const ALERTS_RUN_SCAN_CAP = 3000;

// ===========================================================================
// B. THE CLOSED ALERT VOCABULARY
// ===========================================================================

export const ALERT_KINDS = [
  "accept_rate_collapse",
  "attio_mirror_failed",
  "checkpoint_or_rate_signal",
  "day_cap_early",
  "indeterminate",
  "ledger_unbalanced",
  "penalty",
  "pending_invites_high",
  "poll_failing",
  // 2026-10-08: the two prospect pings (a LinkedIn reply, an accepted
  // invite), the LinkedIn twin of the email positive-reply alert, and the
  // proxy-country hold on a real seat.
  "prospect_accepted",
  "prospect_replied",
  "ramp_step_passed",
  "row_needs_human",
  "row_stuck_sending",
  "run_raised",
  "seat_blocked_uncertain",
  "seat_disconnected",
  "seat_dormant",
  "seat_errored",
  "seat_halt_unattended",
  "seat_locked",
  "seat_proxy_mismatch",
  "two_seat_incident",
] as const;

export type AlertKind = (typeof ALERT_KINDS)[number];

// Aligned with seats.ts's own ALERT_META where the two vocabularies
// overlap (seat_disconnected/seat_errored/checkpoint_or_rate_signal/
// accept_rate_collapse); the rest have no seats.ts counterpart (they are
// row- or run-level, not seat-level) and are assigned from PRD §3.8/§4.7's
// own urgency language.
export const ALERT_SEVERITY: Record<AlertKind, "page" | "notify" | "escalate"> = {
  accept_rate_collapse: "notify", // seats.ts ALERT_META["alert:accept_rate_floor"] = notify
  attio_mirror_failed: "notify", // PRD §3.8: five consecutive failures raise one line; not a page
  checkpoint_or_rate_signal: "page", // seats.ts ALERT_META["alert:checkpoint_outside_connect"] = page
  day_cap_early: "notify", // an anomaly worth same-day attention, not a halt
  indeterminate: "page", // a charged, uncertain send blocks the seat's one write lane
  ledger_unbalanced: "escalate", // a ledger-law violation surfaced by the daily report, not a live hazard
  pending_invites_high: "notify", // seats.ts ALERT_META["alert:pending_invites_250"] = notify
  penalty: "notify", // informational: a penalty charge already happened
  poll_failing: "page", // 2026-10-19 A1: detection is blind on that seat until fixed
  prospect_accepted: "notify", // good news: a prospect accepted an invite
  prospect_replied: "notify", // good news that needs a human answer, like the email positive reply
  ramp_step_passed: "notify", // a deliberate positive signal, not an incident
  row_needs_human: "notify", // a specific stuck row, same-day review
  row_stuck_sending: "page", // a crashed in-flight send, same urgency as a checkpoint
  run_raised: "notify", // the generic bucket for a raise() with no more specific kind
  seat_blocked_uncertain: "page", // the seat's one write lane is stuck until reconciled
  seat_disconnected: "page", // seats.ts ALERT_META["alert:seat_disconnected"] = page
  seat_dormant: "notify", // seats.ts ALERT_META["alert:dormancy_day3"] = notify
  seat_halt_unattended: "escalate", // seats.ts ALERT_META["alert:halt_unattended"] = escalate
  seat_locked: "page", // seats.ts ALERT_META["alert:seat_locked"] = page
  seat_errored: "notify", // seats.ts ALERT_META["alert:seat_errored_proxy"] = notify
  seat_proxy_mismatch: "page", // seats.ts ALERT_META["alert:proxy_country_mismatch"] = page: a real seat's writes are held
  two_seat_incident: "page", // §9.5's all-seats halt: the highest urgency in the vocabulary
};

// ===========================================================================
// C. renderAlert — PURE. No ctx, no clock, no fetch.
// ===========================================================================

export type AlertFacts = {
  rowId?: string;
  seatName?: string;
  checkpointType?: string;
  code?: string;
  time?: string;
  pct?: number;
  n?: number;
  signal?: string;
  seatA?: string;
  seatB?: string;
  step?: string;
  nextN?: number;
  status?: "disconnected" | "errored" | "degraded";
  owner?: "Luka" | "Mahan" | "Filip";
  /** seat_proxy_mismatch: the country the seat's last health read showed
   * (lower-case, or "unknown"). */
  proxyCountry?: string;
  /** seat_proxy_mismatch: the seat's own expected country (lower-case;
   * per seat since 2026-10-08, "ae" for a seat with no setting). */
  expectedProxyCountry?: string;
  /** accept_rate_collapse: overrides governor.ts ACCEPT_RATE_ENFORCED (tests). */
  acceptRateEnforced?: boolean;
  // Free text a caller (raise()'s own `detail` argument, in particular) may
  // carry. renderAlert NEVER reads this field, for ANY kind, including the
  // "unknown kind" fallback below — it is exactly the field that might
  // carry a URL, a hosted-auth link, a webhook URL or an API key, and the
  // simplest guarantee against ever rendering one into a Slack message is
  // that this function never looks at it at all.
  detail?: string;
};

function f(value: string | number | undefined, fallback = "unknown"): string {
  return value === undefined ? fallback : String(value);
}

/** PRD §9.4's five texts, verbatim, with placeholders filled from `facts`.
 * Every other kind — closed-vocabulary or not — renders a generic line
 * rather than throwing (unit instruction B: an alert that refuses to fire
 * is worse than an ugly one). */
export function renderAlert(kind: string, facts: AlertFacts): string {
  switch (kind) {
    case "checkpoint_or_rate_signal":
      return (
        `:rotating_light: LinkedIn engine, seat \`${f(facts.seatName)}\` hit a checkpoint ` +
        `(\`${f(facts.checkpointType)}\`) / rate signal (\`${f(facts.code)}\`) at \`${f(facts.time)}\`. ` +
        `Sending on this seat is halted automatically, no retry attempted. <@Luka> / <@Mahan>: open ` +
        `LinkedIn directly on this account, screenshot whatever it shows, and reply here with what you ` +
        `see. Do not reconnect the seat in Unipile until this thread is closed.`
      );

    // §9.4's "Account disconnected or errored" text covers BOTH cases —
    // these are that one text's two cases, not two separate texts (unit
    // instruction C).
    case "seat_disconnected":
    case "seat_errored": {
      const status = facts.status ?? (kind === "seat_disconnected" ? "disconnected" : "errored");
      return (
        `:warning: LinkedIn engine, seat \`${f(facts.seatName)}\` status flipped to \`${status}\` at ` +
        `\`${f(facts.time)}\`. Halted automatically. This can be a checkpoint gone unanswered, a proxy ` +
        `failure, or LinkedIn revoking the session. <@${facts.owner ?? "Luka"}>: check the LinkedIn app ` +
        `for a banner before doing anything else.`
      );
    }

    case "accept_rate_collapse":
      // 2026-10-19 S3: while ACCEPT_RATE_ENFORCED is off the engine only
      // flags, so the text must not promise a halved cap or a halt.
      if (!(facts.acceptRateEnforced ?? ACCEPT_RATE_ENFORCED)) {
        return (
          `:chart_with_downwards_trend: LinkedIn engine, seat \`${f(facts.seatName)}\`'s rolling 30-day ` +
          `accept rate is \`${f(facts.pct)}\`% over \`${f(facts.n)}\` invitations, under the 20% floor. ` +
          `Flag only: the engine is not halving or halting this seat (ACCEPT_RATE_ENFORCED is off until Luka decides).`
        );
      }
      // The PRD text itself reuses `<n>` for both the invitation
      // denominator and the halved daily cap — rendered verbatim, so both
      // spots read from the same `facts.n`.
      return (
        `:chart_with_downwards_trend: LinkedIn engine, seat \`${f(facts.seatName)}\`'s rolling 30-day ` +
        `accept rate is \`${f(facts.pct)}\`% over \`${f(facts.n)}\` invitations, under the 20% floor. ` +
        `Ramp frozen and tomorrow's drawn cap halved to \`${f(facts.n)}\`/day until it recovers (§2.3). ` +
        `This does not halt sending by itself, but two consecutive weeks under 20% escalates, and under ` +
        `15% the seat halts automatically.`
      );

    case "two_seat_incident":
      return (
        `:sos: LinkedIn engine, the same signal (\`${f(facts.signal)}\`) fired on two seats within 24h: ` +
        `\`${f(facts.seatA)}\`, \`${f(facts.seatB)}\`. All LinkedIn seats halted automatically pending a ` +
        `shared-cause check (Unipile status, proxy, webhook delivery). <@Luka>: this needs a human call ` +
        `before anything resumes.`
      );

    case "seat_proxy_mismatch":
      return (
        `:warning: LinkedIn engine, seat \`${f(facts.seatName)}\`'s Unipile proxy reads ` +
        `\`${f(facts.proxyCountry).toUpperCase()}\`, not this seat's expected ` +
        `\`${f(facts.expectedProxyCountry ?? "ae").toUpperCase()}\`, at \`${f(facts.time)}\`. ` +
        `Sending on this seat is held (reads continue) until a health read shows ` +
        `\`${f(facts.expectedProxyCountry ?? "ae").toUpperCase()}\` again. ` +
        `<@${facts.owner ?? "Luka"}>: no VPN on this account; the operator fixes the proxy country ` +
        `(tools/linkedin/CLAUDE.md, "Proxy not in the seat's country"), or you reconnect from your normal network.`
      );

    // 2026-10-19 A1/A2: conditions that used to show only in control:status.
    case "poll_failing":
      return (
        `:warning: LinkedIn engine, the \`${f(facts.code)}\` poll on seat \`${f(facts.seatName)}\` has failed ` +
        `${POLL_FAILING_RUN} times in a row (last at \`${f(facts.time)}\`). Accepts, replies or pending ` +
        `invites on this seat are not being seen. Check the poll's actionEvents errorType.`
      );

    case "seat_halt_unattended":
      return (
        `:hourglass: LinkedIn engine, seat \`${f(facts.seatName)}\` has been halted (\`${f(facts.code)}\`) ` +
        `for more than a day with no release. <@${facts.owner ?? "Luka"}>: look, then \`control:release\` or leave it.`
      );

    case "seat_dormant":
      return (
        `:zzz: LinkedIn engine, seat \`${f(facts.seatName)}\` has made no LinkedIn write in \`${f(facts.n)}\` days.`
      );

    case "pending_invites_high":
      return (
        `:warning: LinkedIn engine, seat \`${f(facts.seatName)}\` has \`${f(facts.n)}\` pending invitations ` +
        `(alarm 250, sending stops at 350).`
      );

    case "seat_locked":
      return (
        `:lock: LinkedIn engine, seat \`${f(facts.seatName)}\` reads as locked in Unipile at \`${f(facts.time)}\`. ` +
        `<@${facts.owner ?? "Luka"}>: open LinkedIn on this account and check for a banner.`
      );

    case "ramp_step_passed":
      return (
        `:white_check_mark: LinkedIn engine, seat \`${f(facts.seatName)}\` cleared ramp step ` +
        `\`${f(facts.step)}\` (\`${f(facts.n)}\`/day, accept rate \`${f(facts.pct)}\`%, zero checkpoints ` +
        `in 7 days). Cap raised to \`${f(facts.nextN)}\`/day starting tomorrow.`
      );

    default:
      // row_needs_human, row_stuck_sending, seat_blocked_uncertain,
      // ledger_unbalanced, run_raised, penalty, indeterminate,
      // attio_mirror_failed, day_cap_early, and any string a future caller
      // passes that this vocabulary has never heard of. NEVER reads
      // facts.detail — see the AlertFacts.detail comment.
      return (
        `:grey_question: LinkedIn engine, alert \`${kind}\` on row \`${f(facts.rowId)}\`` +
        `${facts.seatName !== undefined ? ` (seat \`${facts.seatName}\`)` : ""} at \`${f(facts.time)}\`. ` +
        `See the next daily report for detail.`
      );
  }
}

// ===========================================================================
// D. postSlack — ONE attempt, no retry, no backoff, no re-schedule.
// ===========================================================================

export const SLACK_POST_MESSAGE_URL = "https://slack.com/api/chat.postMessage";

/** The Nairon Slack app's bot token and the alerts channel id. */
export type SlackConfig = { token: string; channel: string };

/** `ok` is Slack's own body `ok` and nothing else. `error` is Slack's error
 * code (not_in_channel, invalid_auth, ratelimited, ...) or a local one
 * (not_configured, network_error, unreadable_body); null when delivered.
 * `retryAfterSec` is set only on a 429. Never carries the token. */
export type SlackPostResult = {
  ok: boolean;
  status: number | null;
  error: string | null;
  retryAfterSec: number | null;
};

/** Reads the two variables through `env` widened to a string record (see
 * OPEN ISSUE 7). A missing one comes back "" and postSlack answers
 * `not_configured` without a fetch. */
export function slackConfigFromEnv(): SlackConfig {
  const vars: Readonly<Record<string, string | undefined>> = env;
  return { token: vars.SLACK_BOT_TOKEN ?? "", channel: vars.SLACK_ALERTS_CHANNEL ?? "" };
}

/** Slack's error codes are short snake_case strings. Anything else a body
 * carries is cut to that alphabet and 64 characters before it can reach a
 * run document. */
export function slackErrorCode(raw: unknown): string {
  const code = typeof raw === "string" ? raw.replace(/[^A-Za-z0-9_]/g, "").slice(0, 64) : "";
  return code === "" ? "slack_error_unspecified" : code;
}

function retryAfterSeconds(header: string | null): number | null {
  if (header === null || header.trim() === "") return null;
  const n = Number(header.trim());
  return Number.isFinite(n) && n >= 0 ? Math.round(n) : null;
}

/** PRD §3.8: "an alert is one attempt". ONE fetch at most, never a retry,
 * never a throw: a Slack outage must never fail the caller (the safety
 * action is always the halt, never the alert). Delivery is the response
 * BODY's `ok` (Slack answers 200 with ok:false on errors); a 429 is
 * undelivered with its Retry-After. The token rides only in the
 * Authorization header — never logged, never returned. */
export async function postSlack(
  config: SlackConfig,
  text: string,
  fetchImpl: typeof fetch = globalThis.fetch,
  // Block Kit, for the prospect pings (2026-10-08). `text` stays the
  // notification fallback; the body carries `blocks` only when given, so
  // every older alert posts the `{channel, text}` it always did (plus the no-preview flags).
  blocks?: readonly unknown[],
): Promise<SlackPostResult> {
  if (config.token === "" || config.channel === "") {
    return { ok: false, status: null, error: "not_configured", retryAfterSec: null };
  }
  let res: Response;
  try {
    res = await fetchImpl(SLACK_POST_MESSAGE_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        Authorization: `Bearer ${config.token}`,
      },
      // No link or media previews under a card (Luka 2026-11-16: "is there anyway that we can avoid these previews completely?").
      body: JSON.stringify({
        channel: config.channel,
        text,
        unfurl_links: false,
        unfurl_media: false,
        ...(blocks === undefined ? {} : { blocks }),
      }),
      signal: AbortSignal.timeout(8000),
    });
  } catch {
    return { ok: false, status: null, error: "network_error", retryAfterSec: null };
  }
  if (res.status === 429) {
    return { ok: false, status: 429, error: "ratelimited", retryAfterSec: retryAfterSeconds(res.headers.get("retry-after")) };
  }
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  const parsed = typeof body === "object" && body !== null ? (body as { ok?: unknown; error?: unknown }) : null;
  if (parsed === null || typeof parsed.ok !== "boolean") {
    return { ok: false, status: res.status, error: "unreadable_body", retryAfterSec: null };
  }
  if (parsed.ok) {
    return { ok: true, status: res.status, error: null, retryAfterSec: null };
  }
  return { ok: false, status: res.status, error: slackErrorCode(parsed.error), retryAfterSec: null };
}

// ===========================================================================
// E. THE DURABLE OUTCOME RECORD (see file header).
// ===========================================================================

export const ALERT_RUN_KIND = "alert";

/** `alert:<kind>:<rowId>:<at>` for a delivered alert (unchanged since
 * WPU10); an undelivered one appends `#<error>[;retry_after=<n>s]` to the
 * last segment (OPEN ISSUE 6). The suffix never contains a colon, so
 * report.ts's parseAlertRunId still reads kind and rowId correctly. */
export function alertRunId(
  kind: string,
  rowId: string,
  at: number,
  outcome: { delivered: boolean; error?: string; retryAfterSec?: number },
): string {
  const base = `alert:${kind}:${rowId}:${at}`;
  if (outcome.delivered) return base;
  const retry = outcome.retryAfterSec !== undefined ? `;retry_after=${Math.round(outcome.retryAfterSec)}s` : "";
  return `${base}#${slackErrorCode(outcome.error ?? "undelivered")}${retry}`;
}

export const recordAlert = internalMutation({
  args: {
    kind: v.string(),
    at: v.number(),
    rowId: v.string(),
    delivered: v.boolean(),
    // See OPEN ISSUE 4: not in the unit spec's literal args list, added
    // because the inserted document needs it "when known" and no other
    // argument supplies it.
    seatId: v.optional(v.id("seats")),
    // Accepted, never persisted (OPEN ISSUE 4).
    detail: v.optional(v.string()),
    // WPU16: Slack's error code and a 429's Retry-After, persisted in the
    // runId suffix of an undelivered alert (OPEN ISSUE 6).
    error: v.optional(v.string()),
    retryAfterSec: v.optional(v.number()),
  },
  returns: v.null(),
  handler: async (ctx, args) => {
    await ctx.db.insert("runs", {
      runId: alertRunId(args.kind, args.rowId, args.at, {
        delivered: args.delivered,
        error: args.error,
        retryAfterSec: args.retryAfterSec,
      }),
      kind: ALERT_RUN_KIND,
      seatId: args.seatId,
      startedAt: args.at,
      endedAt: Date.now(),
      // Deliberate: an alert is not a ledger stage, and inventing one would
      // put a name outside reasons.ts's closed stage vocabulary into the
      // runs table. An empty array folds to nothing in the daily roll-up
      // and is vacuously balanced (arrived 0 == passed 0 + stopped 0).
      stages: [],
      applied: args.delivered,
      balanced: true,
      expiresAt: args.at + 90 * 864e5,
    });
    return null;
  },
});

type RecordAlertArgs = {
  kind: string;
  at: number;
  rowId: string;
  delivered: boolean;
  seatId?: Id<"seats">;
  detail?: string;
  error?: string;
  retryAfterSec?: number;
};

const RECORD_ALERT_REF = makeFunctionReference<"mutation", RecordAlertArgs, null>("alerts:recordAlert");

type AlertRecordFacts = Omit<RecordAlertArgs, "delivered" | "error" | "retryAfterSec">;

/** Records one attempt's outcome: applied = Slack's body `ok`, plus the
 * error code and Retry-After when it was not delivered. */
async function recordOutcome(ctx: ActionCtx, facts: AlertRecordFacts, result: SlackPostResult): Promise<void> {
  await ctx.runMutation(RECORD_ALERT_REF, {
    ...facts,
    delivered: result.ok,
    error: result.ok ? undefined : (result.error ?? undefined),
    retryAfterSec: result.retryAfterSec ?? undefined,
  });
}

/** The kinds allowed to post, from the deployment's `SLACK_ALERT_KINDS`
 * (comma-separated). Unset or empty: every kind posts. Luka 2026-11-10
 * set it to the prospect pings only ("keep replies and connects. delete
 * all seat problems all other garbage"). */
export function slackPostedKinds(): ReadonlySet<string> | null {
  const vars: Readonly<Record<string, string | undefined>> = env;
  const kinds = (vars.SLACK_ALERT_KINDS ?? "").split(",").map((k) => k.trim()).filter(Boolean);
  return kinds.length > 0 ? new Set(kinds) : null;
}

/** The one path every entry point shares: post once, record once. A muted
 * kind is recorded as handled (so standing conditions don't re-raise every
 * sweep) with a muted note, and never reaches Slack. */
async function postAndRecord(
  ctx: ActionCtx,
  text: string,
  facts: AlertRecordFacts,
  blocks?: readonly unknown[],
): Promise<SlackPostResult> {
  const posted = slackPostedKinds();
  if (posted !== null && !posted.has(facts.kind)) {
    const muted: SlackPostResult = { ok: true, status: null, error: null, retryAfterSec: null };
    const detail = [facts.detail, "muted: not posted to Slack"].filter(Boolean).join(" · ");
    await recordOutcome(ctx, { ...facts, detail }, muted);
    return muted;
  }
  const result = await postSlack(slackConfigFromEnv(), text, globalThis.fetch, blocks);
  await recordOutcome(ctx, facts, result);
  return result;
}

// ===========================================================================
// A. THE TWO ENTRY POINTS
// ===========================================================================

type EventFacts = {
  seatId: Id<"seats">;
  seatName: string;
  time: string;
  status?: "disconnected" | "errored" | "degraded";
};

function statusForSlack(status: Doc<"seats">["unipileStatus"]): "disconnected" | "errored" | "degraded" | undefined {
  return status === "disconnected" || status === "errored" || status === "degraded" ? status : undefined;
}

/** Loads the actionEvent + its seat's display facts. An action has no
 * `ctx.db` — this is the internalQuery `slack` reads through. */
export const loadEventFacts = internalQuery({
  args: { eventId: v.id("actionEvents") },
  returns: v.union(
    v.object({
      seatId: v.id("seats"),
      seatName: v.string(),
      time: v.string(),
      status: v.optional(v.union(v.literal("disconnected"), v.literal("errored"), v.literal("degraded"))),
    }),
    v.null(),
  ),
  handler: async (ctx, args): Promise<EventFacts | null> => {
    const event = await ctx.db.get("actionEvents", args.eventId);
    if (event === null) return null;
    const seat = await ctx.db.get("seats", event.seatId);
    return {
      seatId: event.seatId,
      seatName: seat?.label ?? seat?.seatId ?? String(event.seatId),
      time: new Date(event.chargeAt).toISOString(),
      status: seat === undefined || seat === null ? undefined : statusForSlack(seat.unipileStatus),
    };
  },
});

const LOAD_EVENT_FACTS_REF = makeFunctionReference<"query", { eventId: Id<"actionEvents"> }, EventFacts | null>(
  "alerts:loadEventFacts",
);

/** `send.ts` and `attio.ts` ALREADY declare and schedule this exact shape —
 * see the file header. Renaming or reshaping it breaks two live call
 * sites. */
export const slack = internalAction({
  args: { eventId: v.id("actionEvents"), kind: v.string() },
  returns: v.null(),
  handler: async (ctx, args) => {
    const facts = await ctx.runQuery(LOAD_EVENT_FACTS_REF, { eventId: args.eventId });
    const at = Date.now();
    const text = renderAlert(
      args.kind,
      facts === null
        ? { rowId: String(args.eventId), time: new Date(at).toISOString() }
        : { rowId: String(args.eventId), seatName: facts.seatName, time: facts.time, status: facts.status },
    );
    await postAndRecord(ctx, text, {
      kind: args.kind,
      at,
      rowId: String(args.eventId),
      seatId: facts?.seatId,
    });
    return null;
  },
});

export const loadSeatName = internalQuery({
  args: { seatId: v.id("seats") },
  returns: v.union(v.string(), v.null()),
  handler: async (ctx, args) => {
    const seat = await ctx.db.get("seats", args.seatId);
    return seat === null ? null : (seat.label ?? seat.seatId);
  },
});

const LOAD_SEAT_NAME_REF = makeFunctionReference<"query", { seatId: Id<"seats"> }, string | null>(
  "alerts:loadSeatName",
);

/** The general entry point (see file header, and OPEN ISSUE 3): an
 * unbalanced ledger, a stuck row and a two-seat incident have no
 * `actionEvents._id` to attach. */
export type AlertRaiseArgs = {
  kind: string;
  at: number;
  seatId?: Id<"seats">;
  outboxId?: Id<"outbox">;
  enrollmentId?: Id<"enrollments">;
  actionEventId?: Id<"actionEvents">;
  runId?: string;
  detail?: string;
};

export const raise = internalAction({
  args: {
    kind: v.string(),
    at: v.number(),
    seatId: v.optional(v.id("seats")),
    outboxId: v.optional(v.id("outbox")),
    enrollmentId: v.optional(v.id("enrollments")),
    actionEventId: v.optional(v.id("actionEvents")),
    runId: v.optional(v.string()),
    detail: v.optional(v.string()),
  },
  returns: v.null(),
  handler: async (ctx, rawArgs) => {
    const args: AlertRaiseArgs = rawArgs;
    const rowId =
      args.outboxId !== undefined
        ? String(args.outboxId)
        : args.enrollmentId !== undefined
          ? String(args.enrollmentId)
          : args.actionEventId !== undefined
            ? String(args.actionEventId)
            : args.seatId !== undefined
              ? String(args.seatId)
              : (args.runId ?? `raise:${args.kind}:${args.at}`);

    const seatName =
      args.seatId !== undefined ? ((await ctx.runQuery(LOAD_SEAT_NAME_REF, { seatId: args.seatId })) ?? undefined) : undefined;

    const text = renderAlert(args.kind, {
      rowId,
      seatName,
      time: new Date(args.at).toISOString(),
    });
    await postAndRecord(ctx, text, {
      kind: args.kind,
      at: args.at,
      rowId,
      seatId: args.seatId,
      detail: args.detail,
    });
    return null;
  },
});

// ===========================================================================
// F. STANDING CONDITIONS
// ===========================================================================

export const MID_AFTERNOON_HOUR = 15;

export type SeatDayCapFact = { seatId: string; timezone: string; capHitAt: number };
export type StuckSendingFact = { id: string; seatId?: Id<"seats">; sendingAt: number };
export type NeedsHumanFact = { id: string; table: "outbox" | "enrollments" };
export type PollFailingFact = { seatId: string; type: string; lastAt: number };

export type StandingFacts = {
  now: number;
  seats: Doc<"seats">[];
  dayCapHits: SeatDayCapFact[];
  stuckSendingOutbox: StuckSendingFact[];
  needsHumanRows: NeedsHumanFact[];
  /** 2026-10-19 A1: polls whose last POLL_FAILING_RUN attempts all failed. */
  pollFailures?: PollFailingFact[];
  /** `${kind}:${rowId}` of every alert delivered in the last ALERT_REPEAT_MS. */
  recentAlertKeys?: string[];
  /** 2026-10-19 (b): engine invites each seat has sent since
   * ACCEPT_RATE_REVIEW_FROM, capped at ACCEPT_RATE_REVIEW_AFTER_INVITES. A
   * seat listed below the cap posts no accept_rate_collapse. Absent (older
   * callers, tests) = no hold, the alert posts as before. */
  acceptReviewInvites?: AcceptReviewFact[];
};

export type AcceptReviewFact = { seatId: string; invites: number };

export type StandingCondition = { kind: AlertKind; rowId: string; detail: string };

// 2026-10-19 A2: seat alerts evaluateSeatAlerts raised that only ever showed
// in control:status. Each posts at most once per seat per ALERT_REPEAT_MS.
const SEAT_ALERT_TO_KIND: Partial<Record<string, AlertKind>> = {
  "alert:accept_rate_floor": "accept_rate_collapse",
  "alert:halt_unattended": "seat_halt_unattended",
  "alert:dormancy_day3": "seat_dormant",
  "alert:checkpoint_outside_connect": "checkpoint_or_rate_signal",
  "alert:send_halt_signal": "checkpoint_or_rate_signal",
  "alert:pending_invites_250": "pending_invites_high",
  "alert:seat_locked": "seat_locked",
};
// row_needs_human joined 2026-10-23: two closed invites re-posted every
// 30-minute pass for a day (~90 lines in #alerts) before anyone acted.
const ONCE_A_DAY_KINDS: ReadonlySet<string> = new Set<string>([...Object.values(SEAT_ALERT_TO_KIND), "poll_failing", "row_needs_human"] as string[]);

/** PURE. Evaluates the five standing conditions from already-fetched facts
 * — no ctx, no clock, no fetch (unit instruction F). */
export function standingAlerts(facts: StandingFacts): StandingCondition[] {
  const out: StandingCondition[] = [];

  // Seat-side: disconnected/errored (REUSE evaluateSeatAlerts rather than
  // re-deriving §4.7's seven alerts, unit instruction F) plus the
  // uncertain-attempt condition, which is a plain field read.
  for (const seat of facts.seats) {
    const reviewInvites = facts.acceptReviewInvites?.find((f) => f.seatId === seat.seatId)?.invites;
    const acceptAlertHeld = reviewInvites !== undefined && reviewInvites < ACCEPT_RATE_REVIEW_AFTER_INVITES;
    for (const a of evaluateSeatAlerts(seat, facts.now)) {
      if (a.id === "alert:accept_rate_floor" && acceptAlertHeld) continue; // Luka 2026-10-19: 300 invites first
      if (a.id === "alert:seat_disconnected") {
        out.push({ kind: "seat_disconnected", rowId: seat.seatId, detail: a.detail });
      } else if (a.id === "alert:seat_errored_proxy") {
        out.push({ kind: "seat_errored", rowId: seat.seatId, detail: a.detail });
      } else if (a.id === "alert:proxy_country_mismatch") {
        out.push({ kind: "seat_proxy_mismatch", rowId: seat.seatId, detail: a.detail });
      } else {
        const kind = SEAT_ALERT_TO_KIND[a.id];
        if (kind !== undefined) out.push({ kind, rowId: seat.seatId, detail: a.detail });
      }
    }
    if (seat.activeAttemptState === "uncertain") {
      out.push({
        kind: "seat_blocked_uncertain",
        rowId: seat.seatId,
        detail: `activeAttemptId=${seat.activeAttemptId ?? "unknown"}`,
      });
    }
  }

  // A day cap hit before mid-afternoon, in the SEAT'S OWN ZONE — never UTC.
  for (const hit of facts.dayCapHits) {
    // Hours of the SEAT day (2026-10-19): a cap hit at 00:30 seat-local in
    // the 00:00-02:00 tail is hour 24 of the day before, never "early".
    const dateKey = seatDayKey(hit.capHitAt, hit.timezone);
    const sameDate = dateKey === localDateKey(hit.capHitAt, hit.timezone);
    const hour = zonedFields(hit.capHitAt, hit.timezone).hour + (sameDate ? 0 : 24);
    if (hour < MID_AFTERNOON_HOUR) {
      out.push({
        kind: "day_cap_early",
        rowId: `${hit.seatId}:${dateKey}`,
        detail: `capHitAt=${new Date(hit.capHitAt).toISOString()} localHour=${hour}`,
      });
    }
  }

  // Any outbox row still `sending` past SENDING_SWEEP_AGE_MS — imported
  // from sequence.ts, never redeclared (unit instruction F).
  for (const row of facts.stuckSendingOutbox) {
    if (facts.now - row.sendingAt > SENDING_SWEEP_AGE_MS) {
      out.push({
        kind: "row_stuck_sending",
        rowId: row.id,
        detail: `sendingAt=${new Date(row.sendingAt).toISOString()}`,
      });
    }
  }

  // Any row in needs_human, outbox or enrollments alike.
  for (const row of facts.needsHumanRows) {
    out.push({ kind: "row_needs_human", rowId: row.id, detail: `table=${row.table}` });
  }

  // 2026-10-19 A1: a poll failing run after run on one seat (luka-main's
  // invite poll failed 172 times over 11 days with nobody told).
  for (const p of facts.pollFailures ?? []) {
    out.push({ kind: "poll_failing", rowId: `${p.seatId}:${p.type}`, detail: `lastAt=${new Date(p.lastAt).toISOString()}` });
  }

  const recent = new Set(facts.recentAlertKeys ?? []);
  return out.filter((c) => !(ONCE_A_DAY_KINDS.has(c.kind) && recent.has(`${c.kind}:${c.rowId}`)));
}

/** `alert:<kind>:<rowId>:<at>` (delivered runs carry no `#error` suffix) ->
 * `<kind>:<rowId>`. rowId may itself contain ':'. */
export function alertKeyOfRunId(runId: string): string | null {
  if (!runId.startsWith("alert:") || runId.includes("#")) return null;
  const rest = runId.slice("alert:".length);
  const cut = rest.lastIndexOf(":");
  return cut > 0 ? rest.slice(0, cut) : null;
}

/** A seat's cap is "hit" when its latest non-superseded day plan for
 * TODAY (in the seat's own zone) has zero `open` slots left; `capHitAt` is
 * the latest `consumedAt` among them. Read-only, best-effort — see OPEN
 * ISSUE 5. */
async function dayCapHitForSeat(ctx: QueryCtx, seat: Doc<"seats">, now: number): Promise<SeatDayCapFact | null> {
  const dateKey = seatDayKey(now, seat.timezone);
  const plans = await ctx.db
    .query("dayPlans")
    .withIndex("by_seat_and_localDate_and_revision", (q) => q.eq("seatId", seat._id).eq("localDate", dateKey))
    .take(ALERTS_DAY_PLAN_SCAN_CAP);
  const active = plans.filter((p) => !p.superseded);
  if (active.length === 0) return null;
  const plan = active.reduce((a, b) => (b.revision > a.revision ? b : a));

  const slots = await ctx.db
    .query("slots")
    .withIndex("by_plan_and_index", (q) => q.eq("planId", plan._id))
    .take(ALERTS_SLOT_SCAN_CAP);
  if (slots.length === 0) return null;
  if (slots.some((s) => s.state === "open")) return null; // cap not fully drawn down yet

  const capHitAt = slots.reduce((max, s) => (s.consumedAt !== undefined && s.consumedAt > max ? s.consumedAt : max), 0);
  if (capHitAt === 0) return null; // nothing was ever consumed (e.g. an all-expired plan)
  return { seatId: seat.seatId, timezone: seat.timezone, capHitAt };
}

const stuckSendingReturns = v.object({ id: v.string(), seatId: v.optional(v.id("seats")), sendingAt: v.number() });
const needsHumanReturns = v.object({ id: v.string(), table: v.union(v.literal("outbox"), v.literal("enrollments")) });
const pollFailingReturns = v.object({ seatId: v.string(), type: v.string(), lastAt: v.number() });
const acceptReviewReturns = v.object({ seatId: v.string(), invites: v.number() });
// Bounded read for the 300-invite review count: every invite actionEvent on
// the seat since ACCEPT_RATE_REVIEW_FROM (dry runs and failures included,
// filtered after), so 1000 rows covers 300 sends with room to spare.
const ACCEPT_REVIEW_SCAN_CAP = 1000;
const POLL_TYPES_FOR_ALERTS = ["poll_invites", "poll_relations", "poll_messages"] as const;
const dayCapHitReturns = v.object({ seatId: v.string(), timezone: v.string(), capHitAt: v.number() });

export const loadStandingFacts = internalQuery({
  args: { now: v.number() },
  returns: v.object({
    seats: v.array(schema.doc("seats")),
    dayCapHits: v.array(dayCapHitReturns),
    stuckSendingOutbox: v.array(stuckSendingReturns),
    needsHumanRows: v.array(needsHumanReturns),
    pollFailures: v.array(pollFailingReturns),
    recentAlertKeys: v.array(v.string()),
    acceptReviewInvites: v.array(acceptReviewReturns),
  }),
  handler: async (ctx, args) => {
    const seats = await ctx.db.query("seats").withIndex("by_seatId").take(ALERTS_SEAT_SCAN_CAP);

    const dayCapHits: SeatDayCapFact[] = [];
    for (const seat of seats) {
      const hit = await dayCapHitForSeat(ctx, seat, args.now);
      if (hit !== null) dayCapHits.push(hit);
    }

    const cutoff = args.now - SENDING_SWEEP_AGE_MS;
    const stuckOutbox = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "sending").lt("sendingAt", cutoff))
      .take(ALERTS_OUTBOX_SCAN_CAP);
    const stuckSendingOutbox: StuckSendingFact[] = stuckOutbox
      .filter((r) => r.sendingAt !== undefined)
      .map((r) => ({ id: String(r._id), seatId: r.seatId, sendingAt: r.sendingAt as number }));

    const needsHumanOutbox = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "needs_human"))
      .take(ALERTS_OUTBOX_SCAN_CAP);
    const needsHumanEnrollments = await ctx.db
      .query("enrollments")
      .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", "needs_human"))
      .take(ALERTS_ENROLLMENT_SCAN_CAP);
    const needsHumanRows: NeedsHumanFact[] = [
      ...needsHumanOutbox.map((r) => ({ id: String(r._id), table: "outbox" as const })),
      ...needsHumanEnrollments.map((r) => ({ id: String(r._id), table: "enrollments" as const })),
    ];

    const pollFailures: PollFailingFact[] = [];
    for (const seat of seats) {
      for (const type of POLL_TYPES_FOR_ALERTS) {
        const last = await ctx.db
          .query("actionEvents")
          .withIndex("by_seat_and_actionType_and_chargeAt", (q) => q.eq("seatId", seat._id).eq("actionType", type))
          .order("desc")
          .take(POLL_FAILING_RUN);
        if (last.length === POLL_FAILING_RUN && last.every((e) => e.outcome === "failed")) {
          pollFailures.push({ seatId: seat.seatId, type, lastAt: last[0].chargeAt });
        }
      }
    }

    const recentRuns = await ctx.db
      .query("runs")
      .withIndex("by_startedAt", (q) => q.gte("startedAt", args.now - ALERT_REPEAT_MS))
      .take(ALERTS_RUN_SCAN_CAP);
    const recentAlertKeys: string[] = [];
    for (const r of recentRuns) {
      if (r.kind !== ALERT_RUN_KIND || !r.applied) continue;
      const key = alertKeyOfRunId(r.runId);
      if (key !== null) recentAlertKeys.push(key);
    }

    const acceptReviewInvites: AcceptReviewFact[] = [];
    for (const seat of seats) {
      const rows = await ctx.db
        .query("actionEvents")
        .withIndex("by_seat_and_actionType_and_chargeAt", (q) =>
          q.eq("seatId", seat._id).eq("actionType", "invite").gte("chargeAt", ACCEPT_RATE_REVIEW_FROM),
        )
        .take(ACCEPT_REVIEW_SCAN_CAP);
      const sent = rows.filter((e) => e.source === "machine" && e.outcome === "sent").length;
      acceptReviewInvites.push({ seatId: seat.seatId, invites: Math.min(sent, ACCEPT_RATE_REVIEW_AFTER_INVITES) });
    }

    return { seats, dayCapHits, stuckSendingOutbox, needsHumanRows, pollFailures, recentAlertKeys, acceptReviewInvites };
  },
});

const LOAD_STANDING_FACTS_REF = makeFunctionReference<
  "query",
  { now: number },
  {
    seats: Doc<"seats">[];
    dayCapHits: SeatDayCapFact[];
    stuckSendingOutbox: StuckSendingFact[];
    needsHumanRows: NeedsHumanFact[];
    pollFailures: PollFailingFact[];
    recentAlertKeys: string[];
    acceptReviewInvites: AcceptReviewFact[];
  }
>("alerts:loadStandingFacts");

/** Reads through loadStandingFacts, renders, posts once per condition, and
 * records each.
 *
 * REVIEW FIX (2026-09-19, OPEN ISSUE 2's own resolution): this used to be
 * reachable only through the `sweepStandingAlerts` action below, and
 * NOTHING called that action — no cron (crons.ts's four are fixed by WPU2
 * and not in this package's allowed list), no scheduler call, no test. Four
 * of WPU10's five specified alert conditions (seat disconnected/errored, a
 * day cap hit before mid-afternoon, a row stuck sending, a needs_human row)
 * never fired; a disconnected seat surfaced only in next morning's report,
 * up to ~19 hours later. Rather than widen this package's file list to add
 * a fifth cron (crons.ts) or raise poll.ts's own documented "at most one
 * continuation slot plus one reconciler mirror job" scheduled-job budget
 * (adding a THIRD scheduled job there would violate that invariant AND the
 * note 08 §7.6 concurrency ceiling it exists to protect), this is exported
 * as a plain async function so poll.ts's already-cron-scheduled `run`
 * action (crons.ts: "poll unipile", every 30 minutes) can call it DIRECTLY,
 * inline, the same zero-scheduled-job-cost way poll.ts already calls
 * reconcile.ts's `reconcilePass` — see the Convex guidelines: "pull out the
 * shared code into a helper async function and call that directly instead"
 * of chaining actions. `sweepStandingAlerts` below is kept as a real,
 * directly-invocable action (in case a fifth cron is ever wired to it
 * instead) and is now a thin wrapper over this. */
export async function runStandingAlertsSweep(ctx: ActionCtx, now: number): Promise<void> {
  const facts = await ctx.runQuery(LOAD_STANDING_FACTS_REF, { now });
  const conditions = standingAlerts({ now, ...facts });
  const seatsBySeatId = new Map(facts.seats.map((s) => [s.seatId, s] as const));

  // WPU16: after a 429 the rest of this sweep is not posted (Retry-After
  // has not elapsed a few milliseconds later); each remaining condition is
  // recorded undelivered with the same Retry-After. Never a retry.
  let rateLimited: SlackPostResult | null = null;

  for (const c of conditions) {
    const seatKey = c.rowId.includes(":") ? c.rowId.slice(0, c.rowId.indexOf(":")) : c.rowId;
    const seat = seatsBySeatId.get(seatKey);
    const record: AlertRecordFacts = { kind: c.kind, at: now, rowId: c.rowId, seatId: seat?._id };
    if (rateLimited !== null) {
      await recordOutcome(ctx, record, rateLimited);
      continue;
    }
    const text = renderAlert(c.kind, {
      rowId: c.rowId,
      seatName: seat?.label ?? seat?.seatId,
      time: new Date(now).toISOString(),
      // The seat's own owner is the one paged for it (PRD §4.7: "page the
      // seat owner"); two real seats since 2026-10-08.
      owner: ownerDisplay(seat?.owner),
      proxyCountry: seat?.proxyCountry,
      expectedProxyCountry: seat ? expectedProxyCountryOf(seat) : undefined,
      // 2026-10-19 A1/A2 facts for the seat-alert texts.
      code: c.kind === "poll_failing" ? c.rowId.slice(c.rowId.indexOf(":") + 1) : seat?.haltedReason,
      checkpointType: seat?.haltedReason,
      pct: c.kind === "accept_rate_collapse" && seat ? Math.round(seat.acceptRate30d * 100) : undefined,
      n:
        c.kind === "accept_rate_collapse"
          ? seat?.acceptDenominator30d
          : c.kind === "pending_invites_high"
            ? seat?.pendingInvites
            : c.kind === "seat_dormant"
              ? Number(c.detail.replace(/^.*=/, ""))
              : undefined,
    });
    const result = await postAndRecord(ctx, text, record);
    if (result.status === 429) rateLimited = result;
  }
}

export const sweepStandingAlerts = internalAction({
  args: { now: v.number() },
  returns: v.null(),
  handler: async (ctx, args) => {
    await runStandingAlertsSweep(ctx, args.now);
    return null;
  },
});

/** "mahan" -> "Mahan", "luka" -> "Luka", "filip" -> "Filip"; anything else is left to the
 * texts' own default (Luka). */
export function ownerDisplay(owner: string | undefined): "Luka" | "Mahan" | "Filip" | undefined {
  const o = (owner ?? "").trim().toLowerCase();
  if (o === "mahan") return "Mahan";
  if (o === "filip") return "Filip";
  if (o === "luka") return "Luka";
  return undefined;
}

// ===========================================================================
// G. THE PROSPECT PINGS (2026-10-08): a reply on LinkedIn, an accepted
//    invite. The LinkedIn twin of the email positive-reply alert
//    (tools/ingest/events.py `slack_alert_blocks`): a header, a fields grid
//    (person, company, campaign, seat, time in US Eastern), the reply's own
//    words, a grey footer. No links. Quiet for everything else: detect.ts
//    schedules `prospectEvent` only on the branch that writes an
//    enrollment's FIRST reply or FIRST confirmed accept, so each fires at
//    most once per enrollment. One attempt, recorded like every alert.
// ===========================================================================

export type ProspectEventKind = "replied" | "accepted";

export type ProspectAlertFacts = {
  event: ProspectEventKind;
  personName: string | null;
  jobTitle: string | null;
  companyName: string | null;
  publicIdentifier: string;
  campaignName: string;
  seatKey: string;
  owner: "Luka" | "Mahan" | "Filip" | undefined;
  replyText: string | null;
  occurredAt: number;
  /** detect.ts's accept source; "already_connected" means they were a
   * connection already (the invite was answered 422), not a fresh accept. */
  acceptSource: string | null;
};

const URL_RE = /https?:\/\/\S+/g;
export const PROSPECT_SNIPPET_CHARS = 300;

/** Slack mrkdwn needs &, <, > escaped; this also stops a reply that says
 * "<!channel>" from pinging everyone (events.py `_mrkdwn`). */
export function slackEscape(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/** "Tue, Oct 6, 2026, 7:07 PM EDT", the email alert's own format. */
export function usEastern(ms: number): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(new Date(ms));
}

/** PURE. The fallback text and the Block Kit message for one prospect
 * event. Reply words have their links replaced, as the email alert does. */
export function renderProspectAlert(facts: ProspectAlertFacts): { text: string; blocks: unknown[] } {
  const owner = facts.owner ?? "Luka";
  const name = facts.personName ?? facts.publicIdentifier;
  const who = facts.jobTitle ? `${name}, ${facts.jobTitle}` : name;
  const seat = `${owner} · ${facts.seatKey}`;
  const words = facts.replyText ? facts.replyText.replace(URL_RE, "[link]").trim() : "";
  const alreadyConnected = facts.event === "accepted" && facts.acceptSource === "already_connected";

  let text: string;
  if (facts.event === "replied") {
    text = `${name} replied on LinkedIn to ${facts.campaignName} (seat ${facts.seatKey}). Answer in LinkedIn as ${owner}.`;
    if (words) {
      const snippet = words.length <= PROSPECT_SNIPPET_CHARS ? words : `${words.slice(0, PROSPECT_SNIPPET_CHARS)}…`;
      text += ` They wrote: "${snippet}"`;
    }
  } else if (alreadyConnected) {
    text = `${name} is already connected to ${owner} on LinkedIn (${facts.campaignName}, seat ${facts.seatKey}). The sequence moves to message 1.`;
  } else {
    text = `${name} accepted ${owner}'s LinkedIn invite (${facts.campaignName}, seat ${facts.seatKey}). Message 1 goes out on the sequence's schedule.`;
  }

  // The siren marks the one that needs a human answer, as on the email
  // "🚨 Positive email reply" header (Luka, 2026-10-08); accepts carry none.
  const header =
    facts.event === "replied" ? "🚨 LinkedIn reply" : alreadyConnected ? "LinkedIn: already connected" : "LinkedIn invite accepted";
  const fields = [
    { type: "mrkdwn", text: `*Person*\n${slackEscape(who)}` },
    { type: "mrkdwn", text: `*Company*\n${slackEscape(facts.companyName ?? "not on file")}` },
    { type: "mrkdwn", text: `*Campaign*\n${slackEscape(facts.campaignName)}` },
    { type: "mrkdwn", text: `*Seat*\n${slackEscape(seat)}` },
    { type: "mrkdwn", text: `*${facts.event === "replied" ? "Received" : "Seen"} (US Eastern)*\n${usEastern(facts.occurredAt)}` },
  ];
  let body: string;
  if (facts.event === "replied") {
    const first = name.split(/\s+/)[0] || "They";
    body = words ? `*${slackEscape(first)}:* ${slackEscape(words).slice(0, 2900)}` : "_No reply text came with the message._";
  } else if (alreadyConnected) {
    body = "_Already a first-degree connection, so no invite was needed. Message 1 goes out on the sequence's schedule._";
  } else {
    body = "_Accepted the invitation. Message 1 goes out on the sequence's own schedule; nothing to do unless you want to write first._";
  }
  const footer =
    facts.event === "replied"
      ? [`Answer in LinkedIn as ${owner}, same conversation`, "The sequence stopped for this person", `LinkedIn: ${facts.publicIdentifier}`]
      : ["No action needed", `LinkedIn: ${facts.publicIdentifier}`];
  const blocks: unknown[] = [
    { type: "header", text: { type: "plain_text", text: header, emoji: false } },
    { type: "section", fields },
    { type: "divider" },
    { type: "section", text: { type: "mrkdwn", text: body } },
    { type: "context", elements: [{ type: "mrkdwn", text: slackEscape(footer.join(" · ")).slice(0, 2900) }] },
  ];
  return { text, blocks };
}

type ProspectBase = {
  seatId: Id<"seats">;
  seatKey: string;
  owner: string;
  campaignId: string;
  campaignName: string | null;
  attioRecordId: string;
  publicIdentifier: string;
  replyText: string | null;
};

/** The engine's own facts for one prospect event: the enrollment, its seat,
 * its campaign's name and, for a reply, the message text (stored by
 * poll.applyMessages before detect.resolveReply runs). */
export const loadProspectFacts = internalQuery({
  args: { enrollmentId: v.id("enrollments"), messageId: v.optional(v.string()) },
  returns: v.union(
    v.null(),
    v.object({
      seatId: v.id("seats"),
      seatKey: v.string(),
      owner: v.string(),
      campaignId: v.string(),
      campaignName: v.union(v.string(), v.null()),
      attioRecordId: v.string(),
      publicIdentifier: v.string(),
      replyText: v.union(v.string(), v.null()),
    }),
  ),
  handler: async (ctx, args): Promise<ProspectBase | null> => {
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (enrollment === null) return null;
    const seat = await ctx.db.get("seats", enrollment.seatId);
    const campaign = await ctx.db
      .query("campaigns")
      .withIndex("by_campaignId", (q) => q.eq("campaignId", enrollment.campaignId))
      .first();
    let replyText: string | null = null;
    if (args.messageId !== undefined) {
      const message = await ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", args.messageId as string))
        .first();
      replyText = message?.text ?? null;
    }
    return {
      seatId: enrollment.seatId,
      seatKey: seat?.seatId ?? String(enrollment.seatId),
      owner: seat?.owner ?? "",
      campaignId: enrollment.campaignId,
      campaignName: campaign?.name ?? null,
      attioRecordId: enrollment.attioRecordId,
      publicIdentifier: enrollment.publicIdentifier,
      replyText,
    };
  },
});

const LOAD_PROSPECT_FACTS_REF = makeFunctionReference<
  "query",
  { enrollmentId: Id<"enrollments">; messageId?: string },
  ProspectBase | null
>("alerts:loadProspectFacts");

export const ATTIO_READ_TIMEOUT_MS = 5000;

/** One attribute's first value off a raw Attio record body, the shape
 * tools/ingest/attio.py `Attio.value` reads (value, option title, or a
 * personal name's full_name). */
function attioFirst(record: unknown, slug: string): string | null {
  const values = (record as { data?: { values?: Record<string, unknown> } } | null)?.data?.values;
  const entries = values?.[slug];
  if (!Array.isArray(entries) || entries.length === 0) return null;
  const first = entries[0] as Record<string, unknown> | null;
  if (first === null || typeof first !== "object") return null;
  const candidates = [first.value, (first.option as { title?: unknown } | undefined)?.title, first.full_name];
  for (const c of candidates) if (typeof c === "string" && c.trim() !== "") return c.trim();
  return null;
}

function attioRefId(record: unknown, slug: string): string | null {
  const values = (record as { data?: { values?: Record<string, unknown> } } | null)?.data?.values;
  const entries = values?.[slug];
  if (!Array.isArray(entries) || entries.length === 0) return null;
  const id = (entries[0] as { target_record_id?: unknown } | null)?.target_record_id;
  return typeof id === "string" && id !== "" ? id : null;
}

/** BEST EFFORT, read only: the person's name and title and their company's
 * name, for the ping. At most two GETs (person, company), each with a
 * timeout; any failure, a missing key or an empty record just leaves the
 * field null and the ping falls back to the LinkedIn handle. Never throws:
 * a ping with a handle beats no ping. */
export async function readAttioPersonFacts(
  apiKey: string,
  attioRecordId: string,
  fetchImpl: typeof fetch = globalThis.fetch,
): Promise<{ personName: string | null; jobTitle: string | null; companyName: string | null }> {
  const none = { personName: null, jobTitle: null, companyName: null };
  if (apiKey === "" || attioRecordId === "") return none;
  const get = async (path: string): Promise<unknown> => {
    try {
      const res = await fetchImpl(`${ATTIO_BASE}${path}`, {
        method: "GET",
        headers: { Authorization: `Bearer ${apiKey}`, Accept: "application/json" },
        signal: AbortSignal.timeout(ATTIO_READ_TIMEOUT_MS),
      });
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  };
  const person = await get(`/objects/people/records/${encodeURIComponent(attioRecordId)}`);
  if (person === null) return none;
  const companyId = attioRefId(person, "company");
  const company = companyId === null ? null : await get(`/objects/companies/records/${encodeURIComponent(companyId)}`);
  return {
    personName: attioFirst(person, "name"),
    jobTitle: attioFirst(person, "job_title"),
    companyName: company === null ? null : attioFirst(company, "name"),
  };
}

export const prospectEvent = internalAction({
  args: {
    enrollmentId: v.id("enrollments"),
    event: v.union(v.literal("replied"), v.literal("accepted")),
    occurredAt: v.number(),
    messageId: v.optional(v.string()),
    acceptSource: v.optional(v.string()),
  },
  returns: v.null(),
  handler: async (ctx, args) => {
    const kind = `prospect_${args.event}`;
    const at = Date.now();
    const base = await ctx.runQuery(LOAD_PROSPECT_FACTS_REF, {
      enrollmentId: args.enrollmentId,
      ...(args.messageId !== undefined ? { messageId: args.messageId } : {}),
    });
    if (base === null) {
      // Nothing to name: recorded undelivered, never a guess.
      await recordOutcome(
        ctx,
        { kind, at, rowId: String(args.enrollmentId) },
        { ok: false, status: null, error: "enrollment_not_found", retryAfterSec: null },
      );
      return null;
    }
    const vars: Readonly<Record<string, string | undefined>> = env;
    const person = await readAttioPersonFacts(vars.ATTIO_API_KEY ?? "", base.attioRecordId);
    const { text, blocks } = renderProspectAlert({
      event: args.event,
      ...person,
      publicIdentifier: base.publicIdentifier,
      campaignName: base.campaignName ?? base.campaignId,
      seatKey: base.seatKey,
      owner: ownerDisplay(base.owner),
      replyText: base.replyText,
      occurredAt: args.occurredAt,
      acceptSource: args.acceptSource ?? null,
    });
    await postAndRecord(ctx, text, { kind, at, rowId: String(args.enrollmentId), seatId: base.seatId }, blocks);
    return null;
  },
});

// Referenced only to keep `ActionCtx` used in the type-only import above
// meaningful to readers scanning for it — every handler here is declared
// inline with an inferred ctx type, but the type alias documents the
// contract (an action, never a mutation or query) the two frozen entry
// points and the sweep action share.
export type { ActionCtx as _AlertsActionCtx };
