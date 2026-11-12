// LinkedIn engine schema — Convex runtime (decisions.md, 2026-09-17 18:35).
//
// Ground truth is PRD §3.3 (context/process/12-linkedin-engine-prd.md), copied
// field-for-field. Where PRD §10.2's WPU2 scope text disagrees with §3.3, §3.3
// wins (six expiring tables, eight never-swept — see the two lists below).
//
// Fifteen physical tables for thirteen logical ones. Every field carries a
// validator (schema validation is on, so a bad insert fails at the write, not
// three days later at a read). Every table is queried through a named index,
// never a filter over a scan; index fields are spelled into the index name and
// queried in the order they are declared. `_id` and `_creationTime` are added
// automatically, so no table declares its own creation-time field.
//
// No table carries more than three indexes, with exactly one named exception:
// `enrollments` carries four, because `by_personId_and_state` is what lets
// `POST /orders` refuse a duplicate person at acceptance time and lets
// `GET /orders/holding` answer without a scan (PRD §3.3, S19/G6). A second
// exception needs a line in PRD §3.3, not a quiet addition here.
//
// SIX tables carry `expiresAt` plus `by_expiresAt`, because there is no native
// TTL: messages (12 months), webhookReceipts (30 days), decisions (90 days),
// runs (90 days), dayPlans (90 days), slots (90 days) — dayPlans and slots are
// pure scheduling residue that nothing reads once superseded (S3, G8).
//
// EIGHT tables carry no expiresAt and are never swept, named exhaustively
// (G8, extended by round two F1 and F5): actionEvents, outbox,
// observedInvitations, enrollments, seats, campaigns, suppressions,
// orderTombstones. actionEvents/outbox/observedInvitations are Luka's
// 2026-09-17 18:35 decision (the actions spine is kept forever); enrollments
// is the audit trail §9.6 commits to keeping; seats and campaigns are
// configuration; suppressions is the one §9.6 already promises to keep
// indefinitely; a tombstone that expires is a tombstone that lets a cancelled
// order come back.
//
// Anything not on one of these two lists is a bug in the schema, not an
// oversight in the sweep (convex/sweep.ts, a separate unit, reads only the
// six by_expiresAt indexes above).

import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

export default defineSchema({
  // Two to five documents, always read whole.
  seats: defineTable({
    seatId: v.string(), // our id, e.g. "mahan-throwaway"
    unipileAccountId: v.string(),
    owner: v.string(),
    label: v.string(),
    unipileStatus: v.union(
      v.literal("running"),
      v.literal("errored"),
      v.literal("disconnected"),
      v.literal("degraded"),
      v.literal("partial"),
      v.literal("paused"),
    ),
    isLocked: v.boolean(), // Unipile has blocked API access. Hard stop
    governState: v.union(
      v.literal("provisioning"),
      v.literal("ramping"),
      v.literal("active"),
      v.literal("paused"),
      v.literal("halted"),
      v.literal("retired"),
    ),
    connectPhase: v.optional(
      v.union(
        v.literal("auth_link_sent"), // §4.3 axis 1's `connecting`
        v.literal("needs_checkpoint"),
      ),
    ),
    checkpointType: v.optional(v.string()), // 2FA | OTP | IN_APP_VALIDATION | CAPTCHA | PHONE_REGISTER
    connectIntentExpiresAt: v.optional(v.number()), // the 5-minute intent clock (note 01 §1.2)
    rampStage: v.number(),
    rampStageStartedOn: v.string(), // 1..4, seat-local date
    timezone: v.string(), // IANA. "UTC+2" raises at seat creation
    holidayCalendarId: v.optional(v.string()),
    activeDays: v.array(v.number()), // default Mon..Fri
    caps: v.record(
      v.string(), // invite | message | profile_view | withdraw | poll_relations | poll_invites | poll_messages
      v.object({
        dayMax: v.number(),
        weekMax: v.optional(v.number()),
        randomisationFloorPct: v.number(), // 80
        hardStopDay: v.number(),
        hardStopWeek: v.optional(v.number()),
      }),
    ),
    humanReserve: v.number(), // 8 of 80 on a daily driver, 0 on the throwaway
    proxyCountry: v.string(), // since 2026-10-08 the last country a health read OBSERVED, lower-case ("unknown" if none)
    // The country this seat's Unipile proxy must egress from, lower-case
    // ISO 3166 alpha-2 (Luka 2026-10-08: luka-main "gb", mahan-main "fr").
    // Set at registration, changed by control:setSeatProxyCountry. Absent on
    // a seat registered before the setting existed, which reads as "ae".
    expectedProxyCountry: v.optional(v.string()),
    // Unipile's connection_params.im.premiumFeatures as last read (e.g.
    // ["premium"]); [] is a free LinkedIn account. Absent = never read,
    // treated as free: a `note` campaign's orders wait (sequence:note_needs_premium).
    premiumFeatures: v.optional(v.array(v.string())),
    nextSlotAt: v.optional(v.number()), // cached pointer, not the source of the gap
    lastReserveAt: v.optional(v.number()), // audit only. NEVER the spacing input (F4)
    lastWriteAt: v.optional(v.number()), // the last COMPLETED write. 90s floor and 5-day dormancy
    fence: v.number(), // monotonic. Replaces the lease entirely (3.4)
    activeAttemptId: v.optional(v.string()), // THE one write in flight. Absent means the lane is free
    activeAttemptEventId: v.optional(v.id("actionEvents")),
    activeAttemptOutboxId: v.optional(v.id("outbox")), // so status can name the row without a scan
    activeAttemptActionKey: v.optional(v.string()), // <campaign>#<person>#<step>, for the Slack line
    activeAttemptStartedAt: v.optional(v.number()),
    activeAttemptState: v.optional(
      v.union(
        v.literal("in_flight"),
        v.literal("uncertain"), // uncertain BLOCKS until reconciled
      ),
    ),
    attemptsStarted: v.number(),
    attemptsResolved: v.number(), // the bookkeeping the status query reports
    lastAttemptResolvedAt: v.optional(v.number()),
    healthCheckedAt: v.optional(v.number()), // §6.2's 60-minute seat-health budget reads THIS
    observedInvitesAsOf: v.optional(v.number()), // §6.2's 60-minute high-water-mark budget
    pendingInvitesAsOf: v.optional(v.number()), // §6.2's 4-hour pending-count budget
    pollState: v.record(
      v.string(), // poll_relations | poll_invites | poll_messages
      v.object({
        cursor: v.optional(v.string()),
        lastPolledAt: v.optional(v.number()),
        lastCompletedAt: v.optional(v.number()), // the asOf a freshness check reads
        coverage: v.union(v.literal("full"), v.literal("partial"), v.literal("unknown")),
        lastDeepWalkAt: v.optional(v.number()), // the 24-hour full cursor walk (§6.2)
      }),
    ),
    haltedAt: v.optional(v.number()),
    haltedReason: v.optional(v.string()),
    haltedDetail: v.optional(v.string()), // first reason wins
    releasedBy: v.optional(v.string()),
    releasedAt: v.optional(v.number()),
    releaseNote: v.optional(v.string()),
    acceptRate30d: v.number(),
    acceptDenominator30d: v.number(),
    pendingInvites: v.number(),
    paused: v.boolean(),
    pauseReason: v.optional(v.string()),
    updatedAt: v.number(),
  }).index("by_seatId", ["seatId"]),

  // The append-only spine. The only place a count comes from (note 02 §(e.2)).
  // Never expires. About 75 rows a day at under 1 KB.
  actionEvents: defineTable({
    seatId: v.id("seats"),
    actionType: v.string(),
    reservedAt: v.number(), // AUDIT. The instant the reserve committed
    chargeAt: v.number(), // THE budget timestamp. Starts == reservedAt,
    //  re-anchored FORWARD on resolution, never back
    chargeBasis: v.union(
      v.literal("reserved"), // still unresolved
      v.literal("begin_send"), // beginSend's own commit instant
      v.literal("provider_timestamp"), // the provider's own send time, when it gives one
      v.literal("observed"), // a reconciled or human-observed send time
    ),
    resolvedAt: v.optional(v.number()), // ABSENT means the row never ages out of a window
    completedAt: v.optional(v.number()), // when the one fetch returned, if it did
    attemptId: v.optional(v.string()), // the invocation this row belongs to
    source: v.union(v.literal("machine"), v.literal("human"), v.literal("penalty")),
    cost: v.number(), // 1 normally, 5 for a penalty
    outcome: v.union(
      v.literal("reserved"),
      v.literal("sent"),
      v.literal("indeterminate"),
      v.literal("failed"),
      v.literal("dry_run"),
    ),
    actionKey: v.optional(v.string()), // <campaign>#<person>#<step>. Absent means a human sent it
    fence: v.number(),
    externalId: v.optional(v.string()), // invitation_id or message_id, once known
    targetProviderId: v.optional(v.string()),
    errorType: v.optional(v.string()),
    usagePct: v.optional(v.number()),
  })
    .index("by_seat_and_actionType_and_chargeAt", ["seatId", "actionType", "chargeAt"])
    .index("by_actionKey", ["actionKey"])
    .index("by_outcome_and_chargeAt", ["outcome", "chargeAt"]),

  // The high-water mark. Never deleted, never expires. `GET /users/invite/sent`
  // is pending-only, so a live count undercounts by roughly the accept rate in
  // the unsafe direction (note 02 §(a), §(c.2)).
  observedInvitations: defineTable({
    seatId: v.id("seats"),
    invitedUserId: v.string(), // Unipile's provider id is the natural key
    firstSeenAt: v.number(), // NEVER updated after insert (invariant I11)
    sentAt: v.number(), // parsed_datetime from Unipile; the windows read this
    lastSeenPendingAt: v.number(),
    actionKey: v.optional(v.string()), // absent means a human sent it
    resolvedAt: v.optional(v.number()),
    resolution: v.optional(
      v.union(v.literal("accepted"), v.literal("withdrawn"), v.literal("unknown")),
    ),
    resolutionSource: v.optional(v.string()), // relations_poll | invitations_diff | webhook | ours | human
    withdrawnBy: v.optional(v.union(v.literal("machine"), v.literal("human"))),
    acceptConfirmedAt: v.optional(v.number()), // positive accept evidence only. The NUMERATOR
    coverageAtLastSeen: v.union(v.literal("full"), v.literal("partial")), // F6: a partial page is not disappearance
  })
    .index("by_seat_and_invitedUserId", ["seatId", "invitedUserId"])
    .index("by_seat_and_sentAt", ["seatId", "sentAt"]),

  dayPlans: defineTable({
    seatId: v.id("seats"),
    localDate: v.string(), // the seat's OWN calendar date
    revision: v.number(), // a re-draw supersedes, never edits
    drawnCap: v.number(), // drawn once from 80..100% of dayMax
    windowOpen: v.string(),
    windowClose: v.string(), // UTC instants of the day's INTERSECTED window
    windowBasis: v.string(), // which campaign window and recipient zone produced it
    randomSeed: v.string(), // recorded, so a day is reproducible after an incident
    drawnAt: v.number(),
    superseded: v.boolean(),
    expiresAt: v.number(), // drawnAt + 90 days (G8)
  })
    .index("by_seat_and_localDate_and_revision", ["seatId", "localDate", "revision"])
    .index("by_expiresAt", ["expiresAt"]),

  slots: defineTable({
    planId: v.id("dayPlans"),
    seatId: v.id("seats"),
    index: v.number(),
    at: v.number(), // UTC instant of the local slot time
    state: v.union(v.literal("open"), v.literal("consumed"), v.literal("expired")),
    jobId: v.optional(v.id("_scheduled_functions")), // so a re-draw or a pause can cancel it
    consumedBy: v.optional(v.id("actionEvents")),
    consumedAt: v.optional(v.number()),
    expiredReason: v.optional(v.string()), // a code from the closed list
    expiresAt: v.number(), // at + 90 days (G8)
  })
    .index("by_plan_and_index", ["planId", "index"])
    .index("by_seat_and_state_and_at", ["seatId", "state", "at"])
    .index("by_expiresAt", ["expiresAt"]),

  enrollments: defineTable({
    enrollmentId: v.string(), // <campaignId>#<personId>, deterministic
    orderKey: v.string(), // the facade's idempotency key
    seatId: v.id("seats"), // a lead never changes seat mid-sequence
    campaignId: v.string(),
    personId: v.string(),
    attioRecordId: v.string(),
    state: v.union(
      // note 03 §(c.3) plus needs_human
      v.literal("planned"),
      v.literal("invite_sending"),
      v.literal("invite_sent"),
      v.literal("invite_indeterminate"),
      v.literal("accept_window_closed"),
      v.literal("connected"),
      v.literal("m1_sending"),
      v.literal("m1_sent"),
      v.literal("m2_sending"),
      v.literal("m2_sent"),
      v.literal("m3_sending"),
      v.literal("m3_sent"),
      v.literal("replied"),
      v.literal("withdrawn"),
      v.literal("completed_no_reply"),
      v.literal("unsubscribed"),
      v.literal("unreachable"),
      v.literal("paused_seat_halted"),
      v.literal("never_sent"),
      v.literal("needs_human"),
    ),
    stateSince: v.number(),
    updatedAt: v.number(),
    nextStepId: v.optional(v.string()),
    nextDueAt: v.optional(v.number()), // the only two the tick reads
    publicIdentifier: v.string(),
    profileUrl: v.string(),
    providerId: v.optional(v.string()),
    providerIdResolvedAt: v.optional(v.number()),
    steps: v.array(v.object({ stepId: v.string(), text: v.string(), bodyHash: v.string() })),
    noteRequiresHook: v.boolean(),
    variantIndex: v.number(),
    orderImmutableHash: v.string(), // sha256 over (campaignId, personId, seatId,
    //  stepBodyHashes). NEVER patched. The 409 check
    orderAcceptedAt: v.number(),
    recipientTimezone: v.string(), // IANA, written ONCE at dispatch (F5)
    recipientTzSource: v.union(v.literal("state"), v.literal("default")),
    recipientState: v.optional(v.string()), // the US state the zone came from, or absent
    campaignWindowAtOrder: v.object({
      // AUDIT ONLY. The live window is on `campaigns`
      startLocal: v.string(),
      endLocal: v.string(),
      days: v.array(v.number()),
      source: v.union(v.literal("tab"), v.literal("default")),
    }),
    replyStateAsOf: v.optional(v.number()), // §6.2's 5-minute per-conversation budget
    attributionHold: v.optional(
      v.object({
        // F4: an unmatched outbound message, unresolved
        since: v.number(),
        reason: v.string(),
        messageId: v.optional(v.string()),
      }),
    ),
    quarantineState: v.optional(v.union(v.literal("quarantined"), v.literal("cleared"))),
    quarantineReason: v.optional(v.string()),
    quarantinedAt: v.optional(v.number()),
    quarantineClearedAt: v.optional(v.number()),
    quarantineClearedBy: v.optional(v.string()),
    invitationId: v.optional(v.string()),
    inviteSentAt: v.optional(v.number()),
    acceptDetectedAt: v.optional(v.number()),
    acceptSource: v.optional(
      v.union(
        v.literal("webhook"),
        v.literal("relations_poll"),
        v.literal("invitations_diff"),
        v.literal("chat_inferred"),
        v.literal("already_connected"),
      ),
    ),
    relationCreatedAt: v.optional(v.number()), // the relation's own created_at: survives the lag
    chatId: v.optional(v.string()),
    m1SentAt: v.optional(v.number()),
    m1MessageId: v.optional(v.string()),
    m2SentAt: v.optional(v.number()),
    m2MessageId: v.optional(v.string()),
    m3SentAt: v.optional(v.number()),
    m3MessageId: v.optional(v.string()),
    replyDetectedAt: v.optional(v.number()),
    replyMessageId: v.optional(v.string()),
    replyChatId: v.optional(v.string()),
    withdrawDueAt: v.optional(v.number()),
    withdrawnAt: v.optional(v.number()),
    attempts: v.record(v.string(), v.number()),
    lastErrorCode: v.optional(v.string()),
    lastErrorAt: v.optional(v.number()),
    indeterminateStep: v.optional(v.string()),
    indeterminateSince: v.optional(v.number()),
    verifyAttempts: v.number(),
    stopReason: v.optional(v.string()), // a code from reasons.py, never free text
    terminalOutcome: v.optional(v.string()),
    terminalReason: v.optional(v.string()),
    endedAt: v.optional(v.number()),
  })
    .index("by_seat_and_nextDueAt", ["seatId", "nextDueAt"]) // the slot run's queue, bounded .take()
    .index("by_state_and_nextDueAt", ["state", "nextDueAt"]) // the poll and the daily report
    .index("by_orderKey", ["orderKey"]) // the facade's idempotent upsert
    .index("by_personId_and_state", ["personId", "state"]), // order-time dedupe and /orders/holding — the
  // ONE named four-index exception (PRD §3.3, S19/G6)

  // The minimal campaign representation. Unipile has no campaign object, so
  // the engine owns one (F9). A mirror of the Campaigns tab row, never a
  // second place to author copy.
  campaigns: defineTable({
    campaignId: v.string(), // the Campaigns tab's column A value
    name: v.string(),
    channel: v.string(), // "linkedin"
    seatId: v.id("seats"),
    live: v.boolean(), // activate() flips this and nothing else
    status: v.string(), // our normalised STATUSES, never a vendor word
    sendWindow: v.object({
      startLocal: v.string(),
      endLocal: v.string(), // "09:00" / "17:00", RECIPIENT-local
      days: v.array(v.number()), // default Mon..Fri
      source: v.union(v.literal("tab"), v.literal("default")),
    }),
    steps: v.array(v.object({ stepId: v.string(), delayAfterDays: v.number() })),
    variant: v.union(v.literal("note"), v.literal("no-note")),
    noteRequiresHook: v.boolean(), // D8, per campaign. G5: the gate lives here and nowhere else
    copyApprovedAt: v.optional(v.number()),
    updatedAt: v.number(),
    updatedBy: v.string(),
  }).index("by_campaignId", ["campaignId"]),

  // One explicit verdict per person, never an absence. Never deleted, never
  // expires (§9.6 keeps opt-out records indefinitely). The engine's own
  // answer to "may we write to this person right now" (round two F1).
  suppressions: defineTable({
    personId: v.string(), // the engine holds no email address (G6)
    state: v.union(v.literal("clear"), v.literal("suppressed"), v.literal("unknown")),
    reasons: v.array(v.string()), // do_not_contact | unsubscribed | cross_channel_reply | email_window_open
    emailWindowOpenUntil: v.optional(v.number()), // the one-channel-per-person rule (G6)
    observedAt: v.number(), // the asOf of the Attio read behind the verdict.
    //  MONOTONIC: an older write is rejected, not applied
    source: v.union(v.literal("push"), v.literal("engine_refresh")),
    localHold: v.boolean(), // a stop word we saw ourselves. Survives any clear
    localHoldReason: v.optional(v.string()),
    localHoldAt: v.optional(v.number()),
    releasedBy: v.optional(v.string()),
    releasedAt: v.optional(v.number()),
    lastRefreshAttemptAt: v.optional(v.number()),
    lastRefreshError: v.optional(v.string()),
    updatedAt: v.number(),
  }).index("by_personId", ["personId"]),

  // One row per abandoned orderKey (round two F5). Never deleted, never
  // expires: a tombstone that expires is a tombstone that lets a cancelled
  // order come back.
  orderTombstones: defineTable({
    orderKey: v.string(),
    by: v.string(),
    reason: v.string(), // a code from the closed list
    at: v.number(),
  }).index("by_orderKey", ["orderKey"]),

  // Append-heavy, never deleted, no expiry: this key is the idempotency
  // guarantee, because Unipile documents no idempotency key on any write route.
  outbox: defineTable({
    actionKey: v.string(), // <campaignId>#<personId>#<stepId>
    seatId: v.id("seats"),
    actionType: v.string(),
    stepId: v.string(), // invite | m1 | m2 | m3 | withdraw
    state: v.union(
      v.literal("claimed"),
      v.literal("sending"),
      v.literal("sent"),
      v.literal("failed"),
      v.literal("released"),
      v.literal("needs_human"),
      v.literal("abandoned"),
      v.literal("quarantined"),
    ),
    attemptId: v.string(),
    fence: v.number(), // the invocation and the fence at claim time
    claimedAt: v.number(),
    sendingAt: v.optional(v.number()),
    sentAt: v.optional(v.number()),
    releasedAt: v.optional(v.number()),
    disposition: v.optional(v.string()), // §5.5: terminate | halt_campaign | halt_seat |
    //  transition | defer | retry_once | needs_human
    delivered: v.optional(v.union(v.literal("no"), v.literal("yes"), v.literal("unknown"))),
    retriesUsed: v.number(), // at most 1, and only on a retry_once disposition
    noRetry: v.boolean(), // PERMANENT. Set by abandonAttempt and never cleared
    attemptHistory: v.array(
      v.object({
        // prior attempts on this same actionKey
        attemptId: v.string(),
        claimedAt: v.number(),
        endedAt: v.number(),
        endState: v.string(),
        errorType: v.optional(v.string()),
        reason: v.optional(v.string()),
        fence: v.number(),
      }),
    ),
    providerId: v.optional(v.string()), // invitation_id or message_id
    errorType: v.optional(v.string()),
    reason: v.optional(v.string()),
    usagePct: v.optional(v.number()), // log unconditionally from the first send
    bodyHash: v.string(),
  })
    .index("by_actionKey", ["actionKey"])
    .index("by_seat_and_sentAt", ["seatId", "sentAt"])
    .index("by_state_and_sendingAt", ["state", "sendingAt"]), // the maybe-sent sweep

  // Full threads, one document per message, 12-month expiry (decisions.md
  // 2026-09-17 18:35, batch 4). A thread cannot be one document: documents cap
  // at 1 MiB and 8,192 array elements. So the thread is an index, not a
  // container.
  messages: defineTable({
    seatId: v.id("seats"),
    chatId: v.string(),
    messageId: v.string(), // Message.id, the dedupe key
    enrollmentId: v.optional(v.id("enrollments")),
    providerId: v.optional(v.string()),
    isSender: v.boolean(),
    messageType: v.string(), // MESSAGE | INVITATION | INMAIL_REPLY | ...
    text: v.string(),
    sentAt: v.number(),
    seenAt: v.optional(v.number()),
    source: v.union(
      v.literal("ours"),
      v.literal("human"),
      v.literal("inbound"),
      v.literal("unresolved"), // F4: unmatched WITH an attempt of ours in flight
    ),
    attributionResolvedAt: v.optional(v.number()),
    expiresAt: v.number(), // sentAt + 12 months
  })
    .index("by_messageId", ["messageId"])
    .index("by_chatId_and_sentAt", ["chatId", "sentAt"])
    .index("by_expiresAt", ["expiresAt"]),

  // 30-day expiry.
  webhookReceipts: defineTable({
    eventId: v.string(), // Unipile's Event Object id, THE dedupe key
    type: v.string(),
    accountId: v.string(),
    raw: v.string(),
    receivedAt: v.number(),
    processedAt: v.optional(v.number()),
    webhookSeenAt: v.optional(v.number()),
    httpStatus: v.optional(v.number()),
    outcome: v.optional(v.string()),
    expiresAt: v.number(), // receivedAt + 30 days
  })
    .index("by_eventId", ["eventId"])
    .index("by_expiresAt", ["expiresAt"]),

  // The governor's audit record, 90-day expiry. One document for EVERY call to
  // decide(), allowed or not (invariant I2).
  decisions: defineTable({
    seatId: v.id("seats"),
    at: v.number(),
    actionType: v.string(),
    actionKey: v.optional(v.string()),
    eventId: v.optional(v.id("actionEvents")),
    verdict: v.union(v.literal("allow"), v.literal("defer"), v.literal("halt")),
    reason: v.optional(v.string()), // a govern: code. Absent only when allow
    nextEligibleAt: v.optional(v.number()), // set on defer, except the three unknowable reasons
    // Field-for-field with governor.ts's own `Decision["snapshot"]" (WPU4) —
    // not a renamed/collapsed projection. `v.object` is strict, so this is
    // the only shape an insert of decide()'s output can pass. acceptRate is
    // nullable because decide() reports `null` below the minimum accept-rate
    // denominator (governor.ts's emptySnapshot and the real computation
    // both do this); a bare v.number() would reject exactly the decisions
    // this table exists to record.
    snapshot: v.object({
      dayUsed: v.number(),
      dayCap: v.number(),
      weekUsed: v.number(),
      weekCeiling: v.number(),
      humanWeekUsed: v.number(),
      totalUsed: v.number(),
      totalCap: v.number(),
      pendingInvites: v.number(),
      acceptRate: v.union(v.number(), v.null()),
      acceptDenominator: v.number(),
      windowsAsOf: v.number(),
      rowsCounted: v.number(),
      seed: v.union(v.string(), v.null()),
      recipientTzSource: v.union(v.literal("state"), v.literal("default"), v.null()),
      dryRun: v.boolean(),
    }),
    expiresAt: v.number(), // at + 90 days (open question Q21)
  })
    .index("by_seat_and_at", ["seatId", "at"])
    .index("by_expiresAt", ["expiresAt"]),

  control: defineTable({
    scope: v.string(), // "global" or a seatId
    paused: v.boolean(),
    dryRun: v.boolean(),
    maxActionsPerTick: v.number(), // ALWAYS 1. `control` refuses any other value (S34)
    engagedBy: v.optional(v.string()),
    engagedAt: v.optional(v.number()),
    reason: v.optional(v.string()),
    updatedAt: v.number(),
  }).index("by_scope", ["scope"]),

  // The per-run ledger. One document per run, with a `stages` array — never a
  // single `stage: v.string()` (S25). A slot run has four stages: select,
  // govern, send, record. 90-day expiry; the daily roll-up is the durable
  // record.
  // The warm-path lookup (Luka 2026-11-12, network.ts): one row per LinkedIn
  // lookup a seat made, read back as the 7-day cache and the seat's daily
  // budget. `people` is bounded: at most 3 search pages of 10.
  networkLookups: defineTable({
    seat: v.id("seats"),
    kind: v.union(v.literal("person"), v.literal("company")),
    target: v.string(), // the profile slug or company name as asked; case kept
    requestedAt: v.number(),
    by: v.string(),
    status: v.union(v.literal("reserved"), v.literal("ok"), v.literal("failed")),
    name: v.optional(v.string()),
    headline: v.optional(v.string()),
    distance: v.optional(v.string()),
    sharedCount: v.optional(v.number()),
    people: v.optional(
      v.array(
        v.object({
          name: v.string(),
          headline: v.string(),
          publicIdentifier: v.string(),
          distance: v.string(),
        }),
      ),
    ),
    error: v.optional(v.string()),
    backoff: v.optional(v.boolean()), // a 429 or checkpoint: no lookups on this seat for 24h
  })
    .index("by_seat_and_requestedAt", ["seat", "requestedAt"])
    .index("by_seat_and_kind_and_target", ["seat", "kind", "target"]),

  runs: defineTable({
    runId: v.string(),
    kind: v.string(), // slot | poll | sweep | report | webhook
    seatId: v.optional(v.id("seats")),
    startedAt: v.number(),
    endedAt: v.number(),
    stages: v.array(
      v.object({
        // ONE document per run, one entry per stage
        name: v.string(), // select | govern | send | record
        arrived: v.number(),
        passed: v.number(),
        stops: v.array(
          v.object({ id: v.string(), reason: v.string(), detail: v.optional(v.string()) }),
        ),
        // Informational markers (reasons.ts's closed GOVERN_FLAGS vocabulary
        // on the govern stage; empty elsewhere) — never touch balance(),
        // same {id, reason, detail} shape as `stops` (tools/ingest/ledger.py's
        // `flag()`/`to_dict()`, mirrored by this package's own report.ts
        // `stageRow`). Without this field a real `govern:penalty_charged` /
        // `govern:cap_held_low_accept` / `govern:near_day_limit` flag has
        // nowhere to persist between decide() and the daily report.
        flags: v.array(
          v.object({ id: v.string(), reason: v.string(), detail: v.optional(v.string()) }),
        ),
        // Stage duration (tools/ingest/ledger.py's `to_dict()`: last_at -
        // first_at, seconds), required by report.ts's own `stageRow`.
        seconds: v.number(),
      }),
    ),
    applied: v.boolean(),
    balanced: v.boolean(),
    expiresAt: v.number(), // 90 days; the daily roll-up is the durable record
  })
    .index("by_startedAt", ["startedAt"])
    .index("by_expiresAt", ["expiresAt"]),
});
