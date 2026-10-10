# Accept and reply detection on Unipile: the endpoints, the webhooks, and how to reconcile them (2026-09-17)

Component research for the detection layer of a Unipile-based LinkedIn outreach engine (internal use, not
committed). Two questions sit under everything else in this file: how do we know an invitation was accepted,
and how do we know a lead replied, without trusting a single source. Every fact below carries a URL and the
date it was read, all 2026-09-17 unless stated otherwise. **"Not documented" means Unipile's own docs do not
say, not that the answer is unknowable** - most of those gaps are closed by the 48-hour test in section 6.

Read first: `unipile-reliability-2026-09-17.md` sections 2.1 to 2.3 and 4 (the v1/v2 split, the two-call
invite, the three accept-detection methods, the account/checkpoint model) and
`unipile-prior-art-2026-09-17.md` section (e) (the governor table, including the 4-hour relations poll
cooldown and the "poll, do not trust the webhook" consensus). This file does not repeat those findings, it
adds the endpoint-level detail neither file went into: exact parameters, exact payload shapes, and the join
keys that connect an invitation to a relation to a chat.

**Superseded, 2026-09-18 (`context/process/decisions.md` 13:43, 14:23).** This file was written against
Unipile v2. Live probes (WPU3b, runs 2026-09-18-wpu3b-30 and -32) proved we cannot reach v2 at all — our
key gets `401 api/invalid_credentials` there — and are, and always were, a **v1 tenant**
(`UNIPILE_DSN + /api/v1`, `X-API-KEY` header, `account_id` as a query param on GET/DELETE and a body field
on POST). Each `§1.x`/`§2.x` heading below is marked **(v2 — not ours)** where it described the
unreachable API; a **"Confirmed live, v1"** callout immediately under it gives the real v1 shape, sourced
from the 25 sanitised fixtures in `tools/linkedin/fixtures/unipile/real/`. The v1 items in every list below
are **flat** — there is no nested `user` object on a v1 `UserRelation`, `InvitationSent` or webhook payload,
unlike the v2 shapes this file originally documented. The poll-cadence and detection-lag analysis (§5, §6)
was written from the vendor-documented behavioural rules, which apply to v1 as stated, and stands unchanged.

---

## 1. Accept detection: every endpoint and webhook

### 1.1 List relations - `GET /v2/{account_id}/users/{user_id}/relations` (v2 - not ours)

**Confirmed live, v1 (2026-09-18, run 30, fixture `relations_page.json`):**
`GET /api/v1/users/relations?account_id&limit&cursor` answers `{object: "UserRelationsList", items,
cursor}`. Every item is a **flat** `UserRelation` -- `connection_urn`, `created_at` (a number),
`first_name`, `last_name`, `member_id`, `member_urn`, `headline`, `public_identifier`,
`public_profile_url`, `profile_picture_url` -- there is no nested `user` object. `member_urn` is
present (Q14 answered). `cursor` is a non-null string on this page (contract diff against WPU3's
inferred fixture, run 30: blocker, `body.cursor` was assumed `NoneType`).

Source: https://developer.unipile.com/v2.0/reference/getuserrelations,
https://developer.unipile.com/v2.0/docs/linkedin-fetch-users-profiles. Read 2026-09-17.

- Use `user_id = me` to list the seat's own relations.
- Parameters: `search` (filter by name), `offset`, `cursor`, `limit` (default 20).
- **Pagination uses `cursor` exclusively for this method** - the v2 guide states it in a callout, despite
  `offset` appearing in the parameter schema. Use `next_cursor` from the previous page.
- Response `data[]` is a `UserRelation`: `id` (provider-internal relation id), `created_at`, and a nested
  `user` object (`id` = provider internal id, `type`, `public_identifier`, `display_name`, `first_name`,
  `last_name`, `profile_url`).
- The v1 equivalent, `GET /v1/users/relations` (`developer.unipile.com/reference/userscontroller_getrelations`),
  returns the same shape under `UserRelationsList` / `UserRelation`, and additionally exposes `member_id`,
  `member_urn`, `connection_urn` and `profile_picture_url` on each item (per the schema fragment surfaced at
  `cdn.jsdelivr.net/npm/relay-code-pi@0.6.0/skills/unipile-api/users/list-all-relations.md`, mirroring the v1
  reference page). v2's `UserRelation` does not expose `member_urn` in the reference response shown, but
  this is now moot: v2 is unreachable with our key, and the "Confirmed live, v1" callout above already
  settles Q14 on the version we actually run -- `member_urn` is present.
- **Rate advice, "4 calls per hour":** https://developer.unipile.com/v2.0/docs/provider-limits-and-restrictions
  (updatedAt 2026-08-05): *"batches of 500, with a limit on the number of calls per hour, for example, a
  maximum of 4 calls per hour, depending on the account. This may result in disconnection for some
  accounts."* The v1 limits page (updatedAt 2026-08-28) states the same constraint as a behavioural rule
  rather than a number: *"we do not recommend polling every hour or at fixed times... retrieving the first
  page only a few times a day with randomly spaced intervals of several hours."*
- **No `status` field on the response.** A `UserRelation` is a confirmed, bidirectional connection. There is
  no partial or pending state here - pending sits only in the relation-requests list (1.2).

### 1.2 List sent invitations - `GET /v2/{account_id}/users/me/relation-requests?type=sent` (v2 - not ours)

**Confirmed live, v1 (2026-09-18, run 30, fixture `invitations_sent_page.json`):**
`GET /api/v1/users/invite/sent?account_id&limit&cursor` answers `{object: "InvitationList", items,
cursor}`. Every item is a **flat** `InvitationSent` -- `id`, `date`, `parsed_datetime`,
`invitation_text`, `invited_user`, `invited_user_id`, `invited_user_public_id`,
`invited_user_profile_picture_url`, `invited_user_description` -- no nested `user` object, and no
status field, matching the "pending only" behaviour this section already documents. The page
**does carry a `cursor`** (a base64 string, e.g. `eyJsaW1pdCI6MTAwLCJjdXJzb3IiOjQzfQ==`) --
PRD Q7 answered yes.

Source: https://developer.unipile.com/v2.0/reference/getrelationrequestslist,
https://developer.unipile.com/v2.0/docs/linkedin-manage-invitations. Read 2026-09-17.

- Required parameter `type`: `sent` or `received`.
- Parameters: `offset`, `cursor`, `limit` (default 20). **The v2 guide states pagination for this endpoint
  works with `offset`** - the opposite convention from the relations list (1.1), which is cursor-only.
- Response `data[]` is a `RelationRequest`: `id` (invitation id, provider-internal), `type` (`sent`/`received`),
  `created_at`, `message` (the note text, if any), and a nested `user` object with the same shape as 1.1's.
- **Does it show status changes, or do accepted ones disappear?** The endpoint's own description is
  the answer: *"Returns a list of pending relation / follow requests"* - **pending only**. There is no status
  field on the object at all. An invitation drops off this list the moment it stops being pending, whether
  because it was **accepted, rejected, ignored past LinkedIn's own expiry, or withdrawn by us**. The v1
  equivalent, `GET /v1/users/invite/sent` (`developer.unipile.com/reference/userscontroller_listalluserinvitationssent`),
  is described identically: *"Returns a list of all invitations sent that are pending."* Its `InvitationSent`
  object additionally carries `invited_user_public_id`, `date`, `parsed_datetime`, `invitation_text` and an
  `inviter` block, but still no status field.
- **Consequence:** disappearance from this list is a signal, not a confirmation, and it does not distinguish
  accept from reject from withdrawal from expiry. Unipile's own guide names this limitation directly (see
  1.4). Confirming *acceptance* specifically requires either a `relation.new` webhook/list-relations diff, or
  a profile fetch showing `network_distance: FIRST_DEGREE` (1.3).
- **`POST /v2/{account_id}/users/me/relation-requests`** (v2, not ours; `createRelationRequest`, same
  reference page) is the send call: body `user_id` (provider-internal id, required). Our v1 send is
  `POST /api/v1/users/invite`, section 1.2's callout. **No idempotency key or field is
  documented anywhere on this endpoint or its v1 equivalent** - confirmed by re-reading the full request and
  response schema; nothing resembling `Idempotency-Key` appears. Sending the same request twice is not
  documented to be deduplicated by Unipile. Not documented, would need live verification (see section 6,
  test 9).

### 1.3 Get a user profile - the `network_distance` field

**Confirmed live, v1 (2026-09-18, run 30, fixture `profile_recipient_a.json`):**
`GET /api/v1/users/{identifier}?account_id&notify` answers a `UserProfile` matching the worked
example below field-for-field, plus live-only fields `primary_locale`, `is_open_profile`,
`is_premium`, `is_influencer`, `is_creator`, `is_verified`, `websites`, `location`,
`contact_info`, `connected_at`, `profile_picture_url(_large)`, `background_picture_url`,
`pronoun`, `shared_connections_count` (41 contract diffs recorded against WPU3's inferred
fixture, run 30 -- all additive, none a blocker). `member_urn` is present (Q14 answered) and
`network_distance` reads `FIRST_DEGREE` once connected, as documented below.

Source: https://developer.unipile.com/docs/retrieving-users, https://developer.unipile.com/docs/invite-users,
https://developer.unipile.com/reference/userscontroller_getprofilebyidentifier,
https://developer.unipile.com/v2.0/reference/getuserprofile. Read 2026-09-17.

- `GET /v1/users/{identifier}` (v1, ours) or `GET /v2/{account_id}/users/{user_id}` (v2, not ours).
  `identifier`/`user_id` can be **either** the provider's internal id (`ACoAAA...`) or the provider's public
  id (the LinkedIn URL slug, e.g. `satyanadella`).
- Worked example straight from the docs (`retrieving-users`, `invite-users`):

  ```json
  {
    "object": "UserProfile",
    "provider": "LINKEDIN",
    "provider_id": "ACoAAAEkwwAB9KEc2TrQgOLEQ-vzRyZeCDyc6DQ",
    "public_identifier": "satyanadella",
    "member_urn": "19186432",
    "first_name": "Satya",
    "last_name": "Nadella",
    "headline": "Chairman and CEO at Microsoft",
    "is_relationship": false,
    "network_distance": "THIRD_DEGREE",
    "is_self": false,
    "follower_count": 11888916,
    "connections_count": 831
  }
  ```

- **`network_distance` enum, confirmed from the v1 reference schema:** `FIRST_DEGREE`, `SECOND_DEGREE`,
  `THIRD_DEGREE`, `OUT_OF_NETWORK`. `FIRST_DEGREE` is the ground truth for "this person is connected to the
  seat" - it is the strongest single-call confirmation of an accepted invitation, independent of the
  relations list or the webhook.
- Also on the object: `is_relationship` (boolean, redundant with `network_distance == FIRST_DEGREE`),
  `follower_count`, `connections_count`, `shared_connections_count`, and (Sales Navigator only) `locked` /
  `unlock_credit`.
- **`notify` query parameter** (v1 reference, default `false`): whether the profile visit is shown to the
  viewee as "X viewed your profile." Leave `false` for reconciliation fetches to avoid spending a second,
  unnecessary visible action on someone we already invited.
- This is the endpoint the two-call invite depends on (fetch profile to resolve `provider_id`, then send the
  relation request), and it is the same endpoint a reconciler would call to confirm a specific person's
  status when the relations list and the webhook disagree.

### 1.4 The `relation.new` webhook (v2 event name - not ours; v1 name below)

Source: https://developer.unipile.com/v2.0/reference/event-types-1,
https://developer.unipile.com/docs/detecting-accepted-invitations,
https://developer.unipile.com/v2.0/docs/detecting-accepted-invitations,
https://developer.unipile.com/v2.0/docs/migration-webhooks,
https://developer.unipile.com/v2.0/reference/createwebhookendpoint. Read 2026-09-17.

- **v1 event name:** `new_relation`, delivered on the `USERS` webhook type. **v2 event type:**
  `relation.new`, one of 39 selectable `trigger_events` on a Webhook Endpoint.
- **v1 payload**, quoted in full from `detecting-accepted-invitations`:

  ```json
  {
    "event": "new_relation",
    "account_id": "SDF4tGaPSPSzNe1D1xsOs",
    "account_type": "LINKEDIN",
    "webhook_name": "",
    "user_full_name": "Satya Nadella",
    "user_provider_id": "ACoAAAEkwwAB9KEc2TrQgOLEQ-vzRyZeCDyc6DQ",
    "user_public_identifier": "satyanadella",
    "user_profile_url": "https://www.linkedin.com/in/satyanadella/",
    "user_picture_url": "https://media.licdn.com/..."
  }
  ```

- **v2 payload:** per `event-types-1`, *"Payload is a User Relation object. See response of List Relations
  of a User for the object shape"* - i.e. the same `UserRelation` shape as section 1.1 (`id`, `created_at`,
  nested `user` with `id`/`public_identifier`/`display_name`). It sits inside the standard v2 Event Object
  envelope: `id` (event id), `created_at`, `account_id`, `account_provider`, `account_name`, `application_id`,
  `application_production`, `type: "relation.new"`, `payload`.
- **Documented lag: up to 8 hours.** Verbatim from the v1 guide: *"this webhook is not real-time, as
  LinkedIn does not support real-time events for this action. We poll the relation list at random intervals
  to avoid any suspicious activity. As a result, the webhook event may be triggered up to 8 hours after the
  connection is accepted."* This means `relation.new` is **not actually a push from LinkedIn** - it is
  Unipile's own backend poll of the relations list, re-surfaced to us as a webhook. We would effectively be
  paying for Unipile's polling latency either way, whether we read the list ourselves or wait for their
  webhook.
- **The v2 guide silently drops the 8-hour claim.** `v2.0/docs/detecting-accepted-invitations` describes the
  same three methods (webhook, note-carrying `message.new`, periodic list diff) but **never restates the lag
  number**, even though `relation.new` is still a listed v2 event type. Whether v2's underlying poll runs on
  a different, tighter interval is **not documented anywhere found**. This is the single largest open
  question in the file (also flagged in `unipile-reliability-2026-09-17.md` open question 3) and only the
  48-hour test (section 6, test 5) can settle it.
- **Retries in v1 vs v2:** see section 3 (shared with the reply webhook, since both use the same delivery
  infrastructure). v1: 5 retries, incremental delay, 30-second ack window, no signature
  (`developer.unipile.com/docs/webhooks-2`). v2: 2 retries at 2 and 12 seconds, 5-second ack window,
  HMAC-SHA256 signature (`developer.unipile.com/v2.0/docs/configure-a-webhook`, re-confirmed live
  2026-09-17, see section 3).
- **v1 event catalogue has "four types" of webhooks** (`docs/webhooks-2`: *"Unipile provide four types of
  Webhooks"*), of which `USERS` carries `new_relation`; the other three names were not resurfaced in this
  pass and are not needed here since v2 replaces the type-based model with per-event subscription entirely
  (`migration-webhooks`).

---

## 2. Reply detection: every endpoint and webhook

### 2.1 List chats - `GET /api/v1/chats?account_id&limit&cursor&after` (v1; v2 path not ours)

**Confirmed live, v1 (2026-09-18, run 30, fixture `chats_list.json`):** matches the inferred shape
on every checked path (`probe:shape_confirmed`). Note (`tools/linkedin/docs/unipile-v1-api-notes.md`): **`/chats`
does not validate `account_id`** -- an unknown id still 200s with an empty list, so seat presence
must be confirmed via `GET /accounts/{id}`, never inferred from an empty chats page.

Source: https://developer.unipile.com/reference/chatscontroller_listallchats,
https://developer.unipile.com/v2.0/docs/retrieve-chats-messages,
https://developer.unipile.com/v2.0/docs/linkedin-retrieve-chats-messages. Read 2026-09-17.

- Parameters (v1 reference, mirrored in v2): `unread` (bool), `cursor`, `before`/`after` (ISO 8601 UTC
  datetime filters, exclusive), `limit` (1-250, default not stated on this page), `account_type` (enum
  including `LINKEDIN`), `account_id` (comma-separated list allowed).
- Response `Chat` object fields confirmed from the v1 schema: `object: "Chat"`, `id`, `account_id`,
  `account_type`, **`provider_id`** (the chat's own provider-side id), **`attendee_provider_id`** (the other
  party's provider-internal id - this is the join key back to the relation/invitation, see section 4),
  `name`, `type` (individual/group), plus (per the v2 guides) `unread_count` and filters for archive/unread
  status.
- **Pagination note specific to LinkedIn (v2 guide, `linkedin-retrieve-chats-messages`):** *"Pagination
  method differs by product. Classic and Sales navigator use `offset`, while Recruiter uses `cursor`."* This
  is a real trap if a seat is ever moved onto Recruiter or Sales Navigator - the pacer's polling loop has to
  branch on account product, not assume one pagination style.

### 2.2 List messages in a chat - `GET /api/v1/chats/{chat_id}/messages?limit&cursor` (v1; v2 path not ours)

**Confirmed live, v1 (2026-09-18, run 30, fixture `chat_messages_page.json`):** `is_sender` is an
**int** (`0`/`1`), not a boolean (contract diff, run 30: blocker, `body.items[].is_sender` assumed
`bool`, real `int`). Items also carry `seen`, `delivered`, `edited`, `hidden`, `deleted`, `is_event`
as the same 0/1 int convention, `sender_id`, `attendee_distance`, `chat_provider_id`,
`sender_attendee_id`, `provider_id`, `message_type`, `attendee_type`, `id`, `timestamp`, `text`,
`original`, `reactions`, `attachments` -- flat, no nested objects beyond `seen_by`.

Source: https://developer.unipile.com/v2.0/reference/getmessageslist,
https://developer.unipile.com/reference/messagescontroller_listallmessages,
https://developer.unipile.com/v2.0/docs/retrieve-chats-messages. Read 2026-09-17.

- Parameters: `before`, `after` (ISO 8601 UTC, exclusive), `user_id` (filter to one sender), `offset`,
  `cursor`, `limit` (default 20). **This is the "since a cursor" mechanism**: page forward with `next_cursor`,
  or filter with `after: <last-seen-timestamp>` for a lighter poll that does not need cursor state at all.
- **Messages are returned most-recent-first**, per the endpoint description - reconciliation code that wants
  chronological order has to reverse the page or paginate deliberately.
- Response `Message` object, fields per the v2 schema: `object: "Message"`, `id`, `text`,
  `sender_id`, `chat_id`, `timestamp` (ISO 8601 UTC), `is_sender` (bool - **is the account owner the sender of
  this message**), `is_hidden`, `is_seen`, `is_delivered`, `is_deleted`, `is_edited`, `is_pinned`, `is_event`,
  `is_mentionned`, `reactions_counter`, `provider`, `attachments`, `hyperlinks`. **On the v1 route we
  actually run, `is_sender` (and `seen`/`delivered`/`edited`/`hidden`/`deleted`/`is_event`) come back as an
  int (`0`/`1`), not a bool** -- confirmed live, see the 2.2 callout above.
- **`sender_id` is the provider-internal id**, per `docs/users-overview`: *"A Provider internal ID, which is
  the ID used internally by the provider to identify the user and used in Unipile to reference attendees of
  resources. For exemple in Message object."* This means `Message.sender_id` and `Chat.attendee_provider_id`
  and `UserProfile.provider_id` and `RelationRequest.user.id` are **the same identifier space** - the join
  key across the whole detection surface (see section 4).
- The v1 equivalent, `GET /v1/messages` (`messagescontroller_listallmessages`), returns a flatter
  `MessageList`/`Message` shape with `message_id`, `provider_id`, `sender_id`, `text`, `attachments`; filters
  by `sender_id` and `account_id`; same cursor/before/after/limit parameters.

### 2.3 The `message.new` (v2, not ours) / `message_received` (v1) webhook

Source: https://developer.unipile.com/docs/new-messages-webhook,
https://developer.unipile.com/v2.0/reference/event-types-1,
https://developer.unipile.com/v2.0/docs/migration-webhooks,
https://developer.unipile.com/v2.0/docs/retrieve-chats-messages. Read 2026-09-17.

- **v1 event name:** `message_received` (also `message_reaction`, `message_read`, `message_edited`,
  `message_deleted`, `message_delivered` on the same `MESSAGING` webhook type). **v2 event type:**
  `message.new`. Fires for **both received and sent messages** in both versions - Unipile's own words on the
  v2 guide: *"You'll be notified about any received message, but also any sent messages. This can be useful
  for your application to be aware of messages sent by the account owner from other devices."*
- **v1 payload, quoted in full** from `new-messages-webhook`:

  ```json
  {
    "account_id": "dfXlh46vQYCsMbVarumWlg",
    "account_type": "LINKEDIN",
    "account_info": {
      "type": "LINKEDIN",
      "feature": "classic",
      "user_id": "ACoAAAcDMMQBODyLwZrRcgYhrkCafURGqva0U4E"
    },
    "event": "message_received",
    "chat_id": "R8J-xM9WX7eoHLp6gSVtWQ",
    "timestamp": "2023-09-24T13:49:07.965Z",
    "webhook_name": "Webhook demo",
    "message_id": "ykmhfXlRW0W_cqReJYrfBw",
    "message": "Hello World !",
    "sender": {
      "attendee_id": "C8zaRZTlVcmfnke_Vai4Gg",
      "attendee_name": "Kim Unipile",
      "attendee_provider_id": "ACoAAAcDMMQBODyLwZrRcgYhrkCafURGqva0U4E",
      "attendee_profile_url": "https://www.linkedin.com/in/ACoAAAcDMMQBODyLwZrRcgYhrkCafURGqva0U4E/"
    },
    "attendees": [ { "attendee_id": "...", "attendee_provider_id": "...", "..." : "..." } ],
    "attachments": [ { "id": "...", "type": "img", "url": "att://...", "..." : "..." } ]
  }
  ```

  The doc's own guidance for "is this our own message": *"Sent messages are included in message_received,
  they can be sent by the connected user from another device or from API. **You can compare
  `account_info.user_id` with `sender.attendee_provider_id` to know if linked Unipile account is the sender or
  not.**"*
- **v2 payload is a `Message` object** (section 2.2's shape) inside the standard Event envelope. **The
  `is_sender` boolean is the direct v2 replacement** for the v1 comparison trick - no manual id comparison
  needed. Unipile's own migration note: *"Reduced Event Payload: Event payloads are now lighter. For
  instance, in v1, a `message_read` event included the full message and parent chat objects. In v2, only
  their IDs are included."* This applies to `message.new` too where relevant - fetch the full object via
  section 2.2 if the payload is thin.
- **Chat id and text are both present directly on the payload** in both versions - `chat_id`/`message`
  (v1) and `chat_id`/`text` (v2, on the Message object). No follow-up call is required just to read what was
  said.

### 2.4 Read receipts (v2 event names below; not confirmed on v1, see open question)

Source: https://developer.unipile.com/v2.0/reference/event-types-1,
https://developer.unipile.com/v2.0/docs/mark-as-read,
https://developer.unipile.com/v2.0/docs/linkedin-handle-read-status,
https://developer.unipile.com/docs/message-payload. Read 2026-09-17.

- **v1 event:** `message_read`, full message + chat objects included (per the v1/v2 migration note).
  **v2 event:** `message.receipt.read`, payload reduced to: `chat_id`, `message_id`, `user_id` (who read it),
  `timestamp`.
- v1 also exposes a `seen_by` field directly on the message payload (`docs/message-payload`): *"List of
  message read receipts. The key is the provider's user id, and the value can be a boolean telling if the
  message has been seen/read by this user, or a timestamp telling when it was seen/read."*
- **Marking messages read is a separate write call (v2, not ours)**, `POST /v2/{account_id}/chats/{chat_id}/messages/{message_id}/read`
  (`readMessage`). Not re-verified on v1 -- see open question in section 2.4's heading. It
  does not happen automatically when we read a message via the API - Unipile's own
  recommendation: *"When marking a chat as read, also mark all unread messages within it as read to maintain
  consistent, expected behavior... It's not automatically done."* Chat-level read state is a separate
  `PATCH` (Update a Chat, `read_status: true`), and it drives `unread_count`/`is_unread` on the Chat object.
- **Not available on every product.** `linkedin-handle-read-status`, verbatim: *"This functionality is not
  available on Recruiter nor Sales navigator as there are no read receipts."* Relevant only if we ever run a
  Recruiter or Sales Navigator seat.
- For our purposes read receipts are a nice-to-have (did the lead open message 2 before message 3 sends),
  not part of the accept/reply core - they are not required to detect a reply, `message.new` already gives us
  the reply's text and timestamp.

### 2.5 Detecting the lead's first reply vs our sent messages

- The mechanism is `is_sender` (v2) or the `account_info.user_id` / `sender.attendee_provider_id` comparison
  (v1), both from section 2.3. A message where `is_sender = false` (v2) or where the two ids differ (v1) is
  incoming.
- **The "first reply" is a state we own, not a field Unipile exposes.** Nothing in the API marks a message as
  "first reply in this enrollment." The reconciler has to look up the chat's `attendee_provider_id` (2.1) or
  the message's `sender_id` (2.2/2.3) against our own enrollment table, find the matching person, and check
  whether we already recorded a reply for them. Section 5.4 covers the dedupe key.

### 2.6 Replies outside the campaign - a person messaging first

- There is **no campaign object in the API** (confirmed in `unipile-reliability-2026-09-17.md` section 2.2),
  so Unipile has no concept of "a message that started a sequence" versus "a message that came out of
  nowhere." Every inbound message is just a `message.new` event on some `chat_id` with some
  `attendee_provider_id`.
- A message from someone **not in our enrollment table** (no connection request logged, no relation, no
  prior chat) is, by construction, outside anything the engine started. It still fires `message.new`
  identically to a campaign reply. **Distinguishing "in campaign" from "cold inbound" is entirely our own
  join** against the enrollment store, not anything Unipile signals.
- The same is true for someone who *was* in a campaign but is now writing back well after `completed` or
  `stopped` - the webhook does not know our own state machine's status, it only knows a message existed.

---

## 3. The webhook transport: ack, retries, signature, and the delivery log

**We run v1.** Everything under "v1" below is our transport; "v2" rows are kept only because they
were read as comparison points before the tenant was confirmed (decisions.md 2026-09-18 13:43).

Source: https://developer.unipile.com/docs/webhooks-2 (v1, "Updated about 1 year ago" per page footer, read
2026-09-17), https://developer.unipile.com/v2.0/docs/configure-a-webhook (re-fetched live 2026-09-17),
https://developer.unipile.com/v2.0/reference/listwebhookconversations,
https://developer.unipile.com/v2.0/reference/createwebhookendpoint. Read 2026-09-17.

- **v1: 5-second... no, 30-second ack window, 5 retries, incremental delay, no signature.** Verbatim:
  *"Make sure to reply a status code 200 in less than 30sec as a Webhook makes five retry attempts when the
  HTTP response code is not equal to 200 in less than 30sec, with an incremental time delay between each
  attempt."* Authentication is an optional shared-secret header we set ourselves (`Unipile-Auth:
  yoursecretkey`), not a cryptographic signature.
- **v2: 5-second ack window, exactly 2 retries, at 2 and 12 seconds, HMAC-SHA256 signature.** Confirmed live
  today by direct fetch of `v2.0/docs/configure-a-webhook`: the handler guidance says to return a `2xx`
  *"in less than 5 seconds, before any complex logic that could cause a timeout,"* and the retry schedule is
  stated as two attempts after the first failure, at 2 seconds and 12 seconds. Signature: header
  `unipile-signature: t=<unix_ts>,v0=<hex_hmac_sha256>`, computed over `${timestamp}.${raw_body}` with the
  per-endpoint secret, verified with a constant-time comparison; Unipile's own sample code checks a
  `maxAgeInSeconds = 300` window on the timestamp. **Verify against the raw body, before JSON parsing** -
  Unipile's own warning: whitespace changes, key reordering, or re-serializing before verifying will break
  the signature.
- **The Event Object envelope is shared across every event type** (`event-types-1`): `id` (event id),
  `created_at`, `account_id`, `account_provider`, `account_name`, `application_id`,
  `application_production`, `type`, `payload`. **`id` is the field to dedupe on** for duplicate deliveries
  (section 5.4).
- **Webhook Conversations is a v2-only endpoint, confirmed unreachable.** `GET /v2/webhooks/conversations/`
  (`listWebhookConversations`) is real and documented -- filterable by `endpoint_id` (required) and
  `event_id`, returning `http_status`, `response_body`, `first_attempt` (bool), `created_at`, `event_type`
  per delivery attempt -- but it lives on the API we cannot reach. Confirmed live: `GET /webhooks` (the
  nearest v1 route) 404s when asked for `/webhooks/conversations/` on our DSN (fixture
  `webhook_conversations_404.json`). **v1 has no webhook delivery-log endpoint of any kind**, with or
  without a resend/replay action, so we cannot query "did event X reach us and with what status" at all; a
  missed event is recovered by our own poll or not at all (invariant I16).
- **v2's full `trigger_events` enum** (from `createWebhookEndpoint`'s request schema, 39 values): the account
  lifecycle (`account.status.disconnected/running/errored/degraded/partial`, `account.locked/unlocked`,
  `account.add/reconnect/remove`, `account.initial_sync.running/failed/completed`), messaging
  (`message.new/update/delete`, `message.receipt.read/delivery`, `message.reaction.new/delete`,
  `chat.delete/update`), email (7 types), calendar (6 types), `tracking.open`, `tracking.click`, and
  `relation.new`. No `follower.new` appeared in this specific enum pull, though the reliability file's
  earlier catalogue read included it - **treat the event list as versioned and re-read
  `event-types-1`/`createWebhookEndpoint` before wiring subscriptions**, since it is explicitly stated to grow
  over time (*"We may add more types at any time"*).
- **`account.status.errored` carries a `reason` field**, one of `unipile`, `proxy`, or `provider`
  (`event-types-1`), which is the signal to distinguish "Unipile's own outage" from "our proxy failed" from
  "LinkedIn did something" - relevant to failure case 4.2.

---

## 4. Identifiers, and the join from invitation to relation to chat

Source: https://developer.unipile.com/docs/users-overview,
https://developer.unipile.com/docs/retrieving-users. Read 2026-09-17.

| Identifier | What it is | Where it appears | Stable across chat/relation/invite? |
|---|---|---|---|
| **Provider internal id** (`provider_id`, `sender_id`, `attendee_provider_id`, relation `user.id`) | LinkedIn's own internal id for the member, format `ACoAAA...` (Classic) or `ADoAAA...` (newer). *"the ID used internally by the provider to identify the user and used in Unipile to reference attendees of resources"* | `UserProfile.provider_id`, `Message.sender_id`, `Chat.attendee_provider_id`, `RelationRequest.user.id`, `UserRelation.user.id` | **Yes, within one LinkedIn product.** This is the join key. |
| **Provider public id** (`public_identifier`) | The vanity URL slug, e.g. `satyanadella` from `linkedin.com/in/satyanadella` | `UserProfile.public_identifier`, `RelationRequest.user.public_identifier` | Stable while the person keeps that vanity URL, but LinkedIn users can change it. Not safe as a long-term key. |
| **Member URN** (`member_urn`) | A legacy numeric LinkedIn member id, e.g. `19186432` | `UserProfile.member_urn` and `UserRelation.member_urn` -- **confirmed present live on v1** (run 2026-09-18-wpu3b-30, `profile_recipient_a.json`, `relations_page.json`); v2 was never confirmed and is now moot (unreachable, 401) | Numeric, provider-wide, not confirmed present on every object. |
| **Unipile id** | A separate internal Unipile id used to reference "attendees of resources" per `users-overview` | Not directly observed on the objects pulled in this research; documented as existing but not surfaced on `Message`/`Chat` in the schemas read | Not confirmed where this appears distinct from the provider id in practice. |
| **Per-product provider ids** | `users-overview`: *"Each user has a multiple fixed provider ID for Classic, Recruiter and Sales Navigator, they start differently and you need to convert it with get profile route using the right `api` parameter"* | n/a | **Not stable across products.** A seat on Classic and a seat on Recruiter see different ids for the same human. Irrelevant to us unless we ever run Recruiter/Sales Navigator. |

**The join, concretely:**

1. Finder gives us a public LinkedIn URL. `GET /users/{public_identifier}` (section 1.3) resolves it to a
   `provider_id`. This is the identity we store against the person in our enrollment table.
2. We send the invitation with that `provider_id` as `user_id` (section 1.2). The `RelationRequest` we get
   back has `user.id == provider_id`, confirming the invite is against the right person.
3. Acceptance shows up as either: a `UserRelation` in the relations list (1.1) whose `user.id == provider_id`,
   a `relation.new` webhook whose payload's `user.id` (v2) or `user_provider_id` (v1) matches, or a
   `network_distance: FIRST_DEGREE` on a profile re-fetch (1.3).
4. A chat with that person has `Chat.attendee_provider_id == provider_id` (2.1). Every message in it has
   `Message.sender_id == provider_id` when it is theirs, or the seat's own provider id when it is ours
   (confirmed same id space per `users-overview`, section 2.2).
5. **One `provider_id` is therefore the single key that threads invitation, relation, chat and message
   together**, as long as everything stays on the same LinkedIn product (Classic). No Unipile object was
   found that already pre-joins these four resources for us - the join is entirely something our own store
   has to do by keying on `provider_id`.

---

## 5. Reconciliation design

### 5.1 Sources of truth, ranked

1. **`network_distance == FIRST_DEGREE` from a direct profile fetch** is the strongest single confirmation of
   an accepted invitation - it is LinkedIn's own relationship state, read live, not a diff against a cached
   list.
2. **The relations list (1.1), diffed against our own sent-invitation record**, is the standard method and
   what open-source prior art (`YALC`) actually ships (per `unipile-prior-art-2026-09-17.md` section (b)).
3. **`relation.new` webhook** is an accelerator on top of 1 and 2, not a replacement - it is Unipile's own
   background poll re-surfaced to us, with a documented ceiling of up to 8 hours on v1 and an undocumented
   interval on v2.
4. **The sent-invitations list disappearing (1.2)** is the weakest signal alone, since disappearance does not
   distinguish accept from reject from expiry from withdrawal - use it only as a trigger to run 1 or 2 on
   that specific person, not as a source of truth by itself.
5. **`message.new` on a note-carrying invitation** is real-time and free (no extra call), but only covers the
   subset of campaigns that send a note, and still needs verification per Unipile's own caveat: a recipient
   can reply to the invitation note without accepting it, so a chat existing is not proof of a connection -
   confirm with a profile fetch (source 1) before branching the sequence.

### 5.2 Poll schedule

- **Relations poll: every 4 hours per seat, at a randomised offset, first page only unless `next_cursor`
  indicates more pending diffs to reconcile.** This satisfies both the v2 numeric ceiling (*"a maximum of 4
  calls per hour"* - four **per hour**, so a 4-hour cadence spends 1 of the available 4 calls in any given
  hour) and the v1 behavioural rule (*"only a few times a day with randomly spaced intervals of several
  hours"*, *"not at fixed times, such as 8:00 AM daily"*). Draw the offset fresh each day from a random
  distribution rather than a fixed schedule, per that same guidance and the prior-art file's governor table.
- **Sent-invitations poll: same 4-hour cadence, same call**, since it is the same rate-limited surface family
  (Users API) and the two lists are naturally read together to build the diff.
- **Chat/message poll: lighter and more frequent than the relations poll**, since messaging has its own,
  separate rate budget (100 to 150 sends/day per seat, no published read-side number found for
  `GET /chats` or `GET /chats/{id}/messages` specifically). A reasonable cadence is every 15 to 30 minutes,
  using `after: <last-seen-timestamp>` per chat rather than paging the entire inbox, and widening the
  interval automatically for chats with no activity in the last 7 days.
- **First page only, unless the cursor moved.** If the first page of relations returns nothing new
  (no unseen `user.id` inside since the last poll), stop - do not walk the full cursor chain every cycle.
  Only page deeper when the diff shows more new relations than one page can hold, which will be rare at our
  volumes.

### 5.3 Webhook as accelerator, not source of truth

- Treat `relation.new` and `message.new` purely as a **wake-up signal that shortcuts the next scheduled
  poll**, never as the only place a piece of state gets written. Concretely: on `relation.new`, immediately
  run the profile-fetch confirmation (5.1 source 1) rather than trusting the webhook payload alone, since the
  webhook's own documentation says it is Unipile's poll re-surfaced, not a live LinkedIn event.
- On `message.new`, write the message straight to our store (chat_id, sender_id, text, timestamp, is_sender)
  - this one is safe to trust directly, since it is not a delayed poll re-surfaced, it is delivered as the
  message is upserted server-side.
- **Every write path (webhook-triggered or poll-triggered) must converge on the same idempotent write**,
  keyed as below, so it does not matter which one gets there first.

### 5.4 Dedupe keys

- **Webhook delivery dedupe:** the Event Object's `id` field (section 3). Store seen event ids for at least
  the retry window (v2: 14 seconds is the whole retry ladder, but keep a day's worth for safety against
  redeliveries after our own downtime) and drop duplicates on receipt.
- **Accept dedupe:** `provider_id` of the person, unique within our enrollment table. A `relation.new`
  webhook, a relations-list diff, and a profile-fetch confirmation for the same person must all resolve to
  one `accepted_at` write, not three.
- **Message dedupe:** `Message.id` (v2) / `message_id` (v1), unique within a chat. The poll and the webhook
  will both eventually see the same message; the message id, not the (chat_id, timestamp) pair, is the safe
  key, since two messages can share a timestamp at second-level ISO precision.
- **Our own sent-message dedupe:** none is provided by Unipile (`no idempotency key... anywhere,` confirmed
  again in section 1.2). This has to be an outbox pattern on our side: write "sending" before the call,
  confirm "sent" with the returned `message_id`/relation-request `id` after, mark "indeterminate" on a
  timeout and verify against the read-side (2.2/1.2) before ever retrying. This is exactly the failure a
  public operator hit and described in the prior-art file's practitioner section (*"the sender wrote 'sent'
  to the row only after the message went out... crash in between... I watched it double-message someone"*).

### 5.5 Measuring accept lag and webhook loss, from day one

- **Log, per event, both a `webhook_seen_at` and a `poll_confirmed_at` timestamp**, even when they agree.
  `accept_lag = poll_confirmed_at (or the earlier of the two) - invitation_sent_at`. Over the first week this
  is the only way to get a real p50/p95 for `relation.new` lag, which nobody in the public record has ever
  published (open question, both prior files).
- **Webhook loss rate = (accepts confirmed only by poll) / (all accepts confirmed).** An accept that the poll
  finds but no `relation.new` ever arrived for, within a generous window (say, 24 hours past the poll's own
  confirmation), is a lost or absent webhook. **Cannot be cross-checked against a delivery log on v1** --
  `GET /webhooks/conversations/?event_id=...` is v2-only and confirmed 404 on our DSN (section 3) -- so
  "Unipile never sent it" and "Unipile sent it and our endpoint failed to ack it" are indistinguishable from
  our side; the poll being the source of truth (invariant I16) is what makes that gap survivable.
- **Log every webhook delivery attempt we receive, successful or not**, with its `event.id`, `type`,
  `account_id`, our own processing outcome, and processing latency. This is the dataset that answers "is our
  v1 ack window actually enough for us" before it becomes an outage.

### 5.6 Webhook before the poll, or after

- **Webhook arrives first (the common case for messages, the possible case for relations on a good day):**
  write the confirmed state immediately using the dedupe keys above. The next poll cycle will see the same
  state and no-op, since the write is idempotent on `provider_id` (accepts) or `message_id` (messages).
- **Poll arrives first (expected for the up-to-8-hour relation case):** write the confirmed state from the
  poll. When the webhook eventually arrives, it is a no-op against the same idempotent key, but it is still
  worth recording `webhook_seen_at` on the existing row rather than discarding the event, purely for the lag
  measurement in 5.5.
- **Neither arrives within a person's expected window:** this is an accept-check failure, not a reconciler
  bug. Our existing 7-day `ACCEPT_CHECK_DAYS` design (noted in `unipile-reliability-2026-09-17.md` section
  2.3) already tolerates the up-to-8-hour lag; a person still pending relation after that full window is
  either genuinely not yet accepted, or stuck behind a checkpoint/restriction on the seat (check
  `account.status.*` first, section 3) before assuming it's a lost signal.

---

## 6. Failure cases

### 6.1 Webhook endpoint down for 2 hours

- v1's 30-second ack window with 5 retries and v2's 5-second window with 2 retries at 2s/12s (section 3) mean
  **every single event delivered during that outage is permanently lost from Unipile's side** - there is no
  documented dead-letter queue, retry-after-recovery mechanism, or resend endpoint (confirmed absent in
  section 3). The only recovery path is the poll: the next scheduled relations poll (up to 4 hours later) and
  the next chat poll (up to 30 minutes later, per 5.2) will independently pick up whatever happened during
  the outage, because the poll never depended on the webhook in the first place (section 5.3's whole point).
- Action item: alert on `account.status.*` and on a rising gap between `now()` and the last successfully
  processed webhook event's `created_at` across all subscriptions, so a dead endpoint is caught by monitoring
  rather than by a customer noticing a missed reply.

### 6.2 Unipile shard outage (a named `API-nn` server down, per the v1 architecture in
`unipile-reliability-2026-09-17.md` section 2.4)

- On v1 this is a **single-tenant failure** - only accounts pinned to that server are affected, and it can
  run for hours (the file's incident table shows RAID resyncs and disk failures lasting 1 to 5 hours). On v2
  it is a shared `api.unipile.com` host, so an outage there is broader but (per the same file's uptime
  numbers) rarer.
- `account.status.errored` with `reason: "unipile"` (section 3) is the documented signal to distinguish this
  from a proxy or provider-side problem. On receiving it, **pause every enrollment on that seat** (Unipile's
  own instruction in `docs/fundamentals`, quoted in the reliability file: *"pause workflows that depend on an
  unavailable account... and resume them when connectivity returns"*) rather than letting the pacer keep
  trying and queuing up a burst of retries for when the shard comes back.
- The status page (`status.unipile.com`) is the independent confirmation channel - check it before assuming
  the fault is ours.

### 6.3 The human sends connection requests or messages manually from the same seat

- Unipile does not distinguish "sent by a human in the LinkedIn app" from "sent by our API call" at the
  webhook or list level - both produce an identical `RelationRequest`/`Message`/`is_sender: true` entry. The
  only place this is documented as solvable is `printing-press-library/budget.go`'s approach (per the
  prior-art file): **count against budget from Unipile's synced history**, which naturally captures
  hand-sent invitations too.
- For distinguishing a **human reply** from a scripted one (so the engine does not treat a human's own
  conversation as a campaign thread to keep automating against): the only reliable method is a **negative
  match against our own outbox**. Every message our engine sends is logged with the `message_id`/relation
  request `id` Unipile's API returns synchronously at send time (section 1.2, section 2.2). A `message.new`
  event where `is_sender: true` and the `message_id` is **not** in our own sent-log is, by elimination, a
  message the human sent directly from the LinkedIn app or dashboard, on the same seat. Treat any such
  message as a signal to **pause automation on that specific chat/person** - a human is now in the
  conversation and it should not receive a scripted follow-up next.
- This needs to be designed in from day one (package 8/9 territory in the reliability file's build costing),
  since nothing in Unipile's docs offers it as a feature.

### 6.4 A lead who connects but never opens the chat

- This is not a distinguishable state from Unipile's side beyond what's already covered: the relation
  confirms (`FIRST_DEGREE` / `UserRelation` / `relation.new`), the message we send afterward is a normal
  `Message` with `is_sender: true`, and its `is_seen`/`is_delivered` fields (section 2.2) or a
  `message.receipt.read`/`message.receipt.delivery` event (section 2.4) tell us whether **our own message**
  was opened - not whether the lead is "using" the chat generally.
- **Recruiter and Sales Navigator have no read receipts at all** (section 2.4's quoted limitation). On
  Classic, absence of a `message.receipt.read` after a reasonable window (say, matching the existing 3/7-day
  step delays already in the sequence) is the closest available signal to "connected, sent to, not opened" -
  it is not a distinct account state, it is an inference from the absence of a read receipt.

### 6.5 Duplicate webhook deliveries

- v1's 5 retries and v2's 2 retries are both designed to **fire again on anything other than a clean 2xx**,
  which by construction can double-deliver a successfully-processed event if our own 2xx response is lost in
  transit (a TCP reset, a proxy timeout) even though we did process it. Unipile's docs do not claim at-most-
  once delivery anywhere found - the retry ladder implies at-least-once, with duplicates as an accepted cost.
- **Mitigation is entirely ours**: dedupe on the Event Object's `id` (section 3, section 5.4). This has to sit
  in front of any side-effecting logic (writing an "accepted" state, triggering the next sequence step),
  not just in front of a database insert, since a duplicate `relation.new` that slips past a naive `INSERT`
  guard could still re-trigger a "send message 1" action if the dedupe check is in the wrong layer.

---

## 7. Test list for the throwaway seat's first week

Builds directly on `unipile-reliability-2026-09-17.md` section 7 (the 48-hour test), extended for a week and
narrowed to exactly the detection questions this file could not answer from documentation alone. **Same two
hard rules apply: a throwaway account only, no real prospect ever receives a message.**

| Day | Test | What it settles |
|---|---|---|
| 1 | Send a **no-note** invitation from the throwaway seat to a second account we control. Accept it at a logged wall-clock time. | Baseline `relation.new` lag measurement starts (open question: is v2's lag anywhere near v1's documented 8-hour ceiling). |
| 1 | Send a **note-carrying** invitation to a third controlled account. Accept it, and separately have the recipient reply to the note **without** accepting. | Confirms whether `message.new` really fires immediately on accept, and reproduces Unipile's own documented trap (a reply-without-accept still creates a chat). |
| 1-7 | Repeat the no-note accept test at three different times of day, three different days. | Builds a real p50/p95 for `relation.new` lag - the single most-cited missing number in both prior files. |
| 1 | ~~Call the v2 and v1 relations endpoints and diff the fields.~~ | **Answered (run 2026-09-18-wpu3b-30):** `member_urn` is present on the real v1 response; v2 is unreachable with our key (401), so no diff is possible or needed (section 1.1's callout). |
| 2 | Send the identical relation request twice in immediate succession with the same `user_id`. | Settles whether Unipile silently dedupes at-most-once or actually sends two invitations (section 1.2, no idempotency key documented). |
| 2 | Force a `429`/`too_many_requests` by polling relations faster than 4/hour for one seat, deliberately, on the throwaway account only. | Confirms the real threshold and whether it produces a disconnection warning, as the docs claim it can. |
| 3 | Register a v1 webhook endpoint, subscribe to `relation.new` and `message.new`, then return `500` from the endpoint for 60 seconds before recovering. | Times our actual v1 retry ladder live (the v1 reference page says 30s ack / 5 retries; the 2-retry/2s+12s number is v2, not ours) -- still not run, no webhook is registered yet (WPU3c/WPU11). |
| 3 | ~~Query `GET /v2/webhooks/conversations/?endpoint_id=...` after the above test.~~ | **Not possible on v1** -- confirmed 404 (fixture `webhook_conversations_404.json`); v1 has no delivery-log endpoint, so wall-clock timing from the test above is the only evidence we get. |
| 4 | Have the human (Luka or Mahan, on a **non-production, throwaway** seat only) send a connection request manually from the LinkedIn app while the API is also live on the same account. | Confirms the 6.3 mitigation actually works: the manually-sent invite/message shows up in the same lists/webhooks, and our "not in our outbox" detection correctly flags it. |
| 4 | Send a message from the API, then reply from the *other* controlled account, and check `is_sender`, `is_seen`, `is_delivered` at each step, plus a `message.receipt.read` event after opening it. | Confirms the reply-detection fields behave as documented, end to end. |
| 5 | Withdraw a pending invitation, then immediately re-invite the same person. | Not covered by any endpoint here - checks the "3-week re-invite lockout" claim from the prior-art governor table against this specific detection surface (does the relation-request list, or a subsequent invite attempt, surface any error naming the lockout). |
| 5 | Log the throwaway account out of LinkedIn in a browser. | Confirms `account.status.disconnected` fires with the documented `reason` field, and that our pause-on-disconnect logic (6.2) actually triggers before any further sends. |
| 6-7 | Let the account sit idle with no accepts, no messages, and run the 4-hour relations poll and the 15-30 minute chat poll on schedule. | Confirms the poll cadence itself does not trip LinkedIn's own automation detection over a full week, and produces a clean webhook-loss baseline (5.5) with zero real activity as the control. |

---

## Open questions

1. **Does the 8-hour `relation.new` ceiling documented on v1 hold in practice?** v2's guide silently omits the
   number while keeping the event type, but that is not our version. Not confirmed by a live measurement yet.
   Settled only by test day 1-7 above.
2. ~~Is `member_urn` present on the v2 relations/profile response, or a v1-only field?~~ **Answered (run
   2026-09-18-wpu3b-30):** present on both the real v1 profile response and real v1 relation items (section
   1.1's, 1.3's callouts). v2 was never confirmed and is now moot -- unreachable with our key.
3. **Does sending the same relation request twice produce a documented conflict, or two invitations?** No
   idempotency key or documented dedupe behaviour was found on `createRelationRequest` in either version.
   Settled only by test day 2.
4. **What exactly is the "Unipile id" referenced in `docs/users-overview` as a third identifier**, distinct
   from the provider internal id and the provider public id? It was never observed directly on a `Message`,
   `Chat`, or `UserRelation` object in any schema pulled for this file. Possibly an internal-only concept not
   exposed on these particular resources, but not confirmed either way.
5. **Is there really no resend/replay action for a missed webhook delivery?** No corresponding `POST
   .../resend` or similar was found in the reference surface searched, on either version. On v1, the
   question is moot beyond that: there is no delivery-log endpoint at all (confirmed 404,
   `webhook_conversations_404.json`), so even measuring a loss is unavailable, let alone replaying one. If a
   resend action exists but wasn't surfaced by this pass, it would materially change the section 6.1
   recovery story (a replay call would recover exact lost events instead of relying purely on the next poll
   cycle).
6. **What happens to the sent-invitations list entry when an invitation is withdrawn by us, versus rejected
   by the recipient, versus simply expiring?** All three, per the documented behaviour, just make the entry
   disappear from the "pending" list identically. Whether any of the three states is distinguishable via a
   different endpoint (e.g. a distinct rejection signal) was not found and may not exist at all - LinkedIn
   itself does not expose rejection to inviters in its own product.
7. **Does the 4-hour, 4-calls-per-hour relations-poll guidance apply identically to `list sent invitations`
   (section 1.2), or does that endpoint have its own, undocumented ceiling?** Both sit under the same Users
   API rate-limiting umbrella, but the "4 calls per hour" example in the v2 provider-limits page is stated
   specifically for the relations list, not the relation-requests list. Treat them as sharing a budget until
   proven otherwise.
8. **Does v2's built-in GET caching (mentioned in `unipile-reliability-2026-09-17.md` section 2.1) apply to
   the relations list, the relation-requests list, or the chats/messages lists** - and if so, does a cached
   response returned during our poll window count against the "4 calls per hour" ceiling, or is it free (as
   the reliability file states caching is, generically)? Not confirmed for these specific endpoints.
