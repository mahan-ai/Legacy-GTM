# Unipile webhook fixture corpus

Ground truth: `context/process/12-linkedin-engine-prd.md` §3.5, §6.3, §6.5, §10.2 WPU6;
`context/research/linkedin-engine/05-accept-and-reply-detection.md` §2.1-2.3, §3, §5.3, §5.4, §6.5;
`context/research/linkedin-engine/08-convex-runtime.md` §3, §9.3;
`context/process/decisions.md` 2026-09-18 14:20 "Wire contract is Unipile v1" (WPU3c U4).

## The rule the whole directory exists to enforce

**Each `.json` file's bytes are the wire body.** `http.test.ts` imports every fixture with
vite's `?raw` suffix (`import relationNew from "./relation_new.json?raw"`), which reads the
file's own source as a string with no parsing — no `JSON.parse`, no re-serialisation. That
string is posted exactly as written: two-space indent, trailing newline, byte for byte.

This is no longer about matching a signature over raw bytes — v1 deliveries carry none (see
"The authentication recipe" below). It is about two other things that still depend on the
bytes staying stable: (1) `id` is the dedupe key `webhookReceipts.eventId` is keyed on, and
(2) the stored `raw` column must stay byte-stable across reruns so a re-delivered fixture
actually dedupes against itself instead of silently minting a second receipt because the
bytes drifted. **Never run a formatter, linter, or "clean up JSON" pass over this
directory** — it will not change what the file means, but it can silently make a fixture's
bytes stop matching a previous run's stored `raw`.

## UNPINNED: the v1 delivery envelope

Every fixture in this directory is **inferred**, not pinned. Unipile's v1 reference
documents the `POST /webhooks` *registration* request (`createWebhook`, including the
`headers: [{key, value}]` array our auth relies on) in full, but it documents **no delivery
body for any v1 event, anywhere** — there is no page describing what actually arrives on the
wire. Independently, WPU3b's live run 30 found **zero registered webhooks** on our tenant
(`tools/linkedin/fixtures/unipile/real/webhooks_list.json`, `items: []`): nothing has ever
been observed. So every fixture here is built from the v2 Event Object (note 05 §3) as the
closest documented analogue, not from a real v1 delivery.

This package (WPU3c) deliberately does **not** re-cut the envelope parser or the event-type
switch in `http.ts`/`events.ts` on a guess. `parseEnvelope` has **no** v1-alias fallbacks —
it requires exactly `body.id`/`body.type`/`body.account_id` and returns `null` for anything
else, including v1's own `event_id`/`event` spelling — and the event-type strings matched in
`events.ts` are left exactly as they were, unrecut. The gap
is recorded as this package's own stop, `wpu3c:unpinned_shape` — refusing to infer, not
covering the gap with an inference. **The first real v1 delivery must be pinned into
`fixtures/unipile/real/` and the envelope/vocabulary re-cut against it before any fixture in
this directory is trusted as more than inferred.**

## The v1 source/events table (assumed shape, not confirmed live)

The table below is the **v1** analogue of what the fixtures in this directory assume — kept
as the *assumed* shape per the previous section, not a confirmed live read. Source: note 05
§2.1-2.3, §3 (the v1 webhook guide, `docs/webhooks-2` and its siblings).

| v1 source (webhook type) | v1 event name(s) | v2 spelling these fixtures use instead |
|---|---|---|
| `users` | `new_relation` | `relation.new` |
| `messaging` | `message_received` (also `message_reaction`, `message_read`, `message_edited`, …) | `message.new` |
| `account_status` | `ok`, `error`, `credentials`, `stopped`, `connecting`, `permissions`, `reconnected`, `deleted`, `creation_success`, `creation_fail`, `sync_success` | `account.status.*` |

None of `events.ts`'s matched strings (`relation.new`, `message.new`, `account.status.*`,
`account.locked`/`account.unlocked`) are v1 spellings — every one of them is v2. A v1
delivery may use none of them. This table exists so a later reader does not assume otherwise;
it does not change what `http.ts` or `events.ts` do (see "UNPINNED" above).

The *assumed* per-event envelope these fixtures encode, carried over unchanged from the v2
Event Object (note 05 §3) since no v1 delivery body exists to re-cut it against:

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

## The authentication recipe

Header: `x-nairon-webhook-secret: <UNIPILE_WEBHOOK_SECRET>`

- v1 deliveries carry no HMAC signature and no per-delivery timestamp anywhere in the wire
  format — the v1 webhook reference documents no signature or secret field on a delivery at
  all. What v1 does offer is `headers`, an optional array of `{key, value}` pairs on
  `POST /webhooks` that Unipile attaches to every delivery it makes to an endpoint.
- `createWebhook` is BUILT to set exactly one such header when called:
  `headers: [{key: "x-nairon-webhook-secret", value: <UNIPILE_WEBHOOK_SECRET>}]`. `http.ts`
  reads that same header name (`WEBHOOK_SECRET_HEADER`) off every delivery and compares it,
  constant-time, against `env.UNIPILE_WEBHOOK_SECRET`. The header name and the registered
  value are a matched pair — change one without the other and every delivery starts
  401-ing. **Nothing calls `createWebhook` in production yet** — grep finds no call site
  outside `unipile.test.ts`. No file that could hold a one-time registration/deploy call is
  in this unit's allowed file list, so this is recorded as an open gap, not fixed here: until
  something registers the webhook against the real tenant, no subscription carries this
  header and every real delivery 401s at `http.ts`.
- **No timestamp, no HMAC, no age window.** There is nothing to bind a replay window to (no
  per-delivery timestamp exists in v1), and none is needed: dedupe on
  `webhookReceipts.eventId` already makes a replayed delivery a no-op, and the poll-first
  rule (invariant I16) means a webhook can only ever accelerate state the poll would reach
  anyway.
- A missing, empty, or non-matching header is a 401 and nothing is written.

`http.test.ts` posts every fixture in this directory with a header set independently of
`http.ts`'s own comparison (a literal expected string, not a call into `constantTimeEqual`),
so the test is a genuine check of the production code's behavior rather than a tautology
against its own implementation.

## The four subscribed event families

Per PRD §3.5 and §10.2 WPU6, the engine subscribes to exactly these families (spelled here in
the v2 form the fixtures use — see "UNPINNED" above for why):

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
`POST /webhooks` call against the list frozen here without checking it is still current. This
enum is itself v2 — see "UNPINNED" above; the v1 catalogue (note 05 §3) is a different,
smaller list documented on the v1 webhook guide.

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
| `not_json.txt` | n/a | The 400 from the `JSON.parse` catch (U) | Plain text, not JSON |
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
