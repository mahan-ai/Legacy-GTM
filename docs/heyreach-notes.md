# HeyReach ↔ Attio — verified findings

Durable research only. The build plan lives in the task list; this is the stuff
that stays true regardless of how we build it.

## Attio cannot accept LinkedIn activity as native "Activity"

Verified three independent ways:

1. **Live API spec** — the only writable timeline entities are meetings, notes,
   and tasks. Interaction values (`last_email_interaction` etc.) are explicitly
   system-generated, no write API.
2. **Tested it** — created a meeting-as-activity on a real record. It renders as
   *"A user attended a meeting"*, which is wrong for a LinkedIn message, and there
   is **no DELETE endpoint for meetings** (manual UI cleanup only).
3. **Every vendor says so** — the Neon Deer marketplace app's FAQ states it
   verbatim: *"Attio does not currently allow third-party apps to write to the
   native activity stream."* OutboundSync, Groovin, and Kondo all use
   records/fields/notes instead.

**Consequence:** LinkedIn activity lives in the `linkedin_activities` custom
object, surfaced as a tab on Person and Company. Built and verified with a real
thread (Victor Valenzuela, 5 messages).

## Webhook events

12 types: `connection_request_sent`, `connection_request_accepted`,
`message_sent`, `message_reply_received`, `every_message_reply_received`,
`inmail_sent`, `inmail_reply_received`, `follow_sent`, `liked_post`,
`viewed_profile`, `campaign_completed`, `lead_tag_updated`, plus auto-tag
variants (`lead_auto_tagged_positive` / `negative` / `generic`).

**Enable `every_message_reply_received`, not the first-reply variants.** Running
both produces duplicate activity rows for the same message.

**HeyReach auto-tags reply sentiment.** That's where positive/negative status
comes from — no AI layer needed on our side. Victor was auto-tagged "Not
interested" correctly.

**Replies outside campaigns** only fire if "track & import all conversations" is
enabled in HeyReach.

## Payload shape

```
event_type, correlation_id, timestamp,
sender{ profile_url, full_name },
lead{ profile_url, full_name, email_address?, company_name, position },
campaign{ id, name },
recent_messages[{ message, creation_time, is_reply }],
tags / auto_tag
```

**Only the latest message is included.** Full threads need
`POST /inbox/GetChatroom` with `linkedInAccountId` + `conversationId`.

`correlation_id` is the natural dedupe key.

## API notes

- Base `https://api.heyreach.io/api/public`, header `X-API-KEY` (not Bearer).
- **300 req/min, org-wide** — shared across every integration on the account.
- Conversations come back from `POST /inbox/GetConversationsV2` with messages
  inline; the separately-documented `GetChatroom` path 404s on some shapes, so
  prefer the inline `messages` array.
- Live workspace: 1 sender account (Luka Erić, id 210622), 2 campaigns —
  "Solar Outreach | LinkedIn | MJ" (running) and a draft.

## Attio plan dependency

Custom objects require **Pro**. Already true before this work — the existing
schema is 7 objects, over the Plus cap of 5.
