# 03 · Sequence engine and per-lead state (Unipile, internal use), 2026-09-17

Component research for the part of Nairon's own LinkedIn engine that decides **what to send to
whom, when, and exactly once**. Everything else (the pacing governor, the seat fleet, the inbox)
is out of scope here and is costed in `../unipile-reliability-2026-09-17.md` and
`../unipile-prior-art-2026-09-17.md`.

**Method.** YALC and openclaw source read straight off `raw.githubusercontent.com` and the GitHub
trees API; Unipile's own v1 and v2 documentation read through the `.md` form of every ReadMe page
plus both `llms.txt` indexes; Exa search for everything else. Every fact below carries a URL and
the date it was read. **Where a thing is not documented, this file says "not documented" rather
than infer it.** No account, trial or form was used. Facts already established in the two Unipile
files are not repeated; this file only adds what is new or what it corrects.

Reads first (all in this repo): `context/process/11-linkedin-heyreach.md` §2 (the approved sequence
shape), `context/strategy/linkedin-sequences-2026-09-16.md` (the copy), `context/process/01-crm-schema.md`
(Attio), `tools/CLAUDE.md` (the ledger law), `tools/planner/fill.py` and `models.py` (the exclusivity rules).

---

## (a) The one-screen answer

**The state machine is already written, twice, and neither copy is safe to lift as-is.**

- **YALC** (`Othmane-Khadri/YALC-the-GTM-operating-system`, MIT) has the whole LinkedIn lifecycle in
  one 1,018-line file, `src/lib/campaign/tracker.ts`: eleven states, a write-ahead `*_Pending` row
  before every external call, business-day delays in the seat timezone, a send-window gate, a
  per-seat token bucket, staleness sweeps, and a cross-campaign reply blocklist consulted before
  **every** send. That is the shape to port.
- **openclaw** (`CassiaResearch/openclaw-unipile`, MIT) has the one thing YALC gets wrong: a
  `timeout` is **indeterminate**, not a failure. It charges the budget, refuses to retry, and names
  the exact read that verifies whether the write landed.
- **Five YALC behaviours must not be ported.** They are listed in (a.4) with the line that causes
  each. The most expensive is that YALC's `catch` block reverts `DM1_Pending` back to `Connected`
  on **any** error including a 504, which is precisely the double-send the public 601-request run
  observed in the wild.

**On Unipile's side the sequence is four calls and two reads**, and every one of them is documented:
invite (`POST /users/invite`, note capped at 300 characters, returns an `invitation_id`), start chat
(`POST /chats`, returns `chat_id` and `message_id`), send in chat (`POST /chats/{chat_id}/messages`),
withdraw (`DELETE /users/invite/sent/{invitation_id}`); plus relations and messages as the two
polling reads. **The accept is the only genuinely hard part**, and Unipile says so itself: the
`new_relation` webhook "may be triggered up to 8 hours after the connection is accepted", because
Unipile is polling the relation list on our behalf at random intervals.

**Three findings that are new to our files.**

1. **The invite response carries a quota signal we did not know existed.** `POST /users/invite`
   returns an optional `usage` field, documented as "A percentage of query usage based on the limit
   set by the provider. Triggers only on passing a new landing (50, 75, 90, 95)." If that populates
   for LinkedIn it is a free, first-party early warning that beats every vendor-consensus number in
   the governor table.
2. **Our own prior-art file has one row wrong.** It reads `422 cannot_resend_yet` as the
   weekly-invitation-limit signal. openclaw's error map, built from roughly 90 days of production
   telemetry, reads it as *"A pending invitation from the connected account to this target already
   exists"*, which is per-target, not per-week. The quota type in the same 422 enum is
   `errors/limit_exceeded`. **This changes what a governor should halt on.**
3. **v2 quietly deletes the accept webhook from its own guide.** The v1 page lists three detection
   methods including the `new_relation` webhook. The v2 page lists only two, dropping the webhook,
   while `relation.new` is still in the v2 event-type reference. Both read 2026-09-17. Do not design
   around the webhook being the primary path on either version.

**The design that falls out of all of this**: poll-first with the webhook as an accelerator, one
row per lead with an explicit `state` and a `next_due_at` stored in UTC and computed in the seat's
timezone, a unique `(campaign, person, step)` key, write-ahead before every call, and a verifier
that reads Unipile before any retry. Terminal outcomes fold into Attio's existing closed select
without adding an option, using `step_reached` to carry the detail.

---

## (a.1) YALC's state machine, extracted

Source: `https://raw.githubusercontent.com/Othmane-Khadri/YALC-the-GTM-operating-system/main/src/lib/campaign/tracker.ts`,
read 2026-09-17. Licence MIT (`/LICENSE`). Companions: `src/lib/campaign/schedule.ts`,
`src/lib/campaign/blocklist.ts`, `src/lib/rate-limiter/index.ts`, `src/lib/services/unipile.ts`.

### States

One column, `campaignLeads.lifecycleStatus`. Eleven values appear in the tracker:

| State | Set by | Meaning |
|---|---|---|
| `Queued` | import | picked, nothing sent |
| `Connect_Pending` | write-ahead, before `sendConnection` | the invite call is in flight |
| `Connect_Sent` | after `sendConnection` returns | invitation pending on LinkedIn |
| `Connected` | `checkAcceptances` | the relation exists |
| `DM1_Pending` | write-ahead, before `sendMessage` | message 1 call in flight |
| `DM1_Sent` | after `sendMessage` returns | |
| `DM2_Pending` / `DM2_Sent` | same pair for message 2 | |
| `Replied` | `checkReplies`, or an Instantly email reply | terminal |
| `Expired` | Phase 6, `Connect_Sent` older than 30 calendar days | terminal |
| `No_Reply` | Phase 6, `DM2_Sent` older than 14 calendar days | terminal |

There is no third message. YALC ships a two-message sequence; our approved shape has three.

### Transitions, in the order one tracker run evaluates them

| # | Gate or phase | Rule |
|---|---|---|
| A | auto-activate | `status='scheduled'` and `shouldAutoActivate(schedule)`: the `startAt` date has passed **in the campaign timezone**. |
| B | send window | `isWithinSendWindow`: weekday in `activeDays` and local `HH:mm` inside `sendWindow`, else the whole campaign is skipped this run. An empty `activeDays` means never send. |
| C | pace | `paceDelayMs = sendingPace.secondsBetweenSends * 1000`, default **180 s**, slept **after** every send. A constant, which the prior-art file's own evidence says is the tell. |
| 2 | accept check | for every `Connect_Sent` lead: `listRelations(accountId, 500)`, build a set of ids, membership means accepted. `Connected`, `connectedAt = now`. |
| 3 | reply check | for every `DM1_Sent` or `DM2_Sent` lead: `listChats(accountId)`, a chat with a message from an attendee means replied. `Replied`, `repliedAt = now`. |
| 4a | advance to DM1 | `Connected` and `isBusinessDaysAgo(connectedAt, connect_to_dm1_days)`, default **2**. |
| 4b | advance to DM2 | `DM1_Sent` and `isBusinessDaysAgo(dm1SentAt, dm1_to_dm2_days)`, default **3**. |
| 5 | send queued invites | `budget = max(0, dailyLimit - todaysSends)`, where `todaysSends` counts leads whose `connectSentAt` is today; take that many `Queued` leads. |
| 6 | staleness | `Connect_Sent` + 30 calendar days becomes `Expired`; `DM2_Sent` + 14 calendar days becomes `No_Reply`. Commented "always calendar days, staleness isn't business-sensitive". |
| 7 | metrics | recompute per-variant sends, accepts, acceptRate, dmsSent, replies, replyRate; run an A/B significance test and retire the loser. |

Every send in phases 4 and 5 is preceded by two gates: `rateLimiter.acquire(category, accountId)`
and `hasReplied(...)`. A failed `acquire` **breaks the loop** for that category rather than skipping
one lead, so the day's budget is respected rather than burned on the next lead in the list.

### How a step becomes due, and the business-day arithmetic

`src/lib/campaign/schedule.ts`, read 2026-09-17:

```
export function isBusinessDaysAgo(dateStr, days, schedule) {
  if (!schedule || schedule.delayMode === 'calendar') { ...plain 24h arithmetic... }
  const cursor = new Date(dateStr)
  let counted = 0
  while (counted < days) {
    cursor.setDate(cursor.getDate() + 1)
    const { dayOfWeek } = getNowInTimezone(schedule.timezone, cursor)   // 1=Mon .. 7=Sun
    if (schedule.activeDays.includes(dayOfWeek)) counted++
  }
  return Date.now() >= cursor.getTime()
}
```

Four properties worth naming, because they are the ones a reimplementation gets wrong:

1. **It counts forward from the anchor, not backward from now.** A delay is "N active days after the
   event", which is the intuitive reading and the one our copy doc implies.
2. **The time of day is preserved.** `setDate` moves the calendar day and leaves the clock alone, so
   a 3-business-day delay anchored Friday 16:00 comes due Wednesday 16:00, not Wednesday 00:00.
3. **The weekday test is done in the campaign timezone** via `Intl.DateTimeFormat` with `timeZone`,
   with no external dependency. `getNowInTimezone` returns `{hours, minutes, dayOfWeek, dateStr}`.
4. **Due is not the same as sendable.** Gate B is evaluated separately and per run, so a step that
   comes due at 16:00 Wednesday is sent on the next run that falls inside the window. Nothing
   re-anchors, so a step due during a closed window is simply late, never skipped.

Defaults: `DEFAULT_SCHEDULE = { timezone: 'Europe/Paris', sendWindow: 09:00-18:00, activeDays: [1..5],
sendingPace: { secondsBetweenSends: 180 }, delayMode: 'business' }`.

### What stops a lead

`src/lib/campaign/blocklist.ts`, read 2026-09-17. `hasReplied(tenantId, ident, {campaignId})` returns
true when any of three things hold, short-circuiting on the first:

1. any `campaign_leads` row in the tenant matching on provider id **or** LinkedIn URL **or** email
   has `replied_at` or `email_replied_at` set. **Cross-campaign and cross-channel by construction.**
2. a `lead_blocklist` row with `scope='permanent'` matches.
3. a `lead_blocklist` row with `scope='campaign'` matches this campaign.

It is called before the invite, before DM1, before DM2 and before the Instantly email push, and every
skip writes a `send.skipped.already_replied` row to a signals log. **On a DB error it logs and returns
false**, deliberately fail-open, "so a transient outage can't freeze the whole tracker". That is the
wrong trade for us: fail-open here means messaging someone who told you to stop.

### What is persisted

**Per lead** (columns on `campaign_leads`): `id`, `tenantId`, `campaignId`, `variantId`, `providerId`,
`linkedinUrl`, `email`, `emailStatus`, `firstName`, `lastName`, `company`, `headline`,
`lifecycleStatus`, `connectSentAt`, `connectedAt`, `dm1SentAt`, `dm2SentAt`, `repliedAt`,
`emailSentAt`, `emailOpenedAt`, `emailRepliedAt`, `emailBouncedAt`, `instantlyCampaignId`,
`updatedAt`.

**Per step: nothing.** There is no step table. A step's existence is inferred from its timestamp
column, which is why the design caps at two messages: a third needs a third column. Attempts,
error codes and provider message ids are not persisted at all.

**Per variant**: `sends`, `accepts`, `acceptRate`, `dmsSent`, `replies`, `replyRate`, `status`,
recomputed from the lead rows on every run rather than incremented, which makes them self-healing.

**Per seat**: `rate_limit_buckets(tenantId, provider, accountId, tokensRemaining, maxTokens, refillAt)`.
`RATE_LIMITS = { 'linkedin.connect': 30, 'linkedin.dm': 50, 'instantly.send': 50 }` per day,
refilled at local midnight, decremented atomically inside a transaction guarded by
`gte(tokensRemaining, count)`.

### The generic engine in the same repo, and why it is the wrong one to copy

`src/lib/campaign/sequence-engine.ts` plus `sequence.ts` is a second, YAML-driven engine with a
condition DSL (`!replied_email AND connected_linkedin`, NOT > AND > OR, recursive descent) and a
`getNextStep(state, sequence, daysSinceStart)` that scans steps in order and returns the first one
whose `day <= daysSinceStart` and whose condition passes. It is **calendar-day only**
(`Math.floor((now - start) / 86400000)`), it has no send window, no rate limiter and no idempotency,
and nothing in `tracker.ts` calls it. It is the prettier design and the unused one. Read it for the
condition grammar if we ever want branching; do not build on it.

---

## (a.2) openclaw's contribution: the indeterminate write

Source: `https://raw.githubusercontent.com/CassiaResearch/openclaw-unipile/main/src/errors.ts` and
`src/tools/runner.ts` and `skills/unipile-linkedin/references/error-codes.md`, all read 2026-09-17.
Licence MIT.

```
export function isIndeterminateSend(err, category) {
  if (category !== "invitation_write" && category !== "message_write") return false;
  const { type, status } = inspectError(err);
  return type === "errors/request_timeout" || status === 504;
}
```

In `runner.ts` an indeterminate error takes a third path, distinct from success and from failure:
`recordSuccess({ ..., indeterminate: true })` **charges the budget** (the write probably happened)
and returns `errorCode: "timeout"` with `details.indeterminate = true`. Its reasoning, verbatim from
the comment: *"Timed-out writes may still have landed on LinkedIn. Count against budget
(conservative) but flag as indeterminate so the agent verifies before retrying, retrying blindly
risks double-sending invites/DMs."*

The verification recipe, from `error-codes.md`:

> `linkedin_send_invitation` to check `linkedin_list_invitations_sent`
> `linkedin_send_message` to check `linkedin_list_chat_messages(chatId)`
> `linkedin_start_chat` to scan `linkedin_list_chats` for a recent chat with the attendee `provider_id`s
> Cached reads lag ~30 to 60 s behind LinkedIn; wait before verifying.

Two more openclaw details we should port verbatim:

- **`normalizeOutboundText`**: collapse `\r\n` and `\r` to `\n` and trim, applied to every outbound
  body, note and subject, with the stated reason that *"mixed `\r\n` vs `\n` silently breaks
  byte-for-byte equality"*. A verifier that compares our stored body against what Unipile read back
  is useless without it.
- **Writes serialize, reads do not**: `rule.serializeCalls ? limiter.runExclusive(invoke) : invoke()`,
  with `executionMode: "sequential"` on every write tool as defence in depth.

---

## (a.3) The error vocabulary, and the correction to our own file

The full documented 422 type list for `POST /api/v1/users/invite`
(`https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md`, `updatedAt`
2026-04-28, read 2026-09-17) includes: `errors/invalid_account`, `errors/invalid_recipient`,
`errors/no_connection_with_recipient`, `errors/blocked_recipient`, `errors/user_unreachable`,
`errors/action_already_performed`, `errors/invalid_message`, `errors/not_allowed_inmail`,
`errors/insufficient_credits`, **`errors/cannot_resend_yet`**, **`errors/cannot_resend_within_24hrs`**,
**`errors/limit_exceeded`**, **`errors/already_invited_recently`**, **`errors/already_connected`**,
`errors/cannot_invite_attendee`. It is the shared `UnprocessableEntityResponseSchema` used across the
API, so membership means "documented as possible on this route", not "specific to this route".

openclaw's mapping of the ones that matter, from ~90 days of production telemetry:

| Unipile type | openclaw code | openclaw's own wording | What it means for the state machine |
|---|---|---|---|
| `errors/already_connected` | `already_connected` | "The connected account is already a 1st-degree connection with this target, so no invitation is needed." | skip the invite, enter `connected` |
| `errors/cannot_resend_yet` | `invitation_pending` | "A pending invitation from the connected account to this target already exists, LinkedIn does not allow a second one until it is accepted or withdrawn." | **per target, not per week.** Adopt the existing invite, do not retry |
| `errors/limit_exceeded` | `rate_limit` | "LinkedIn account limit exceeded (usually daily/weekly quota). Back off and retry tomorrow." | the quota signal. A calendar event, not a retry |
| `errors/cannot_invite_attendee` | `invalid_target` | "LinkedIn refused this invitation target. The profile may be restricted from receiving invites from the connected account." | terminate the lead |
| `errors/blocked_recipient` | `blocked_recipient` | "Recipient is not reachable, account appears deactivated or messaging is blocked." | terminate |
| `errors/no_connection_with_recipient` | `not_connected` | "Not a 1st-degree connection and the send was not routed as an InMail / Open-Profile message." | the accept was wrong, go back to waiting |
| `errors/too_many_characters` / `errors/invalid_message` | `content_invalid` | length or content rejected | copy bug, halt the campaign not the lead |
| `errors/request_timeout` or 504 | `timeout` | indeterminate | verify before retry |
| `errors/checkpoint_error`, `errors/invalid_checkpoint_solution` | `checkpoint` | "LinkedIn is requesting verification (captcha / 2FA)." | **halt the seat, page a human** |
| `errors/account_restricted` | `account_restricted` | "restricted by LinkedIn. Manual action in the LinkedIn UI is required." | halt the seat |

**Correction to `../unipile-prior-art-2026-09-17.md`.** Two rows in that file treat
`422 cannot_resend_yet` as the "stop the week" weekly-limit signal (the governor table's weekly row,
and the `connexion-for-linkedin` row in section (b)). The evidence above says the weekly quota type
is `errors/limit_exceeded` and `cannot_resend_yet` is a per-target duplicate-invite refusal. Both
should halt something, but they halt different things: one halts the seat's week, the other resolves
one lead. **Unipile does not document which type it returns when the weekly invitation ceiling is
reached** (not documented), so the first real 422 from a live seat must be captured and pinned in a
fixture before we trust either reading.

---

## (a.4) What to port, and the five things not to

**Port**: the eleven-state shape extended to three messages; the write-ahead `*_Pending` row before
every external call; `isBusinessDaysAgo`'s forward-walk shape; the two-gate send (budget then
blocklist) before every write; the break-the-loop-on-budget-exhaustion behaviour; recompute-rather-
than-increment aggregates; openclaw's `isIndeterminateSend` plus its per-tool verification recipe,
`normalizeOutboundText`, the writes-only mutex, and the whole `errorCode` taxonomy.

**Do not port, with the line that causes each:**

1. **The `catch` reverts a pending state on every error, including a timeout.**
   `catch (err) { await db.update(...).set({ lifecycleStatus: 'Connected' }) ... }`. A 504 that
   actually delivered is rolled back to "not sent", and the next run sends again. This is the
   double-send the public 601-request operator watched happen (r/GTMbuilders, 2026-08-21, quoted in
   the prior-art file). openclaw's third path is the fix.
2. **`isToday()` compares UTC date strings** (`date.toISOString().slice(0,10)`) while the send window
   is evaluated in the seat's IANA timezone. The daily invitation budget therefore rolls over at UTC
   midnight, which for a US seat is mid-afternoon. Roll the budget at local midnight.
3. **`hasReplied` fails open on a DB error.** Fail closed: skip the send and stop the row with a
   ledger code. A missed send costs one slot; a send to someone who replied costs the relationship.
4. **Reply polling only covers `DM1_Sent` and `DM2_Sent`.** A reply that arrives while the invite is
   still pending, which Unipile explicitly documents as possible, is invisible. Our reply watcher
   must cover every non-terminal state.
5. **`checkReplies` cannot tell our message from theirs.** It tests
   `attendeeIds.includes(m.sender_id) && m.sender_id !== accountId`, where `accountId` is a **Unipile
   account id** and `sender_id` is a **provider id**. They are never equal, so the guard never fires
   and our own outbound message in a fresh chat reads as a reply. Use the Message object's
   `is_sender` boolean instead (see (b.5)).

One more to verify rather than reject: `checkAcceptances` reads `rel.provider_id` off relation items,
but the documented `UserRelation` object has `member_id`, `member_urn`, `connection_urn` and
`public_identifier` and **no `provider_id`**. Either the v1 SDK normalises it or that code path is
matching nothing. Confirm against a live response before copying the join.

---

## (b) Unipile, step by step, with sources

All URLs read **2026-09-17**. `updatedAt` is quoted where ReadMe exposes it. v1 paths are prefixed
`/api/v1`; v2 paths are `/v2/{account_id}/...` and are listed where they differ. **Settled 2026-09-18
(decisions.md 13:43): we are a v1 tenant, v2 is a separate beta API our key cannot reach (401).** v2
rows below are kept for comparison only, marked **(v2 - not ours)**.

### (b.1) Send the invitation, with and without a note

| Fact | Value | Source |
|---|---|---|
| Endpoint (v1) | `POST /api/v1/users/invite`, body `{ account_id, provider_id, message?, user_email? }` | `developer.unipile.com/docs/invite-users.md`; `reference/userscontroller_adduserbyidentifier.md`, updatedAt 2026-04-28 |
| Note length limit | **`message` maxLength 300**, described "An optional message to go with the invitation (max 300 chars)" | same OpenAPI |
| No-note variant | **omit `message` entirely.** The SDK sample sends only `account_id` and `provider_id` | same |
| Success response | **Confirmed live (run 2026-09-18-wpu3b-30): HTTP 201**, not 200, `{ object: "UserInvitationSent", invitation_id }` -- no `usage` field on this first send (`invite_ok_with_note.json`) | same; contract diff, run 30 |
| **`usage`** | "A percentage of query usage based on the limit set by the provider. **Triggers only on passing a new landing (50, 75, 90, 95)**." | same. **New to our files** |
| Over-length note | `400 errors/too_many_characters`, "The provided content exceeds the character limit" | same |
| Already connected | `422 errors/already_connected` | same, plus openclaw `errors.ts` |
| Already invited | `422 errors/cannot_resend_yet` (a pending invite exists), and/or `errors/already_invited_recently`, `errors/cannot_resend_within_24hrs` | same |
| Weekly ceiling reached | **Not documented which type.** `errors/limit_exceeded` is the quota type in the same enum and is what openclaw maps to "usually daily/weekly quota, back off and retry tomorrow" | OpenAPI enum + openclaw `errors.ts` |
| "Email required" case | v1 has `user_email`, "The email address of the user when it's required (Linkedin specific)". **The error returned when it is required and absent is not documented.** The route's own enum makes `errors/cannot_invite_attendee` the likeliest candidate | same OpenAPI; `withone.ai` mirror of the same schema shows a worked "LinkedIn invite where email is required" curl |
| Endpoint (v2, not ours) | `POST /v2/{account_id}/users/me/relation-requests`, body `{ user_id, message? }`. `provider_id` renamed `user_id`; **`user_email` removed "as it is not applicable in all cases"** | `developer.unipile.com/v2.0/docs/migration-users-api.md` |
| Vendor limit prose (v2 guide, not ours; directional only) | "For a Basic free account, you should be able to send approximately 150 invitations per week... only 5 invitations with custom messages are allowed per month. For a Premium paid account, you should be able to send from 200 to 250 invitations per week, without any limitations on custom messages." | `v2.0/docs/linkedin-manage-invitations.md` |

Our longest note is 148 characters (`li/mentorship/L4/Owner/note`), so the 300 cap is not binding and
the copy doc's own 280 rule is stricter than the platform. **The `user_email` removal in v2 is a real
design consequence**: on v2 a lead LinkedIn will only let us invite by email is simply not invitable
by API, and must terminate with a reason code rather than retry.

**Two Unipile pages disagree on the free-account note limit.** The v2 guide above says ~150/week and
5 custom-message invites per month; `v2.0/docs/provider-limits-and-restrictions.md` (updatedAt
2026-08-05, quoted in the prior-art file) says "about 15 per week with a 200-character note, or 150
without a note". Our seats are paid so neither binds us, but it is a clean example of why no single
Unipile page should be a governor's only source.

### (b.2) Detect acceptance

`developer.unipile.com/docs/detecting-accepted-invitations.md` names **three** methods; the v2 page
at `v2.0/docs/detecting-accepted-invitations.md` names **two**, having dropped the webhook.

**Method 1, the `new_relation` webhook (v1) / `relation.new` event (v2).**

- Created with `POST /api/v1/webhooks`, `{ "source": "users", "request_url": ..., "name": ... }`.
  The event type is `new_relation` and is "included by default in the USERS webhook".
- Documented lag, verbatim: *"this webhook is not real-time, as LinkedIn does not support real-time
  events for this action. We poll the relation list at random intervals to avoid any suspicious
  activity. As a result, the webhook event may be triggered **up to 8 hours** after the connection is
  accepted."*
- Payload fields: `event`, `account_id`, `account_type`, `webhook_name`, `user_full_name`,
  **`user_provider_id`**, **`user_public_identifier`**, `user_profile_url`, `user_picture_url`.
  **There is no invitation id in the payload.** The join back to our row is by provider id, public
  identifier or profile URL, in that order of preference.
- v2 equivalent: event type `relation.new`, "Occurs when a new bi-directional relation has been
  established between the owner of the account and an other user. Payload is a User Relation object."
  (`v2.0/reference/event-types-1.md`).
- Delivery: "a Webhook makes five retry attempts when the HTTP response code is not equal to 200 in
  less than 30sec, with an incremental time delay between each attempt" (`docs/webhooks-2.md`).
  Authentication is a custom header of our choosing, for example `Unipile-Auth`.

**Method 2, the chat side-effect, note invites only.** *"If your invitation includes a message,
accepting the invitation generates a new chat containing only your invitation message. Leverage the
'new message' webhook to detect this event."* And the trap, stated by Unipile: *"the recipient may
reply to the invitation without accepting it. In that case, the chat will still be created. You can
use Retrieve Profile to verify the relation level."* This method is unavailable for our four
`no-note` campaigns.

**Method 3, periodic reads.**

| Read | Shape | Limits |
|---|---|---|
| `GET /api/v1/users/relations?account_id=&limit=&cursor=` | `{ object: "UserRelationsList", items: [{ object:"UserRelation", first_name, last_name, headline, public_identifier, public_profile_url, **created_at** (number), member_id, member_urn, connection_urn, profile_picture_url }], cursor }` | `limit` 1 to 1000; the v2 limits page says batches of 500 and "a maximum of 4 calls per hour, depending on the account. This may result in disconnection for some accounts" |
| `GET /api/v1/users/invite/sent?account_id=&limit=&cursor=` | `{ object: "InvitationList", items: [{ object:"InvitationSent", **id**, invited_user, **invited_user_id**, invited_user_public_id, invited_user_description, date, parsed_datetime, **invitation_text**, inviter{...}, specifics{provider, shared_secret} }], cursor }`. **Pending only.** | `limit` 1 to 250 |
| `GET /api/v1/users/{identifier}?account_id=` | `{ object:"UserProfile", provider_id, public_identifier, member_urn, ..., **is_relationship**, **network_distance**: "THIRD_DEGREE" }` | this is the authoritative relation-level check |

Sources: `reference/userscontroller_getrelations.md`, `reference/userscontroller_listalluserinvitationssent.md`
(updatedAt 2026-04-28), `docs/retrieving-users.md`.

Two facts the design hangs on:

- **`UserRelation.created_at` is a number.** That is what lets a poll date the accept rather than just
  detect it, which is what makes the 8-hour lag survivable: the accept timestamp is the relation's,
  not ours.
- **Disappearing from `invite/sent` is not the same as accepted.** It means accepted **or** declined
  **or** withdrawn. Unipile says as much: *"you can detect which invitations are no longer pending,
  indicating acceptance or rejection."* A disappearance must be confirmed against relations or
  `network_distance` before it becomes `connected`.

Cadence rule, from `docs/provider-limits-and-restrictions.md` (updatedAt 2026-08-28): *"we do not
recommend polling every hour or at fixed times, such as 8:00 AM daily, as this pattern can be easily
flagged as automation... we recommend retrieving the first page only a few times a day with randomly
spaced intervals of several hours."* `docs/account-lifecycle.md` (updatedAt 2026-04-16) lists
"Excessive, repetitive, or non-randomized requests to sensitive endpoints (such as fetching profiles
or list of relations every day at same hour...)" as a documented **cause of LinkedIn disconnection**.

### (b.3) The identifiers, and how they join up

| Identifier | Where it comes from | Where it is used | Gotcha |
|---|---|---|---|
| public identifier (`satyanadella`) | the profile URL we already store in Attio | `GET /users/{identifier}` | changes when the person edits their slug |
| **provider id** (`ACoAAA...`) | `GET /users/{identifier}` returns `provider_id` | invite (`provider_id` / v2 `user_id`), start chat (`attendees_ids` / v2 `users_ids`) | **per product.** `docs/users-overview.md`: "Sales Navigator: ACw... Recruiter: AE... Classic: ACo...(and since few time ADo...)", and "you need to convert it with get profile route using the right 'api' parameter". A Sales Navigator id will not work on a classic send |
| `invitation_id` | the invite response | withdraw (`DELETE /users/invite/sent/{invitation_id}`), and equals `items[].id` in `invite/sent` | not present in the `new_relation` payload |
| relation `member_id` (v2: `id`) | `users/relations` items | matching an accept back to a lead | **`provider_id` is not a documented field on `UserRelation`.** Match on `public_identifier` / `public_profile_url`, or verify the id shape against a live response |
| `chat_id` | `POST /chats` response, or `GET /chats` | every follow-up message | one 1-to-1 chat per person on LinkedIn, see (b.4) |
| `message_id` | `POST /chats` and `POST /chats/{id}/messages` | idempotency and verification | the Message object's `id` "Can be used to prevent duplicate entries" (`docs/message-payload.md`) |
| `attendee_id` | webhook `sender.attendee_id`, chat objects | attendee lookups only | openclaw: "a chat-scoped identifier, **NOT** a LinkedIn provider_id, do not pass it to linkedin_send_invitation or linkedin_get_profile" |

### (b.4) Send message 1, and the follow-ups

| Fact | Value | Source |
|---|---|---|
| Start a chat (v1) | `POST /api/v1/chats`, form fields `account_id`, `text`, `attendees_ids` (one provider id) | `docs/send-messages.md` |
| Response | `201 { object: "ChatStarted", chat_id, message_id }` | `reference/chatscontroller_startnewchat.md` |
| Behaviour | "If the chat does not exist, it will be created, synced, and returned. If the user was not an attendee yet, it will be synced" | `docs/send-messages.md` |
| Precondition | "With Linkedin, unless InMail, **you can start new chats only with your Relations**" | same |
| Send in an existing chat (v1) | `POST /api/v1/chats/{chat_id}/messages`, field `text` | same. "If you have the choice, **always prefer the usage of `chat_id`**" |
| v2 (not ours) | start: `POST /v2/{account_id}/inboxes/{inbox_id}/chats` with `inbox_id: "CLASSIC_PRIMARY"`, body `{ users_ids: [...], text }`. Send: `POST /v2/{account_id}/chats/{chat_id}/messages/send` | `v2.0/docs/linkedin-send-messages.md` |
| **One chat per person** | "LinkedIn generally allows only one individual chat per user... **starting a chat with a user who already has an existing conversation will add a new message to that ongoing chat, rather than creating a new conversation**" | same v2 page |
| Message length | **Not documented.** Unipile publishes no character number for LinkedIn messages; the failure modes are `400 errors/too_many_characters` and `422 errors/invalid_message`. openclaw's schema caps at 8000 and notes "InMail bodies are further capped at ~2000 chars by LinkedIn", which is third-party | OpenAPI enums; openclaw `src/tools/messaging.ts` |
| Pacing | "ensure intervals of **at least 10-20 seconds** between messages to align with natural conversation patterns" | `v2.0/docs/linkedin-send-messages.md` |
| Group-chat trap | openclaw: "passing multiple IDs creates ONE group chat, not one chat per recipient. For individual outreach to N people, call linkedin_start_chat N times" | openclaw `src/tools/messaging.ts` |

**The consequence for our note campaigns.** On a `note` invite the accept creates a chat that already
contains our note. Message 1 is therefore a **send into an existing chat**, not a start-chat, and the
"one chat per person" rule means calling start-chat anyway would still land in that same thread. Our
engine should always resolve `chat_id` first (from the accept-side chat, or `GET /chats`) and only
fall back to start-chat when there is genuinely no thread. Our longest message is 275 characters, so
no length rule binds.

### (b.5) Detect a reply

| Fact | Value | Source |
|---|---|---|
| Webhook (v1) | `source: "messaging"`, event **`message_received`** | `docs/new-messages-webhook.md` |
| Our own sends come back too | "Sent messages are included in message_received, they can be sent by the connected user from another device or from API. **You can compare `account_info.user_id` with `sender.attendee_provider_id` to know if linked Unipile account is the sender or not**" | same |
| Payload | `account_id`, `account_info{type, feature, user_id}`, `event`, `chat_id`, `timestamp`, `message_id`, `message`, `sender{attendee_id, attendee_name, attendee_provider_id, attendee_profile_url}`, `attendees[]`, `attachments[]` | same |
| Gap behaviour | "You will not receive webhooks for old messages upon account connection. However, in the case of reconnection, you will receive messages that arrived during the disconnection period" | same |
| v2 (not ours) | event **`message.new`**, "Occurs when a new message is upserted (received or sent) in a chat. Payload is a Message object" | `v2.0/reference/event-types-1.md` |
| Poll by cursor | `GET /api/v1/messages?account_id=&after=<ISO8601 UTC>&sender_id=&limit=&cursor=`. `after` is documented "A filter to target items created after the datetime (exclusive). Must be an ISO 8601 UTC datetime (YYYY-MM-DDTHH:MM:SS.sssZ)" | `reference/messagescontroller_listallmessages.md` |
| Poll chats | `GET /api/v1/chats?account_id=&after=&unread=&limit=` (limit 1 to 250) | `reference/chatscontroller_listallchats.md` |
| **Theirs vs ours** | Message object field **`is_sender`**: "Boolean telling if the message sender is the account's user or someone else" | `docs/message-payload.md` |
| **Recognising the invitation note** | Message object field **`message_type`**, LinkedIn values `MESSAGE`, **`INVITATION`**, `INMAIL`, `INMAIL_DECLINE`, `INMAIL_REPLY`, `INMAIL_ACCEPT`. null for regular messages | same |
| Dedupe | Message `id`: "Unique identifier of the message for Unipile. **Can be used to prevent duplicate entries**" | same |
| Cron guidance | "We advise fetching a larger period than your cron delay to account for any potential disconnects... implementing a unique ID verification on your history entry based on the message ID can help prevent duplicate entries" | `docs/get-messages.md` |

**The reply test, stated precisely**: a message counts as a reply from the lead when `is_sender ===
false` **and** `message_type` is `MESSAGE` or `INMAIL_REPLY` (never `INVITATION`, which is our own
note echoed into the new chat) **and** its `chat_id` or sender provider id resolves to a lead in a
non-terminal state on that seat. On the webhook path where the full Message object is not present,
the equivalent is `account_info.user_id !== sender.attendee_provider_id`.

### (b.6) Withdraw an invitation

| Fact | Value | Source |
|---|---|---|
| v1 | `DELETE /api/v1/users/invite/sent/{invitation_id}`; SDK `users.cancelInvitationSent({account_id, invitation_id})` | `reference/userscontroller_cancelinvitation.md`; `v2.0/docs/migration-users-api.md` names the v1 path |
| v2 (not ours) | `POST /v2/{account_id}/users/me/relation-requests/{request_id}/cancel` | `v2.0/docs/linkedin-manage-invitations.md` |
| Input | the `invitation_id` from the send response, or `items[].id` from `invite/sent` | as above |
| Policy | **None published, by anyone.** Prior-art open question 7: every open-source withdrawal project found is a browser DOM clicker that withdraws everything with no age rule | `../unipile-prior-art-2026-09-17.md` §(g) |
| The cost | LinkedIn's own rule: after withdrawing you cannot re-invite that person for up to three weeks, and withdrawing does not lift an existing restriction | LinkedIn help, via the prior-art governor table |

### (b.7) InMail, explicitly a non-goal

Available (`linkedin[inmail]=true` on v1 `POST /chats`; `options.linkedin.classic.inmail` on v2), and
deliberately unused. Four reasons, three of them structural rather than aesthetic:

1. **It routes around the accept gate.** The entire safety argument for our sequence is that nothing
   is sent until a human accepted an invitation. InMail sends to strangers.
2. **It has a credit economy** (`errors/insufficient_credits`, a `Get inmail credit balance` route,
   and a documented free-Open-Profile allowance of about 800 a month per account), which would put a
   second consumable in the governor.
3. **It has states our machine does not model**: `INMAIL_DECLINE` and `INMAIL_ACCEPT` are real
   `message_type` values, so an InMail can be declined in a way a DM cannot.
4. It needs Premium on every seat.

Sources: `docs/send-messages.md`, `v2.0/docs/linkedin-send-messages.md`, `docs/message-payload.md`,
`docs/provider-limits-and-restrictions.md`.

### (b.8) Profile view as an optional warm step

There is no "view profile" endpoint. **The profile fetch is the view**: Unipile's own outreach guide
tells you to convert the public identifier to the provider id "shortly before dispatch, throughout
the day" precisely because that fetch is itself a metered, visible action, and the v1 SDK exposes
`getProfile({ notify: true })` (`docs/how-to-create-outreach-sequence.md`, updatedAt 2025-08-31; SDK
README, both via the prior-art file).

**Recommendation: do not model it as a separate step.** Our two-call invite already spends exactly
one profile fetch per lead at slot time, so the warm view is free if we take it there and costs a
second fetch from the same daily pool if we schedule it days earlier. Record the fetch as a
`profile_viewed` activity if we want the data; do not add a step, a delay, or a state for it.

---

## (c) The sequence spec for the PRD

### (c.1) Sequence definition format

One definition per Campaigns-tab row, generated from `context/strategy/linkedin-sequences-2026-09-16.md`
by the same parser that feeds `campaign_reconcile`. The copy doc already yields request note,
messages 1 to 3 and the delays; the spec adds the two numbers it does not carry (the accept window
and the withdrawal age) and makes every delay anchor explicit so "message 3 after 7 days" can never
be read two ways.

```yaml
id: li/podcast/L4/Owner/note      # matches the Campaigns tab row, column A
channel: linkedin
variant: note                     # note | no-note
seat_pool: [luka, mahan]          # Unipile account ids, resolved at dispatch

request:
  note: "{{first_name}}, working on a podcast about AI in property management, ..."
  # omit the whole `request.note` key for variant: no-note. An empty string is a
  # different call from an absent field and must not be sent.
  max_chars: 300                  # Unipile's documented cap; our own gate stays at 280

accept:
  window_days: 7                  # ACCEPT_CHECK_DAYS, 1..30, per 11-linkedin-heyreach.md §2
  withdraw_after_days: 21         # >= window_days; prior-art governor row
  late_accept_resumes: true       # an accept between window_days and withdrawal still starts m1

steps:
  - id: m1
    anchor: on_accept
    delay_business_days: 0
    body: "{{first_name}}, {{outreach_hook}} I make content for ..."
  - id: m2
    anchor: m1
    delay_business_days: 3
    body: "More on me, I've spent the last year ..."
  - id: m3
    anchor: m2
    delay_business_days: 7
    body: "I'll stop here, three notes is enough from a stranger. ..."

end:
  no_reply_grace_days: 14         # after m3, calendar days, then Completed - no reply
variables: [first_name, company_name, outreach_hook, sender_first_name]
```

Rules the loader enforces, each one a pre-flight failure rather than a runtime surprise:

- `anchor` is `on_accept` or the id of an earlier step. No forward references, no absolute days.
- **`delay_business_days` is counted in the seat's timezone, never the lead's.** We do not know the
  lead's timezone and Unipile does not supply one.
- Every `{{variable}}` in every body is in the `variables` list and resolves non-empty at fill time,
  including inside `request.note`. **Unipile performs no substitution**: whatever string we pass is
  what LinkedIn stores, so an unrendered `{{first_name}}` ships as literal text.
- Every body passes `normalizeOutboundText` (CRLF collapse plus trim) **before** it is stored, so the
  stored body and the read-back body are byte-comparable for the verifier.
- `note` length checked against 300 at load, against our own 280 at pre-flight.
- `withdraw_after_days >= accept.window_days`, and `no_reply_grace_days > 0`.

### (c.2) Per-lead runtime state

One row per `(campaign, person)`. This is the only mutable state the engine owns; Attio is a mirror,
never the source of truth for scheduling.

| Field | Type | Written by | Note |
|---|---|---|---|
| `campaign_id`, `person_id`, `account_id` | text | fill | the planner's pick |
| `seat` | text | dispatch | Unipile `account_id`; a lead never changes seat mid-sequence |
| `public_identifier`, `profile_url` | text | fill | canonicalised via `normalize.clean_linkedin` |
| `provider_id`, `provider_id_resolved_at` | text, ts | dispatch | classic `ACo...`/`ADo...` only; re-resolve if older than 30 days |
| `state` | enum | engine | see (c.3) |
| `state_since` | ts (UTC) | engine | |
| `next_step_id`, `next_due_at` | text, ts (UTC) | scheduler | the only two fields the tick reads |
| `invitation_id` | text | invite | from the send response |
| `invite_sent_at` | ts | invite | the anchor for the accept window and the withdrawal age |
| `accept_detected_at`, `accept_source` | ts, enum | reconciler | `webhook` / `relations_poll` / `invitations_diff` / `chat_inferred` / `already_connected` |
| `relation_created_at` | ts | reconciler | the relation's own `created_at`, so the true accept time survives an 8-hour lag |
| `chat_id` | text | m1 | resolved before m1, reused by m2 and m3 |
| `m1_sent_at`, `m1_message_id` (and m2, m3) | ts, text | engine | one pair per step |
| `reply_detected_at`, `reply_message_id`, `reply_chat_id` | ts, text | reply watcher | |
| `withdraw_due_at`, `withdrawn_at` | ts | engine | |
| `attempts` | json `{step_id: n}` | engine | |
| `last_error_code`, `last_error_at` | text, ts | engine | openclaw's `UnipileErrorCode` vocabulary |
| `indeterminate_step`, `indeterminate_since`, `verify_attempts` | text, ts, int | engine | the timeout path |
| `terminal_outcome`, `terminal_reason`, `ended_at` | enum, text, ts | engine | `terminal_reason` is a ledger code |
| `idem_keys` | json `{step_id: key}` | engine | see (c.5) |

### (c.3) States and transitions, with the Attio write on each

`Attio enrollment.outcome` is a **closed select** and a bad option cannot be un-created
(`01-crm-schema.md`), so the table below maps ten engine states onto the existing nine values and
carries the detail in `step_reached` (a text field that already exists).

| From | Event | To | `linkedin_activities` row | Person | Enrollment |
|---|---|---|---|---|---|
| (none) | planner pick written | `planned` | none | none | **create**: person, company, `campaign_name`, `enrolled_date` = today, `channel` = LinkedIn, `provider` = `unipile`, `outcome` = Active |
| `planned` | pre-flight passes, write-ahead | `invite_sending` | none | none | none |
| `invite_sending` | `200 UserInvitationSent` | `invite_sent` | `connection_request_sent`, Outbound, `content` = the note or blank, `occurred_at`, `linkedin_url` | `last_contacted` = today; `contact_status` Not contacted to In sequence | `last_contacted` = today; `first_sent` if blank; `step_reached` = `invite` |
| `invite_sending` | `422 already_connected` or pre-flight `network_distance == FIRST_DEGREE` | `connected` | none (no invitation happened) | none yet | `step_reached` = `already_connected` |
| `invite_sending` | 504 / `errors/request_timeout` | `invite_indeterminate` | none | none | none |
| `invite_sending` | any "definitely not sent" error | `planned` or terminal | none | none | `Never sent` if terminal |
| `invite_sent` | relation appears (any source) | `connected` | `connection_request_accepted`, **Inbound**, content blank | **nothing** (an accept is a touch, not a reply) | `last_contacted` = today |
| `invite_sent` | `accept.window_days` passes | `accept_window_closed` | none | none | none (still Active) |
| `accept_window_closed` | accept arrives, `late_accept_resumes` | `connected` | as above | nothing | as above |
| `accept_window_closed` | `withdraw_after_days` passes, withdrawal succeeds | `withdrawn` (terminal) | `connection_request_withdrawn`, Outbound, content blank | `contact_status` to Contacted - no reply if still In sequence | `outcome` = **Completed - no reply**; `ended_date`; `step_reached` = `invite_withdrawn` |
| `connected` | m1 due, write-ahead | `m1_sending` | none | none | none |
| `m1_sending` | `201 ChatStarted` or `MessageSent` | `m1_sent` | `message_sent`, Outbound, content = body | `last_contacted`; `contact_status` to In sequence | `last_contacted`; `first_sent` if blank; `step_reached` = `m1` |
| `m1_sent` / `m2_sent` | next step due | `m2_sending` / `m3_sending` then `_sent` | same | same | `step_reached` = `m2` / `m3` |
| any non-terminal | inbound message, `is_sender == false` | `replied` (terminal for sending) | `every_message_reply_received`, Inbound, content = their text truncated to 2000 | `last_replied` = today | `replied_date` = today; `replies` + 1. **`outcome` stays Active** until classified, see open question 6 |
| `m3_sent` | `no_reply_grace_days` pass | `completed_no_reply` | none | `contact_status` to Contacted - no reply if still In sequence | `outcome` = Completed - no reply; `ended_date`; `step_reached` = `m3` |
| any | stop word in a reply | `unsubscribed` | none extra (the reply row already exists) | **`do_not_contact` = true**; `contact_status` = Unsubscribed | `outcome` = Unsubscribed; `ended_date` |
| any | unreachable class error | `unreachable` | none | none | `outcome` = **Never sent** if no touch yet, else Completed - no reply; `step_reached` = the error code |
| any non-terminal | seat halted | `paused_seat_halted` | none | none | `outcome` = **Paused**. Reverts to Active on resume |
| `planned` / `invite_sending` | dispatch rollback | `never_sent` | none | none | `outcome` = **Never sent** (the existing Dispatcher rollback path) |

Three notes on the Attio side:

- **Do not write `Bounced` from the LinkedIn lane.** In `events.py` the email `Bounced` path also sets
  `email_verification = Invalid`, and any report that reads `outcome == Bounced` as a deliverability
  signal would be poisoned by LinkedIn unreachables. `Never sent` plus `step_reached` says the same
  thing without a schema change.
- **Do not bump `emails_sent` for a LinkedIn message.** It is the email counter; `step_reached` carries
  the LinkedIn progress, which is exactly what the HeyReach lane does today.
- **Activity dedupe** reuses `_activity_exists`: `content` for message-bearing events, `event_type`
  plus `occurred_at` for the blank ones (accept, no-note request, withdrawal). We now have a better
  key (`message_id` / `invitation_id`) but `linkedin_activities` has nowhere to persist it. See open
  question 8.

### (c.4) The scheduler: computing the due step

```
def due_at(anchor_utc, n_business_days, seat) -> datetime_utc:
    cursor = anchor_utc
    counted = 0
    while counted < n_business_days:
        cursor += 1 day
        if weekday_of(cursor, seat.tz) in seat.active_days:
            counted += 1
    local = cursor in seat.tz                      # time of day preserved from the anchor
    if local.time < seat.window_start:
        local = local.date at window_start + random(0, 45 min)
    elif local.time >= seat.window_end:
        local = next_active_day(local, seat) at window_start + random(0, 45 min)
    return local in UTC
```

- **`n = 0` means "the next open slot"**, not "now": m1 on accept still waits for the window.
- **All anchors are stored in UTC and every weekday/window comparison is done in the seat's IANA
  timezone**, YALC's approach with `Intl.DateTimeFormat`. Because `next_due_at` is recomputed from the
  stored anchor, a DST change moves the local window, not the anchor.
- **The random 0 to 45 minute offset on the window boundary** is InstaPy's `sleepyhead` idea from the
  prior-art file: resuming at exactly 09:00 every day is a pattern.
- **The daily budget rolls at local midnight in the seat's timezone.** This is the YALC `isToday` bug
  and it is one line.
- **The tick** (every 10 to 15 minutes, at a jittered offset) selects rows where `next_due_at <= now`
  **and** the seat is `running` **and** the seat has budget in that action's bucket **and** the window
  is open, ordered by `next_due_at` ascending so the oldest debt clears first. It then draws a gap
  from the distribution (4 to 12 minutes between invitations, 90 s absolute floor) and holds the
  per-seat write mutex for the duration of each write.
- **Due is not sendable.** A step that came due during a closed window, a halt or a budget exhaustion
  is late, never skipped, and never re-anchored. Lateness is a reported number, not an error.

### (c.5) Idempotency, and recovering from a crash mid-send

**Unipile documents no idempotency key** on any write route (checked across the invite, start-chat and
send-message references, 2026-09-17). The whole guarantee is therefore ours.

**Our key** is `(campaign_id, person_id, step_id)`, unique in the runtime store. `step_id` is one of
`invite`, `m1`, `m2`, `m3`, `withdraw`. A step with a row in `*_sent` is never attempted again, full
stop; the key is the row's existence, not a header.

**Write-ahead, the three-outcome call:**

1. Write `state = <step>_sending`, `attempts[step] += 1`, `sending_started_at = now`. Commit.
2. Call Unipile.
3. On success: write `<step>_sent`, the returned `invitation_id` / `message_id` / `chat_id`, and
   `sent_at`. Commit. Then write Attio.
4. On a **classified definite failure** (400 content, 422 `already_connected`, `cannot_invite_attendee`,
   `blocked_recipient`, and the rest of the "not sent" set): roll back to the prior state or terminate
   with the matching ledger code. Safe, because these errors mean LinkedIn refused before doing
   anything.
5. On **`timeout`** (`errors/request_timeout` or HTTP 504) or a network error: write
   `state = <step>_indeterminate`, **charge the budget**, do not retry in this tick.

**Recovering after a crash between "sent" and "recorded".** The row is already in `<step>_sending`
from step 1, so on start-up the engine sweeps every `*_sending` row older than the call timeout plus
a minute into `*_indeterminate`. There is no window in which a delivered message has no row. This is
the exact failure the public 601-request operator described: *"the sender wrote 'sent' to the row only
after the message went out... crash in between and the message is delivered but the row still says
pending, so it sends again next run. I watched it double-message someone."*

**Verify before retry**, on the next tick and never inline, because openclaw records that Unipile's
cached reads lag 30 to 60 s behind LinkedIn:

| Step | Read | Match on |
|---|---|---|
| `invite` | `GET /users/invite/sent` (pending), then `GET /users/relations` and `GET /users/{id}` | `invited_user_id == provider_id`; if absent from pending, `network_distance == FIRST_DEGREE` means it was sent **and** accepted |
| `m1` (start chat) | `GET /chats?account_id=&after=<sending_started_at - 5 min>`, then `GET /chats/{id}/messages` | a chat whose attendee provider id matches, containing a message with `is_sender == true` and normalised text equal to our stored body |
| `m2`, `m3` | `GET /chats/{chat_id}/messages?after=<sending_started_at - 5 min>` | `is_sender == true` and normalised text equality |
| `withdraw` | `GET /users/invite/sent` | the `invitation_id` is gone |

Found means promote to `<step>_sent` with the discovered id and no second send. Not found after **3
verification attempts spanning at least 30 minutes** means retry exactly once. A second timeout on the
retry halts the lead with `sequence:indeterminate` and pages a human; it never tries a third time.

### (c.6) Stop rules

Evaluated at the tick **and** re-evaluated immediately before every write, because a reply can land in
the seconds between.

| # | Rule | Signal | Effect |
|---|---|---|---|
| 1 | **Reply** | any message on the seat with `is_sender == false` and `message_type` in {`MESSAGE`, `INMAIL_REPLY`} resolving to a non-terminal lead | `replied`, stop sending, write the reply to Attio, Slack ping |
| 2 | **Accepted then replied** | same rule. An accept alone is explicitly **not** a reply; that is already how `events.py` treats `connection_request_accepted` and the rule should not drift | no `last_replied`, no `replies` bump on the accept |
| 3 | **Reply to a pending invitation** | same rule, but arriving in `invite_sent` or `accept_window_closed`. Unipile documents that a chat is created in this case without an accept | `replied`. **Crucially the later accept must not then trigger m1** |
| 4 | **Stop words** | case-insensitive, word-boundary match on the reply body: `stop`, `unsubscribe`, `remove me`, `take me off`, `do not contact`, `stop contacting` | `do_not_contact = true` on the person, enrollment `Unsubscribed`. LinkedIn has no unsubscribe mechanism, so this is our own courtesy rule layered on top of rule 1 |
| 5 | **`do_not_contact`** | the Attio checkbox, checked at fill and again at tick | never send; `Never sent` if no touch has happened |
| 6 | **Bounce equivalents** | `errors/resource_not_found` / 404 on the profile, `errors/blocked_recipient`, `errors/user_unreachable`, `errors/invalid_recipient`, `errors/resource_access_restricted`, `errors/cannot_invite_attendee`, and `errors/no_connection_with_recipient` **after** a claimed accept | terminate the lead, never retry. `no_connection_with_recipient` additionally means the accept detection was wrong: revert to `invite_sent` once, then terminate |
| 7 | **Copy failure** | `400 errors/too_many_characters`, `422 errors/invalid_message` | halt the **campaign**, not the lead. Every lead would hit it |
| 8 | **Seat halt** | `checkpoint`, `account_restricted`, `account_disconnected`, the `account.status.disconnected` / `.errored` webhook (v1, unsigned), or repeated 429 | halt that seat's lane, page a human, **no automatic retry ever**. Non-terminal leads to `paused_seat_halted` / Attio `Paused`, `next_due_at` frozen |
| 9 | **Quota** | `errors/limit_exceeded`, or `usage >= 90` on an invite response | stop the seat's invitations for the rest of the rolling window. A calendar event, not a retry, per Unipile's own outreach guide |

### (c.7) Exclusivity, which is already law in the planner

The engine inherits these and must never create an enrollment the planner did not authorise
(`tools/planner/models.py`, `fill.py`, read 2026-09-17):

- **`LINKEDIN_ACCOUNT_CAP = 2`**, two people per account per 14 days. Counted by `fill.linkedin_active`
  as **distinct people** with a LinkedIn enrollment inside `CHANNEL_WINDOW_DAYS` whose outcome is not
  `Never sent`.
- **`CHANNEL_WINDOW_DAYS = 14`**, one channel per person. `fill.other_channel_open` blocks a LinkedIn
  pick when the person has a non-`Never sent` enrollment on the other channel inside the window; an
  enrollment with no `channel` value reads as `Email`, never as unknown.
- The email side, `account_state.ACCOUNT_CAP = 4`, is **channel-blind** and so also counts
  LinkedIn-active people. Conservative in the right direction: it can only bind early.
- **Cross-lane exclusion** (memory: `cross-lane-exclusion-gap`) still applies: exclude the other lane's
  enrollees before any dispatch.

**The engine's own addition** is a duplicate-person rule the planner cannot see, because it only
appears after provider-id resolution: two picks that resolve to the same classic `provider_id` in one
run, or a pick whose person already has a non-terminal LinkedIn state on the other seat. See edge
case 5.

### (c.8) Ledger

`tools/CLAUDE.md`: `arrived = passed + stopped`, every stop carries a code from a closed list, an
unknown code raises `LedgerError`, and the code is added **before** the drop path exists. New codes
this engine needs, per stage:

`sequence:window_closed`, `sequence:budget_exhausted`, `sequence:spacing`, `sequence:seat_halted`,
`sequence:seat_disconnected`, `sequence:already_connected`, `sequence:invite_pending`,
`sequence:email_required`, `sequence:unreachable`, `sequence:replied`, `sequence:do_not_contact`,
`sequence:unsubscribed`, `sequence:indeterminate`, `sequence:accept_window_expired`,
`sequence:invite_withdrawn`, `sequence:duplicate_profile`, `sequence:no_provider_id`,
`sequence:copy_invalid`.

---

## (d) Edge cases, each as a test

Every one is a unit test against a fake Unipile plus a fake Attio, in the style of
`tools/planner/test_*.py`. None of them needs a live seat.

**1. Accept arrives 9 days later.**
Given `accept.window_days = 7`, invite sent D0, no accept by D7, relation with `created_at = D9`
appears in the D9 poll. Expected: at D7 the lead is `accept_window_closed` and the enrollment is
**still Active** (not terminal). At D9 it becomes `connected` with `accept_source = relations_poll`
and `relation_created_at = D9`, and m1 is scheduled for the next open slot. Assert the accept activity
row is written and no invitation was withdrawn. Second case: same timeline with the invitation already
withdrawn on D21 and the accept arriving D22 - the accept is ignored and the lead stays `withdrawn`.
Third case, the regression named in `11-linkedin-heyreach.md` §2: with `window_days = 1` the sequence
must **not** silently end for anyone who accepts on D2.

**2. Accept never arrives and the invitation is withdrawn.**
Invite D0, `withdraw_after_days = 21`. Expected at D21: one `DELETE /users/invite/sent/{id}`, state
`withdrawn`, `outcome = Completed - no reply`, `step_reached = invite_withdrawn`, an activity row, and
a re-entry block on the person for 21 days (LinkedIn's own re-invite lockout). Assert the withdrawal
is **capped**: given 300 leads past their withdrawal age on one seat, the tick issues at most 20,
oldest first, and the rest roll to the next tick. Three hundred withdrawals in ten minutes is itself
an automation spike.

**3. The person replies to the invitation note before accepting.**
State `invite_sent`. A `message_received` arrives with `is_sender == false` in a chat whose only other
message is ours with `message_type == INVITATION`. Expected: `replied`, sending stops, the reply is
written to Attio, and **when the accept later lands m1 is not sent**. This is the case YALC misses
because it only polls replies for `DM1_Sent` and `DM2_Sent`. Also assert the negative: our own
`INVITATION` message echoed into the new chat does **not** register as a reply.

**4. The person was already a 1st-degree connection.**
Two paths, both must work. (a) Pre-flight `GET /users/{identifier}` returns
`network_distance == "FIRST_DEGREE"`. (b) We invite anyway and get `422 errors/already_connected`.
Expected in both: state jumps to `connected` with `accept_source = already_connected`, **no invitation
budget token is consumed** on path (a), no `connection_request_sent` activity row is written, and the
Attio lifecycle still opens correctly on the first outbound touch (m1) rather than on a
`connection_request_sent` that never happens. `events.py` already encodes this; the test locks it.

**5. Duplicate profile URLs across two accounts.**
(a) Two planner picks in one run resolve to the same classic `provider_id`: the second stops with
`sequence:duplicate_profile` and `Never sent`, and the ledger balances. (b) A person with a
non-terminal LinkedIn state on seat A is picked for seat B: refused, same code. Two invitations from
two seats are legal on LinkedIn and are still two touches on one human, which is what the
one-channel-per-person rule exists to prevent. (c) The same human under two Attio person records with
different profile URLs (slug changed): once `provider_id` is resolved, dedupe is on `provider_id`, not
on the URL, and the second record is refused.

**6. A step is due during quiet hours.**
m2 comes due Friday 19:30 in the seat's timezone with a window of 09:00 to 18:00 Mon to Fri. Expected:
nothing sent; `next_due_at` rolls to Monday between 09:00 and 09:45; `state` unchanged; the tick
records `sequence:window_closed` as a **stop**, not a failure, so the run report balances. Second case:
due Saturday 11:00 rolls to Monday. Third case: assert the offset is drawn per tick, so two
consecutive Mondays do not resume at the same minute.

**7. A seat is halted mid-sequence.**
A `checkpoint` error (or an `account.status.disconnected` webhook) arrives while 40 leads on that seat
are in `invite_sent`, `connected` and `m2_sent`. Expected: the seat's lane halts immediately, **zero
automatic retries**, a human is paged, all 40 non-terminal leads go to `paused_seat_halted` with Attio
`outcome = Paused`, and `next_due_at` is **frozen rather than advanced**. On resume: delays are
recomputed from the **original** anchors, every step that came due during the halt is late, and the
resume day sends no more than that day's cap with the normal gap between writes. Assert the backlog
does not burst.

**8. Unipile returns a timeout on send.**
`errors/request_timeout` or HTTP 504 on m2. Expected: `m2_indeterminate`, the budget is charged, no
retry in this tick. Case (a) the verifier reads `GET /chats/{chat_id}/messages?after=...` on the next
tick and finds a message with `is_sender == true` and normalised text equal to our body: promote to
`m2_sent` with the discovered `message_id`, **exactly one message exists on LinkedIn**. Case (b) three
verifications over 30 minutes find nothing: one retry, and exactly one message exists. Case (c) the
retry also times out: `sequence:indeterminate`, human paged, no third attempt. Case (d) the process is
killed between the Unipile call and the success write: on restart the `m2_sending` row older than the
timeout is swept to `m2_indeterminate` and enters case (a).

**Two more worth writing while the harness is open.** (9) Invitation note over 300 characters: caught
at load, the campaign never goes live, `sequence:copy_invalid`. (10) `errors/limit_exceeded` on an
invite: the seat's invitations stop for the rolling window, already-connected leads keep receiving
messages (separate budget pool, per Unipile's "limits are per account, independent of the route, and
do not accumulate"), and nothing retries.

---

## (e) Open questions

1. **The `relation.new` lag has still never been measured by anyone.** Eight hours is Unipile's own
   stated ceiling with no observed p50 behind it. Instrument it from day one: store
   `relation_created_at` alongside `accept_detected_at` for the first 200 accepts and publish the
   distribution. Until then no due-step computation may depend on the webhook.
2. ~~v1 or v2?~~ **Answered (decisions.md 2026-09-18 13:43): v1.** Live probes (WPU3b) proved v2
   unreachable with our key (401 `api/invalid_credentials`); every account-in-path route on our DSN
   404s. We keep `user_email` on the invite (though its error path stays undocumented) and
   `GET /users/invite/sent`, `provider_id`, `account_id` as a query/body param never a path segment,
   `InvitationSent` not `RelationRequest`, cursor pagination on that listing (confirmed live, a string
   cursor), and the webhook method the v1 guide still documents. The state machine this section built
   is unaffected either way; only the transport and reconciler needed the rewrite (WPU3c).
3. **Unipile's pages disagree with each other on free-account invitation limits** (v2 manage-invitations
   vs v2 provider-limits, both read 2026-09-17). Our seats are paid so nothing binds, but it argues
   against ever sourcing a governor number from one page.
4. **Which 422 type comes back when the weekly invitation ceiling is reached?** Not documented.
   `errors/limit_exceeded` is the most likely; `cannot_resend_yet`, `cannot_resend_within_24hrs` and
   `already_invited_recently` are the other candidates in the same enum and mean different things.
   Capture the first real one and pin it in a fixture.
5. **Does the invite response's `usage` percentage actually populate for LinkedIn?** If it does, it is
   a first-party quota signal at 50/75/90/95 that beats every vendor-consensus number in the governor
   table. Unipile does not say which providers emit it. Log it unconditionally from the first send.
6. **Reply sentiment.** HeyReach classified for us and `events.py` has branches for
   `lead_auto_tagged_positive` / `_negative`. Unipile classifies nothing. Options: (a) leave
   `outcome = Active` on a reply, ping Slack, let the human inbox decide; (b) run our own classifier;
   (c) fire the existing `_engage` path (Attio task plus Slack) on every reply. **Recommendation (a)
   plus the Slack ping**, on the same evidence the prior-art file used to defer the inbox: we are two
   people.
7. **Outcome vocabulary for unreachables.** Overload `Never sent` plus `step_reached` (recommended, no
   schema change, reversible), or add an `Unreachable` option to the enrollment `outcome` select
   (cleaner reporting, and a select option is one-way). Luka's call.
8. **Should `linkedin_activities` gain a `provider_event_id` text field?** Today dedupe is content-based
   with an `event_type` plus `occurred_at` fallback, because the fixed schema has nowhere to put a
   provider id. Unipile gives us `message_id` and `invitation_id`, which would make dedupe exact. The
   create-only `schema apply` script already exists.
9. **Does the invitation note get a hook?** Today it is a fixed one-liner per campaign and only m1
   carries `{{outreach_hook}}`. Confirm the pre-flight hook gate covers the note too, or explicitly
   exempt it.
10. **Message 1 lands directly under the note in the same thread** for the four `note` campaigns, since
    LinkedIn keeps one 1-to-1 chat per person. Does the m1 copy read right immediately below the note
    it repeats context from? A copy question for Luka, not an engineering one.
11. **The 7-day accept window and the 21-day withdrawal age leave a 14-day gap** in which the lead is
    neither being messaged nor withdrawn. That gap is what buys the late accept in edge case 1.
    Confirm it is intended, or collapse the two numbers.
12. **Profile view as a warm step**: no evidence either way in the entire corpus. If we want to know,
    it is a cheap A/B because the fetch already happens.
13. **Our 40 invitations per seat per day does not survive the move**, per the prior-art file's governor
    table. Not this document's decision, but the sequence engine should read its cap from the governor
    rather than hard-code one, so the number can change without a code change.
