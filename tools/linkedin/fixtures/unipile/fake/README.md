# `fixtures/unipile/fake/` — the v1 corpus `FakeUnipile` serves

WPU3 invented 36 v2-shaped fixtures under `tools/linkedin/fixtures/unipile/`
before a live Unipile call existed. WPU3b pinned sanitised REAL v1
responses under `fixtures/unipile/real/`. This directory is the corpus that
replaces the invented set: every file here is v1-shaped, and every file
says, in its own JSON, whether it is evidence or invention. The legacy
top-level 36 stay exactly where they are and are read by nothing new —
`tools/linkedin/probe/taxonomy.py` still reads them as its own, separate
`INFERRED_DIR` regression job, and this directory does not touch or
replace that.

## The two-marker law

Every file in this directory carries a top-level `_source` field, and
`_source` is the ONLY field that decides which of the two buckets a file is
in. Nothing else in a file's shape, name, or content overrides it.

- **REAL** — `_source` is `"live-probe"` or `"live"`. Both mean the same
  thing: this is a pinned, sanitised, ACTUAL Unipile response, copied here
  byte-for-byte (`cp`, never a JSON round-trip — a round-trip re-serialises
  key order and number/string formatting even when the values are
  unchanged, which is exactly the kind of silent drift this law exists to
  forbid) from its origin directory. **Never reformat, never re-key, never
  re-indent a REAL file. A formatter pass over this directory is a defect.**
  A REAL file's basename matches its origin file exactly:
  - `_source: "live-probe"` → byte-for-byte identical to
    `fixtures/unipile/real/<same basename>.json` (WPU3b's `contract.py`
    probe run, the structured contract-validation harness).
  - `_source: "live"` → byte-for-byte identical to
    `fixtures/unipile/live/<same basename>.json` (an earlier hand probe
    made in WPU3b "part A", before `contract.py` existed, confirming the
    wire prefix and the basic account/error shapes).
  **Open naming note, not fixed here:** the plan that specified this
  directory described the law as a single marker, `"live-probe"` ⇒ REAL,
  and separately instructed copying three named `live/` files in "unchanged"
  — but those three files carry `_source: "live"` on disk, a value the plan
  text never named. Rather than rewrite pinned evidence to fit a label (which
  the "never re-key" rule above forbids for exactly this reason), this
  README documents both values as they actually exist.
- **INVENTED** — `_source` is `"inferred"`. The file additionally carries:
  - `_reference`, naming the exact Unipile v1 reference page it was built
    from (`https://developer.unipile.com/reference/<page>.md`), and
  - `_note`, saying in plain language what the fixture stands for and,
    where relevant, what in it is genuinely undocumented, or was observed
    live but never preserved as its own artifact, rather than just
    unobserved outright.
  An inferred fixture is built from the SHAPE of its real sibling where one
  exists (same envelope, same field names, same JSON types) and only from
  the reference page where none does. No field is invented that the
  reference does not name.

**No third value is legal.** A file with any other `_source` — or none —
does not belong in this directory.

## `chats_list_404.json` — why it exists despite `real/` already having it

Kept for exactly one reason: it pins the bare NestJS `"Cannot GET …"` 404
body a wrong-prefix (v2-style, account-in-path) route returns on this
tenant. That shape — `{message, error, statusCode}`, no `type`, no `title`,
no `detail` — is NOT an RFC 7807 error envelope, and a classifier must
never mistake it for one (a `resource_not_found`/`terminate` verdict on this
body would mean "we hit a routing bug" gets treated as "the recipient
doesn't exist" and a real, reachable lead is silently killed). Its own
`_note` (unchanged from `real/chats_list_404.json`, since this file is
REAL) says the same thing in its own words.

## What changed from the invented v2 corpus, in one paragraph

Every route is v1: `account_id` rides as a query parameter on GET/DELETE and
a body field on POST, never a path segment; list envelopes are
`{object, items, cursor}`, never `{data, next_cursor}`; profile, relation
and invitation items are FLAT (no nested `user` object); `is_sender` on a
chat message is an integer, not a boolean; a successful invitation is HTTP
201 with no `usage` field on a first send; `POST /chats` and
`POST /chats/{id}/messages` are `multipart/form-data`, not JSON; there is no
inbox segment in the v1 chat-start route at all. See
`tools/linkedin/docs/unipile-v1-api-notes.md` (moved from CLAUDE.md's "Live contract facts" section) for the full,
evidence-cited list, and `tools/linkedin/probe/http.py`'s route builders for
the per-route reference pages this corpus was checked against.

## Fixed by this pass: the `errors/*` vs `api/`/`provider/*` namespace gap

Fetched live against `developer.unipile.com` on 2026-09-18 while building
this corpus (not merely inferred from `convex/errors.ts`'s own comments):
**Unipile's real v1 reference documents every RFC 7807 `type` string under a
SINGLE `errors/*` namespace.** There is no `api/*` or `provider/*` prefix
anywhere in the reference pages checked
(`userscontroller_adduserbyidentifier.md`, `chatscontroller_startnewchat.md`).
`convex/errors.ts`'s `UNIPILE_TYPE_TABLE` originally keyed roughly half its
rows under `api/*` or `provider/*` — those keys never match a real v1
response and fall through to `UNKNOWN_TYPE_ROW`. `invite_422_unprocessable_generic.json`,
`rate_limit_too_many_requests.json`, `api_500_unexpected_error.json` and
`auth_invalid_credentials.json` were each built on the real, verified type
string precisely so a test against them would surface this rather than hide
it — each file's own `_note` still names the specific key that used to be
missing. `errors.ts`'s own WPU3c pass has since added the matching
`errors/*` aliases (`errors/invalid_credentials`, `errors/too_many_requests`,
`errors/unexpected_error`, `errors/unprocessable_entity`), each pointing at
the same `TypeRow` as the row it mirrors, so `errors.test.ts` now asserts
the fixed behaviour these fixtures expose rather than the gap.

## Every fixture, by bucket

`FIXTURE_OWNERSHIP` in `../../../convex/fakeUnipile.ts` is the actual
contract `unipile.test.ts` and `errors.test.ts` import and assert against —
this list mirrors it for a human reader, not the other way around.

**`unipile` (24)** — success-shaped: `account_get.json`,
`account_get_after.json`, `accounts_list.json`, `accounts_list_cursor.json`,
`accounts_list_empty.json`, `chat_messages_page.json`,
`chat_messages_page_received.json`, `chats_list.json`,
`chats_list_empty.json`, `hosted_accounts_link_created.json`,
`invitations_sent_page.json`, `invitations_sent_page_after.json`,
`invitations_sent_page_empty.json`, `invite_ok_no_note.json`,
`invite_ok_with_note.json`, `invite_ok_with_usage.json`,
`profile_recipient_a.json`, `profile_recipient_b.json`,
`relations_page.json`, `relations_page_empty.json`, `webhook_created.json`,
`webhooks_list.json`, `webhooks_list_populated.json`,
`withdraw_invitation_ok.json`.

**`errors` (16)** — error-envelope-shaped: `account_not_found_404.json`,
`api_500_unexpected_error.json`, `auth_invalid_credentials.json`,
`checkpoint_error.json`, `chats_list_404.json`,
`gateway_request_timeout.json`, `invite_400_too_many_characters.json`,
`invite_422_already_connected.json`, `invite_422_blocked_recipient.json`,
`invite_422_cannot_resend_yet.json`, `invite_422_invalid_message.json`,
`invite_422_limit_exceeded.json`, `invite_422_unprocessable_generic.json`,
`profile_recipient_a_404.json`, `rate_limit_too_many_requests.json`,
`start_chat_ok_422.json`.

Twelve of the sixteen `errors` fixtures and eight of the twenty-four
`unipile` fixtures are `_source: "inferred"` — built from a real sibling's
shape (a genuinely empty page, a mid-list cursor, an inbound `is_sender: 0`
message, a `usage`-bearing invitation) or from the v1 reference where no
real sibling existed at all. The other twenty are `_source: "live-probe"` or
`"live"`, copied byte-for-byte from `real/` or `live/`.

## Open gap: two real fixtures this corpus does not carry

`real/start_chat_ok.json` does not exist (WPU3b run 32's genuine 201
`ChatStarted` was never pinned as its own file — only run 30's 422 was), and
`real/send_message_ok.json` DOES exist but was not on this unit's copy list
and was left out to keep the corpus matched exactly to what `unipile.test.ts`
exercises through the glob. `unipile.test.ts` works around both gaps with
inline, self-contained fixture tables built from the real body text (see its
`startChat`/`sendMessage` describe blocks) rather than depending on either
basename existing here. Recommended follow-up, not done in this unit: copy
`real/send_message_ok.json` in under the same name, and pin a real
`start_chat_ok.json` the next time a live probe produces one, then move
`unipile.test.ts`'s two inline tables onto the glob.
