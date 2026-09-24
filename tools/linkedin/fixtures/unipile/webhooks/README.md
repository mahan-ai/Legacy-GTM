# Unipile webhook fixture corpus

Ground truth: `context/process/decisions.md` 2026-09-24 "Resume after the pause" (WPU15) and
2026-09-18 14:20 "Wire contract is Unipile v1"; `tools/linkedin/runs/2026-09-19-wpu11-webhook.json`
(the live 400 on the v1 envelope); Unipile's v1 pages, read 2026-09-24 and named per fixture below;
`context/process/12-linkedin-engine-prd.md` §3.5, §6.3, §6.5.

## The rule the whole directory exists to enforce

**Each `.json` file's bytes are the wire body.** `http.test.ts` imports every fixture with
vite's `?raw` suffix (`import v1NewRelation from "./v1_new_relation.json?raw"`), which reads the
file's own source as a string with no parsing — no `JSON.parse`, no re-serialisation. That
string is posted exactly as written and stored verbatim in `webhookReceipts.raw`. **Never run a
formatter, linter, or "clean up JSON" pass over this directory.** The dedupe key no longer
depends on the bytes (see below), but the tests assert the stored `raw` equals the file.

## What a Unipile v1 delivery looks like (WPU15)

A v1 delivery is **one flat JSON object**: no `id`, no `event_id`, no `type`, no `payload`
wrapper. The event name is `event`, the seat is `account_id`, every other field sits beside them.

| v1 source | Event(s) | Body fields | Page |
|---|---|---|---|
| `messaging` | `message_received` (processed); `message_reaction`, `message_read`, `message_edited`, `message_deleted`, `message_delivered` (ignored) | `account_id`, `account_type`, `account_info {type, feature, user_id}`, `event`, `chat_id`, `timestamp`, `webhook_name`, `message_id`, `message`, `sender {attendee_id, attendee_name, attendee_provider_id, attendee_profile_url}`, `attendees[]`, `attachments[]`, `reaction`, `reaction_sender`. **No `is_sender`, no `message_type`.** Sent messages are included in `message_received` | https://developer.unipile.com/docs/new-messages-webhook |
| `users` | `new_relation` (processed) | `event`, `account_id`, `account_type`, `webhook_name`, `user_full_name`, `user_provider_id`, `user_public_identifier`, `user_profile_url`, `user_picture_url`. May fire up to 8 hours after the accept | https://developer.unipile.com/docs/detecting-accepted-invitations |
| `account_status` | none — the body has no `event` | `{"AccountStatus": {account_id, account_type, message}}`, `message` one of OK, ERROR, STOPPED, CREDENTIALS, CONNECTING, DELETED, CREATION_SUCCESS, RECONNECTED, SYNC_SUCCESS. **Not registered, not mapped** | https://developer.unipile.com/docs/account-lifecycle |

Retry contract (https://developer.unipile.com/docs/webhooks-2): *"a Webhook makes five retry
attempts when the HTTP response code is not equal to 200 in less than 30sec"*. So every
authenticated delivery is answered **200**, including a fresh one (a 202 would buy one pointless
redelivery per event).

## How `http.ts` reads it

- **Dedupe key** (v1 has no event id): `<event>:<account_id>:<natural id>` —
  `message_received:<account_id>:<message_id>`, `new_relation:<account_id>:<user_provider_id>`.
  Built from the delivery's own fields only, so a redelivery that Unipile re-serialises still
  collides. The account id is in the key because a natural id is only unique per seat (one person
  accepting two seats is two events). Stored as `webhookReceipts.eventId`.
- **Stored `type`** is the engine's internal vocabulary: `message_received` → `message.new`,
  `new_relation` → `relation.new`. `events.ts`'s switch and `reconcile.ts`'s webhook-loss join
  read that vocabulary unchanged.
- **Answers.** Wrong or missing secret → **401**, nothing written. Authenticated → **200** with the
  body `fresh`, `duplicate`, `handler_error`, or `ignored:<reason>` where the reason is one of the
  closed `IGNORED_REASONS`: `too_large`, `unparseable`, `unrecognised_envelope` (no string
  `event`: a v2 Event Object, an AccountStatus body), `unhandled_event` (any event other than the
  two processed ones), `missing_fields` (a processed event without a usable `account_id` or
  natural id). An ignored delivery writes nothing; its reason is in the response and the log line.

## The authentication recipe

Header: `x-nairon-webhook-secret: <UNIPILE_WEBHOOK_SECRET>`, set on the registration through v1's
`headers: [{key, value}]` array and compared constant-time by `http.ts`. v1 deliveries carry no
HMAC and no per-delivery timestamp; none is needed, because dedupe makes a replay a no-op and the
poll is the source of truth (invariant I16). The one live registration is WPU11's webhook Ms7g
(source `messaging`, dev deployment, `runs/2026-09-19-wpu11-webhook.json`).

## The fixtures

**All of them are INFERRED, none is pinned.** No real v1 delivery has arrived yet; the first one
is captured into `fixtures/unipile/real/` (never written by a test or a WP that has not received
one), and these are re-checked against it. Each v1 fixture names its source page in
`_inferred_from` — our annotation, not a Unipile field; the parser ignores unknown keys, as it must
for the fields real deliveries carry and we do not read.

### v1 deliveries (WPU15)

| File | Event | Page | Proves |
|---|---|---|---|
| `v1_message_received_inbound.json` | `message_received` | new-messages-webhook | A prospect's message: key `message_received:acc-1:msg-v1-inbound-0001`; `is_sender` false via `account_info.user_id ≠ sender.attendee_provider_id`; `providerId` is the prospect; stored `unresolved` because v1 sends no `message_type`; three deliveries → one row |
| `v1_message_received_outbound.json` | `message_received` | new-messages-webhook | Our own message (`sender` = `account_info.user_id`): F4 both orderings — `unresolved` before `send.record`, `ours` once the enrollment's `m1MessageId` matches |
| `v1_message_reaction.json` | `message_reaction` | new-messages-webhook | A documented messaging event we do not process → `ignored:unhandled_event`, nothing written |
| `v1_new_relation.json` | `new_relation` | detecting-accepted-invitations | Key `new_relation:acc-1:ACoAAtestRelation0001`, type `relation.new`, `webhookSeenAt` stamped, exactly one `poll:run` however often it is redelivered |
| `v1_new_relation_unknown_account.json` | `new_relation` | detecting-accepted-invitations | `account_id: "acc-nobody"` → receipt kept, `events:unknown_account` |
| `v1_account_status_credentials.json` | (none) | account-lifecycle | A real v1 body from a source we do not register → `ignored:unrecognised_envelope`, never 400 |

### Legacy v2 Event Objects (WPU6) — a regression corpus

`relation_new.json`, `message_new_*.json`, `account_status_*.json`, `account_locked.json`,
`account_unlocked.json`, `unknown_account.json`, `unhandled_type.json`, `malformed_envelope.json`
are the `{id, type, account_id, payload}` shape the pre-WPU15 parser accepted, built from the v2
Event Object. v2 is unreachable with our key. Each is now posted once to prove it is
`ignored:unrecognised_envelope` and writes nothing. The `account.status.*` /
`account.locked|unlocked` logic they used to drive is unreachable from the wire and is proven
directly in `events.test.ts`, for the package that maps v1 AccountStatus onto it.

`envelope_alias_event_id.json` (`{event_id, event: "relation.new", account_id}`) is the shape
WPU11 measured a live 400 on; it is now `ignored:unhandled_event` (a v2 event name).

### Transport probes

| File | Proves |
|---|---|
| `not_json.txt` | Authenticated plain text → `ignored:unparseable` |
| `oversize_body.json` | Over `MAX_RAW_BYTES` (128 KiB): 401 without the secret (the secret check now runs first), `ignored:too_large` with it |

Every fixture's `account_id` is `"acc-1"` except the two unknown-account ones (`"acc-nobody"`),
matching the seat `http.test.ts` seeds. Boundary probes (a field deleted, an event renamed) are
built inline in `http.test.ts` with its `mutate` helper and never saved here, since re-serialising
a fixture would break the byte rule above.
