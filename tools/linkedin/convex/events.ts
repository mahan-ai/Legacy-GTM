// events.ts — the webhook receipt, the dedupe, the deferral, the processing,
// the ledger row (WPU6 unit U1). PRD §3.5 steps 5-6, §6.3, §6.5, §6.7 (F4),
// §3.8; research note 05 §1.4, §2.2, §2.3, §5.3, §5.4, §6.5; note 08 §3.6,
// §9.3.
//
// OWNS: this file and events.test.ts only. Never http.ts, schema.ts,
// control.ts, reasons.py/ts or _generated/.
//
// The two exported mutations are the whole write surface a webhook delivery
// ever touches. `receive` is the dedupe gate: it decides fresh-vs-duplicate
// and only a fresh delivery ever schedules `process`, so a duplicate never
// re-triggers the side effect that follows (note 05 §5.4, §6.5 — "in front
// of any side-effecting logic, not just in front of a database insert").
// `process` is where the payload actually gets interpreted; every branch
// that is not a recognised, currently-handled event type writes nothing and
// passes, because the event-type enum is explicitly versioned and grows
// (PRD §6.3).
//
// GENERAL RULE for `process`: any unexpected condition THROWS. A thrown
// scheduled mutation rolls back — it writes no `runs` row, so nothing is
// left unbalanced — and leaves `webhookReceipts.processedAt` absent, which
// is exactly the durable "unfinished receipt" signal WPU5's repair reads.
// Never invent a reason code to keep a ledger balanced artificially.
//
// HARD INVARIANT (I16, structural not argued): this file NEVER writes to
// `enrollments`. No `acceptDetectedAt`, no `replyDetectedAt`, no
// `attributionHold`, no state transition. Tables this file may write:
// `webhookReceipts`, `messages`, `runs`, and `seats` — directly
// (`unipileStatus`, `isLocked`, `updatedAt`) for `account.status.{degraded,
// partial,paused}`/`account.{locked,unlocked}`, and indirectly, through
// `internal.control.recordSeatStatus`, for the engine's own governState/
// pauseReason/halted* fields on `account.status.{disconnected,errored,
// running}` (seats.ts's `applyUnipileStatus`, the two-axis dispatcher).
// This file NEVER calls `internal.control.seatPause` or any other control
// mutation that touches `seats.paused` — that boolean is the separate
// operator/kill-switch axis, and a webhook may neither set nor clear it.
// Asserted directly in events.test.ts.
//
// `PROCESS_REF` (below): `_generated/api.d.ts` does not yet contain an
// `events` module — this unit ships in a directory shared with the parallel
// WPU7 and may not regenerate it. `makeFunctionReference` builds the exact
// same wire reference `internal.events.process` will resolve to once the
// orchestrator regenerates `_generated/`; `ctx.scheduler.runAfter` and
// `ctx.runMutation` both accept a FunctionReference typed "public"
// (convex/dist server/scheduler.d.ts line 10, registration.d.ts line 112),
// so this typechecks today and needs no edit when `_generated/` catches up.
//
// WPU15 (decisions.md 2026-09-24 "Resume after the pause"): the v1
// delivery envelope, as Unipile's own v1 pages document it (http.ts's
// block above `V1_HANDLED_EVENTS` quotes them and names the URLs). What
// that means for THIS file:
//
// 1. THE RECEIPT'S `type` IS OUR INTERNAL VOCABULARY, NOT THE WIRE NAME.
//    http.ts translates once at the ingress: v1 `message_received` ->
//    "message.new", v1 `new_relation` -> "relation.new". So the switch
//    below keeps matching those two strings, and reconcile.ts's webhook-
//    loss join (`receipt.type === "relation.new"`) keeps working
//    unchanged. The `account.status.*` / `account.locked|unlocked`
//    branches are NOT reachable from the wire today: v1's account_status
//    source sends a different body (`{"AccountStatus": {...}}`, no
//    `event`), we do not register that source, and http.ts ignores it with
//    `ignored:unrecognised_envelope`. The branches stay, tested directly,
//    for the package that maps AccountStatus onto them.
//
// 2. THE RECEIPT'S `raw` IS THE FLAT v1 BODY. There is no `payload`
//    wrapper on v1: `message_id`, `chat_id`, `message`, `timestamp`,
//    `sender`, `account_info`, `user_provider_id` all sit at the top level
//    beside `event` and `account_id`, so `process` hands the whole parsed
//    body to its handler.
//
// 3. `eventId` IS A DERIVED KEY. v1 carries no event id; http.ts's
//    `dedupeKey` builds `<event>:<account_id>:<natural id>` (message_id for
//    message_received, user_provider_id for new_relation). The dedupe in
//    `receive` is unchanged — it simply keys on that string.
//
// 4. v1 message_received CARRIES NO `is_sender` AND NO `message_type`.
//    `is_sender` falls back to Unipile's own documented comparison
//    (`account_info.user_id === sender.attendee_provider_id`), already
//    below. `message_type` is absent, so it is stored "UNKNOWN" and a
//    prospect's message arriving by webhook is recorded "unresolved", never
//    "inbound" (PRD §6.7's reply predicate needs the type). Classifying it
//    is the poll's job (invariant I16): poll.ts's `applyMessages` re-drives
//    any stored row detection has not settled through the same reply and
//    attribution path a poll-first message takes (WPU15b), so storing it
//    here first never hides it from the reply stop.
//
// Every fixture under fixtures/unipile/webhooks/v1_*.json is still
// INFERRED from those pages (each names its URL); the first real delivery
// is still to be pinned under fixtures/unipile/real/.

import { v } from "convex/values";
import { internalMutation } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";
import { internal } from "./_generated/api";
import { makeFunctionReference } from "convex/server";
import type { Id } from "./_generated/dataModel";
import { SEAT_SCAN_CAP } from "./control";

// Replaced by `internal.events.process` the moment the orchestrator
// regenerates `_generated/`; the wire name is identical either way.
const PROCESS_REF = makeFunctionReference<
  "mutation",
  { receiptId: Id<"webhookReceipts"> },
  { outcome: string; stop: string | null }
>("events:process");

export const RECEIPT_TTL_MS = 30 * 24 * 60 * 60 * 1000;
export const MESSAGE_TTL_MS = 365 * 24 * 60 * 60 * 1000;
export const RUN_TTL_MS = 90 * 24 * 60 * 60 * 1000;
export const MESSAGE_CHAT_JOIN_CAP = 50;

// The unit-local, closed set of `webhookReceipts.outcome` strings. This is
// NOT a ledger vocabulary (that is reasons.ts's EVENTS_STOPS) and must never
// leak into a `stops[].reason`.
export const RECEIPT_OUTCOMES = [
  "processed",
  "duplicate_event",
  "duplicate_message",
  "unknown_account",
  "ignored_unhandled_type",
  // An account.status.* receipt whose own created_at is older than the
  // seat's last recorded health check — a stale, out-of-order redelivery
  // superseded by one already applied. Passed, not stopped: nothing failed.
  "stale_status",
] as const;

// ---------------------------------------------------------------------------
// receive — the dedupe gate. Order is the requirement: the dedupe check runs
// BEFORE the side effect (the schedule), not merely before the insert.
// ---------------------------------------------------------------------------

export const receive = internalMutation({
  args: {
    eventId: v.string(),
    type: v.string(),
    accountId: v.string(),
    raw: v.string(),
    receivedAt: v.number(),
  },
  returns: v.object({
    fresh: v.boolean(),
    receiptId: v.union(v.id("webhookReceipts"), v.null()),
  }),
  handler: async (ctx, args) => {
    // .unique(), not .first(): eventId is unique by construction and a
    // second row is an invariant breach worth throwing on.
    const existing = await ctx.db
      .query("webhookReceipts")
      .withIndex("by_eventId", (q) => q.eq("eventId", args.eventId))
      .unique();

    if (existing) {
      // Duplicate: schedule nothing, never patch the existing receipt. Write
      // one `runs` row so the duplicate is visible in the ledger, with the
      // seat unresolved on this path (no seatId).
      await ctx.db.insert("runs", {
        runId: `webhook-${args.receivedAt}-${args.eventId}-dup`,
        kind: "webhook",
        startedAt: args.receivedAt,
        endedAt: Date.now(),
        stages: [
          {
            name: "events",
            arrived: 1,
            passed: 0,
            stops: [{ id: args.eventId, reason: "events:duplicate", detail: args.type }],
            flags: [],
            seconds: 0,
          },
        ],
        applied: true,
        balanced: true,
        expiresAt: args.receivedAt + RUN_TTL_MS,
      });
      return { fresh: false, receiptId: existing._id };
    }

    const receiptId = await ctx.db.insert("webhookReceipts", {
      eventId: args.eventId,
      type: args.type,
      accountId: args.accountId,
      raw: args.raw,
      receivedAt: args.receivedAt,
      // What ingress answered: 200 for every authenticated delivery since
      // WPU15 (http.ts step 7), never 202.
      httpStatus: 200,
      webhookSeenAt: args.type === "relation.new" ? args.receivedAt : undefined,
      expiresAt: args.receivedAt + RECEIPT_TTL_MS,
      // processedAt and outcome are left absent: an absent processedAt is
      // the durable "unfinished receipt" signal WPU5's repair reads.
    });

    // ONLY THEN does the side effect get scheduled — after the row exists.
    await ctx.scheduler.runAfter(0, PROCESS_REF, { receiptId });

    return { fresh: true, receiptId };
  },
});

// ---------------------------------------------------------------------------
// process — interprets the receipt's payload and performs the one
// idempotent write each event type calls for. Exported name shadows Node's
// global `process` inside this module; intentional (the wire name must be
// `events:process`) and harmless — nothing here reads `process.env`.
// ---------------------------------------------------------------------------

// Narrowing helpers. The guidelines treat a parsed body as `unknown`; every
// field is checked with `typeof` before use.
function asRecord(x: unknown): Record<string, unknown> | undefined {
  return typeof x === "object" && x !== null ? (x as Record<string, unknown>) : undefined;
}
function asNonEmptyString(x: unknown): string | undefined {
  return typeof x === "string" && x.length > 0 ? x : undefined;
}

type MessageAttribution = "inbound" | "ours" | "unresolved";

// PRD §6.7's reply test is narrower than "not ours": is_sender === false
// AND message_type in this set. A connection invitation, a chat event, or
// a missing/unrecognised message_type on an is_sender:false message.new is
// NOT a reply — it resolves "unresolved", never "inbound".
const REPLY_MESSAGE_TYPES = new Set(["MESSAGE", "INMAIL_REPLY"]);

// The message.new path (PRD §6.3, §6.5, §6.7 F4). Returns the (outcome,
// stop) pair `process`'s finish step writes to the receipt and the run.
// Never writes to `enrollments` — reads one enrollment document only to
// check its m1/m2/m3 message ids.
async function handleMessageNew(
  ctx: MutationCtx,
  seatId: Id<"seats">,
  payload: unknown,
  receiptReceivedAt: number,
  now: number,
): Promise<{ outcome: string; stop: string | null }> {
  const p = asRecord(payload);
  if (!p) throw new Error("events.process: message.new payload is not an object");

  // v1 spellings first — they are what the wire carries (WPU15, the flat
  // message_received body: message_id, message, sender.attendee_provider_id).
  // The older v2 spellings (id, text, sender_id) stay as tolerated
  // fallbacks (decisions.md 2026-09-16 18:26(d)); they never outrank a v1
  // field that is present.
  const senderRecord = asRecord(p.sender);
  const messageId = asNonEmptyString(p.message_id) ?? asNonEmptyString(p.id);
  if (!messageId) throw new Error("events.process: message.new payload missing message_id/id");
  const chatId = asNonEmptyString(p.chat_id);
  if (!chatId) throw new Error("events.process: message.new payload missing chat_id");
  const text = asNonEmptyString(p.message) ?? asNonEmptyString(p.text) ?? "";

  const senderId =
    (senderRecord ? asNonEmptyString(senderRecord.attendee_provider_id) : undefined) ??
    asNonEmptyString(p.sender_id);

  const accountInfo = asRecord(p.account_info);
  const accountUserId = accountInfo ? asNonEmptyString(accountInfo.user_id) : undefined;
  const isSenderRaw = p.is_sender;
  // Unipile's own documented v1 trick: compare account_info.user_id against
  // sender.attendee_provider_id when is_sender is not present (v2 replaces
  // this comparison with the boolean directly). When NEITHER the v2
  // boolean NOR both v1 ids are available, sender identity cannot be
  // resolved at all — `undefined`, never a guessed `false`. Every other
  // unresolvable field in this handler throws; this one does not, because
  // Unipile's v2 migration is trimming payloads (research note 05 §2.3)
  // and a thin `message.new` is a live possibility, not a malformed one —
  // but the guess must never be the destructive answer, so "can't tell"
  // resolves to the attribution rules' "unresolved", not to "inbound".
  //
  // v1's own `is_sender` is an int `0 | 1`, not a boolean (unipile.ts's
  // `Message` type and `isFromUs` — the file header's renamed-field table).
  // This payload is untyped JSON off the wire, not a parsed `Message`, so
  // the same `=== 1`/`=== 0` comparison `isFromUs` uses is duplicated here
  // rather than imported. Only the two int spellings are trusted as
  // resolved values; anything else (a string "0"/"1", any other number)
  // falls through to the id comparison exactly like a missing field would
  // — never guessed toward a boolean via truthiness.
  const isSender: boolean | undefined =
    typeof isSenderRaw === "boolean"
      ? isSenderRaw
      : isSenderRaw === 1 || isSenderRaw === 0
        ? isSenderRaw === 1
        : accountUserId !== undefined && senderId !== undefined
          ? accountUserId === senderId
          : undefined;

  // note 05 §2.2: message_type is NOT among the v2 Message object's required
  // fields (open issue). "UNKNOWN" must never be treated as an invitation
  // echo — it fails the messageType === "INVITATION" check below by
  // construction, which is the point.
  const messageTypeRaw = p.message_type;
  const messageType = typeof messageTypeRaw === "string" ? messageTypeRaw : "UNKNOWN";

  const timestampRaw = p.timestamp;
  const parsedTimestamp = typeof timestampRaw === "string" ? Date.parse(timestampRaw) : NaN;
  const sentAt = Number.isFinite(parsedTimestamp) ? parsedTimestamp : receiptReceivedAt;

  // a. Message dedupe on messages.by_messageId.
  const existingMessage = await ctx.db
    .query("messages")
    .withIndex("by_messageId", (q) => q.eq("messageId", messageId))
    .unique();
  if (existingMessage) {
    // Never patch the existing row.
    return { outcome: "duplicate_message", stop: "events:duplicate" };
  }

  // b. Enrollment join, index-only. There is no chatId/providerId index on
  // enrollments and this unit may not add one — an unjoinable chat leaves
  // enrollmentId absent, which is correct, not a gap (the providerId join
  // is WPU5's).
  const priorRows = await ctx.db
    .query("messages")
    .withIndex("by_chatId_and_sentAt", (q) => q.eq("chatId", chatId))
    .order("desc")
    .take(MESSAGE_CHAT_JOIN_CAP);
  const priorWithEnrollment = priorRows.find((row) => row.enrollmentId !== undefined);
  const enrollmentId = priorWithEnrollment?.enrollmentId;
  const enrollment = enrollmentId ? await ctx.db.get("enrollments", enrollmentId) : null;

  // c. Attribution — in order. This unit NEVER writes source: "human" (F4):
  // an unmatched outbound message is "unresolved", never a human takeover,
  // because the webhook can legitimately beat send.record. Classification
  // to human is the reconciler's, after it can prove no attempt was
  // pending. A sender identity that could not be resolved at all
  // (isSender undefined, above) is ALSO "unresolved" — never guessed
  // toward "inbound", which is the one answer that stops the sequence and
  // pages a human. And a resolved is_sender===false message is "inbound"
  // only when message_type says it is actually a reply (PRD §6.7); every
  // other is_sender===false message.new (a connection invite, a chat
  // event, a missing/unrecognised message_type) is "unresolved" too.
  let source: MessageAttribution;
  if (isSender === undefined) {
    source = "unresolved";
  } else if (isSender === false) {
    source = REPLY_MESSAGE_TYPES.has(messageType) ? "inbound" : "unresolved";
  } else if (messageType === "INVITATION") {
    // Our own note echoed into the new chat (PRD §6.7). Not a reply —
    // asserted as a negative in events.test.ts.
    source = "ours";
  } else if (
    enrollment !== null &&
    (messageId === enrollment.m1MessageId ||
      messageId === enrollment.m2MessageId ||
      messageId === enrollment.m3MessageId)
  ) {
    source = "ours";
  } else {
    source = "unresolved";
  }

  // providerId is the JOIN KEY WPU5's detection layer uses, and it must be
  // the PROSPECT's id — never ours. It is only trustworthy on a message we
  // are CONFIDENT is not from us (isSender === false, resolved above): on
  // any message that is ours, or whose sender could not be resolved,
  // `sender_id` is either the seat's own provider id or of unknown
  // ownership, and storing it would let an outbound row join to (and
  // poison detection for) every enrollment on this seat. The counterparty
  // id for an outbound row lives on Chat.attendee_provider_id, which is
  // not in this payload — left absent here, not guessed.
  const providerId = isSender === false ? senderId : undefined;

  await ctx.db.insert("messages", {
    seatId,
    chatId,
    messageId,
    enrollmentId,
    providerId,
    // Schema requires a boolean; `source` (not this field) is the
    // authoritative attribution signal when identity could not be
    // resolved (isSender undefined above -> stored false, source
    // "unresolved").
    isSender: isSender ?? false,
    messageType,
    text,
    sentAt,
    source,
    attributionResolvedAt: source === "unresolved" ? undefined : now,
    expiresAt: sentAt + MESSAGE_TTL_MS,
  });

  return { outcome: "processed", stop: null };
}

// The three account.status.* types that flow through the engine's own
// two-axis dispatcher (seats.ts's `applyUnipileStatus`, reached only
// through `internal.control.recordSeatStatus` — control.ts's own comment
// on that verb: "WPU5's reconciler and WPU6's webhook path call these
// while paused or halted, on purpose"). NEVER `internal.control.seatPause`:
// that mirrors onto `seats.paused`, the separate operator/kill-switch axis
// a webhook must never set or clear. Only the engine axis
// (governState/pauseReason, prefixed "unipile:") auto-recovers on a later
// "running" event, and only `applyUnipileStatus` maps "disconnected" onto
// the STICKY halt the design requires (halt:unipile_status, mayAutoRecover
// false) instead of a reversible pause. `degraded`/`partial`/`paused`
// remain plain unipileStatus mirrors below — unchanged by this fix, not
// implicated by it.
async function handleAccountStatusRecord(
  ctx: MutationCtx,
  seat: { _id: Id<"seats">; isLocked: boolean; healthCheckedAt?: number },
  unipileStatus: "disconnected" | "errored" | "running",
  eventAt: number,
): Promise<{ outcome: string }> {
  // Out-of-order guard (research note 05 §3: Unipile retries a failed
  // delivery at +2s/+12s, and each receipt runs as its own independently
  // scheduled mutation — even in-order arrivals have no ordering
  // guarantee). A receipt whose OWN envelope `created_at` is older than
  // the seat's last recorded health check is racing a newer delivery that
  // already landed (e.g. a delayed "disconnected" retry chasing a
  // "running" that already cleared it) — skip the write rather than let
  // the stale one win.
  if (seat.healthCheckedAt !== undefined && eventAt < seat.healthCheckedAt) {
    return { outcome: "stale_status" };
  }
  await ctx.runMutation(internal.control.recordSeatStatus, {
    seatId: seat._id,
    unipileStatus,
    isLocked: seat.isLocked,
    now: eventAt,
  });
  return { outcome: "processed" };
}

export const process = internalMutation({
  args: { receiptId: v.id("webhookReceipts") },
  returns: v.object({ outcome: v.string(), stop: v.union(v.string(), v.null()) }),
  handler: async (ctx, args) => {
    const now = Date.now();
    const receipt = await ctx.db.get("webhookReceipts", args.receiptId);
    if (!receipt) throw new Error(`events.process: unknown receipt ${args.receiptId}`);

    // seats has ONLY a by_seatId index (there is no by_unipileAccountId
    // index) — bounded scan-and-find is the house precedent (control.ts),
    // two to five documents in practice, never .collect().
    const seats = await ctx.db.query("seats").take(SEAT_SCAN_CAP);
    const seat = seats.find((s) => s.unipileAccountId === receipt.accountId) ?? null;

    let outcome: string;
    let stop: string | null = null;

    if (!seat) {
      // The receipt is KEPT so a redelivery still dedupes.
      outcome = "unknown_account";
      stop = "events:unknown_account";
    } else {
      // Re-parse the stored raw (http.ts already proved it parses to an
      // object) and treat the result as unknown; every field is narrowed
      // with `typeof` before use. A v1 delivery is flat (point 2 of the
      // header), so the whole body IS the payload each handler reads.
      const body = asRecord(JSON.parse(receipt.raw) as unknown);
      if (!body) throw new Error("events.process: stored raw is not a JSON object");
      const payload: unknown = body;
      // `created_at` (Unix seconds) orders the account.status branches
      // against a stale redelivery. v1's message/relation bodies carry
      // none, and those branches are not reached from the wire today
      // (header point 1), so this falls back to arrival time when absent
      // or malformed — never throws: a missing `created_at` degrades to
      // arrival-order, it does not invalidate the delivery.
      const envelopeCreatedAtRaw = body.created_at;
      const envelopeCreatedAt =
        typeof envelopeCreatedAtRaw === "number" && Number.isFinite(envelopeCreatedAtRaw)
          ? envelopeCreatedAtRaw * 1000
          : receipt.receivedAt;

      switch (receipt.type) {
        case "relation.new": {
          // WRITE NO STATE. The profile-fetch confirmation is the poll's,
          // never the payload's — the webhook is Unipile's own poll
          // re-surfaced (PRD §6.3, note 05 §5.3).
          await ctx.scheduler.runAfter(0, internal.poll.run, {});
          outcome = "processed";
          break;
        }
        case "message.new": {
          const result = await handleMessageNew(ctx, seat._id, payload, receipt.receivedAt, now);
          outcome = result.outcome;
          stop = result.stop;
          break;
        }
        case "account.status.disconnected": {
          const result = await handleAccountStatusRecord(ctx, seat, "disconnected", envelopeCreatedAt);
          outcome = result.outcome;
          break;
        }
        case "account.status.errored": {
          const result = await handleAccountStatusRecord(ctx, seat, "errored", envelopeCreatedAt);
          outcome = result.outcome;
          break;
        }
        case "account.status.running": {
          // Unlike disconnected/errored, running is not itself a
          // halt/pause cause — but it is the ONLY event that can lift an
          // engine pause the errored/degraded/partial/paused branches set,
          // so it goes through the same dispatcher (applyUnipileStatus's
          // own "unipile:"-prefixed auto-recovery check), never a bare
          // patch, or the recovery loop this fix exists for never closes.
          const result = await handleAccountStatusRecord(ctx, seat, "running", envelopeCreatedAt);
          outcome = result.outcome;
          break;
        }
        // A webhook NEVER resumes, never clears a pause or a halt — these
        // three branches patch unipileStatus ONLY (not implicated by, and
        // deliberately left outside, this fix's scope).
        case "account.status.degraded": {
          await ctx.db.patch("seats", seat._id, { unipileStatus: "degraded", updatedAt: now });
          outcome = "processed";
          break;
        }
        case "account.status.partial": {
          await ctx.db.patch("seats", seat._id, { unipileStatus: "partial", updatedAt: now });
          outcome = "processed";
          break;
        }
        case "account.status.paused": {
          await ctx.db.patch("seats", seat._id, { unipileStatus: "paused", updatedAt: now });
          outcome = "processed";
          break;
        }
        case "account.locked": {
          // isLocked is itself the hard stop; the governor already refuses
          // with govern:seat_locked, so no pause is needed here.
          await ctx.db.patch("seats", seat._id, { isLocked: true, updatedAt: now });
          outcome = "processed";
          break;
        }
        case "account.unlocked": {
          // Mirrors a provider fact, which is NOT the same as clearing a
          // kill switch (that is a named human's action through control.ts).
          await ctx.db.patch("seats", seat._id, { isLocked: false, updatedAt: now });
          outcome = "processed";
          break;
        }
        default: {
          // The event-type enum is explicitly versioned and grows. Write
          // nothing; the row is PASSED, not stopped.
          outcome = "ignored_unhandled_type";
          stop = null;
        }
      }
    }

    // Finish: patch the receipt, write one balanced `runs` row, log one
    // structured line, return the outcome.
    await ctx.db.patch("webhookReceipts", receipt._id, { processedAt: now, outcome });

    await ctx.db.insert("runs", {
      runId: `webhook-${receipt.receivedAt}-${receipt.eventId}`,
      kind: "webhook",
      seatId: seat?._id,
      startedAt: receipt.receivedAt,
      endedAt: now,
      stages: [
        {
          name: "events",
          arrived: 1,
          passed: stop ? 0 : 1,
          stops: stop ? [{ id: receipt.eventId, reason: stop, detail: receipt.type }] : [],
          flags: [],
          // startedAt is deliberately the ack instant, so this is the
          // ack-to-processed latency §6.6 asks for.
          seconds: (now - receipt.receivedAt) / 1000,
        },
      ],
      applied: true,
      balanced: true,
      expiresAt: receipt.receivedAt + RUN_TTL_MS,
    });

    console.log(
      JSON.stringify({
        at: "events.process",
        eventId: receipt.eventId,
        type: receipt.type,
        accountId: receipt.accountId,
        seatId: seat?._id,
        outcome,
        stop,
        latencyMs: now - receipt.receivedAt,
      }),
    );

    return { outcome, stop };
  },
});
