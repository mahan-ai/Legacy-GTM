# Unipile webhook fixture corpus

Ground truth: `context/process/12-linkedin-engine-prd.md` §3.5, §6.3, §6.5, §10.2 WPU6;
`context/research/linkedin-engine/05-accept-and-reply-detection.md` §3, §5.3, §5.4, §6.5;
`context/research/linkedin-engine/08-convex-runtime.md` §3, §9.3.

## The rule the whole directory exists to enforce

**Each `.json` file's bytes are the wire body.** `http.test.ts` imports every fixture with
vite's `?raw` suffix (`import relationNew from "./relation_new.json?raw"`), which reads the
file's own source as a string with no parsing — no `JSON.parse`, no re-serialisation. That
string is signed and posted exactly as written: two-space indent, trailing newline, byte for
byte. This is deliberate, not incidental formatting. Unipile's v2 signature is computed over
the *raw request body*, and `JSON.parse` followed by `JSON.stringify` does not reproduce the
original bytes (whitespace and key order are not preserved). A fixture that got minified or
re-saved by a formatter would silently stop matching any signature computed over it, and the
one test that exists specifically to catch that failure mode (`http.test.ts`'s
"re-serialised body returns 401") works by deliberately constructing the mismatch: sign
`JSON.stringify(JSON.parse(raw))` and POST the original `raw`. **Never run a formatter,
linter, or "clean up JSON" pass over this directory** — it will not change what the file
means, but it can silently make a fixture stop matching the signature a test computed over
its previous bytes.

## The v2 Event Object envelope

Every event type shares one envelope, confirmed live against `developer.unipile.com` on
2026-09-17 (note 05 §3):

| Field | Type | Notes |
|---|---|---|
| `id` | string | The event id. **This is the dedupe key** (`webhookReceipts.eventId`), not `event_id` — see the pin below |
| `created_at` | number | Unix seconds. Not asserted anywhere in these tests; present for shape completeness |
| `account_id` | string | The Unipile account (seat) the event belongs to. Joined against `seats.unipileAccountId` |
| `account_provider` | string | e.g. `"LINKEDIN"` |
| `account_name` | string | The seat's label, as configured in Unipile |
| `application_id` | string | Unipile's own app id |
| `application_production` | boolean | Whether the triggering app is live or sandboxed |
| `type` | string | The event type, e.g. `"relation.new"`, `"message.new"`. **Not** `event` — see the pin below |
| `payload` | object | Shape depends on `type`. For `relation.new`, a `UserRelation`. For `message.new`, a `Message` |

## The signing recipe

Header: `unipile-signature: t=<unix>,v0=<hex>`

- `t` — the sender's unix-seconds timestamp, as a decimal string.
- `v0` — lowercase hex HMAC-SHA256, computed over the string `` `${t}.${rawBytes}` `` (the
  literal timestamp string, a literal `.`, then the exact request body bytes — not a
  re-parsed or re-serialised form of it), keyed with the per-endpoint webhook secret.
- **Age window: 300 seconds**, checked both directions (a timestamp more than 300 seconds in
  the past *or* the future is rejected). Verification must run against the raw bytes *before*
  `JSON.parse` — Unipile's own warning: whitespace changes, key reordering, or
  re-serialising before verifying will break the signature.

`http.test.ts` reimplements this recipe independently (its own `sign()` helper, built on
`crypto.subtle`, not a call into `http.ts`'s `hmacSha256Hex`) so the test is a genuine check
of the production code's behavior rather than a tautology against its own implementation.

## The four subscribed event families

Per PRD §3.5 and §10.2 WPU6, the engine subscribes to exactly these families:

1. **`relation.new`** — exemplified by `relation_new.json`. Treated as an accelerator only:
   receiving it schedules the profile-fetch confirmation (today, `poll.run`; PRD §6.3), and
   never writes state directly, because the webhook is Unipile's own poll re-surfaced, not a
   live LinkedIn event (up to an 8-hour documented lag, note 05 §1.4).
2. **`message.new`** — exemplified by `message_new_outbound_unmatched.json`,
   `message_new_invitation_echo.json`, `message_new_inbound_reply.json`,
   `message_new_outbound_ours.json`, `message_new_v1_aliases.json` and
   `message_new_no_message_type.json`. Safe to trust directly and written straight to the
   `messages` table, because it is delivered as the message is upserted server-side, not a
   delayed poll.
3. **`account.status.*`** (`disconnected`, `errored`, `running`, `degraded`, `partial`,
   `paused`) — `disconnected`, `errored` and `running` are exemplified by
   `account_status_disconnected.json`, `account_status_errored_proxy.json` and
   `account_status_running.json`; the envelope shape is identical to the two families above,
   only `type` and `payload` differ (`payload` is `{ reason }` for `errored`, otherwise
   typically empty). `events.ts` mirrors `unipileStatus` and, on `disconnected`/`errored`,
   pauses the seat through `control.seatPause`. A webhook never resumes and never clears a
   pause set earlier (`account_status_running.json`'s own test).
4. **`account.locked`** / **`account.unlocked`** — exemplified by `account_locked.json` and
   `account_unlocked.json`. `events.ts` mirrors `seats.isLocked` only; it never clears a kill
   switch, which stays a named human's action through `control.ts` (`account_unlocked.json`'s
   own test asserts a prior pause survives it).

## The Unipile event-type enum was last re-read: 2026-09-17

Source: `event-types-1` / `createWebhookEndpoint`'s request schema (note 08 §3), **39
values**, and the reference page says outright that the list is **explicitly versioned and
growing** (*"We may add more types at any time"*). **Re-read `event-types-1` and
`createWebhookEndpoint` before the real subscription is actually created** — do not wire a
`POST /webhooks` call against the list frozen here without checking it is still current.

## The fixtures

| File | Event `type` | Used by | Why it exists |
|---|---|---|---|
| `relation_new.json` | `relation.new` | Transport tests (A), dedupe/deferral (B), no-re-trigger (C), the exception path (D) | The accelerator-only event: proves dedupe sits in front of the `poll.run` schedule, not just the receipt insert |
| `message_new_outbound_unmatched.json` | `message.new` | F4 ordering, both directions (E) | `is_sender: true`, `message_type: "MESSAGE"`, a message id the enrollment does not yet carry on `m1MessageId`. Delivered against two different pre-seeded states to prove both race orderings resolve correctly: webhook-before-record leaves it `"unresolved"` (never a premature human takeover — F4), record-before-webhook (enrollment's `m1MessageId` already matches) resolves it `"ours"` |
| `message_new_invitation_echo.json` | `message.new` | The invitation echo (F) | `is_sender: true`, `message_type: "INVITATION"` — our own connection note echoed into the new chat. PRD §6.7's mandatory negative: this must read as `source: "ours"` and must never satisfy the reply predicate (`is_sender: false` and `message_type` in `{MESSAGE, INMAIL_REPLY}`) |
| `envelope_alias_event_id.json` | (invalid — see below) | The envelope-alias pin (H) | Carries `event_id` / `event` instead of `id` / `type` — the shape research note 08 §9.3's own sketch assumed before note 05 §3's live re-read corrected it. Signed correctly; must return 400. If Unipile's real envelope ever disagreed with note 05 §3 in this exact way, this test names the mismatch instead of silently mis-deduping every event on the wrong field |
| `message_new_inbound_reply.json` | `message.new` | Source inbound, and the three-delivery dedupe test on `message.new` (I) | `is_sender: false`, `message_type: "MESSAGE"`, `sender_id: "ACoAAA-provider-1"` — a genuine reply. Also driven through the same three-delivery dedupe law B proves for `relation.new`, to show the law holds on the other subscribed family too |
| `message_new_outbound_ours.json` | `message.new` | Record-before-webhook resolves `"ours"` (J) | `is_sender: true`, payload id `"msg-m1-ours"`, delivered against an enrollment pre-seeded with `m1MessageId === "msg-m1-ours"` — the dedicated fixture the unit spec names for this law, distinct from reusing `message_new_outbound_unmatched.json`'s bytes under a different seed |
| `message_new_v1_aliases.json` | `message.new` (v1 spelling) | The alias narrowing and `is_sender` fallback (K) | `message_id`/`chat_id`/`message`/`sender.attendee_provider_id`/`account_info.user_id`, no boolean `is_sender` at all — proves the documented v1 fallback (`account_info.user_id === sender.attendee_provider_id`) computes `is_sender` correctly |
| `message_new_no_message_type.json` | `message.new` | `messageType` stored `"UNKNOWN"`, never an invitation echo (L) | A v2 `Message` with no `message_type` field at all (note 05 §2.2 does not list it among the required fields) — `is_sender: true` alone must never satisfy the `INVITATION`-echo branch |
| `account_status_disconnected.json` | `account.status.disconnected` | `unipileStatus` mirrored and `internal.control.seatPause` called (M) | Empty payload; the pause path's plain case |
| `account_status_errored_proxy.json` | `account.status.errored` | The same pause path, with the reason preserved in the receipt's raw (N) | `payload: { reason: "proxy" }` |
| `account_status_running.json` | `account.status.running` | The hard rule: a webhook mirrors the status and never clears a pause set earlier (O) | Empty payload, delivered against a seat pre-paused by an earlier `errored` event |
| `account_locked.json` | `account.locked` | `isLocked = true` with no pause (P) | The governor's own `govern:seat_locked` is the stop, not a webhook-driven pause; asserts no `control` row is written |
| `account_unlocked.json` | `account.unlocked` | `isLocked = false`, asserted NOT to be a kill-switch clear (Q) | Delivered against a seat already paused by a human; the pause must survive |
| `unknown_account.json` | `relation.new` | `events:unknown_account`, receipt kept, nothing else written (R) | `account_id: "acc-nobody"`, matching no seeded seat — otherwise a fully valid, signable envelope |
| `unhandled_type.json` | `message.reaction.new` | `outcome: "ignored_unhandled_type"`, counted PASSED, no stop, no write (S) | A real member of the 39-value v2 enum this engine does not subscribe to |
| `malformed_envelope.json` | `relation.new` | The 400 with nothing written (T) | Valid JSON, a valid object, but no `id` field at all |
| `not_json.txt` | n/a | The 400 from the `JSON.parse` catch (U) | Plain text, not JSON, signed over its own bytes exactly like every other fixture |
| `oversize_body.json` | n/a | The pre-crypto 400 (V) | A body over `MAX_RAW_BYTES` (128 KiB); the size gate runs before any crypto, so this fixture is never actually parsed |

Every fixture's `account_id` is `"acc-1"` (except `unknown_account.json`, which is `"acc-nobody"`
by design), matching the one seat `http.test.ts` seeds (`unipileAccountId: "acc-1"`) across every
test in the file.

Malformed bodies used elsewhere in `http.test.ts` (headers with the wrong shape, an envelope
missing `type` / `account_id` specifically, a body over `MAX_RAW_BYTES` built inline) are
constructed inline in the test file rather than stored here when they are only probes at the
boundary of the validation logic rather than a named fixture in this corpus; a mutated copy of
`relation_new.json` (field deleted, then `JSON.stringify`d) is deliberately *not* saved as a
sibling fixture, since re-serialising it would violate the one rule this directory exists to
enforce.
