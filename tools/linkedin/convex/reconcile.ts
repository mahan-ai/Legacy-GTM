// reconcile.ts — WPU5 unit U2: the orphaned-poll-reservation sweep,
// maybe-sent resolution, freshness, the restore quarantine, the mirror
// repair, the instrumentation.
//
// OWNS: this file and reconcile.test.ts only. Never poll.ts, detect.ts,
// schema.ts, reasons.ts, control.ts, seats.ts, pacing.ts, unipile.ts or
// errors.ts — this unit imports pure helpers and Convex helpers from those
// files, it never edits them.
//
// GROUND TRUTH: PRD §5.5 (verify-before-retry, the disposition table, late
// evidence, the retired-attempt rule), §6.2's freshness table, §6.6 (lag
// and loss), §6.7 (the four accept-rate rules), §3.7 step 4 (the restore
// quarantine), §3.8 (the Attio mirror repair, G4/G9); review F1, F3, F4,
// F6, F12; round two F4, F6, F7.
//
// THE SHAPE. `reconcilePass` is ONE plain async function, not a registered
// action — poll.ts's own action calls it inline, on the same pass, after
// the polls (§3.6: "there is no reconciler cron and no process start-up on
// Convex"). It spends ZERO extra scheduled jobs. Every provider READ
// happens in this action-side function (it never writes to Unipile); every
// DATABASE WRITE happens through a bounded `internalMutation` reached via
// `ctx.runQuery`/`ctx.runMutation`.
//
// SELF-REFERENCE. `_generated/api.d.ts` is committed and does not list a
// `reconcile` module (regenerating it needs a real deployment, which this
// package may not reach). Every call this file makes back into its own
// registered functions goes through `makeFunctionReference` by wire name,
// exactly like `ops.ts`'s `STATE`/`CLAIM`/`RELEASE`/`TICK`, `http.ts`'s
// `RECEIVE_REF` and `suppression.ts`'s `VERDICT_REF` already do for the
// identical reason. It becomes `internal.reconcile.*` the moment the
// orchestrator regenerates `_generated/`; the wire name is identical
// either way.
//
// WHAT THIS UNIT DOES NOT OWN, stated once so nothing here re-derives it:
//
//   - SUPPRESSION FRESHNESS IS NOT OURS AT ALL (round two F1). It is pushed
//     by Python (`POST /suppression`) and refreshed inline, per person, by
//     WPU4's send action (`suppression.ts`'s `refreshSuppressionIfStale`),
//     because the 15-minute budget has to be met at the moment of the
//     send and a 30-minute poll pass cannot promise that. This file's own
//     freshness section owns exactly two clocks — seat health (60 min) and
//     reply state (5 min) — and only REPORTS the other two (the invitation
//     high-water mark and the pending-invitation count), which are
//     refreshed BY the polls (poll_invites / poll_relations), not by us.
//
//   - THE RESTORE QUARANTINE IS RESOLVED FROM PROVIDER HISTORY ONLY, from
//     this file. The committed daily ledger files under
//     `tools/linkedin/runs/`, the dispatch reports under
//     `tools/ingest/runs/`, and the Attio `linkedin_activities` rows are
//     evidence a restore can also be reconciled against per PRD §3.7 step
//     4 — but none of the three can be read from a Convex function. They
//     reach `applyQuarantineResolution` only as the `evidence` string an
//     OPERATOR supplies by hand when running that verb directly. This
//     file's own automatic pass (`reconcilePass`) therefore only ever
//     calls it with outcome `"delivered"`, and only on POSITIVE provider
//     evidence — it never manufactures `"absent"` or `"hold"` from a mere
//     lack of evidence, which is exactly what keeps a quarantined row from
//     ever being cleared by elapsed time (round two F7). OPEN ISSUE, named
//     again at the bottom of this file: ledger/report/Attio evidence is
//     unreachable from here.
//
//   - THE ATTIO MIRROR HAS NO `mirroredAt` FIELD TO READ. `schema.ts`
//     declares none anywhere on `actionEvents` and it is not this unit's
//     to add (outside `files_allowed`). `repairMirrors`'s window select
//     — `chargeAt` in `[now - 2*horizonMs, now - horizonMs)`, a window
//     exactly `horizonMs` wide that shifts forward by `horizonMs` every
//     reconcile pass — is the substitute: at a steady 30-minute pass
//     cadence every `outcome: "sent"` row crosses that window once. OPEN
//     ISSUE, named again below.
//
//   - DETECTION LAG NEEDS A LOGGED HUMAN ACCEPT TIME `schema.ts` HAS NO
//     TABLE FOR. `controlledAccepts` is therefore an ARGUMENT to
//     `reconcilePass`/`instrumentation`, not a table read — an operator
//     (or a probe script) supplies `{providerId, loggedAcceptAt}` pairs by
//     hand. OPEN ISSUE, named again below.
//
// STYLE. Object-form functions, argument and return validators on every
// one, `withIndex` only, bounded reads, no wall-clock read inside a query
// (`now` is always an argument), the two-argument `ctx.db.get`/`.delete`
// forms, `crons.interval`/`crons.cron` only (this file declares no cron at
// all — see the header above and PRD §3.6/G9).

import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalQuery, internalMutation } from "./_generated/server";
import type { ActionCtx, MutationCtx, QueryCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";

import { enrollmentIdFromActionKey, personIdFromActionKey, matchesOurBody, foldChatMessages } from "./detect";
import { RECONCILE_HORIZON_MS, readControl } from "./control";
import { clearActiveAttemptIf, applyUnipileStatus, proxyCountryOf, premiumFeaturesOf, TERMINAL_ENROLLMENT_OUTCOMES } from "./seats";
import { acceptRate, type InvitationRow, ACCEPT_MATURITY_DAYS, ACCEPT_WINDOW_DAYS } from "./pacing";
import {
  getProfile,
  listSentInvitations,
  listRelations,
  listChats,
  listChatMessages,
  getAccount,
  seatPresenceOf,
  isFromUs,
  type Message,
  type UnipileConfig,
  type SentInvitation,
  type UserRelation,
} from "./unipile";
import { classifyResponse, isIndeterminateSend, type UnipileClassification } from "./errors";

// ===========================================================================
// CONSTANTS
// ===========================================================================

export const RECONCILE_ATTEMPT_CAP = 25;
export const RECONCILE_ORPHAN_POLL_CAP = 25;
export const RECONCILE_QUARANTINE_CAP = 25;
export const RECONCILE_FRESHNESS_CAP = 50;
// Review finding ("indeterminate attempts are re-verified every 30 minutes
// forever, with unbudgeted profile views and no backoff"): the
// `indeterminate` leg of `selectAttempts` is the only one whose rows can
// verify FOREVER without ever earning a `resolvedAt` (a missing
// `providerId`, or a recipient who never appears in relations, is a fact
// no amount of re-checking changes) — the other two legs' rows always
// resolve to something terminal within a pass or two. A separate, smaller
// cap keeps a growing backlog of such permanently-stuck rows from being
// able to consume the WHOLE per-pass budget of `verifyInvite`'s
// `getProfile` calls (governor.ts caps profile views at 50/day). See the
// leg's own comment in `selectAttempts` for the ordering half of this
// fix — true per-row backoff needs a persisted last-verified field
// (schema.ts) and governor-side charging (governor.ts), both outside this
// package's file list; flagged as an open issue rather than guessed at.
export const RECONCILE_INDETERMINATE_LEG_CAP = 10;
// AT MOST ONE scheduled job per pass — the poll's total scheduled-job
// budget is 2 (its own continuation + this one).
export const RECONCILE_MIRROR_CAP = 1;
// Rows read from the repair window before keeping only sends (2026-10-19 A3).
const MIRROR_WINDOW_SCAN_CAP = 200;

export const FRESHNESS_REPLY_MS = 5 * 60_000;
export const FRESHNESS_SEAT_HEALTH_MS = 60 * 60_000;
// Refreshed BY poll_invites, only REPORTED here.
export const FRESHNESS_OBSERVED_INVITES_MS = 60 * 60_000;
// Refreshed BY poll_relations/poll_invites, only REPORTED here.
export const FRESHNESS_PENDING_INVITES_MS = 4 * 60 * 60_000;

export const WEBHOOK_LOSS_WINDOW_MS = 24 * 60 * 60_000;
export const RECEIPT_SCAN_CAP = 500;

// events.ts's own PROCESS_REF precedent (that module does not exist yet
// either, at the time some of these units are written — the wire name is
// what it will resolve to once WPU8 lands attio.ts).
export const ATTIO_MIRROR_REF = makeFunctionReference<
  "action",
  { eventId: Id<"actionEvents"> },
  null
>("attio:mirror");

export type StopRow = { id: string; reason: string; detail?: string };

// A 30-day table's worth of receipt TTL, mirrored from schema.ts's own
// comment on `webhookReceipts.expiresAt` ("receivedAt + 30 days") — this
// file does not import events.ts (a different unit), so the constant is
// restated here rather than shared.
const RECEIPT_TTL_MS = 30 * 24 * 60 * 60 * 1000;

// Verification reads are bounded, real provider calls — a handful of pages
// at a generous page size is enough to find positive evidence without
// walking an unbounded list every reconcile pass.
const VERIFY_PAGE_CAP = 3;
const VERIFY_PAGE_LIMIT = 100;
const MESSAGE_PAGE_LIMIT = 50;

// Bounded prefix-query cap when resolving an enrollment from a person id —
// mirrors detect.ts's own `ENROLLMENT_BY_PERSON_SCAN_CAP` (8): a person
// carries at most a handful of enrollments (PRD rule: 4 active slices at
// once) plus a little history.
const ENROLLMENT_BY_PERSON_SCAN_CAP = 20;
const ACTION_EVENT_BY_KEY_SCAN_CAP = 10;
const SEAT_SCAN_CAP_LOCAL = 50;

// ===========================================================================
// Shared helpers — actionKey / enrollment / actionEvent resolution.
//
// `outbox` carries no `enrollmentId` (schema.ts, not this unit's to
// change), and `enrollments` carries no index on its own string
// `enrollmentId` field or on `actionKey` (the one four-index exception is
// `by_personId_and_state`, PRD §3.3/S19/G6). So the join back from an
// outbox row to its enrollment is the same PREFIX-QUERY pattern
// detect.ts's `findEnrollmentByPersonAndSeat` already uses: split the
// actionKey with detect.ts's own `personIdFromActionKey`/
// `enrollmentIdFromActionKey`, query `by_personId_and_state` on personId
// alone (a legal prefix of a two-field index), then match the enrollment's
// own `enrollmentId` string field in JS over the small bounded result.
// ===========================================================================

async function findEnrollmentByActionKey(
  ctx: QueryCtx | MutationCtx,
  actionKey: string,
): Promise<Doc<"enrollments"> | null> {
  const personId = personIdFromActionKey(actionKey);
  const enrollmentKey = enrollmentIdFromActionKey(actionKey);
  if (personId === null || enrollmentKey === null) return null;
  const rows = await ctx.db
    .query("enrollments")
    .withIndex("by_personId_and_state", (q) => q.eq("personId", personId))
    .take(ENROLLMENT_BY_PERSON_SCAN_CAP);
  return rows.find((row) => row.enrollmentId === enrollmentKey) ?? null;
}

/** The actionEvent tied to THIS attempt, not merely THIS actionKey — a
 * released-then-reclaimed row (`outbox:retry_armed`) can have more than one
 * actionEvent under the same actionKey over its lifetime, one per
 * attemptId. Bounded, never `.collect()`. */
async function findActionEventForAttempt(
  ctx: QueryCtx | MutationCtx,
  actionKey: string,
  attemptId: string,
): Promise<Doc<"actionEvents"> | null> {
  const rows = await ctx.db
    .query("actionEvents")
    .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
    .take(ACTION_EVENT_BY_KEY_SCAN_CAP);
  return rows.find((row) => row.attemptId === attemptId) ?? null;
}

// PRD §5.3's transition table, DUPLICATED from control.ts's own
// STEP_SENT_STATE/STEP_NOT_SENT_STATE/sentStepFields (control.ts is a
// different unit's file and not in this unit's `files_allowed`) — keyed on
// the outbox row's own `stepId`, never on the enrollment's current state,
// for exactly the reason control.ts's own comment gives: the enrollment
// can be sitting in `needs_human` with no reliable record of which state
// it left, but the outbox row it is resolving always still knows which
// step it was. `control.ts` is the twin of these three tables — a change
// to either must change both.
const STEP_SENT_STATE: Record<string, { state: Doc<"enrollments">["state"]; terminal: boolean }> = {
  invite: { state: "invite_sent", terminal: false },
  m1: { state: "m1_sent", terminal: false },
  m2: { state: "m2_sent", terminal: false },
  m3: { state: "m3_sent", terminal: false },
  withdraw: { state: "withdrawn", terminal: true },
};

const STEP_NOT_SENT_STATE: Record<string, Doc<"enrollments">["state"]> = {
  invite: "planned",
  m1: "connected",
  m2: "m1_sent",
  m3: "m2_sent",
  withdraw: "accept_window_closed",
};

function sentStepFields(
  stepId: string,
  observedSentAt: number,
  externalId: string | undefined,
): Partial<Doc<"enrollments">> {
  switch (stepId) {
    case "invite":
      return { inviteSentAt: observedSentAt, invitationId: externalId };
    case "m1":
      return { m1SentAt: observedSentAt, m1MessageId: externalId };
    case "m2":
      return { m2SentAt: observedSentAt, m2MessageId: externalId };
    case "m3":
      return { m3SentAt: observedSentAt, m3MessageId: externalId };
    case "withdraw":
      return { withdrawnAt: observedSentAt };
    default:
      return {};
  }
}

// ===========================================================================
// 1 · MAYBE-SENT ATTEMPTS (review F1/F3, round two F4)
// ===========================================================================

const attemptRowValidator = v.object({
  outboxId: v.id("outbox"),
  actionKey: v.string(),
  seatId: v.id("seats"),
  unipileAccountId: v.string(),
  stepId: v.string(),
  attemptId: v.string(),
  claimedAt: v.number(),
  sendingAt: v.union(v.number(), v.null()),
  bodyHash: v.string(),
  eventId: v.union(v.id("actionEvents"), v.null()),
  enrollmentId: v.union(v.id("enrollments"), v.null()),
  providerId: v.union(v.string(), v.null()),
  chatId: v.union(v.string(), v.null()),
  stepText: v.union(v.string(), v.null()),
  isSeatActiveAttempt: v.boolean(),
});
export type AttemptRow = {
  outboxId: Id<"outbox">;
  actionKey: string;
  seatId: Id<"seats">;
  unipileAccountId: string;
  stepId: string;
  attemptId: string;
  claimedAt: number;
  sendingAt: number | null;
  bodyHash: string;
  eventId: Id<"actionEvents"> | null;
  enrollmentId: Id<"enrollments"> | null;
  providerId: string | null;
  chatId: string | null;
  stepText: string | null;
  isSeatActiveAttempt: boolean;
};

const orphanedPollReservationValidator = v.object({
  eventId: v.id("actionEvents"),
  seatId: v.id("seats"),
  actionType: v.string(),
});
type OrphanedPollReservationRow = {
  eventId: Id<"actionEvents">;
  seatId: Id<"seats">;
  actionType: string;
};

/**
 * decidePoll (poll.ts) reserves an `actionEvents` row with NO `actionKey`
 * before it ever fetches anything — schema.ts's own comment on the field
 * ("Absent means a human sent it") is the only other actionKey-absent
 * case, and a human-sent row's outcome is written "sent" immediately
 * (poll.ts's applyInvitations), never left "reserved". So the only
 * actionKey-absent row this table can ever hold in outcome "reserved" is a
 * poll reservation whose action died hard (the platform's 10-minute cap, a
 * deploy, an OOM) before failPoll or applyX ran. `selectAttempts` below
 * reads this SAME index-and-range for real send/withdraw attempts — every
 * one of which always carries an actionKey (tick.ts's own reserve mutation
 * always sets one) — and used to silently `continue` past these instead of
 * ever resolving them, so they piled up at the front of that oldest-first
 * page forever (invariant I7's "every reserved row reaches a terminal
 * outcome or is swept within one reconcile horizon" — a poll reservation
 * was structurally exempt). `reconcilePass` runs this query FIRST and
 * resolves what it finds before `selectAttempts` ever runs, so a stale
 * poll reservation never occupies that page in the same pass it could be
 * cleared in.
 */
export const selectOrphanedPollReservations = internalQuery({
  args: { now: v.number(), horizonMs: v.number(), cap: v.number() },
  returns: v.array(orphanedPollReservationValidator),
  handler: async (ctx, args) => {
    const threshold = args.now - args.horizonMs;
    const reservedEvents = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved").lt("chargeAt", threshold))
      .take(args.cap);
    const out: OrphanedPollReservationRow[] = [];
    for (const event of reservedEvents) {
      if (event.actionKey !== undefined) continue; // a real attempt — selectAttempts' own row
      out.push({ eventId: event._id, seatId: event.seatId, actionType: event.actionType });
    }
    return out;
  },
});

const orphanedPollResolutionValidator = v.object({ resolved: v.boolean() });
type OrphanedPollResolutionResult = { resolved: boolean };

/**
 * Writes a terminal `outcome: "failed"` on one orphaned poll reservation —
 * never a provider read (there is nothing to verify: the poll action
 * itself died, not a send whose landing we could confirm). Re-reads the
 * row's own `outcome` before writing so a poll that finishes normally
 * between this pass's query and this mutation (astronomically unlikely at
 * a 30-minute horizon against a sub-10-minute action cap, but never
 * assumed away) is never clobbered — only a row still genuinely `reserved`
 * is touched.
 */
export const resolveOrphanedPollReservation = internalMutation({
  args: { eventId: v.id("actionEvents"), now: v.number() },
  returns: orphanedPollResolutionValidator,
  handler: async (ctx, args) => {
    const event = await ctx.db.get("actionEvents", args.eventId);
    if (!event) return { resolved: false };
    if (event.outcome !== "reserved") return { resolved: false };
    await ctx.db.patch("actionEvents", args.eventId, {
      outcome: "failed",
      resolvedAt: args.now,
      completedAt: args.now,
      errorType: "reconcile:orphaned_poll_reservation",
    });
    return { resolved: true };
  },
});

/**
 * Selection, index-only and bounded (PRD §5.5's crash-recovery sweep plus
 * round-two F4's stuck-reservation case): every outbox row still `sending`
 * older than the horizon, UNION every `actionEvents` row still `reserved`
 * older than the horizon, UNION every `actionEvents` row still
 * `indeterminate` (unresolved) older than the horizon, each mapped back to
 * its outbox row through `outbox.by_actionKey`. The third leg is WPU4f: it
 * is what lets an attempt `send.record` already moved to `needs_human` /
 * `indeterminate` before this query ever ran get reconciled at all — see
 * the leg's own inline comment for why it is guarded on `resolvedAt` and
 * outbox state rather than selecting `needs_human` outright. `now` is an
 * argument — no `Date.now()` in here.
 *
 * Review finding ("selectAttempts can return up to 3x the attempt cap"):
 * each leg used to do its own independent `.take(args.cap)`, so three
 * disjoint leg results could return up to `3 * args.cap` rows total —
 * `reconcilePass` then ran the full `verifyAttempt` waterfall (up to
 * several Unipile calls each) on every one of them, well past the budget
 * the cap exists to bound. Fixed by capping the FINAL union to `args.cap`,
 * oldest-overdue-first, after building it — not per leg — with one
 * exception: the `indeterminate` leg reserves its own small, separate
 * capacity (see that leg's own comment) so a large backlog from the other
 * two legs can never crowd it out entirely; the two together still never
 * exceed `args.cap` rows total.
 */
export const selectAttempts = internalQuery({
  args: { now: v.number(), horizonMs: v.number(), cap: v.number() },
  returns: v.array(attemptRowValidator),
  handler: async (ctx, args) => {
    const threshold = args.now - args.horizonMs;

    // `sending`/`reserved` candidates, oldest-overdue-first, with the
    // timestamp that decides ordering carried alongside each row (a row
    // seen by both legs keeps its OLDER — more overdue — timestamp).
    const primary = new Map<Id<"outbox">, { row: Doc<"outbox">; at: number }>();
    const notePrimary = (row: Doc<"outbox">, at: number) => {
      const existing = primary.get(row._id);
      primary.set(row._id, { row, at: existing === undefined ? at : Math.min(existing.at, at) });
    };

    const sendingRows = await ctx.db
      .query("outbox")
      .withIndex("by_state_and_sendingAt", (q) => q.eq("state", "sending").lt("sendingAt", threshold))
      .take(args.cap);
    for (const row of sendingRows) notePrimary(row, row.sendingAt ?? row.claimedAt);

    const reservedEvents = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "reserved").lt("chargeAt", threshold))
      .take(args.cap);
    for (const event of reservedEvents) {
      // A human-sourced event carries no actionKey — not ours to verify.
      if (event.actionKey === undefined) continue;
      const outboxRow = await ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", event.actionKey as string))
        .unique();
      if (outboxRow) notePrimary(outboxRow, event.chargeAt);
    }

    // A THIRD leg (WPU4f): `send.record`'s "unresolved" branch already
    // moved an ambiguous send to outbox `needs_human` and actionEvent
    // `outcome: "indeterminate"` BEFORE this query ever runs — it never
    // passes through `sending` or `reserved` again, so without this leg
    // the row is invisible to the reconciler forever (sendpath (d)/(f)).
    // Select the ATTEMPT being unresolved, never the outbox state alone:
    // a `resolvedAt` already set, or an outbox row already moved past
    // `needs_human` by a human or an earlier pass, means someone already
    // settled this attempt and it must never be dragged back through the
    // verifier — that is what keeps a definitively-failed row (also
    // `needs_human`, but `outcome: "failed"` with `resolvedAt` set) out.
    //
    // Review finding ("indeterminate attempts are re-verified every 30
    // minutes forever, with unbudgeted profile views and no backoff"): a
    // row this leg can never resolve automatically (e.g.
    // `invite:missing_provider_id` — that fact never changes) has the
    // OLDEST `chargeAt` among indeterminate rows and, ordered
    // oldest-first like the other two legs, would permanently fill this
    // leg's own capped window — a genuinely fresh indeterminate attempt,
    // the one most likely to still resolve, would never be selected at
    // all once a backlog of such rows built up. Ordered NEWEST-first
    // instead, with its own small `RECONCILE_INDETERMINATE_LEG_CAP`
    // (independent of `args.cap`, and never allowed to push the total
    // union above `args.cap` — see below): a growing backlog of
    // permanently-stuck rows ages out of this leg's own window rather
    // than blocking it forever. This bounds the leg's own worst case
    // (each row can cost up to 3 Unipile pages plus one `getProfile`
    // call) but is not full backoff — a row can still be re-verified on
    // every pass until it ages out of the newest-`RECONCILE_INDETERMINATE_
    // LEG_CAP` window; true per-row backoff needs a persisted last-verified
    // field (schema.ts) and governor-side `getProfile` charging
    // (governor.ts), both outside this package's file list.
    const indeterminate = new Map<Id<"outbox">, { row: Doc<"outbox">; at: number }>();
    const indeterminateEvents = await ctx.db
      .query("actionEvents")
      .withIndex("by_outcome_and_chargeAt", (q) => q.eq("outcome", "indeterminate").lt("chargeAt", threshold))
      .order("desc")
      .take(RECONCILE_INDETERMINATE_LEG_CAP);
    for (const event of indeterminateEvents) {
      // A human-sourced event carries no actionKey — not ours to verify.
      if (event.actionKey === undefined) continue;
      // Already settled by an earlier pass or a human — never reopen it.
      if (event.resolvedAt !== undefined) continue;
      const outboxRow = await ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", event.actionKey as string))
        .unique();
      if (!outboxRow) continue;
      if (outboxRow.state === "sent" || outboxRow.state === "released") continue;
      indeterminate.set(outboxRow._id, { row: outboxRow, at: event.chargeAt });
    }

    // The final union: the indeterminate leg's own rows are guaranteed a
    // place (up to its own cap), and the primary legs fill whatever of
    // `args.cap` remains, oldest-overdue-first — the total never exceeds
    // `args.cap`, the fix for "selectAttempts can return up to 3x the
    // attempt cap".
    const remainingCap = Math.max(0, args.cap - indeterminate.size);
    const primaryCapped = Array.from(primary.values())
      .filter((entry) => !indeterminate.has(entry.row._id))
      .sort((a, b) => a.at - b.at)
      .slice(0, remainingCap);

    const byOutboxId = new Map<Id<"outbox">, Doc<"outbox">>();
    for (const { row } of indeterminate.values()) byOutboxId.set(row._id, row);
    for (const { row } of primaryCapped) byOutboxId.set(row._id, row);

    const out: AttemptRow[] = [];
    for (const outbox of byOutboxId.values()) {
      const seat = await ctx.db.get("seats", outbox.seatId);
      // An orphaned outbox row with no seat cannot be verified against any
      // account — skip it rather than throw, so one bad row cannot sink
      // the whole pass.
      if (!seat) continue;

      const event = await findActionEventForAttempt(ctx, outbox.actionKey, outbox.attemptId);
      const enrollment = await findEnrollmentByActionKey(ctx, outbox.actionKey);
      const stepText = enrollment?.steps.find((s) => s.stepId === outbox.stepId)?.text ?? null;
      // `withdraw` needs the INVITATION's own id (the thing we are
      // confirming is gone from the pending list), never the recipient's
      // providerId every other step uses to match a positive read — this
      // field's meaning is therefore step-dependent, documented once here
      // rather than adding a fifth row field the given return shape has no
      // room for.
      const providerId =
        outbox.stepId === "withdraw" ? enrollment?.invitationId ?? null : enrollment?.providerId ?? null;

      out.push({
        outboxId: outbox._id,
        actionKey: outbox.actionKey,
        seatId: outbox.seatId,
        unipileAccountId: seat.unipileAccountId,
        stepId: outbox.stepId,
        attemptId: outbox.attemptId,
        claimedAt: outbox.claimedAt,
        sendingAt: outbox.sendingAt ?? null,
        bodyHash: outbox.bodyHash,
        eventId: event?._id ?? null,
        enrollmentId: enrollment?._id ?? null,
        providerId,
        chatId: enrollment?.chatId ?? null,
        stepText,
        isSeatActiveAttempt: seat.activeAttemptId === outbox.attemptId,
      });
    }
    return out;
  },
});

const attemptResolutionReturns = v.object({
  outboxState: v.string(),
  eventOutcome: v.union(v.string(), v.null()),
  chargeAt: v.union(v.number(), v.null()),
  chargeBasis: v.union(v.string(), v.null()),
  resolvedAtSet: v.boolean(),
  laneCleared: v.boolean(),
  enrollmentState: v.union(v.string(), v.null()),
  stop: v.union(v.string(), v.null()),
});
type AttemptResolutionResult = {
  outboxState: string;
  eventOutcome: string | null;
  chargeAt: number | null;
  chargeBasis: string | null;
  resolvedAtSet: boolean;
  laneCleared: boolean;
  enrollmentState: string | null;
  stop: string | null;
};

/**
 * THREE BRANCHES, and the third is the one the whole review turned on
 * (PRD §5.5). `outboxId` is the only row identity this mutation needs — it
 * re-derives seat/enrollment/actionEvent from the outbox row itself,
 * exactly like `selectAttempts` does, because a retired attempt's late
 * evidence (round two F9) still needs the outbox/actionEvent facts
 * recorded even when the seat has moved on to a different attempt.
 */
export const applyAttemptResolution = internalMutation({
  args: {
    outboxId: v.id("outbox"),
    resolution: v.union(v.literal("sent"), v.literal("not_sent"), v.literal("unresolved")),
    externalId: v.optional(v.string()),
    observedSentAt: v.optional(v.number()),
    disposition: v.optional(v.string()),
    now: v.number(),
    detail: v.optional(v.string()),
  },
  returns: attemptResolutionReturns,
  handler: async (ctx, args): Promise<AttemptResolutionResult> => {
    const outbox = await ctx.db.get("outbox", args.outboxId);
    if (!outbox) throw new Error(`applyAttemptResolution: unknown outbox ${args.outboxId}`);

    const seat = await ctx.db.get("seats", outbox.seatId);
    if (!seat) throw new Error(`applyAttemptResolution: unknown seat ${outbox.seatId}`);

    const event = await findActionEventForAttempt(ctx, outbox.actionKey, outbox.attemptId);
    const enrollment = await findEnrollmentByActionKey(ctx, outbox.actionKey);
    const now = args.now;

    // Late-evidence rule (§5.5): a call carrying the seat's CURRENT
    // attempt id may write everything; a RETIRED attempt id (a human
    // already resolved/abandoned it, or a newer attempt has since claimed
    // the lane) may still record the outbox/actionEvent facts but must
    // never touch enrollment state or the seat's active-attempt fields.
    const isCurrentAttempt = seat.activeAttemptId === outbox.attemptId;
    const stillOpen = enrollment !== null && enrollment.endedAt === undefined;
    const mayAdvanceEnrollment = stillOpen && isCurrentAttempt;

    if (args.resolution === "sent") {
      if (args.observedSentAt === undefined) {
        throw new Error("applyAttemptResolution: resolution 'sent' requires observedSentAt");
      }
      const observedSentAt = args.observedSentAt;
      const reason = args.detail ?? `reconcile:sent|attempt=${args.outboxId}`;

      await ctx.db.patch("outbox", outbox._id, {
        state: "sent",
        sentAt: observedSentAt,
        providerId: args.externalId,
        reason,
        attemptHistory: [
          ...outbox.attemptHistory,
          {
            attemptId: outbox.attemptId,
            claimedAt: outbox.claimedAt,
            endedAt: now,
            endState: "sent",
            reason,
            fence: outbox.fence,
          },
        ],
      });

      let eventChargeAt: number | null = null;
      let eventChargeBasis: string | null = null;
      if (event) {
        // FORWARD ONLY, Math.max and never a bare assign (round two F4).
        eventChargeAt = Math.max(event.chargeAt, observedSentAt);
        eventChargeBasis = "observed";
        await ctx.db.patch("actionEvents", event._id, {
          outcome: "sent",
          externalId: args.externalId,
          completedAt: observedSentAt,
          resolvedAt: now,
          chargeBasis: "observed",
          chargeAt: eventChargeAt,
        });
      }

      let enrollmentState: string | null = enrollment?.state ?? null;
      if (mayAdvanceEnrollment && enrollment) {
        const transition = STEP_SENT_STATE[outbox.stepId];
        if (transition === undefined) {
          throw new Error(`applyAttemptResolution: unrecognised stepId ${outbox.stepId}`);
        }
        const fields = sentStepFields(outbox.stepId, observedSentAt, args.externalId);
        if (transition.terminal) {
          await ctx.db.patch("enrollments", enrollment._id, {
            state: transition.state,
            stateSince: now,
            terminalOutcome: transition.state,
            terminalReason: reason,
            endedAt: now,
            nextStepId: undefined,
            nextDueAt: undefined,
            updatedAt: now,
            ...fields,
          });
        } else {
          await ctx.db.patch("enrollments", enrollment._id, {
            state: transition.state,
            stateSince: now,
            updatedAt: now,
            ...fields,
          });
        }
        enrollmentState = transition.state;
      }

      // The reconciler is the ONLY path that may clear activeAttemptId,
      // and only after a terminal outcome is written — done. clearActiveAttemptIf
      // itself is the no-op guard for a retired attempt (it only clears
      // when seat.activeAttemptId === attemptId).
      const clearResult = await clearActiveAttemptIf(ctx, { seatId: seat._id, attemptId: outbox.attemptId, at: now });

      return {
        outboxState: "sent",
        eventOutcome: event ? "sent" : null,
        chargeAt: eventChargeAt,
        chargeBasis: eventChargeBasis,
        resolvedAtSet: event !== null,
        laneCleared: clearResult.cleared,
        enrollmentState,
        stop: null,
      };
    }

    if (args.resolution === "not_sent") {
      const reason = args.detail ?? `reconcile:not_sent|attempt=${args.outboxId}`;
      await ctx.db.patch("outbox", outbox._id, {
        state: "released",
        releasedAt: now,
        disposition: args.disposition,
        reason,
        attemptHistory: [
          ...outbox.attemptHistory,
          {
            attemptId: outbox.attemptId,
            claimedAt: outbox.claimedAt,
            endedAt: now,
            endState: "released",
            reason,
            fence: outbox.fence,
          },
        ],
      });

      // The attempt happened; the charge stays (§5.5 step 5b). chargeAt
      // and chargeBasis are UNCHANGED — no patch of either field.
      if (event) {
        await ctx.db.patch("actionEvents", event._id, { outcome: "failed", resolvedAt: now });
      }

      let enrollmentState: string | null = enrollment?.state ?? null;
      if (mayAdvanceEnrollment && enrollment) {
        const preState = STEP_NOT_SENT_STATE[outbox.stepId];
        if (preState === undefined) {
          throw new Error(`applyAttemptResolution: unrecognised stepId ${outbox.stepId}`);
        }
        await ctx.db.patch("enrollments", enrollment._id, {
          state: preState,
          stateSince: now,
          nextStepId: outbox.stepId,
          nextDueAt: now,
          updatedAt: now,
        });
        enrollmentState = preState;
      }

      const clearResult = await clearActiveAttemptIf(ctx, { seatId: seat._id, attemptId: outbox.attemptId, at: now });

      return {
        outboxState: "released",
        eventOutcome: event ? "failed" : null,
        chargeAt: event?.chargeAt ?? null,
        chargeBasis: event?.chargeBasis ?? null,
        resolvedAtSet: event !== null,
        laneCleared: clearResult.cleared,
        enrollmentState,
        stop: null,
      };
    }

    // "unresolved" — record:maybe_sent. seats.activeAttemptId STAYS SET;
    // clearActiveAttemptIf is NEVER called on this branch (structurally —
    // the only call sites are the two branches above), and
    // actionEvents.resolvedAt STAYS ABSENT so the row never ages out of
    // any rolling window (round two F4; pacing.isUnresolved reads exactly
    // this outcome).
    await ctx.db.patch("outbox", outbox._id, { state: "needs_human" });

    if (event) {
      await ctx.db.patch("actionEvents", event._id, { outcome: "indeterminate" });
    }

    let enrollmentState: string | null = enrollment?.state ?? null;
    if (mayAdvanceEnrollment && enrollment) {
      await ctx.db.patch("enrollments", enrollment._id, {
        state: "needs_human",
        stateSince: now,
        stopReason: "record:maybe_sent",
        updatedAt: now,
      });
      enrollmentState = "needs_human";
    }

    if (isCurrentAttempt) {
      await ctx.db.patch("seats", seat._id, { activeAttemptState: "uncertain" });
    }

    // readControl is consulted here for the observability line ONLY — PRD
    // §3.9/F2: a pause never blocks recording, so this value is logged and
    // NEVER branched on. (record:maybe_sent is exactly the row a pause
    // must never suppress the writing-down of.)
    const control = await readControl(ctx, seat._id);
    console.log(
      JSON.stringify({
        event: "reconcile.attempt.unresolved",
        outboxId: args.outboxId,
        seatId: seat._id,
        controlPaused: control.globalPaused || control.seatPaused,
        dryRun: control.dryRun,
      }),
    );

    return {
      outboxState: "needs_human",
      eventOutcome: event ? "indeterminate" : null,
      chargeAt: event?.chargeAt ?? null,
      chargeBasis: event?.chargeBasis ?? null,
      resolvedAtSet: false,
      laneCleared: false,
      enrollmentState,
      stop: "record:maybe_sent",
    };
  },
});

// ===========================================================================
// 2 · FRESHNESS (review F6, round two F1)
// ===========================================================================

const staleObservationValidator = v.object({
  kind: v.union(v.literal("seat_health"), v.literal("reply_state")),
  seatId: v.id("seats"),
  unipileAccountId: v.string(),
  enrollmentId: v.union(v.id("enrollments"), v.null()),
  chatId: v.union(v.string(), v.null()),
  // reply_state only: the enrollment's `orderAcceptedAt`, how far back the
  // refresh reads (nothing older can be a reply to this sequence).
  knownSince: v.union(v.number(), v.null()),
  asOf: v.union(v.number(), v.null()),
  ageMs: v.union(v.number(), v.null()),
});
type StaleObservationRow = {
  kind: "seat_health" | "reply_state";
  seatId: Id<"seats">;
  unipileAccountId: string;
  enrollmentId: Id<"enrollments"> | null;
  chatId: string | null;
  knownSince: number | null;
  asOf: number | null;
  ageMs: number | null;
};

const REPLY_STATE_STATES = ["connected", "m1_sent", "m2_sent"] as const;

/**
 * This package owns TWO of the four freshness clocks — seat health and
 * reply state — and only REPORTS the other two (§6.2's table; see the
 * file header). `seat_health`: every seat whose `healthCheckedAt` is
 * absent or older than `FRESHNESS_SEAT_HEALTH_MS`. `reply_state`: every
 * enrollment with a message step due within 15 minutes (states
 * connected/m1_sent/m2_sent, `nextDueAt <= now + 15min`, read through
 * `by_state_and_nextDueAt`) whose `replyStateAsOf` is absent or older than
 * `FRESHNESS_REPLY_MS`.
 */
export const selectStaleObservations = internalQuery({
  args: { now: v.number(), cap: v.number() },
  returns: v.array(staleObservationValidator),
  handler: async (ctx, args) => {
    const out: StaleObservationRow[] = [];

    const seats = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP_LOCAL);
    for (const seat of seats) {
      const asOf = seat.healthCheckedAt ?? null;
      const ageMs = asOf === null ? null : args.now - asOf;
      const stale = asOf === null || ageMs! > FRESHNESS_SEAT_HEALTH_MS;
      if (!stale) continue;
      out.push({
        kind: "seat_health",
        seatId: seat._id,
        unipileAccountId: seat.unipileAccountId,
        enrollmentId: null,
        chatId: null,
        knownSince: null,
        asOf,
        ageMs,
      });
      if (out.length >= args.cap) return out;
    }

    const dueBy = args.now + 15 * 60_000;
    for (const state of REPLY_STATE_STATES) {
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", state).lte("nextDueAt", dueBy))
        .take(args.cap);
      for (const row of rows) {
        const asOf = row.replyStateAsOf ?? null;
        const ageMs = asOf === null ? null : args.now - asOf;
        const stale = asOf === null || ageMs! > FRESHNESS_REPLY_MS;
        if (!stale) continue;
        out.push({
          kind: "reply_state",
          seatId: row.seatId,
          // Filled in below once the seat is loaded — placeholder swapped
          // in the loop below keeps a single push site.
          unipileAccountId: "",
          enrollmentId: row._id,
          chatId: row.chatId ?? null,
          knownSince: row.orderAcceptedAt,
          asOf,
          ageMs,
        });
        if (out.length >= args.cap) break;
      }
      if (out.length >= args.cap) break;
    }

    // Backfill unipileAccountId for the reply_state rows pushed above —
    // one bounded lookup per DISTINCT seat, never per row.
    const seatCache = new Map<string, string>();
    for (const row of out) {
      if (row.kind !== "reply_state" || row.unipileAccountId !== "") continue;
      const key = row.seatId;
      let acct = seatCache.get(key);
      if (acct === undefined) {
        const seat = await ctx.db.get("seats", row.seatId);
        acct = seat?.unipileAccountId ?? "";
        seatCache.set(key, acct);
      }
      row.unipileAccountId = acct;
    }

    return out.slice(0, args.cap);
  },
});

const freshnessResultValidator = v.object({
  patched: v.boolean(),
  held: v.boolean(),
  stop: v.union(v.string(), v.null()),
});
type FreshnessResult = { patched: boolean; held: boolean; stop: string | null };

/**
 * `ok:true` writes exactly the observation's own clock. `ok:false` WRITES
 * NOTHING AT ALL — the stale clock is left stale on purpose, so the next
 * write path still sees it stale and holds (fail closed, never on the
 * stale read).
 *
 * `kind: "reply_state"` has exactly ONE caller, `refreshReplyState` below,
 * and it passes `ok: true` only after a complete read of the conversation
 * was folded through detection (WPU15d). Never stamp `replyStateAsOf` from
 * anywhere else: send.ts skips its own pre-send read for 5 minutes on the
 * strength of this clock.
 */
export const applyFreshness = internalMutation({
  args: {
    kind: v.union(v.literal("seat_health"), v.literal("reply_state")),
    seatId: v.id("seats"),
    enrollmentId: v.optional(v.id("enrollments")),
    ok: v.boolean(),
    asOf: v.number(),
    unipileStatus: v.optional(v.string()),
    isLocked: v.optional(v.boolean()),
    // 2026-10-08: the proxy country the account read reported (lower-case,
    // null when absent). Omitted by callers that made no account read.
    proxyCountry: v.optional(v.union(v.string(), v.null())),
    // The same read's premiumFeatures (null when absent): the note gate's
    // input (seats.ts seatSendsNotes). Omitted when no account read was made.
    premiumFeatures: v.optional(v.union(v.array(v.string()), v.null())),
    now: v.number(),
  },
  returns: freshnessResultValidator,
  handler: async (ctx, args): Promise<FreshnessResult> => {
    if (args.kind === "seat_health") {
      if (!args.ok) {
        return { patched: false, held: true, stop: "sequence:seat_disconnected" };
      }
      // ctx.runMutation is not available inside a mutation, and
      // control.ts's own seat-status writer is likewise a registered
      // Convex function this file may not call as a plain function
      // (control.ts is a different unit) — seats.ts's exported
      // `applyUnipileStatus` is the plain MutationCtx helper built for
      // exactly this. It already patches `healthCheckedAt = at` itself,
      // so no second patch is needed here. A proxy outside the UAE pauses
      // the seat's writes there (seats.ts PROXY_MISMATCH_PAUSE); the read
      // itself is still fresh, so this observation is not held.
      await applyUnipileStatus(ctx, {
        seatId: args.seatId,
        unipileStatus: (args.unipileStatus ?? "running") as Doc<"seats">["unipileStatus"],
        isLocked: args.isLocked ?? false,
        ...(args.proxyCountry !== undefined ? { proxyCountry: args.proxyCountry } : {}),
        ...(args.premiumFeatures !== undefined ? { premiumFeatures: args.premiumFeatures } : {}),
        at: args.asOf,
      });
      return { patched: true, held: false, stop: null };
    }

    // reply_state
    if (!args.ok) {
      return { patched: false, held: true, stop: "sequence:reply_state_stale" };
    }
    if (args.enrollmentId === undefined) {
      throw new Error("applyFreshness: reply_state requires enrollmentId");
    }
    await ctx.db.patch("enrollments", args.enrollmentId, { replyStateAsOf: args.asOf });
    return { patched: true, held: false, stop: null };
  },
});

// ===========================================================================
// 3 · THE RESTORE QUARANTINE (round two F7)
// ===========================================================================

const dueStepValidator = v.object({ stepId: v.string(), expectedAt: v.number(), text: v.string() });

const quarantineRowValidator = v.object({
  enrollmentId: v.id("enrollments"),
  enrollmentKey: v.string(),
  seatId: v.id("seats"),
  unipileAccountId: v.string(),
  campaignId: v.string(),
  personId: v.string(),
  providerId: v.union(v.string(), v.null()),
  chatId: v.union(v.string(), v.null()),
  quarantinedAt: v.union(v.number(), v.null()),
  dueSteps: v.array(dueStepValidator),
  hasSurvivingOutboxRow: v.boolean(),
});
type QuarantineRow = {
  enrollmentId: Id<"enrollments">;
  enrollmentKey: string;
  seatId: Id<"seats">;
  unipileAccountId: string;
  campaignId: string;
  personId: string;
  providerId: string | null;
  chatId: string | null;
  quarantinedAt: number | null;
  dueSteps: { stepId: string; expectedAt: number; text: string }[];
  hasSurvivingOutboxRow: boolean;
};

const NON_TERMINAL_ENROLLMENT_STATES: readonly Doc<"enrollments">["state"][] = [
  "planned",
  "invite_sending",
  "invite_sent",
  "invite_indeterminate",
  "accept_window_closed",
  "connected",
  "m1_sending",
  "m1_sent",
  "m2_sending",
  "m2_sent",
  "m3_sending",
  "m3_sent",
  "replied",
  "paused_seat_halted",
  "needs_human",
].filter(
  (s) => !(TERMINAL_ENROLLMENT_OUTCOMES as readonly string[]).includes(s),
) as Doc<"enrollments">["state"][];

/**
 * The quarantined set is built FROM THE ENROLLMENT AND THE CALENDAR, never
 * from attempt rows — a restore deletes precisely the attempt rows the
 * ordinary reconciler would examine. `dueSteps` is at most ONE entry: the
 * enrollment's own `nextStepId`/`nextDueAt` — the state machine can only
 * ever have one step outstanding at a time, and those two fields are
 * already the calendar's own answer to "which step, crossed with
 * `campaigns.steps[].delayAfterDays` and the enrollment's own
 * `inviteSentAt`/`acceptDetectedAt`/`m1SentAt`/`m2SentAt`, is due" — the
 * exact computation PRD §5.4 (a different unit) already performs and
 * stores there. Recomputing that calendar math independently here, from
 * scratch, would be a second copy of §5.4's own logic; reading the one the
 * restored document already carries is the one that needs "no reference
 * to outbox rows" (this row never touches `outbox` for the date math,
 * only for `hasSurvivingOutboxRow` below).
 */
export const selectQuarantined = internalQuery({
  args: { now: v.number(), cap: v.number() },
  returns: v.array(quarantineRowValidator),
  handler: async (ctx, args) => {
    const out: QuarantineRow[] = [];
    const seatCache = new Map<string, string>();

    for (const state of NON_TERMINAL_ENROLLMENT_STATES) {
      if (out.length >= args.cap) break;
      const rows = await ctx.db
        .query("enrollments")
        .withIndex("by_state_and_nextDueAt", (q) => q.eq("state", state))
        .take(args.cap);
      for (const row of rows) {
        if (row.quarantineState !== "quarantined") continue;

        let acct = seatCache.get(row.seatId);
        if (acct === undefined) {
          const seat = await ctx.db.get("seats", row.seatId);
          acct = seat?.unipileAccountId ?? "";
          seatCache.set(row.seatId, acct);
        }

        const dueSteps: { stepId: string; expectedAt: number; text: string }[] = [];
        let hasSurvivingOutboxRow = false;
        if (row.nextStepId !== undefined && row.nextDueAt !== undefined) {
          const text = row.steps.find((s) => s.stepId === row.nextStepId)?.text ?? "";
          dueSteps.push({ stepId: row.nextStepId, expectedAt: row.nextDueAt, text });
          const actionKey = `${row.enrollmentId}#${row.nextStepId}`;
          const survivor = await ctx.db
            .query("outbox")
            .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
            .unique();
          hasSurvivingOutboxRow = survivor !== null;
        }

        out.push({
          enrollmentId: row._id,
          enrollmentKey: row.enrollmentId,
          seatId: row.seatId,
          unipileAccountId: acct,
          campaignId: row.campaignId,
          personId: row.personId,
          providerId: row.providerId ?? null,
          chatId: row.chatId ?? null,
          quarantinedAt: row.quarantinedAt ?? null,
          dueSteps,
          hasSurvivingOutboxRow,
        });
        if (out.length >= args.cap) break;
      }
    }
    return out.slice(0, args.cap);
  },
});

const quarantineResolutionReturns = v.object({
  state: v.string(),
  stepCleared: v.boolean(),
  enrollmentCleared: v.boolean(),
  stop: v.union(v.string(), v.null()),
});
type QuarantineResolutionResult = {
  state: string;
  stepCleared: boolean;
  enrollmentCleared: boolean;
  stop: string | null;
};

/**
 * NO BRANCH IN THIS MUTATION MAY READ A DURATION. A quarantine is cleared
 * by positive evidence or by a human, NEVER by a clock (round two F7).
 */
export const applyQuarantineResolution = internalMutation({
  args: {
    enrollmentId: v.id("enrollments"),
    stepId: v.string(),
    outcome: v.union(v.literal("delivered"), v.literal("absent"), v.literal("hold")),
    externalId: v.optional(v.string()),
    observedSentAt: v.optional(v.number()),
    evidence: v.string(),
    by: v.optional(v.string()),
    now: v.number(),
  },
  returns: quarantineResolutionReturns,
  handler: async (ctx, args): Promise<QuarantineResolutionResult> => {
    const enrollment = await ctx.db.get("enrollments", args.enrollmentId);
    if (!enrollment) throw new Error(`applyQuarantineResolution: unknown enrollment ${args.enrollmentId}`);
    const now = args.now;

    if (args.outcome === "delivered") {
      if (args.observedSentAt === undefined) {
        throw new Error("applyQuarantineResolution: outcome 'delivered' requires observedSentAt");
      }
      const observedSentAt = args.observedSentAt;
      const actionKey = `${enrollment.enrollmentId}#${args.stepId}`;
      const existing = await ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", actionKey))
        .unique();

      if (!existing) {
        await ctx.db.insert("outbox", {
          actionKey,
          seatId: enrollment.seatId,
          actionType: args.stepId === "invite" || args.stepId === "withdraw" ? "invite" : "message",
          stepId: args.stepId,
          state: "sent",
          attemptId: `restore-${args.enrollmentId}-${args.stepId}`,
          fence: 0,
          claimedAt: now,
          sendingAt: now,
          sentAt: observedSentAt,
          disposition: "transition",
          delivered: "yes",
          retriesUsed: 0,
          noRetry: true,
          attemptHistory: [],
          providerId: args.externalId,
          reason: args.evidence,
          bodyHash: enrollment.steps.find((s) => s.stepId === args.stepId)?.bodyHash ?? "",
        });
      }
      // Insert-if-absent: an existing row (however it got there) is left
      // untouched — NO SECOND SEND, and this verb never edits an outbox
      // row it did not itself create.

      const transition = STEP_SENT_STATE[args.stepId];
      let enrollmentCleared = false;
      if (transition && enrollment.nextStepId === args.stepId) {
        const fields = sentStepFields(args.stepId, observedSentAt, args.externalId);
        await ctx.db.patch("enrollments", enrollment._id, {
          state: transition.state,
          stateSince: now,
          updatedAt: now,
          ...fields,
        });
        // The enrollment's quarantine stays until EVERY due step
        // resolves — this file's own `selectQuarantined` only ever
        // surfaces one due step at a time (the calendar's own
        // `nextStepId`), so clearing it here means clearing the whole
        // quarantine too.
        await ctx.db.patch("enrollments", enrollment._id, {
          quarantineState: "cleared",
          quarantineClearedAt: now,
          quarantineClearedBy: args.by ?? "reconciler",
        });
        enrollmentCleared = true;
      }

      return { state: "delivered", stepCleared: true, enrollmentCleared, stop: null };
    }

    if (args.outcome === "absent") {
      // Provably not delivered: clear the step. Nothing is written to
      // outbox.
      let enrollmentCleared = false;
      if (enrollment.nextStepId === args.stepId) {
        await ctx.db.patch("enrollments", enrollment._id, {
          quarantineState: "cleared",
          quarantineClearedAt: now,
          quarantineClearedBy: args.by ?? "reconciler",
        });
        enrollmentCleared = true;
      }
      return { state: "absent", stepCleared: true, enrollmentCleared, stop: null };
    }

    // "hold" — the enrollment goes to needs_human; quarantineState STAYS
    // "quarantined".
    await ctx.db.patch("enrollments", enrollment._id, {
      state: "needs_human",
      stateSince: now,
      stopReason: "sequence:restore_quarantine",
      updatedAt: now,
    });
    return { state: "needs_human", stepCleared: false, enrollmentCleared: false, stop: "sequence:restore_quarantine" };
  },
});

// ===========================================================================
// 4 · THE ATTIO MIRROR REPAIR (second-pass G9, G4)
// ===========================================================================

const repairMirrorsReturns = v.object({
  arrived: v.number(),
  scheduled: v.number(),
  candidates: v.array(v.id("actionEvents")),
});
type RepairMirrorsResult = { arrived: number; scheduled: number; candidates: Id<"actionEvents">[] };

/**
 * IT NEVER RETRIES AN ATTIO 429 OR 5xx INLINE, and that is structural, not
 * a promise: this is an `internalMutation`, and a mutation cannot `fetch`
 * — no inline backoff can exist here. Selection window `[now - 2*horizonMs,
 * now - horizonMs)`, oldest first, bounded — see the file header for why
 * there is no `mirroredAt` field to read instead.
 */
export const repairMirrors = internalMutation({
  args: { now: v.number(), horizonMs: v.number(), cap: v.number(), schedule: v.optional(v.boolean()) },
  returns: repairMirrorsReturns,
  handler: async (ctx, args): Promise<RepairMirrorsResult> => {
    const windowStart = args.now - 2 * args.horizonMs;
    const windowEnd = args.now - args.horizonMs;

    // 2026-10-19 A3: only sends have an Attio mirror. The window also holds
    // every poll's own "sent" actionEvent (no actionKey, ~9 per pass), and
    // with a cap of 1 oldest-first those took the slot, so a real send was
    // almost never repaired once the repair was switched on.
    const candidates = (
      await ctx.db
        .query("actionEvents")
        .withIndex("by_outcome_and_chargeAt", (q) =>
          q.eq("outcome", "sent").gte("chargeAt", windowStart).lt("chargeAt", windowEnd),
        )
        .order("asc")
        .take(MIRROR_WINDOW_SCAN_CAP)
    )
      .filter((e) => e.actionKey !== undefined && (e.actionType === "invite" || e.actionType === "message" || e.actionType === "withdraw"))
      .slice(0, args.cap);

    let scheduled = 0;
    if (args.schedule === true) {
      for (const event of candidates) {
        await ctx.scheduler.runAfter(0, ATTIO_MIRROR_REF, { eventId: event._id });
        scheduled++;
      }
    }

    return { arrived: candidates.length, scheduled, candidates: candidates.map((c) => c._id) };
  },
});

// ===========================================================================
// 5 · INSTRUMENTATION (PRD §6.6, review F12, round two F6)
// ===========================================================================

export type Instrumentation = {
  acceptsConfirmed: number;
  acceptsConfirmedByPollOnly: number;
  webhookLoss: { numerator: number; denominator: number; text: string };
  detectionLag: { n: number; recipients: number; samples: number[]; p50: number | null };
  inviteToAcceptOrganic: { n: number; samples: number[]; p50: number | null };
  acceptCohort: {
    numerator: number;
    denominator: number;
    withdrawnInDenominator: number;
    immatureExcluded: number;
    value: number | null;
  };
  withdrawnBy: { machine: number; human: number };
  resolutionUnknown: number;
  freshnessAges: { observedInvitesMs: number | null; pendingInvitesMs: number | null };
};

const instrumentationReturns = v.object({
  acceptsConfirmed: v.number(),
  acceptsConfirmedByPollOnly: v.number(),
  webhookLoss: v.object({ numerator: v.number(), denominator: v.number(), text: v.string() }),
  detectionLag: v.object({
    n: v.number(),
    recipients: v.number(),
    samples: v.array(v.number()),
    p50: v.union(v.number(), v.null()),
  }),
  inviteToAcceptOrganic: v.object({
    n: v.number(),
    samples: v.array(v.number()),
    p50: v.union(v.number(), v.null()),
  }),
  acceptCohort: v.object({
    numerator: v.number(),
    denominator: v.number(),
    withdrawnInDenominator: v.number(),
    immatureExcluded: v.number(),
    value: v.union(v.number(), v.null()),
  }),
  withdrawnBy: v.object({ machine: v.number(), human: v.number() }),
  resolutionUnknown: v.number(),
  freshnessAges: v.object({
    observedInvitesMs: v.union(v.number(), v.null()),
    pendingInvitesMs: v.union(v.number(), v.null()),
  }),
});

function median(samples: readonly number[]): number | null {
  if (samples.length === 0) return null;
  const sorted = [...samples].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
}

/** `type === "relation.new"` and the receipt's raw JSON mentions this
 * providerId anywhere in it. `events.ts` (a different unit) owns the real
 * webhook payload shape; this is a deliberately loose, defensive
 * string-level check — parse first (never throw on malformed JSON), then
 * search the parsed structure's own serialisation rather than assuming a
 * particular nesting. */
function receiptReferencesProvider(receipt: Doc<"webhookReceipts">, providerId: string): boolean {
  if (receipt.type !== "relation.new") return false;
  let parsed: unknown;
  try {
    parsed = JSON.parse(receipt.raw);
  } catch {
    return false;
  }
  try {
    return JSON.stringify(parsed).includes(providerId);
  } catch {
    return false;
  }
}

export const instrumentation = internalQuery({
  args: {
    now: v.number(),
    windowDays: v.optional(v.number()),
    controlledAccepts: v.optional(v.array(v.object({ providerId: v.string(), loggedAcceptAt: v.number() }))),
  },
  returns: instrumentationReturns,
  handler: async (ctx, args): Promise<Instrumentation> => {
    const windowDays = args.windowDays ?? ACCEPT_WINDOW_DAYS;
    const windowMs = windowDays * 24 * 60 * 60 * 1000;

    const seats = await ctx.db.query("seats").withIndex("by_seatId").take(SEAT_SCAN_CAP_LOCAL);

    // acceptCohort — pacing.acceptRate() over observedInvitations across
    // every seat, trailing windowDays, mapped to pacing.InvitationRow. The
    // acceptance denominator keeps every row, withdrawn ones included —
    // the only exclusion is pacing's own fixed maturity rule (round two
    // F6).
    const invitationRows: InvitationRow[] = [];
    // Also the raw rows, kept for the webhook-loss / withdrawnBy /
    // resolutionUnknown passes below so observedInvitations is read once.
    const rawRows: { row: Doc<"observedInvitations">; seatId: Id<"seats"> }[] = [];
    for (const seat of seats) {
      const rows = await ctx.db
        .query("observedInvitations")
        .withIndex("by_seat_and_sentAt", (q) => q.eq("seatId", seat._id).gte("sentAt", args.now - windowMs))
        .take(2000);
      for (const row of rows) {
        rawRows.push({ row, seatId: seat._id });
        invitationRows.push({
          invitationId: row.invitedUserId,
          sentAt: row.sentAt,
          acceptedAt: row.acceptConfirmedAt ?? null,
          withdrawnAt: row.resolution === "withdrawn" ? row.resolvedAt ?? null : null,
        });
      }
    }

    const cohort = acceptRate(invitationRows, args.now, { windowDays, maturityDays: ACCEPT_MATURITY_DAYS });

    // withdrawnBy / resolutionUnknown — reported, never netted (§6.7's
    // closing rule).
    let withdrawnMachine = 0;
    let withdrawnHuman = 0;
    let resolutionUnknown = 0;
    for (const { row } of rawRows) {
      if (row.resolution === "withdrawn") {
        if (row.withdrawnBy === "human") withdrawnHuman++;
        else withdrawnMachine++;
      } else if (row.resolution === "unknown") {
        resolutionUnknown++;
      }
    }

    // acceptsConfirmed / webhookLoss — accepts with acceptConfirmedAt in
    // the trailing window.
    let acceptsConfirmed = 0;
    let acceptsConfirmedByPollOnly = 0;
    for (const { row } of rawRows) {
      if (row.acceptConfirmedAt === undefined) continue;
      if (!(row.acceptConfirmedAt > args.now - windowMs)) continue;
      acceptsConfirmed++;

      const confirmedByPoll = row.resolutionSource === "relations_poll" || row.resolutionSource === "already_connected";
      if (!confirmedByPoll) continue;

      const receipts = await ctx.db
        .query("webhookReceipts")
        .withIndex("by_expiresAt", (q) =>
          q
            .gte("expiresAt", row.acceptConfirmedAt! - WEBHOOK_LOSS_WINDOW_MS + RECEIPT_TTL_MS)
            .lte("expiresAt", row.acceptConfirmedAt! + WEBHOOK_LOSS_WINDOW_MS + RECEIPT_TTL_MS),
        )
        .take(RECEIPT_SCAN_CAP);
      const hasWebhook = receipts.some((r) => receiptReferencesProvider(r, row.invitedUserId));
      if (!hasWebhook) acceptsConfirmedByPollOnly++;
    }

    const webhookLossText = `${acceptsConfirmedByPollOnly} of ${acceptsConfirmed}`;

    // detectionLag — ONLY from controlledAccepts, NEVER organic.
    const controlled = args.controlledAccepts ?? [];
    const lagSamples: number[] = [];
    const recipients = new Set<string>();
    for (const c of controlled) {
      const observed = rawRows.find(({ row }) => row.invitedUserId === c.providerId && row.acceptConfirmedAt !== undefined);
      if (!observed) continue;
      // We hold no separate `webhookSeenAt` field on observedInvitations;
      // `acceptConfirmedAt` is written from whichever source (webhook or
      // poll) got there first (detect.ts's own dedupe rule), so it already
      // IS `min(webhookSeenAt, pollConfirmedAt)` by construction.
      const lag = observed.row.acceptConfirmedAt! - c.loggedAcceptAt;
      lagSamples.push(lag);
      recipients.add(c.providerId);
    }

    // inviteToAcceptOrganic — every OTHER confirmed accept in the window,
    // reported separately and never added to detectionLag.
    const controlledIds = new Set(controlled.map((c) => c.providerId));
    const organicSamples: number[] = [];
    for (const { row } of rawRows) {
      if (row.acceptConfirmedAt === undefined) continue;
      if (controlledIds.has(row.invitedUserId)) continue;
      organicSamples.push(row.acceptConfirmedAt - row.sentAt);
    }

    // freshnessAges — the two REPORTED-only clocks. Youngest across seats
    // (the most conservative/freshest reading available); null when no
    // seat has ever recorded one.
    let observedInvitesMs: number | null = null;
    let pendingInvitesMs: number | null = null;
    for (const seat of seats) {
      if (seat.observedInvitesAsOf !== undefined) {
        const age = args.now - seat.observedInvitesAsOf;
        if (observedInvitesMs === null || age < observedInvitesMs) observedInvitesMs = age;
      }
      if (seat.pendingInvitesAsOf !== undefined) {
        const age = args.now - seat.pendingInvitesAsOf;
        if (pendingInvitesMs === null || age < pendingInvitesMs) pendingInvitesMs = age;
      }
    }

    return {
      acceptsConfirmed,
      acceptsConfirmedByPollOnly,
      webhookLoss: { numerator: acceptsConfirmedByPollOnly, denominator: acceptsConfirmed, text: webhookLossText },
      detectionLag: { n: lagSamples.length, recipients: recipients.size, samples: lagSamples, p50: median(lagSamples) },
      inviteToAcceptOrganic: { n: organicSamples.length, samples: organicSamples, p50: median(organicSamples) },
      acceptCohort: {
        numerator: cohort.numerator,
        denominator: cohort.denominator,
        withdrawnInDenominator: cohort.withdrawnInDenominator,
        immatureExcluded: cohort.immatureExcluded,
        value: cohort.value,
      },
      withdrawnBy: { machine: withdrawnMachine, human: withdrawnHuman },
      resolutionUnknown,
      freshnessAges: { observedInvitesMs, pendingInvitesMs },
    };
  },
});

// ===========================================================================
// Self-reference handles (see file header) — the exact wire references
// `internal.reconcile.*` will resolve to once `_generated/` is regenerated.
// ===========================================================================

const SELECT_ORPHANED_POLL_RESERVATIONS_REF = makeFunctionReference<
  "query",
  { now: number; horizonMs: number; cap: number },
  OrphanedPollReservationRow[]
>("reconcile:selectOrphanedPollReservations");

const RESOLVE_ORPHANED_POLL_RESERVATION_REF = makeFunctionReference<
  "mutation",
  { eventId: Id<"actionEvents">; now: number },
  OrphanedPollResolutionResult
>("reconcile:resolveOrphanedPollReservation");

const SELECT_ATTEMPTS_REF = makeFunctionReference<
  "query",
  { now: number; horizonMs: number; cap: number },
  AttemptRow[]
>("reconcile:selectAttempts");

const APPLY_ATTEMPT_RESOLUTION_REF = makeFunctionReference<
  "mutation",
  {
    outboxId: Id<"outbox">;
    resolution: "sent" | "not_sent" | "unresolved";
    externalId?: string;
    observedSentAt?: number;
    disposition?: string;
    now: number;
    detail?: string;
  },
  AttemptResolutionResult
>("reconcile:applyAttemptResolution");

const SELECT_STALE_OBSERVATIONS_REF = makeFunctionReference<
  "query",
  { now: number; cap: number },
  StaleObservationRow[]
>("reconcile:selectStaleObservations");

const APPLY_FRESHNESS_REF = makeFunctionReference<
  "mutation",
  {
    kind: "seat_health" | "reply_state";
    seatId: Id<"seats">;
    enrollmentId?: Id<"enrollments">;
    ok: boolean;
    asOf: number;
    unipileStatus?: string;
    isLocked?: boolean;
    proxyCountry?: string | null;
    premiumFeatures?: string[] | null;
    now: number;
  },
  FreshnessResult
>("reconcile:applyFreshness");

const SELECT_QUARANTINED_REF = makeFunctionReference<
  "query",
  { now: number; cap: number },
  QuarantineRow[]
>("reconcile:selectQuarantined");

const APPLY_QUARANTINE_RESOLUTION_REF = makeFunctionReference<
  "mutation",
  {
    enrollmentId: Id<"enrollments">;
    stepId: string;
    outcome: "delivered" | "absent" | "hold";
    externalId?: string;
    observedSentAt?: number;
    evidence: string;
    by?: string;
    now: number;
  },
  QuarantineResolutionResult
>("reconcile:applyQuarantineResolution");

const REPAIR_MIRRORS_REF = makeFunctionReference<
  "mutation",
  { now: number; horizonMs: number; cap: number; schedule?: boolean },
  RepairMirrorsResult
>("reconcile:repairMirrors");

const INSTRUMENTATION_REF = makeFunctionReference<
  "query",
  { now: number; windowDays?: number; controlledAccepts?: readonly { providerId: string; loggedAcceptAt: number }[] },
  Instrumentation
>("reconcile:instrumentation");

// ===========================================================================
// Provider-read verification helpers — action-side, read-only, never a
// write. Each returns the WATERFALL's outcome for one step: "sent" only on
// POSITIVE delivery evidence, "unresolved" otherwise. Nothing here ever
// returns "not_sent" — repeated absence from a cached, partial or
// pending-only read is weak evidence, never proof of non-delivery (F3).
// ===========================================================================

type Verified =
  | { resolution: "sent"; externalId?: string; observedSentAt: number }
  | { resolution: "unresolved"; detail: string };

function describeReadFailure(label: string, classification: UnipileClassification | null): string {
  if (classification === null) return `${label}:no_read_attempted`;
  const indeterminate = isIndeterminateSend(classification);
  return `${label}:${classification.code}${indeterminate ? ":indeterminate" : ""}`;
}

async function findSentInvitationByInvitedUserId(
  cfg: UnipileConfig,
  invitedUserId: string,
): Promise<{ hit: SentInvitation | null; lastFailure: UnipileClassification | null }> {
  let cursor: string | undefined;
  let lastFailure: UnipileClassification | null = null;
  for (let page = 0; page < VERIFY_PAGE_CAP; page++) {
    const res = await listSentInvitations(cfg, { limit: VERIFY_PAGE_LIMIT, cursor });
    if (!res.ok) {
      lastFailure = res.error;
      break;
    }
    const hit = res.data.items.find((i) => i.invited_user_id === invitedUserId);
    if (hit) return { hit, lastFailure: null };
    if (res.data.cursor === null) break;
    cursor = res.data.cursor;
  }
  return { hit: null, lastFailure };
}

async function findSentInvitationById(
  cfg: UnipileConfig,
  invitationId: string,
): Promise<{ hit: SentInvitation | null; lastFailure: UnipileClassification | null }> {
  let cursor: string | undefined;
  let lastFailure: UnipileClassification | null = null;
  for (let page = 0; page < VERIFY_PAGE_CAP; page++) {
    const res = await listSentInvitations(cfg, { limit: VERIFY_PAGE_LIMIT, cursor });
    if (!res.ok) {
      lastFailure = res.error;
      break;
    }
    const hit = res.data.items.find((i) => i.id === invitationId);
    if (hit) return { hit, lastFailure: null };
    if (res.data.cursor === null) break;
    cursor = res.data.cursor;
  }
  return { hit: null, lastFailure };
}

async function findRelationByMemberId(
  cfg: UnipileConfig,
  memberId: string,
): Promise<{ hit: UserRelation | null; lastFailure: UnipileClassification | null }> {
  let cursor: string | undefined;
  let lastFailure: UnipileClassification | null = null;
  for (let page = 0; page < VERIFY_PAGE_CAP; page++) {
    const res = await listRelations(cfg, { limit: VERIFY_PAGE_LIMIT, cursor });
    if (!res.ok) {
      lastFailure = res.error;
      break;
    }
    const hit = res.data.items.find((r) => r.member_id === memberId);
    if (hit) return { hit, lastFailure: null };
    if (res.data.cursor === null) break;
    cursor = res.data.cursor;
  }
  return { hit: null, lastFailure };
}

/** Verifies `invite`: listSentInvitations (pending), then listRelations,
 * then a direct profile fetch — PRD §5.5's exact waterfall. */
async function verifyInvite(cfg: UnipileConfig, providerId: string | null): Promise<Verified> {
  if (providerId === null) return { resolution: "unresolved", detail: "invite:missing_provider_id" };

  const pending = await findSentInvitationByInvitedUserId(cfg, providerId);
  if (pending.hit) {
    const parsed = Date.parse(pending.hit.parsed_datetime);
    return {
      resolution: "sent",
      externalId: pending.hit.id,
      observedSentAt: Number.isFinite(parsed) ? parsed : Date.now(),
    };
  }

  const relation = await findRelationByMemberId(cfg, providerId);
  if (relation.hit) {
    return { resolution: "sent", observedSentAt: relation.hit.created_at };
  }

  const profile = await getProfile(cfg, { identifier: providerId, notify: false });
  if (profile.ok && profile.data.network_distance === "FIRST_DEGREE") {
    return { resolution: "sent", observedSentAt: Date.now() };
  }

  const lastFailure = !profile.ok ? profile.error : relation.lastFailure ?? pending.lastFailure;
  return { resolution: "unresolved", detail: describeReadFailure("invite", lastFailure) };
}

/** Verifies `withdraw`: confirm the invitation id is GONE from the
 * pending-sent list. Presence is never proof the withdrawal failed (the
 * same read-lag caveat as every other row here) — only absence is
 * positive evidence, of the withdrawal itself. */
async function verifyWithdraw(cfg: UnipileConfig, invitationId: string | null): Promise<Verified> {
  if (invitationId === null) return { resolution: "unresolved", detail: "withdraw:missing_invitation_id" };

  const found = await findSentInvitationById(cfg, invitationId);
  if (found.lastFailure) {
    return { resolution: "unresolved", detail: describeReadFailure("withdraw", found.lastFailure) };
  }
  if (found.hit === null) {
    return { resolution: "sent", externalId: invitationId, observedSentAt: Date.now() };
  }
  return { resolution: "unresolved", detail: "withdraw:still_pending" };
}

/** Scans one chat's messages, newest page first, stopping at the first
 * message strictly older than `cutoffMs` — `listChatMessages` carries no
 * `after` argument on v1, so this is the page-and-stop the spec calls for. */
async function findOutboundMatchInChat(
  cfg: UnipileConfig,
  chatId: string,
  cutoffMs: number,
  stepText: string,
): Promise<{ hit: { messageId: string; observedSentAt: number } | null; lastFailure: UnipileClassification | null }> {
  let cursor: string | undefined;
  for (let page = 0; page < VERIFY_PAGE_CAP; page++) {
    const res = await listChatMessages(cfg, { chatId, limit: MESSAGE_PAGE_LIMIT, cursor });
    if (!res.ok) return { hit: null, lastFailure: res.error };

    for (const m of res.data.items) {
      const ts = m.timestamp !== undefined ? Date.parse(m.timestamp) : NaN;
      if (Number.isFinite(ts) && ts < cutoffMs) {
        return { hit: null, lastFailure: null };
      }
      if (isFromUs(m) && matchesOurBody(m.text, stepText)) {
        return {
          hit: { messageId: m.id, observedSentAt: Number.isFinite(ts) ? ts : cutoffMs },
          lastFailure: null,
        };
      }
    }
    if (res.data.cursor === null) break;
    cursor = res.data.cursor;
  }
  return { hit: null, lastFailure: null };
}

async function findChatByAttendee(
  cfg: UnipileConfig,
  attendeeProviderId: string,
  afterIso: string,
): Promise<{ chatId: string | null; lastFailure: UnipileClassification | null }> {
  let cursor: string | undefined;
  for (let page = 0; page < VERIFY_PAGE_CAP; page++) {
    const res = await listChats(cfg, { after: afterIso, limit: MESSAGE_PAGE_LIMIT, cursor });
    if (!res.ok) return { chatId: null, lastFailure: res.error };
    const hit = res.data.items.find((c) => c.attendee_provider_id === attendeeProviderId);
    if (hit) return { chatId: hit.id, lastFailure: null };
    if (res.data.cursor === null) break;
    cursor = res.data.cursor;
  }
  return { chatId: null, lastFailure: null };
}

/** Verifies `m1`: locate the chat via `listChats?after=` matching the
 * recipient's providerId, then scan that chat's messages. `slackMs`
 * defaults to the attempt's own 5-minute window; the quarantine caller
 * passes a much wider one (`verifyQuarantinedStep`) because a quarantined
 * step's true send time, if it happened at all, is not known precisely —
 * only that it was some time before the restore. */
async function verifyM1(
  cfg: UnipileConfig,
  providerId: string | null,
  stepText: string | null,
  sendingAt: number,
  slackMs: number = 5 * 60_000,
): Promise<Verified> {
  if (providerId === null || stepText === null) {
    return { resolution: "unresolved", detail: "m1:missing_provider_id_or_text" };
  }
  const cutoffMs = sendingAt - slackMs;
  const afterIso = new Date(cutoffMs).toISOString();

  const chat = await findChatByAttendee(cfg, providerId, afterIso);
  if (chat.chatId === null) {
    return { resolution: "unresolved", detail: describeReadFailure("m1_chat", chat.lastFailure) };
  }

  const match = await findOutboundMatchInChat(cfg, chat.chatId, cutoffMs, stepText);
  if (match.hit) {
    return { resolution: "sent", externalId: match.hit.messageId, observedSentAt: match.hit.observedSentAt };
  }
  return { resolution: "unresolved", detail: describeReadFailure("m1_messages", match.lastFailure) };
}

/** Verifies `m2`/`m3`: scan the already-known chat's messages. `slackMs`
 * — see `verifyM1`'s comment on the same parameter. */
async function verifyFollowup(
  cfg: UnipileConfig,
  chatId: string | null,
  stepText: string | null,
  sendingAt: number,
  slackMs: number = 5 * 60_000,
): Promise<Verified> {
  if (chatId === null || stepText === null) {
    return { resolution: "unresolved", detail: "followup:missing_chat_or_text" };
  }
  const cutoffMs = sendingAt - slackMs;
  const match = await findOutboundMatchInChat(cfg, chatId, cutoffMs, stepText);
  if (match.hit) {
    return { resolution: "sent", externalId: match.hit.messageId, observedSentAt: match.hit.observedSentAt };
  }
  return { resolution: "unresolved", detail: describeReadFailure("followup", match.lastFailure) };
}

async function verifyAttempt(cfg: UnipileConfig, row: AttemptRow): Promise<Verified> {
  const sendingAt = row.sendingAt ?? row.claimedAt;
  switch (row.stepId) {
    case "invite":
      return verifyInvite(cfg, row.providerId);
    case "withdraw":
      return verifyWithdraw(cfg, row.providerId);
    case "m1":
      return verifyM1(cfg, row.providerId, row.stepText, sendingAt);
    case "m2":
    case "m3":
      return verifyFollowup(cfg, row.chatId, row.stepText, sendingAt);
    default:
      return { resolution: "unresolved", detail: `unknown_step:${row.stepId}` };
  }
}

// A quarantined step's true send time, if it happened, is unknown — only
// that it was some time before the restore. 90 days comfortably covers any
// realistic gap between a send and the restore that quarantined it, so the
// message-match scan is never cut off by the attempt-verification's tight
// 5-minute window (which assumes a KNOWN `sendingAt`, the one thing a
// restored, attempt-row-deleted step does not have).
const QUARANTINE_LOOKBACK_MS = 90 * 24 * 60 * 60 * 1000;

/** The quarantine's own per-dueStep verification — the SAME waterfalls as
 * `verifyAttempt`, because the evidence this file can read (provider
 * history) is identical; only the source of the row (the calendar, not an
 * attempt) differs, and the message-match window is far wider (see
 * `QUARANTINE_LOOKBACK_MS`). Never resolves to a definite `"absent"` — see
 * the file header on why that outcome needs an operator. */
async function verifyQuarantinedStep(
  cfg: UnipileConfig,
  row: QuarantineRow,
  stepId: string,
  stepText: string,
): Promise<Verified> {
  const sendingAt = row.quarantinedAt ?? Date.now();
  if (stepId === "invite") return verifyInvite(cfg, row.providerId);
  if (stepId === "m1") return verifyM1(cfg, row.providerId, stepText, sendingAt, QUARANTINE_LOOKBACK_MS);
  return verifyFollowup(cfg, row.chatId, stepText, sendingAt, QUARANTINE_LOOKBACK_MS);
}

// ===========================================================================
// THE REPLY-STATE REFRESH — one read-and-fold, shared by send.ts and the
// freshness step below (WPU15d)
// ===========================================================================

/** A page of 20 covers any real sequence conversation (m1, a reply or two);
 * the cap bounds a runaway chat, and running out of pages before reaching
 * the known point holds. */
const REPLY_REFRESH_PAGE_LIMIT = 20;
const REPLY_REFRESH_PAGE_CAP = 5;

const REATTRIBUTE_HELD_REF = makeFunctionReference<
  "mutation",
  { enrollmentId: Id<"enrollments">; now: number },
  { verdict: "ours" | "human" | "unresolved" | null; holdCleared: boolean; stop: string | null }
>("detect:reattributeHeld");

/**
 * Reads one conversation newest page first (the order
 * `findOutboundMatchInChat` above already relies on), paging only while a
 * page is full and every message on it is still newer than `sinceMs`.
 * Returns every message read, or `null` when a page failed or the cap ran
 * out before the read reached `sinceMs` or the start of the chat: an
 * incomplete read is not an observation (PRD §6.2, "an incomplete snapshot
 * is unknown").
 */
async function readConversationSince(cfg: UnipileConfig, chatId: string, sinceMs: number): Promise<Message[] | null> {
  const messages: Message[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < REPLY_REFRESH_PAGE_CAP; page++) {
    const res = await listChatMessages(cfg, { chatId, limit: REPLY_REFRESH_PAGE_LIMIT, cursor });
    if (!res.ok) return null;
    messages.push(...res.data.items);
    const reachedKnown = res.data.items.some((m) => m.timestamp !== undefined && Date.parse(m.timestamp) <= sinceMs);
    if (reachedKnown || res.data.items.length < REPLY_REFRESH_PAGE_LIMIT || res.data.cursor === null) return messages;
    cursor = res.data.cursor;
  }
  return null;
}

/**
 * THE ONLY WAY `enrollments.replyStateAsOf` IS STAMPED (PRD §6.2, review F6;
 * WPU15c for send.ts, WPU15d for this file). Reads the conversation back to
 * `knownSince`, folds every message through detect.ts's `foldChatMessages`
 * (a prospect's reply stops the enrollment right here; our own messages are
 * attributed ours; a message we cannot match holds it), then re-asks any
 * attribution hold now that our own attempts may have resolved
 * (`reattributeHeld`: ours clears it, a human's ends the enrollment). ONLY a
 * complete read that folded cleanly is `ok`, and only `ok` writes the clock
 * (`applyFreshness`); a failed page, a page cap reached, or a thrown fold
 * writes nothing, so the clock stays stale and the next send holds
 * `sequence:reply_state_stale`. Callers: send.ts's pre-send refresh (with
 * the attempt's `eventId`) and the freshness step of `reconcilePass`.
 */
export async function refreshReplyState(
  ctx: ActionCtx,
  args: {
    cfg: UnipileConfig;
    seatId: Id<"seats">;
    enrollmentId: Id<"enrollments">;
    chatId: string;
    knownSince: number;
    now: number;
    eventId?: Id<"actionEvents">;
  },
): Promise<FreshnessResult> {
  let ok = false;
  try {
    const messages = await readConversationSince(args.cfg, args.chatId, args.knownSince);
    if (messages !== null) {
      await foldChatMessages(ctx, {
        seatId: args.seatId,
        eventId: args.eventId,
        chatId: args.chatId,
        messages,
        cutoff: args.knownSince,
        now: args.now,
        enrollmentId: args.enrollmentId,
      });
      await ctx.runMutation(REATTRIBUTE_HELD_REF, { enrollmentId: args.enrollmentId, now: args.now });
      ok = true;
    }
  } catch {
    ok = false;
  }
  return await ctx.runMutation(APPLY_FRESHNESS_REF, {
    kind: "reply_state",
    seatId: args.seatId,
    enrollmentId: args.enrollmentId,
    ok,
    asOf: args.now,
    now: args.now,
  });
}

// ===========================================================================
// THE ACTION-SIDE ENTRY POINT (what poll.ts calls)
// ===========================================================================

export type ReconcileReport = {
  // Carries no ledger-stage home, same reasoning as `mirrors` below: these
  // are dead poll reservations being swept, never a step in the sequence
  // brief's own `record`/`sequence` stages, so poll.ts does not fold this
  // into either (see poll.ts's own comment at the `reconcilePass` call
  // site for the exact stage mapping it does and does not do).
  orphanedPolls: { arrived: number; resolved: number };
  attempts: { arrived: number; passed: number; stops: StopRow[] };
  freshness: { arrived: number; passed: number; stops: StopRow[] };
  quarantine: { arrived: number; passed: number; stops: StopRow[] };
  mirrors: { arrived: number; scheduled: number };
  instrumentation: Instrumentation;
};

/**
 * A PLAIN ASYNC FUNCTION, not an action — poll.run calls this inline
 * inside its own action, so it consumes ZERO extra scheduled jobs. Order
 * inside: orphaned poll reservations, attempts, freshness, quarantine,
 * mirrors, instrumentation. Orphaned-poll sweep runs FIRST so a stale poll
 * reservation is resolved before the attempts step's own query can ever
 * retrieve it (review finding: "orphaned poll reservations leak forever,
 * starve the attempt reconciler").
 */
export async function reconcilePass(
  ctx: ActionCtx,
  args: {
    now: number;
    horizonMs?: number;
    unipile: { baseUrl: string; apiKey: string; timeoutMs?: number };
    scheduleMirrors?: boolean;
    controlledAccepts?: readonly { providerId: string; loggedAcceptAt: number }[];
  },
): Promise<ReconcileReport> {
  const horizonMs = args.horizonMs ?? RECONCILE_HORIZON_MS;

  // ---- 1. orphaned poll reservations ----
  const orphanedPollRows = await ctx.runQuery(SELECT_ORPHANED_POLL_RESERVATIONS_REF, {
    now: args.now,
    horizonMs,
    cap: RECONCILE_ORPHAN_POLL_CAP,
  });
  let orphanedPollsResolved = 0;
  for (const row of orphanedPollRows) {
    const resolution = await ctx.runMutation(RESOLVE_ORPHANED_POLL_RESERVATION_REF, {
      eventId: row.eventId,
      now: args.now,
    });
    if (resolution.resolved) orphanedPollsResolved += 1;
  }

  // ---- 2. attempts ----
  const attemptRows = await ctx.runQuery(SELECT_ATTEMPTS_REF, {
    now: args.now,
    horizonMs,
    cap: RECONCILE_ATTEMPT_CAP,
  });
  const attemptStops: StopRow[] = [];
  let attemptsPassed = 0;
  for (const row of attemptRows) {
    const cfg: UnipileConfig = {
      baseUrl: args.unipile.baseUrl,
      apiKey: args.unipile.apiKey,
      accountId: row.unipileAccountId,
      timeoutMs: args.unipile.timeoutMs,
    };
    const verdict = await verifyAttempt(cfg, row);
    const result = await ctx.runMutation(APPLY_ATTEMPT_RESOLUTION_REF, {
      outboxId: row.outboxId,
      resolution: verdict.resolution,
      externalId: verdict.resolution === "sent" ? verdict.externalId : undefined,
      observedSentAt: verdict.resolution === "sent" ? verdict.observedSentAt : undefined,
      now: args.now,
      detail: verdict.resolution === "unresolved" ? verdict.detail : undefined,
    });
    if (result.stop !== null) {
      attemptStops.push({ id: row.outboxId, reason: result.stop, detail: verdict.resolution === "unresolved" ? verdict.detail : undefined });
    } else {
      attemptsPassed++;
    }
  }

  // ---- 3. freshness ----
  const staleRows = await ctx.runQuery(SELECT_STALE_OBSERVATIONS_REF, { now: args.now, cap: RECONCILE_FRESHNESS_CAP });
  const freshnessStops: StopRow[] = [];
  let freshnessPassed = 0;
  for (const row of staleRows) {
    const cfg: UnipileConfig = {
      baseUrl: args.unipile.baseUrl,
      apiKey: args.unipile.apiKey,
      accountId: row.unipileAccountId,
      timeoutMs: args.unipile.timeoutMs,
    };
    let applied: FreshnessResult;
    if (row.kind === "seat_health") {
      const res = await getAccount(cfg, { accountId: row.unipileAccountId });
      // §6.2: "Treat as not running unless every source reads OK: no
      // writes." A successful call whose presence is anything other than
      // "running" is therefore just as much a failed refresh as a network
      // error — both hold the write.
      const ok = res.ok && seatPresenceOf(res.data) === "running";
      applied = await ctx.runMutation(APPLY_FRESHNESS_REF, {
        kind: "seat_health",
        seatId: row.seatId,
        ok,
        asOf: args.now,
        unipileStatus: ok ? "running" : undefined,
        isLocked: ok ? false : undefined,
        // The same read carries the proxy country: checked every hour, not
        // only at registration (Unipile moved the throwaway from AE to FR
        // silently between 2026-09-18 and 09-24).
        // The same read carries premiumFeatures: a lapsed Premium holds the
        // seat's note campaigns from the next order on (sequence:note_needs_premium).
        ...(ok && res.ok ? { proxyCountry: proxyCountryOf(res.data), premiumFeatures: premiumFeaturesOf(res.data) } : {}),
        now: args.now,
      });
    } else if (row.enrollmentId !== null && row.chatId !== null && row.knownSince !== null) {
      // WPU15d: the SAME read-and-fold send.ts runs before a follow-up.
      // This pass used to make a limit-1 read, keep only `res.ok` and stamp
      // the clock fresh, so a reply sitting in the chat stayed unread while
      // send.ts skipped its own read for five minutes on that stamp.
      applied = await refreshReplyState(ctx, {
        cfg,
        seatId: row.seatId,
        enrollmentId: row.enrollmentId,
        chatId: row.chatId,
        knownSince: row.knownSince,
        now: args.now,
      });
    } else {
      // No conversation to read (m1 has none yet): nothing can be stamped.
      applied = { patched: false, held: true, stop: "sequence:reply_state_stale" };
    }
    if (applied.held) {
      freshnessStops.push({ id: `${row.kind}:${row.enrollmentId ?? row.seatId}`, reason: applied.stop ?? "sequence:reply_state_stale" });
    } else {
      freshnessPassed++;
    }
  }

  // ---- 4. restore quarantine ----
  const quarantineRows = await ctx.runQuery(SELECT_QUARANTINED_REF, { now: args.now, cap: RECONCILE_QUARANTINE_CAP });
  const quarantineStops: StopRow[] = [];
  let quarantineArrived = 0;
  let quarantinePassed = 0;
  for (const row of quarantineRows) {
    const cfg: UnipileConfig = {
      baseUrl: args.unipile.baseUrl,
      apiKey: args.unipile.apiKey,
      accountId: row.unipileAccountId,
      timeoutMs: args.unipile.timeoutMs,
    };
    for (const dueStep of row.dueSteps) {
      quarantineArrived++;
      const verdict = await verifyQuarantinedStep(cfg, row, dueStep.stepId, dueStep.text);
      if (verdict.resolution === "sent") {
        await ctx.runMutation(APPLY_QUARANTINE_RESOLUTION_REF, {
          enrollmentId: row.enrollmentId,
          stepId: dueStep.stepId,
          outcome: "delivered",
          externalId: verdict.externalId,
          observedSentAt: verdict.observedSentAt,
          evidence: `reconcile:provider_read:${verdict.externalId ?? "relation_or_profile"}`,
          now: args.now,
        });
        quarantinePassed++;
      } else {
        // Never manufactured "absent"/"hold" from a lack of evidence — the
        // row simply stays quarantined for the next pass or a human (see
        // file header). Reported as a stop so the ledger law still holds.
        quarantineStops.push({
          id: `${row.enrollmentId}#${dueStep.stepId}`,
          reason: "sequence:restore_quarantine",
          detail: verdict.detail,
        });
      }
    }
  }

  // ---- 5. mirrors ----
  const mirrorResult = await ctx.runMutation(REPAIR_MIRRORS_REF, {
    now: args.now,
    horizonMs,
    cap: RECONCILE_MIRROR_CAP,
    schedule: args.scheduleMirrors ?? false,
  });

  // ---- 6. instrumentation ----
  const instr = await ctx.runQuery(INSTRUMENTATION_REF, {
    now: args.now,
    controlledAccepts: args.controlledAccepts,
  });

  return {
    orphanedPolls: { arrived: orphanedPollRows.length, resolved: orphanedPollsResolved },
    attempts: { arrived: attemptRows.length, passed: attemptsPassed, stops: attemptStops },
    freshness: { arrived: staleRows.length, passed: freshnessPassed, stops: freshnessStops },
    quarantine: { arrived: quarantineArrived, passed: quarantinePassed, stops: quarantineStops },
    mirrors: { arrived: mirrorResult.arrived, scheduled: mirrorResult.scheduled },
    instrumentation: instr,
  };
}

// Silence unused-symbol lint for an import kept solely for the type surface
// (classifyResponse is genuinely unused today — no read failure in this
// file needs a fresh classification, since unipile.ts's own read methods
// already return one on `UnipileFail` — but it is part of this unit's
// declared import set for a future disposition-aware quarantine read).
void classifyResponse;

// ===========================================================================
// OPEN ISSUES (named per the task's own instruction — none of these is a
// guess; each is a real gap this unit found and did not paper over)
// ===========================================================================
//
// 1. The restore quarantine's "absent" and operator-supplied "delivered"
//    paths depend on evidence (the committed ledger under
//    `tools/linkedin/runs/`, the dispatch reports under
//    `tools/ingest/runs/`, the Attio `linkedin_activities` rows) that
//    cannot be read from a Convex function. `reconcilePass`'s own
//    automatic loop only ever proposes "delivered" from positive provider
//    evidence; an operator must run `applyQuarantineResolution` by hand
//    for every "absent" resolution and for any "delivered"/"hold" the
//    provider reads alone cannot settle.
//
// 2. `schema.ts` has no `mirroredAt` field on `actionEvents` and it is not
//    this unit's file to add it to. `repairMirrors` substitutes a sliding
//    `[now-2h, now-h)` selection window that visits each `outcome:"sent"`
//    row about once at a steady 30-minute poll cadence — the best
//    available selection without that field, not an equivalent one (a
//    missed poll pass, or a pass that runs later than 30 minutes after the
//    last one, can let a row drift outside the window on one side or the
//    other without ever being mirrored).
//
// 3. `schema.ts` has no table for a logged human accept time, so
//    `controlledAccepts` is an ARGUMENT to `reconcilePass`/`instrumentation`
//    rather than a durable row — an operator or a probe script supplies
//    `{providerId, loggedAcceptAt}` pairs by hand on every call that wants
//    detection-lag numbers; nothing persists them between calls.
//
// 4. The seat-health freshness refresh needs a `SeatPresence` (unipile.ts)
//    -> `UnipileStatus` (seats.ts) mapping that exists nowhere in the
//    codebase today. This file narrows it to the one case it actually
//    needs — `ok` is true iff the read succeeds AND presence is exactly
//    "running" (PRD §6.2's own "treat as not running unless every source
//    reads OK" rule) — and never constructs a full mapping for
//    "errored"/"disconnected"/"credentials"/etc., because `applyFreshness`
//    never calls `applyUnipileStatus` on the `ok:false` path at all (no
//    write happens then). The seat-health POLL itself (a different unit,
//    poll.ts, not this file) will still need that full mapping to report
//    seat status outside the pure freshness-refresh path.
