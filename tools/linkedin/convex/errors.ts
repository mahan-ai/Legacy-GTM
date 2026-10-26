/**
 * The Unipile error taxonomy (WPU3, unit "errors.ts, the two-field taxonomy";
 * re-checked WPU3c, unit "errors.ts re-checked against the v1 reference").
 *
 * PRD §5.5/§5.6 (`context/process/12-linkedin-engine-prd.md`); RFC 7807 type
 * table from research note 01 §3.1; the 422 sub-type table from note 03
 * §(a.3).
 *
 * **WPU3c PROVENANCE PASS (2026-09-18).** `decisions.md`'s "Wire contract is
 * Unipile v1" entry means every `errors/*` type this file's callers can
 * actually receive live is one of the types Unipile's v1 reference
 * documents — never `api/*`, never `provider/*` (those two prefixes are a
 * v2-era/prior-art invention, note 01 §3.1, that this file inherited before
 * any v1 call had ever been made). THE HARD CONSTRAINT ON THIS PASS: the
 * taxonomy is kept, not redesigned — no `CallCategory`, `Delivered`,
 * `Disposition`, `UnipileErrorCode`, `LEDGER_REASONS` entry, or exported
 * function signature is added, removed, renamed, or has its `code`/
 * `delivered`/`disposition`/`reason` changed here. The work is (1) a
 * provenance comment on every existing `UNIPILE_TYPE_TABLE` row, (2) the
 * `V1_DOCUMENTED_TYPES`/`INFERRED_ONLY_TYPES` partition this produces,
 * exported as the machine-readable answer, and (3) new `errors/*` keys added
 * as ALIASES — pointing at the SAME `TypeRow` object as the inferred row
 * they mirror, never a new literal — wherever the v1 reference publishes a
 * real spelling for a meaning this table already modeled under an inferred
 * `api/*`/`provider/*` key. See the comment block directly above
 * `UNIPILE_TYPE_TABLE` for the full method, the reference pages checked, THE
 * ONE 429 DECISION (the one place a v1 response is read MORE severely than
 * its v2 equivalent would be — flagged there, not buried), and THE NEST 404
 * (flagged on `UNKNOWN_TYPE_ROW` below).
 *
 * **The one job this file does.** Given the outcome of one Unipile call, say
 * two independent things about it: whether we know the call did NOT deliver
 * (`delivered`), and what the engine should do about it (`disposition`).
 * Round two finding F3 forced the split: the v1.2 draft's single four-class
 * taxonomy put `blocked_recipient`, `invalid_message`, `already_connected`
 * and `limit_exceeded` on a "retry" list while PRD §5.6 required
 * termination, a campaign halt, an alternate transition and a quota stop for
 * those same four. Knowing a request did not deliver is not permission to
 * send it again — `delivered` and `disposition` never collapse into one
 * field again here.
 *
 * **This module imports NOTHING.** Not `_generated/server`, not
 * `convex/values`, not `./reasons` (WPU1's `reasons.ts` may not exist yet at
 * build time, and importing it would break `tsc` for this unit). It
 * registers no Convex function, so no argument validators apply, and it has
 * no `ctx`, no `fetch`, no `Date.now()`. Every input arrives as a plain
 * argument; every output is a plain value.
 *
 * **NEVER LOG.** This file must not log at all: not the Unipile API key, not
 * any `Authorization` / `X-API-KEY` header value, not any
 * `unipile-signature` value, not an outbound message or note body. Callers
 * that do log (send.ts, WPU4) must scrub before writing anything from a
 * classification's `detail` field, which can carry provider-supplied text.
 */

// ---------------------------------------------------------------------------
// Call categories
// ---------------------------------------------------------------------------

export type CallCategory =
  | "profile_read"
  | "list_read"
  | "account_read"
  | "invitation_write"
  | "message_write"
  | "withdraw_write"
  // Hosted-auth link creation (WPU3b): a write against Unipile's gateway
  // that provisions a NEW seat, not a LinkedIn-facing send — but it is still
  // a write (a 504 here means "maybe created, maybe not", never a free
  // retry), so it belongs on the write side of the read-collapse rule below,
  // same as the five sends above.
  | "account_write";

export const WRITE_CATEGORIES: readonly CallCategory[] = [
  "invitation_write",
  "message_write",
  "withdraw_write",
  "account_write",
];

export const READ_CATEGORIES: readonly CallCategory[] = [
  "profile_read",
  "list_read",
  "account_read",
];

function isReadCategory(category: CallCategory): boolean {
  return READ_CATEGORIES.includes(category);
}

function isWriteCategory(category: CallCategory): boolean {
  return WRITE_CATEGORIES.includes(category);
}

// ---------------------------------------------------------------------------
// The two independent attributes, and the closed code set
// ---------------------------------------------------------------------------

export type Delivered = "no" | "unknown";

export type Disposition =
  | "terminate"
  | "terminate_step"
  | "halt_campaign"
  | "halt_seat"
  | "transition"
  | "defer"
  | "retry_once"
  | "needs_human";

/**
 * The closed `UnipileErrorCode` set. Nothing else, ever — a new code is a
 * PRD change, not a patch here.
 */
export type UnipileErrorCode =
  | "content_invalid"
  | "bad_request"
  | "already_connected"
  | "invitation_pending"
  | "not_connected"
  | "invalid_target"
  | "blocked_recipient"
  | "user_unreachable"
  | "invalid_recipient"
  | "resource_access_restricted"
  | "resource_not_found"
  | "rate_limit"
  | "rate_limit_api"
  | "rate_limit_provider"
  | "checkpoint"
  | "account_restricted"
  | "invalid_account"
  | "auth_expired"
  | "api_auth_error"
  | "account_mismatch"
  | "provider_permissions"
  | "already_exists"
  | "conflict"
  | "method_not_allowed"
  | "not_implemented"
  | "invalid_file"
  | "not_allowed_inmail"
  | "insufficient_credits"
  | "action_already_performed"
  | "unprocessable_entity"
  | "internal_error"
  | "proxy_error"
  | "provider_server_error"
  | "timeout"
  | "connection_failed"
  | "connection_dropped"
  | "claim_never_sent"
  | "unknown_type"
  // A Unipile-side 404 (`api/resource_not_found`, research note 01 §3.1: "Unipile-side
  // 404") is NOT the same event as LinkedIn saying the recipient does not exist
  // (`provider/resource_not_found` / `errors/resource_not_found`, both `resource_not_found`
  // below). Conflating the two used to mean a wrong API_PREFIX or a wrong account id
  // terminated every lead in the run as `unreachable` — never retried, per §5.6 rule 6 —
  // instead of surfacing as the config bug it actually is. Split into its own code so the
  // two can carry different dispositions (round-one review finding).
  | "unipile_not_found";

/** One documented outcome: what code, what the two attributes are, and the
 * ledger reason the engine stamps. `httpStatus` is null when the source
 * material gives no fixed status for this type (some of note 03's openclaw
 * rows carry no HTTP status at all — the shared 422 UnprocessableEntity
 * schema is the only status they are documented against, and even that is
 * not asserted here where the unit spec left it unstated). */
export type TypeRow = {
  code: UnipileErrorCode;
  delivered: Delivered;
  disposition: Disposition;
  reason: string;
  httpStatus: number | null;
  transitionTo?: "connected" | "invite_sent";
};

export type UnipileClassification = {
  code: UnipileErrorCode;
  delivered: Delivered;
  disposition: Disposition;
  reason: string;
  cost: 0 | 1;
  indeterminate: boolean;
  category: CallCategory;
  httpStatus: number | null;
  providerType: string | null;
  detail: string | null;
  reqId: string | null;
  retryAfterSeconds: number | null;
  transitionTo: "connected" | "invite_sent" | null;
};

// ---------------------------------------------------------------------------
// The ledger reason vocabulary this package introduces
// ---------------------------------------------------------------------------

/**
 * The closed list of ledger reasons `errors.ts` actually hands out for a
 * disposition that stops a row this tick. `reasons.py` (`tools/linkedin/reasons.py`)
 * is the source of truth for the engine's whole reason vocabulary per PRD §3.2
 * ("`tools/linkedin/reasons.py` is the source, and `convex/reasons.ts` is a
 * mirror") — this file does not import or edit either (see the module comment:
 * `./reasons` may not exist yet at build time). `LEDGER_REASONS` exists so WPU1
 * and WPU4 can diff this package's own vocabulary against `reasons.py`'s and
 * reconcile any mismatch; it is not itself the mirror, and every string in it
 * MUST be verified against `reasons.ts`'s real closed lists in a test that
 * imports `./reasons` directly (`errors.test.ts` can — it is not bound by this
 * file's "imports nothing" rule) rather than merely checking membership in this
 * array, which proves nothing about itself.
 *
 * A prior version of this list invented ten strings that exist nowhere in
 * `reasons.py` (`send:copy_rejected`, `send:request_invalid`,
 * `send:quota_exhausted`, `send:provider_rate_limited`, `send:seat_unavailable`,
 * `send:indeterminate`, `send:not_dispatched`, `send:needs_human`,
 * `sequence:not_connected`, `outbox:claim_never_sent`) — PRD §3.8 fixes the
 * `send` stage at exactly five codes (`send:api_429`, `send:provider_429`,
 * `send:checkpoint`, `send:rejected`, `send:begin_refused`) plus
 * `record:maybe_sent`, and every UNIPILE_TYPE_TABLE/UNIPILE_NETWORK_TABLE row
 * below now cites only strings from that closed set (round-one review finding).
 * `send:begin_refused` is stamped by the caller's own re-check (PRD §5.6), never
 * by this classifier, so it is not repeated here.
 *
 * Two synthetic reasons remain UNRECONCILED on purpose:
 * `UNIPILE_NETWORK_TABLE.connection_failed`'s `send:not_dispatched` and
 * `classifyClaimNeverSent`'s `outbox:claim_never_sent`. Both back a
 * `retry_once` disposition — "nothing was ever sent" — and `reasons.py` has no
 * code for the ORIGINAL failure event that produces that disposition (only
 * `outbox:retry_armed`, stamped later, when a released row is RE-claimed).
 * Inventing one here would repeat exactly the bug this list just fixed, and
 * `reasons.py` is the source that must gain it first (`tools/CLAUDE.md`: "a new
 * way to drop a row means adding the code first"). Left as an open question for
 * whoever owns `reasons.py`/WPU4: either add these two codes to the `send`
 * stage's closed set, or name the existing code a `retry_once` classification
 * should cite instead. Neither string is in `LEDGER_REASONS` below.
 */
export const LEDGER_REASONS: readonly string[] = [
  "record:maybe_sent",
  "send:api_429",
  "send:checkpoint",
  "send:provider_429",
  "send:rejected",
  "sequence:already_connected",
  "sequence:invite_pending",
  "sequence:unreachable",
];

// ---------------------------------------------------------------------------
// The disposition table (PRD §5.5, §5.6 rules 6-9)
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// V1 PROVENANCE PASS (WPU3c, unit "errors.ts re-checked against the v1
// reference"). Every key in `UNIPILE_TYPE_TABLE` below carries a one-line
// provenance comment in exactly one of two forms:
//
//   // v1-documented: <reference page> — that page's own status→type table
//   lists this exact `errors/*` spelling.
//
//   // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
//   page; no v1 response has ever carried this type.
//
// Verified against three v1 reference pages, each of which publishes its own
// complete status→type table (fetched live, WPU3c):
//   https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
//   https://developer.unipile.com/reference/chatscontroller_startnewchat.md
//   https://developer.unipile.com/reference/userscontroller_cancelinvitation.md
// The three tables agree on every `errors/*` spelling that appears on more
// than one of them (a handful of extras belong only to one page — a 415 on
// the chat endpoint, an extra 401 IMAP/SMTP pair on the cancel-invitation
// page — and are cited individually below where they matter).
//
// **The headline finding: across all three pages, Unipile's v1 reference
// documents ONLY `errors/*` type strings. Never `api/*`. Never `provider/*`.**
// That two-prefix split is entirely a v2-era/prior-art artifact (note 01
// §3.1) that predates any live v1 call this package has made. Consequently
// every `api/*` and `provider/*` row below is INFERRED with no exception,
// and the machine-readable partition is exact:
//   V1_DOCUMENTED_TYPES  = every key starting "errors/"
//   INFERRED_ONLY_TYPES  = every key starting "api/" or "provider/"
// `errors.test.ts` asserts this holds for `Object.keys(UNIPILE_TYPE_TABLE)`
// exactly, so a future row can never drift the partition silently.
//
// **V1 ALIASES (the actual wire-correctness fix).** Wherever the v1
// reference publishes an `errors/*` spelling for a meaning this table
// already carries under an inferred `api/*` or `provider/*` key, that
// `errors/*` spelling is added as a key pointing at the SAME `TypeRow`
// object as the row it mirrors — declared once as a `const` below the
// table's original inferred key, referenced by every alias, never
// copy-pasted into a second literal that could drift. Without this, a real
// v1 response like `errors/invalid_credentials` matched nothing in the old
// (v2-shaped) table and fell through to `UNKNOWN_TYPE_ROW`
// (`needs_human`/`record:maybe_sent`) — silently safe, but wrong: it should
// have hit `provider/invalid_credentials`'s `halt_seat`/`send:checkpoint`
// row, a materially different (and correct) outcome for what is, in fact, an
// expired seat.
//
// **THE ONE 429 DECISION, flagged here because it is the one place a v1
// response is deliberately read MORE SEVERELY than its v2 equivalent would
// be.** v1 publishes a single `errors/too_many_requests` type at HTTP 429
// and gives no discriminator between "Unipile's own gateway throttled this"
// and "LinkedIn's own limiter fired" — the `api/*` vs `provider/*` 429 split
// below is v2-era, and no v1 page distinguishes the two. `errors/too_many_requests`
// is mapped to the SAME row as `provider/too_many_requests` (`rate_limit_provider`,
// `defer`, `send:provider_429`) — the conservative side, because it feeds
// `escalateProviderRateLimit`'s threshold-2 seat halt, and a spurious halt
// costs the canary a day of sends while a missed LinkedIn-side throttle
// risks the seat itself. See the open issue this cross-references:
// `context/process/decisions.md`, "2026-09-18 14:23 · WPU3c design
// questions, answered", the "429 on v1" bullet ("Revisit with stage 1
// data.") — this mapping is accepted-as-designed, not settled forever.
//
// **A note on `httpStatus` for an aliased row.** A `TypeRow` object is
// shared by every key that points at it, so its own `httpStatus` field can
// only hold one number even where the v1 reference documents different
// alias spellings at different statuses on the SAME row (e.g.
// `errors/unsupported_media_type` is 415 on the chat endpoint but shares
// `api/invalid_parameters`'s row, whose own `httpStatus` is 400). This is
// harmless in practice: `classifyResponse` always passes the REAL observed
// wire status as `httpStatusOverride` in `fromRow`, so a classification's
// `.httpStatus` is always the true status of the actual response, never the
// table's own documentation value. Every such mismatch is called out at the
// alias line below so the discrepancy is never mistaken for a bug.
// ---------------------------------------------------------------------------

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// Also carries the aliases below (v1's 400 `errors/*` family for a
// malformed/oversized/invalid request), each documented on the same page at
// the same 400 status this row already carries.
const ROW_API_INVALID_PARAMETERS: TypeRow = {
  code: "bad_request",
  delivered: "no",
  disposition: "halt_campaign",
  reason: "send:rejected",
  httpStatus: 400,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// (v1's "Unipile-side 404": a wrong route prefix, a wrong account id, or a
// Unipile-side routing bug — see the long comment on this row's own base key
// below.) `errors/invalid_resource_identifier` is the v1 reference's OWN
// spelling for a malformed/invalid identifier, documented on the same 404
// status as `api/resource_not_found` — the family this row already models.
const ROW_API_RESOURCE_NOT_FOUND: TypeRow = {
  code: "unipile_not_found",
  delivered: "unknown",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 404,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_API_MISSING_AUTHORIZATION: TypeRow = {
  code: "api_auth_error",
  delivered: "no",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 401,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_API_EXPIRED_AUTHORIZATION: TypeRow = {
  code: "api_auth_error",
  delivered: "no",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 401,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_API_PROXY_AUTH_ERROR: TypeRow = {
  code: "api_auth_error",
  delivered: "no",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 401,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_API_INACTIVE_SUBSCRIPTION: TypeRow = {
  code: "api_auth_error",
  delivered: "no",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 403,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_API_NOT_IMPLEMENTED: TypeRow = {
  code: "not_implemented",
  delivered: "unknown",
  disposition: "halt_campaign",
  reason: "send:rejected",
  httpStatus: 501,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_API_INTERNAL_ERROR: TypeRow = {
  code: "internal_error",
  delivered: "unknown",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 500,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// The five `errors/*` aliases below (`no_client_session`, `no_channel`,
// `no_handler`, `network_down`, `service_unavailable`) are v1-documented at
// 503 on every page checked; this row's own `httpStatus` (502, inherited
// from `api/proxy_error`'s inferred sibling `api/*` naming) predates that —
// see the header note above on why the mismatch is inert at runtime. The
// other two aliases (`provider_error`, `authentication_intent_error`) are
// v1-documented at 500.
const ROW_PROVIDER_SERVER_ERROR: TypeRow = {
  code: "provider_server_error",
  delivered: "unknown",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 502,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// The deliberate Q2 pin (see the module comment above): the generic wrapper,
// and the fallback every unresolved 422 fails closed to. Its four
// `errors/*` aliases (`unprocessable_entity`, `payment_error`, `invalid_post`,
// `cant_send_message`) are all v1-documented at 422, matching this row.
const ROW_PROVIDER_UNPROCESSABLE_ENTITY: TypeRow = {
  code: "unprocessable_entity",
  delivered: "no",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 422,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// `errors/insufficient_privileges` is v1-documented at 401 (this row's own
// `httpStatus`, inherited from the inferred `provider/*` naming, is 403 —
// inert at runtime, see the header note above); `errors/insufficient_permissions`
// is v1-documented at 403, matching.
const ROW_PROVIDER_INSUFFICIENT_PERMISSIONS: TypeRow = {
  code: "provider_permissions",
  delivered: "no",
  disposition: "halt_seat",
  reason: "send:checkpoint",
  httpStatus: 403,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// `reasons.py`'s only `record`-stage code, `record:maybe_sent`, is documented
// narrowly ("a write that timed out"); reused here too because every row in
// this group shares the same operational shape the code actually names —
// charged, parked, never auto-retried until a human or the read side
// resolves it — and the closed list has no second `needs_human` code to
// reach for instead. Confirm this reuse against `reasons.py`'s intent when
// WPU4 lands (open question, not a guess made silently). Both `errors/*`
// aliases (`account_mismatch`, `session_mismatch`) are v1-documented at 403
// (this row's own `httpStatus`, inherited from the inferred naming, is 401 —
// inert at runtime, see the header note above).
const ROW_PROVIDER_ACCOUNT_MISMATCH: TypeRow = {
  code: "account_mismatch",
  delivered: "no",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: 401,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
const ROW_PROVIDER_INVALID_CREDENTIALS: TypeRow = {
  code: "auth_expired",
  delivered: "no",
  disposition: "halt_seat",
  reason: "send:checkpoint",
  httpStatus: 401,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// Five `errors/*` aliases below (`disconnected_account`, `disconnected_feature`,
// `wrong_account`, `multiple_sessions`, `expired_link`) are all v1-documented
// at 401, matching this row.
const ROW_PROVIDER_INVALID_AUTHORIZATION: TypeRow = {
  code: "auth_expired",
  delivered: "no",
  disposition: "halt_seat",
  reason: "send:checkpoint",
  httpStatus: 401,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// Both `errors/*` aliases (`unknown_authentication_context`, `action_required`)
// are v1-documented at 403, matching this row.
const ROW_PROVIDER_UNKNOWN_AUTHENTICATION_CONTEXT: TypeRow = {
  code: "checkpoint",
  delivered: "no",
  disposition: "halt_seat",
  reason: "send:checkpoint",
  httpStatus: 403,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// THE ONE 429 DECISION (see the module header above): `errors/too_many_requests`
// is v1's single, undifferentiated 429 type, deliberately mapped to this row
// (the more severe of the two v2-era 429 families) rather than to
// `api/too_many_requests`'s `rate_limit_api`/`send:api_429` row.
const ROW_PROVIDER_TOO_MANY_REQUESTS: TypeRow = {
  code: "rate_limit_provider",
  delivered: "no",
  disposition: "defer",
  reason: "send:provider_429",
  httpStatus: 429,
};

// v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
// LinkedIn's own weekly invitation ceiling, surfaced as a 422 rather than a
// true 429 (note 03 §(a.3)) — still the provider's limit, not Unipile's API
// gateway, so it takes the provider-side closed reason. `errors/connection_limit_reached`
// is v1-documented at 422 too — a genuinely new sub-type the pre-v1 table
// never carried a row for at all — and shares this exact row rather than
// inventing a new `UnipileErrorCode` (the hard constraint on this pass: the
// taxonomy is kept, not redesigned).
const ROW_ERRORS_LIMIT_EXCEEDED: TypeRow = {
  code: "rate_limit",
  delivered: "no",
  disposition: "defer",
  reason: "send:provider_429",
  httpStatus: 422,
};

/**
 * Keyed by the RFC 7807 `type` value Unipile returns, per note 01 §3.1's
 * full catalogue plus note 03 §(a.3)'s 422 sub-type list, RE-CHECKED (WPU3c)
 * field by field against Unipile's v1 reference — see the provenance-pass
 * comment block above this table. This is the write-path table: every row's
 * `delivered`/`disposition` pair is the one that applies on a write. The
 * read-collapse rule below is what turns a subset of these into ordinary
 * deferred reads — the table itself never varies by category, which is why
 * it is single-valued.
 */
export const UNIPILE_TYPE_TABLE: Readonly<Record<string, TypeRow>> = {
  // --- Copy and request-shape rejections: halt the campaign, never the seat ---
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/too_many_characters": {
    code: "content_invalid",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 400,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_message": {
    code: "content_invalid",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 422,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/invalid_parameters": {
    code: "content_invalid",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 400,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for the v1
  // 400-family aliases directly below (see `ROW_API_INVALID_PARAMETERS`'s
  // own comment above the table).
  "api/invalid_parameters": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  // Also the exact key U2's two local guards (unipile.ts) now emit for a
  // client-side shape check that never reaches the wire.
  "errors/invalid_parameters": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/malformed_request": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/missing_parameters": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/content_too_large": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_url": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/unescaped_characters": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/limit_too_high": ROW_API_INVALID_PARAMETERS,
  // v1-documented: https://developer.unipile.com/reference/chatscontroller_startnewchat.md
  // Documented at 415 on this page specifically ("the media has been
  // rejected by the provider") — shares `ROW_API_INVALID_PARAMETERS` rather
  // than a new row, per this row's own header comment above the table.
  "errors/unsupported_media_type": ROW_API_INVALID_PARAMETERS,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/method_not_allowed": {
    code: "method_not_allowed",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 405,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/not_implemented": ROW_API_NOT_IMPLEMENTED,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/feature_not_implemented": ROW_API_NOT_IMPLEMENTED,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/invalid_file": {
    code: "invalid_file",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 415,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/not_allowed_inmail": {
    code: "not_allowed_inmail",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/insufficient_credits": {
    code: "insufficient_credits",
    delivered: "no",
    disposition: "halt_campaign",
    reason: "send:rejected",
    httpStatus: 422,
  },

  // --- Transitions: the lead's state changes, nothing is retried ---
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/already_connected": {
    code: "already_connected",
    delivered: "no",
    disposition: "transition",
    reason: "sequence:already_connected",
    httpStatus: 422,
    transitionTo: "connected",
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  // Note 03 §(c.6) / review bundle: "the accept was wrong, go back to waiting" —
  // this is a bounce-equivalent that reverts the enrollment to invite_sent, the
  // same operational state `sequence:invite_pending` already names elsewhere in
  // this table. `sequence:not_connected` does not exist in reasons.py's closed
  // list; reusing the legal code for "back to waiting on this invite" is exact,
  // not a stretch (round-one review finding).
  "errors/no_connection_with_recipient": {
    code: "not_connected",
    delivered: "no",
    disposition: "transition",
    reason: "sequence:invite_pending",
    httpStatus: 422,
    transitionTo: "invite_sent",
  },

  // --- Per-target duplicate: the step ends, the seat is untouched ---
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/cannot_resend_yet": {
    code: "invitation_pending",
    delivered: "no",
    disposition: "terminate_step",
    reason: "sequence:invite_pending",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/cannot_resend_within_24hrs": {
    code: "invitation_pending",
    delivered: "no",
    disposition: "terminate_step",
    reason: "sequence:invite_pending",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/already_invited_recently": {
    code: "invitation_pending",
    delivered: "no",
    disposition: "terminate_step",
    reason: "sequence:invite_pending",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/action_already_performed": {
    code: "action_already_performed",
    delivered: "no",
    disposition: "terminate_step",
    reason: "sequence:invite_pending",
    httpStatus: 422,
  },

  // --- Terminate the lead: never retried ---
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/blocked_recipient": {
    code: "blocked_recipient",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/cannot_invite_attendee": {
    code: "invalid_target",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/user_unreachable": {
    code: "user_unreachable",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_recipient": {
    code: "invalid_recipient",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 422,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/resource_access_restricted": {
    code: "resource_access_restricted",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 403,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/resource_not_found": {
    code: "resource_not_found",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 404,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  // The spelling PRD §5.5's own disposition table and note 03 §(c) row 6 name
  // for a bounce on the recipient ("`errors/resource_not_found` on the
  // recipient"). Without this key a real Unipile response using this spelling
  // fell through to UNKNOWN_TYPE_ROW instead of terminating the lead
  // (round-one review finding).
  "errors/resource_not_found": {
    code: "resource_not_found",
    delivered: "no",
    disposition: "terminate",
    reason: "sequence:unreachable",
    httpStatus: 404,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  // NOT the same event as the two rows above. Research note 01 §3.1 is explicit:
  // `provider/resource_not_found` = "LinkedIn says the resource does not exist"
  // (the recipient is really gone — terminate, never retried); `api/resource_not_found`
  // = "Unipile-side 404" (a wrong route prefix, a wrong account id, or a Unipile-side
  // routing bug). `API_PREFIX` (unipile.ts) is unproven until WPU3b's live probe
  // settles it — treating this like the recipient case would mean a single URL bug
  // silently terminates every lead in the run as `unreachable`, never retried, with no
  // evidence the recipient was ever really gone. `unipile_not_found` carries its own
  // code so this can never collapse into the recipient-side disposition again, and
  // resolves to `needs_human`/`record:maybe_sent` — parked for a human, not destroyed
  // (round-one review finding). Base row for `errors/invalid_resource_identifier`
  // directly below (see `ROW_API_RESOURCE_NOT_FOUND`'s own comment above the table).
  "api/resource_not_found": ROW_API_RESOURCE_NOT_FOUND,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_resource_identifier": ROW_API_RESOURCE_NOT_FOUND,

  // --- OUR OWN credentials/billing to Unipile's gateway: an integration fault,
  // never a per-seat halt (round-two review finding). All six `api/*` types
  // below are Unipile's gateway rejecting the request before it ever reached
  // LinkedIn — a bad/expired API key, a malformed Authorization header, a
  // scope our key lacks, or (per PRD line 1716, axis 1's `paused` row) our own
  // subscription lapsing ("Our subscription is inactive... Not a LinkedIn
  // signal at all"; note 01 §3.3: "Fix billing"). None of the six is on PRD
  // §4.3's closed halt-trigger list (Unipile account status, a checkpoint, a
  // 422 cannot_resend_yet, repeated rate limits, account_restricted, accept
  // rate, reconciliation overshoot) and `api/inactive_subscription` is
  // explicitly a SEPARATE axis-1 state from `halted_by_governor`, not a
  // second name for it. Halting the seat here was actively harmful: one
  // expired key or lapsed invoice would flip every seat to the sticky
  // `halted` governor state (I14: no automatic retry, human-only release,
  // ALWAYS resumes into ramping stage 1) over a problem no seat contributed
  // to and no seat-level fix resolves, and `send:checkpoint` sent the runbook
  // reader hunting a LinkedIn checkpoint that was never there. Reclassified
  // to the same `needs_human`/`record:maybe_sent` shape as `api/resource_not_found`
  // just above — the established pattern here for "a Unipile-side integration
  // problem, not a LinkedIn signal, park it for a human" — never `halt_seat`
  // and never `halt_campaign` (this is not bad campaign content; every seat's
  // every call fails alike until credentials/billing are fixed, not just this
  // campaign's).
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/invalid_auth_format": {
    code: "api_auth_error",
    delivered: "no",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 400,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/missing_credentials` directly below.
  "api/missing_authorization": ROW_API_MISSING_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/missing_credentials": ROW_API_MISSING_AUTHORIZATION,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/expired_credentials` directly below.
  "api/expired_authorization": ROW_API_EXPIRED_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/expired_credentials": ROW_API_EXPIRED_AUTHORIZATION,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/invalid_proxy_credentials` directly below.
  "api/proxy_auth_error": ROW_API_PROXY_AUTH_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_proxy_credentials": ROW_API_PROXY_AUTH_ERROR,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Distinct from
  // `provider/insufficient_permissions` below (a different `code`,
  // `provider_permissions` vs `api_auth_error`, and a different
  // disposition) — no v1 `errors/*` alias points here; both
  // `errors/insufficient_privileges` and `errors/insufficient_permissions`
  // alias the PROVIDER row instead (see `ROW_PROVIDER_INSUFFICIENT_PERMISSIONS`).
  "api/insufficient_permissions": {
    code: "api_auth_error",
    delivered: "no",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 403,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/feature_not_subscribed` and `errors/subscription_required`
  // directly below.
  "api/inactive_subscription": ROW_API_INACTIVE_SUBSCRIPTION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/feature_not_subscribed": ROW_API_INACTIVE_SUBSCRIPTION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/subscription_required": ROW_API_INACTIVE_SUBSCRIPTION,

  // --- Quota and rate limits: a calendar event, no attempt consumed ---
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  // Base row for `errors/connection_limit_reached` directly below (see
  // `ROW_ERRORS_LIMIT_EXCEEDED`'s own comment above the table).
  "errors/limit_exceeded": ROW_ERRORS_LIMIT_EXCEEDED,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/connection_limit_reached": ROW_ERRORS_LIMIT_EXCEEDED,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. No v1 `errors/*`
  // spelling aliases this row — see THE ONE 429 DECISION in the module
  // header above: v1's single `errors/too_many_requests` type aliases
  // `provider/too_many_requests` below instead, deliberately, not this one.
  "api/too_many_requests": {
    code: "rate_limit_api",
    delivered: "no",
    disposition: "defer",
    reason: "send:api_429",
    httpStatus: 429,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/too_many_requests` directly below — THE ONE 429 DECISION, see
  // the module header above.
  "provider/too_many_requests": ROW_PROVIDER_TOO_MANY_REQUESTS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  // THE ONE 429 DECISION (module header above): v1 publishes exactly one
  // 429 type with no api/provider discriminator; mapped to the MORE SEVERE
  // reading on purpose.
  "errors/too_many_requests": ROW_PROVIDER_TOO_MANY_REQUESTS,

  // --- Checkpoint and seat halts: sticky, never auto-retried ---
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/checkpoint_error": {
    code: "checkpoint",
    delivered: "no",
    disposition: "halt_seat",
    reason: "send:checkpoint",
    httpStatus: null,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_checkpoint_solution": {
    code: "checkpoint",
    delivered: "no",
    disposition: "halt_seat",
    reason: "send:checkpoint",
    httpStatus: null,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/invalid_checkpoint_code": {
    code: "checkpoint",
    delivered: "no",
    disposition: "halt_seat",
    reason: "send:checkpoint",
    httpStatus: 401,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/unknown_authentication_context` and `errors/action_required`
  // directly below.
  "provider/unknown_authentication_context": ROW_PROVIDER_UNKNOWN_AUTHENTICATION_CONTEXT,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/unknown_authentication_context": ROW_PROVIDER_UNKNOWN_AUTHENTICATION_CONTEXT,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/action_required": ROW_PROVIDER_UNKNOWN_AUTHENTICATION_CONTEXT,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/account_restricted": {
    code: "account_restricted",
    delivered: "no",
    disposition: "halt_seat",
    reason: "send:checkpoint",
    httpStatus: 403,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/account_restricted": {
    code: "account_restricted",
    delivered: "no",
    disposition: "halt_seat",
    reason: "send:checkpoint",
    httpStatus: null,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_account": {
    code: "invalid_account",
    delivered: "no",
    disposition: "halt_seat",
    reason: "send:checkpoint",
    httpStatus: 422,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for the five
  // `errors/*` aliases directly below (see `ROW_PROVIDER_INVALID_AUTHORIZATION`'s
  // own comment above the table).
  "provider/invalid_authorization": ROW_PROVIDER_INVALID_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/disconnected_account": ROW_PROVIDER_INVALID_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/disconnected_feature": ROW_PROVIDER_INVALID_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/wrong_account": ROW_PROVIDER_INVALID_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/multiple_sessions": ROW_PROVIDER_INVALID_AUTHORIZATION,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/expired_link": ROW_PROVIDER_INVALID_AUTHORIZATION,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/invalid_credentials` directly below.
  "provider/invalid_credentials": ROW_PROVIDER_INVALID_CREDENTIALS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_credentials": ROW_PROVIDER_INVALID_CREDENTIALS,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for the two
  // `errors/*` aliases directly below (see `ROW_PROVIDER_INSUFFICIENT_PERMISSIONS`'s
  // own comment above the table).
  "provider/insufficient_permissions": ROW_PROVIDER_INSUFFICIENT_PERMISSIONS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/insufficient_privileges": ROW_PROVIDER_INSUFFICIENT_PERMISSIONS,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/insufficient_permissions": ROW_PROVIDER_INSUFFICIENT_PERMISSIONS,

  // --- Needs a human, not because it is a 5xx, but because it is genuinely ambiguous ---
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for the two
  // `errors/*` aliases directly below (see `ROW_PROVIDER_ACCOUNT_MISMATCH`'s
  // own comment above the table).
  "provider/account_mismatch": ROW_PROVIDER_ACCOUNT_MISMATCH,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/account_mismatch": ROW_PROVIDER_ACCOUNT_MISMATCH,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/session_mismatch": ROW_PROVIDER_ACCOUNT_MISMATCH,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/already_exists": {
    code: "already_exists",
    delivered: "no",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 403,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/conflict": {
    code: "conflict",
    delivered: "no",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 409,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/conflict": {
    code: "conflict",
    delivered: "no",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 409,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for the four
  // `errors/*` aliases directly below (see `ROW_PROVIDER_UNPROCESSABLE_ENTITY`'s
  // own comment above the table).
  "provider/unprocessable_entity": ROW_PROVIDER_UNPROCESSABLE_ENTITY,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/unprocessable_entity": ROW_PROVIDER_UNPROCESSABLE_ENTITY,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/payment_error": ROW_PROVIDER_UNPROCESSABLE_ENTITY,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/invalid_post": ROW_PROVIDER_UNPROCESSABLE_ENTITY,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/cant_send_message": ROW_PROVIDER_UNPROCESSABLE_ENTITY,

  // --- Needs a human because delivery is genuinely unknown ---
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for
  // `errors/unexpected_error` directly below.
  "api/internal_error": ROW_API_INTERNAL_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/unexpected_error": ROW_API_INTERNAL_ERROR,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/proxy_error": {
    code: "proxy_error",
    delivered: "unknown",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 502,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type. Base row for the seven
  // `errors/*` aliases directly below (see `ROW_PROVIDER_SERVER_ERROR`'s own
  // comment above the table).
  "provider/server_error": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/provider_error": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/authentication_intent_error": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/no_client_session": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/no_channel": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/no_handler": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/network_down": ROW_PROVIDER_SERVER_ERROR,
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/service_unavailable": ROW_PROVIDER_SERVER_ERROR,
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "api/proxy_timeout": {
    code: "timeout",
    delivered: "unknown",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 504,
  },
  // INFERRED (v2-era, note 01 §3.1) — not documented on any v1 reference
  // page; no v1 response has ever carried this type.
  "provider/timeout": {
    code: "timeout",
    delivered: "unknown",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: 504,
  },
  // v1-documented: https://developer.unipile.com/reference/userscontroller_adduserbyidentifier.md
  "errors/request_timeout": {
    code: "timeout",
    delivered: "unknown",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: null,
  },
};

/**
 * The machine-readable answer to "mark the ones only inferred" (WPU3c step
 * 1). Exactly the `UNIPILE_TYPE_TABLE` keys whose spelling Unipile's v1
 * reference documents — every `errors/*` key, sorted. `errors.test.ts`
 * asserts this is disjoint from `INFERRED_ONLY_TYPES` and that their union
 * is exactly `Object.keys(UNIPILE_TYPE_TABLE)`.
 */
export const V1_DOCUMENTED_TYPES: readonly string[] = [
  "errors/account_mismatch",
  "errors/account_restricted",
  "errors/action_already_performed",
  "errors/action_required",
  "errors/already_connected",
  "errors/already_invited_recently",
  "errors/authentication_intent_error",
  "errors/blocked_recipient",
  "errors/cannot_invite_attendee",
  "errors/cannot_resend_within_24hrs",
  "errors/cannot_resend_yet",
  "errors/cant_send_message",
  "errors/checkpoint_error",
  "errors/connection_limit_reached",
  "errors/content_too_large",
  "errors/disconnected_account",
  "errors/disconnected_feature",
  "errors/expired_credentials",
  "errors/expired_link",
  "errors/feature_not_implemented",
  "errors/feature_not_subscribed",
  "errors/insufficient_credits",
  "errors/insufficient_permissions",
  "errors/insufficient_privileges",
  "errors/invalid_account",
  "errors/invalid_checkpoint_solution",
  "errors/invalid_credentials",
  "errors/invalid_message",
  "errors/invalid_parameters",
  "errors/invalid_post",
  "errors/invalid_proxy_credentials",
  "errors/invalid_recipient",
  "errors/invalid_resource_identifier",
  "errors/invalid_url",
  "errors/limit_exceeded",
  "errors/limit_too_high",
  "errors/malformed_request",
  "errors/missing_credentials",
  "errors/missing_parameters",
  "errors/multiple_sessions",
  "errors/network_down",
  "errors/no_channel",
  "errors/no_client_session",
  "errors/no_connection_with_recipient",
  "errors/no_handler",
  "errors/not_allowed_inmail",
  "errors/payment_error",
  "errors/provider_error",
  "errors/request_timeout",
  "errors/resource_access_restricted",
  "errors/resource_not_found",
  "errors/service_unavailable",
  "errors/session_mismatch",
  "errors/subscription_required",
  "errors/too_many_characters",
  "errors/too_many_requests",
  "errors/unescaped_characters",
  "errors/unexpected_error",
  "errors/unknown_authentication_context",
  "errors/unprocessable_entity",
  "errors/unsupported_media_type",
  "errors/user_unreachable",
  "errors/wrong_account",
];

/**
 * The machine-readable answer to "mark the ones only inferred" (WPU3c step
 * 1), the other half of the partition. Exactly the `UNIPILE_TYPE_TABLE` keys
 * (every `api/*` and `provider/*` spelling) that no v1 reference page
 * documents under any prefix but `errors/*` — sorted. No v1 response has
 * ever carried one of these types; they exist here only because a prior
 * design pass (note 01 §3.1) inferred them from v2-era documentation and
 * prior art before any v1 call had been made.
 */
export const INFERRED_ONLY_TYPES: readonly string[] = [
  "api/account_restricted",
  "api/already_exists",
  "api/conflict",
  "api/expired_authorization",
  "api/inactive_subscription",
  "api/insufficient_permissions",
  "api/internal_error",
  "api/invalid_auth_format",
  "api/invalid_parameters",
  "api/missing_authorization",
  "api/not_implemented",
  "api/proxy_auth_error",
  "api/proxy_error",
  "api/proxy_timeout",
  "api/resource_not_found",
  "api/too_many_requests",
  "provider/account_mismatch",
  "provider/conflict",
  "provider/insufficient_permissions",
  "provider/invalid_authorization",
  "provider/invalid_checkpoint_code",
  "provider/invalid_credentials",
  "provider/invalid_file",
  "provider/invalid_parameters",
  "provider/method_not_allowed",
  "provider/resource_not_found",
  "provider/server_error",
  "provider/timeout",
  "provider/too_many_requests",
  "provider/unknown_authentication_context",
  "provider/unprocessable_entity",
];

/** The fallback row for any status/type combination classifyResponse cannot
 * place in the table above (a genuinely undocumented type). Never used for
 * a 422 — a 422 always resolves to at least `provider/unprocessable_entity`
 * via the sub-type resolver below, which fails closed to `no`/`needs_human`
 * rather than to `unknown_type`, because a 422 is still inside the
 * documented UnprocessableEntity family even when its sub-type is new.
 *
 * **THE NEST 404 (WPU3c step 4).** A route built with a wrong prefix or
 * segment answers with Unipile's own gateway's bare Nest 404 —
 * `{statusCode: 404, message: "Cannot GET /…", error: "Not Found"}` — never
 * an RFC 7807 envelope, and carrying no `type` field at all (evidence:
 * `fixtures/unipile/fake/chats_list_404.json`, mirroring the sanitised
 * `fixtures/unipile/real/chats_list_404.json` from WPU3b run 23). Because
 * `classifyResponse`'s `extractString(body, "type")` finds nothing, this
 * body can never match an `errors/*` (or any) key above by construction —
 * it always lands here, on the STATUS path, `unknown_type`/`needs_human`/
 * `record:maybe_sent`. A "Cannot GET" body is never evidence the lead or
 * account is unreachable: it says OUR url is wrong (a wrong `API_PREFIX`, a
 * stray account-id path segment, a typo'd route), not that LinkedIn or the
 * recipient said anything at all — the same "our own plumbing, not a
 * LinkedIn signal" distinction `api/resource_not_found` draws above, for the
 * same reason. */
const UNKNOWN_TYPE_ROW: TypeRow = {
  code: "unknown_type",
  delivered: "unknown",
  disposition: "needs_human",
  reason: "record:maybe_sent",
  httpStatus: null,
};

/**
 * Network-level failures: no HTTP response exists at all. Keyed by the
 * three shapes distinguished at the boundary — see `classifyNetworkError`
 * for how a caught `unknown` becomes one of these.
 */
export const UNIPILE_NETWORK_TABLE: Readonly<Record<string, TypeRow>> = {
  // UNRECONCILED (see the LEDGER_REASONS comment above): `reasons.py` has no
  // code for this event itself, only for the row's later re-claim
  // (`outbox:retry_armed`). This tick still needs *some* stop reason so
  // arrived == passed + stopped balances, so `send:not_dispatched` stays as a
  // clearly-named placeholder pending a decision on `reasons.py` — never
  // treat it as a verified member of the closed list, and never copy this
  // pattern for a new case without adding the code there first.
  connection_failed: {
    code: "connection_failed",
    delivered: "no",
    disposition: "retry_once",
    reason: "send:not_dispatched",
    httpStatus: null,
  },
  connection_dropped: {
    code: "connection_dropped",
    delivered: "unknown",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: null,
  },
  timeout: {
    code: "timeout",
    delivered: "unknown",
    disposition: "needs_human",
    reason: "record:maybe_sent",
    httpStatus: null,
  },
};

// ---------------------------------------------------------------------------
// Closed derived lists
// ---------------------------------------------------------------------------

/** The retry list is exactly two rows long, and both of them are "the
 * network write never happened": a connection error that provably never
 * reached Unipile, and a write-ahead row still `claimed` that never
 * advanced to `sending` (the caller's synthetic `claimNeverSent`). Nothing
 * may be added to this list by inference. */
export const RETRY_ONCE_CODES: readonly UnipileErrorCode[] = [
  "connection_failed",
  "claim_never_sent",
];

/**
 * The review-F3 eight, PRD §5.5's closed certainly-not-delivered list,
 * stated as eight narrative items: `content_invalid` (the 400
 * too_many_characters case), `already_connected`, `invalid_target`
 * (cannot_invite_attendee), `blocked_recipient`, `content_invalid` again
 * (422 invalid_message — same code, a second fixture case, not a second
 * entry), `resource_not_found` on the recipient, `connection_failed`, and
 * the rate-limit family (`rate_limit`, `rate_limit_api`,
 * `rate_limit_provider`) when the body was read — three codes carrying one
 * narrative item. Deduplicated, that is nine unique `UnipileErrorCode`
 * values for eight narrative items; nothing is added to this list by
 * inference, and it is not "every code with delivered no" — most rows in
 * `UNIPILE_TYPE_TABLE` carry `delivered: "no"` and are not on it. This list
 * is specifically the set review F3 called out as previously, wrongly, on a
 * retry list.
 */
export const CERTAINLY_NOT_DELIVERED_CODES: readonly UnipileErrorCode[] = [
  "content_invalid",
  "already_connected",
  "invalid_target",
  "blocked_recipient",
  "resource_not_found",
  "connection_failed",
  "rate_limit",
  "rate_limit_api",
  "rate_limit_provider",
];

/** Repeated `429 provider/*` halts the seat. `errors.ts` is stateless — it
 * cannot count "repeated" itself — so the count is the caller's job
 * (`escalateProviderRateLimit` below) and this is the threshold PRD §5.6
 * rule 8 applies. */
export const PROVIDER_RATE_LIMIT_HALT_THRESHOLD = 2;

/**
 * Substrings that mark a connection error as having provably happened
 * before any byte of the request was written (DNS resolution failure, TLS
 * handshake failure, or the OS refusing to open the socket). In a V8
 * isolate (the default Convex runtime) this is the only signal available —
 * there is no lower-level hook to ask "did any bytes leave the process".
 * WPU3b pins the real strings once a live seat has produced real Unipile
 * network failures to inspect; these are inferences until then. Anything
 * unmatched falls to `connection_dropped` (`needs_human`), because on a
 * write the fail-safe direction is parking the row for a human, never
 * re-sending it on a guess.
 */
export const PRE_CONNECT_ERROR_PATTERNS: readonly string[] = [
  "ENOTFOUND",
  "getaddrinfo",
  "EAI_AGAIN",
  "ECONNREFUSED",
  "dns",
  "tls",
  "ssl",
  "certificate",
  "unable to connect",
];

// ---------------------------------------------------------------------------
// Small, dependency-free extraction helpers
// ---------------------------------------------------------------------------

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" ? (value as Record<string, unknown>) : null;
}

function extractString(value: unknown, key: string): string | null {
  const record = asRecord(value);
  if (!record) return null;
  const field = record[key];
  return typeof field === "string" ? field : null;
}

function extractNestedErrorType(value: unknown): string | null {
  const record = asRecord(value);
  if (!record) return null;
  const errors = record["errors"];
  if (!Array.isArray(errors) || errors.length === 0) return null;
  return extractString(errors[0], "type");
}

function parseRetryAfterSeconds(headers: Record<string, string> | undefined): number | null {
  if (!headers) return null;
  for (const key of Object.keys(headers)) {
    if (key.toLowerCase() !== "retry-after") continue;
    const parsed = Number.parseInt(headers[key], 10);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function errorName(err: unknown): string | null {
  const record = asRecord(err);
  if (!record) return null;
  const name = record["name"];
  return typeof name === "string" ? name : null;
}

function errorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === "string") return err;
  return "";
}

function matchesPreConnectPattern(message: string): boolean {
  const lower = message.toLowerCase();
  return PRE_CONNECT_ERROR_PATTERNS.some((pattern) => lower.includes(pattern.toLowerCase()));
}

// ---------------------------------------------------------------------------
// The read-collapse rule, implemented exactly once
// ---------------------------------------------------------------------------

/**
 * On a read category (`profile_read`, `list_read`, `account_read`) a
 * classification whose disposition would be `needs_human` or `retry_once`
 * becomes `defer`/`no`/`indeterminate: false` — a failed read has no side
 * effect and is re-attempted on its own cadence, never parked for a human
 * or routed through the outbox retry machinery. Every other disposition
 * (`terminate`, `terminate_step`, `halt_campaign`, `halt_seat`,
 * `transition`, `defer`) passes through a read unchanged: a 404 on a
 * profile fetch still terminates the lead (§5.6 rule 6), a checkpoint on a
 * relations poll still halts the seat, a 429 on a poll still defers.
 * `reason` is deliberately left as the table wrote it — this rule changes
 * what the engine does, not why it is recorded that way.
 *
 * CONFIRMED OPEN ISSUE (round-two review finding, NOT fixed here — see the
 * module comment's "imports nothing" rule and this package's file-scope
 * restriction, both of which put `reasons.py`/`reasons.ts` out of reach of
 * this change): leaving `reason` untouched means a deferred READ still
 * carries whatever stage the WRITE-path table wrote — `classifyResponse(500,
 * "list_read")` comes back `defer`/`record:maybe_sent` (a `record`-stage
 * code documented narrowly as "a write that timed out"), and a 429 on a
 * relations poll comes back `defer`/`send:provider_429` (a `send`-stage
 * code) even though nothing was sent. PRD §3.8 fixes six stages
 * (select/govern/send/record/events/sequence) and `tools/CLAUDE.md` requires
 * every ledger reason to come from the closed per-stage list — but that list
 * has NO code at all for "a read/poll failed and will be retried on its own
 * cadence" (`EVENTS_STOPS` is only `bad_signature`/`duplicate`/`unknown_account`,
 * which is the webhook stage, not this one). This is a missing vocabulary
 * entry, not a mislabelling this function can correct by picking a
 * different existing string — every string in the closed list already
 * belongs to some other stage, so swapping one wrong attribution for
 * another fixes nothing. Adding the real code is `reasons.py`'s call first
 * (`tools/CLAUDE.md`: "a new way to drop a row means adding the code
 * first"), which is why this stays flagged rather than patched here.
 */
function applyReadCollapse(c: UnipileClassification): UnipileClassification {
  if (!isReadCategory(c.category)) return c;
  if (c.disposition !== "needs_human" && c.disposition !== "retry_once") return c;
  return { ...c, disposition: "defer", delivered: "no", indeterminate: false };
}

/**
 * `cost`: 0 for every read category (a failed read never consumes a
 * write-side attempt), 0 when the disposition is `defer` (a calendar event
 * consumes nothing), 0 when the disposition is `retry_once` (both rows on
 * that closed two-member list — `connection_failed`, a request provably
 * never written to the wire, and `claim_never_sent`, a claim that never
 * advanced to `sending` — mean nothing was ever sent, so nothing is
 * charged); 1 otherwise. A 504 on a write is cost 1, charged (its
 * disposition is `needs_human`, not `retry_once` — the write may well have
 * landed), per openclaw's conservative rule; the same 504 on `profile_read`
 * is cost 0 via the first clause.
 */
function computeCost(category: CallCategory, disposition: Disposition, code: UnipileErrorCode): 0 | 1 {
  if (isReadCategory(category)) return 0;
  if (disposition === "defer") return 0;
  if (disposition === "retry_once") return 0;
  return 1;
}

type FromRowOptions = {
  providerType: string | null;
  detail: string | null;
  reqId: string | null;
  retryAfterSeconds: number | null;
  httpStatusOverride?: number | null;
};

function fromRow(row: TypeRow, category: CallCategory, opts: FromRowOptions): UnipileClassification {
  const httpStatus = opts.httpStatusOverride !== undefined ? opts.httpStatusOverride : row.httpStatus;
  const draft: UnipileClassification = {
    code: row.code,
    delivered: row.delivered,
    disposition: row.disposition,
    reason: row.reason,
    cost: 1,
    indeterminate: false,
    category,
    httpStatus,
    providerType: opts.providerType,
    detail: opts.detail,
    reqId: opts.reqId,
    retryAfterSeconds: opts.retryAfterSeconds,
    transitionTo: row.transitionTo ?? null,
  };
  draft.indeterminate = isIndeterminateSend(draft);
  const collapsed = applyReadCollapse(draft);
  collapsed.cost = computeCost(collapsed.category, collapsed.disposition, collapsed.code);
  return collapsed;
}

// ---------------------------------------------------------------------------
// The 422 sub-type resolver — PRD Q2 stays open, and this is how it stays
// open honestly
// ---------------------------------------------------------------------------

/**
 * Note 03 §(a.3) reads `cannot_resend_yet` as a per-target duplicate-invite
 * refusal and `limit_exceeded` as the weekly quota type, correcting the
 * prior-art file's reversed reading; Unipile does not document which type
 * comes back at the weekly invitation ceiling, so this file follows note 03
 * until WPU3b captures a real live 422 and pins it in a fixture.
 *
 * Resolution order for a 422, matching the unit spec exactly: (1) `body.type`
 * matching an `errors/*`-style key directly in `UNIPILE_TYPE_TABLE`; (2)
 * when `body.type` is the generic `provider/unprocessable_entity` wrapper,
 * look for a sub-type in `body.code`, `body.detail` or
 * `body.errors?.[0]?.type` and match that against the same table; (3) no
 * match anywhere → `unprocessable_entity`/`needs_human`, which fails closed
 * and is exactly the signal WPU3b is meant to capture from the first real
 * live 422.
 */
function resolve422(body: unknown, bodyRead: boolean, rawType: string | null): { row: TypeRow; providerType: string | null } {
  if (bodyRead && rawType !== null && rawType !== "provider/unprocessable_entity") {
    const direct = UNIPILE_TYPE_TABLE[rawType];
    if (direct) return { row: direct, providerType: rawType };
  }
  if (bodyRead && rawType === "provider/unprocessable_entity") {
    const candidates = [
      extractString(body, "code"),
      extractString(body, "detail"),
      extractNestedErrorType(body),
    ];
    for (const candidate of candidates) {
      if (candidate && UNIPILE_TYPE_TABLE[candidate]) {
        return { row: UNIPILE_TYPE_TABLE[candidate], providerType: rawType };
      }
    }
  }
  // Step 3: fails closed. A 422 is always inside the documented
  // UnprocessableEntity family, so the fallback is the generic row, never
  // `unknown_type`.
  return { row: UNIPILE_TYPE_TABLE["provider/unprocessable_entity"], providerType: rawType };
}

// ---------------------------------------------------------------------------
// Public classifiers
// ---------------------------------------------------------------------------

export function classifyResponse(input: {
  status: number;
  body: unknown;
  bodyRead: boolean;
  headers?: Record<string, string>;
  category: CallCategory;
}): UnipileClassification {
  const { status, body, bodyRead, headers, category } = input;
  const rawType = bodyRead ? extractString(body, "type") : null;
  const detail = bodyRead ? extractString(body, "detail") : null;
  const reqId = bodyRead ? extractString(body, "req_id") : null;
  const retryAfterSeconds = parseRetryAfterSeconds(headers);

  let row: TypeRow;
  let providerType: string | null;

  if (status === 422) {
    const resolved = resolve422(body, bodyRead, rawType);
    row = resolved.row;
    providerType = resolved.providerType;
  } else if (rawType !== null && UNIPILE_TYPE_TABLE[rawType]) {
    row = UNIPILE_TYPE_TABLE[rawType];
    providerType = rawType;
  } else {
    row = UNKNOWN_TYPE_ROW;
    providerType = rawType;
  }

  return fromRow(row, category, {
    providerType,
    detail,
    reqId,
    retryAfterSeconds,
    httpStatusOverride: status,
  });
}

/**
 * Classifies a caught network-level failure (no HTTP response at all).
 * `err.name === "AbortError" | "TimeoutError"` is our own `AbortSignal`
 * firing, distinguished from a message-pattern match because it is not a
 * pre-connect signal in the same sense — it means we gave up waiting, not
 * that the socket never opened. Anything matching
 * `PRE_CONNECT_ERROR_PATTERNS` is `connection_failed` (the one network
 * retry_once); everything else is `connection_dropped` — unknown, parked,
 * never retried on a guess.
 */
export function classifyNetworkError(err: unknown, category: CallCategory): UnipileClassification {
  const name = errorName(err);
  const message = errorMessage(err);

  let key: "timeout" | "connection_failed" | "connection_dropped";
  if (name === "AbortError" || name === "TimeoutError") {
    key = "timeout";
  } else if (matchesPreConnectPattern(message)) {
    key = "connection_failed";
  } else {
    key = "connection_dropped";
  }

  return fromRow(UNIPILE_NETWORK_TABLE[key], category, {
    providerType: null,
    detail: null,
    reqId: null,
    retryAfterSeconds: null,
    httpStatusOverride: null,
  });
}

/**
 * The synthetic classification for a write-ahead outbox row that was still
 * `claimed` and never advanced to `sending`: the process died before
 * `beginSend` committed and no fetch was ever issued, so nothing can have
 * landed. Cost is always 0 — nothing was ever sent.
 *
 * UNRECONCILED (see the LEDGER_REASONS comment above): `outbox:claim_never_sent`
 * is not a member of `reasons.py`'s closed `outbox` set (`outbox:already_claimed`,
 * `outbox:seat_attempt_in_flight`, `outbox:retry_armed`) — kept as a
 * clearly-named placeholder for this tick's stop pending a decision on
 * `reasons.py`, not a verified closed-list member.
 */
export function classifyClaimNeverSent(category: CallCategory): UnipileClassification {
  const row: TypeRow = {
    code: "claim_never_sent",
    delivered: "no",
    disposition: "retry_once",
    reason: "outbox:claim_never_sent",
    httpStatus: null,
  };
  return fromRow(row, category, {
    providerType: null,
    detail: null,
    reqId: null,
    retryAfterSeconds: null,
    httpStatusOverride: null,
  });
}

/**
 * Deliberately narrow (openclaw, ported verbatim in spirit): true iff the
 * category is a write category AND either the classification's code is
 * `timeout` OR the raw HTTP status was 504. Never 500, never 502, never a
 * dropped connection: those are `delivered: "unknown"` and `needs_human`,
 * but they are not indeterminate and do not enter §5.5's verify-before-retry
 * recipe. Over-applying this stalls the queue by routing ordinary 5xx
 * failures into a recipe meant for "the write may have landed but the
 * connection died before we heard back" — a much narrower claim than
 * "something went wrong server-side".
 *
 * `code === "timeout"` covers every row that means this on purpose: the
 * provider's own `errors/request_timeout` (httpStatus null), the two
 * documented 504 rows (`api/proxy_timeout`, `provider/timeout`), AND our own
 * `AbortSignal` firing before Unipile ever answered (`UNIPILE_NETWORK_TABLE.timeout`,
 * also httpStatus null, providerType null). All four are the identical event from
 * the caller's point of view — the request was on the wire and we stopped waiting
 * for an answer.
 *
 * The `|| c.httpStatus === 504` half is the fix for a real gap (round-two
 * review finding): PRD line 3370 and note 03 §(a.3) both define this class
 * as "`errors/request_timeout` **or HTTP 504**", but a bare `code === "timeout"`
 * check only ever fires when the response body parses as an RFC 7807 envelope
 * whose `type` we hold. A genuine gateway 504 with an unparseable body — a
 * Cloudflare/proxy HTML page, an empty body, or JSON whose `type` is not one
 * we recognise — falls through `classifyResponse` to `UNKNOWN_TYPE_ROW`
 * (`code: "unknown_type"`), and the bare code check missed it: a timed-out
 * write that may well have landed was recorded as an ordinary failure rather
 * than `indeterminate`, which is exactly the double-send risk the 601-request
 * incident in §5.5 is cited for. Checking the actual wire status alongside
 * the parsed code closes that gap regardless of what shape the body was.
 */
export function isIndeterminateSend(c: UnipileClassification): boolean {
  return (c.code === "timeout" || c.httpStatus === 504) && isWriteCategory(c.category);
}

/**
 * `errors.ts` is stateless, so "repeated 429 provider/*" cannot be decided
 * inside `classifyResponse` — the caller (WPU4/WPU5) holds the rolling
 * count. When the count of recent `rate_limit_provider` classifications on
 * this seat reaches `PROVIDER_RATE_LIMIT_HALT_THRESHOLD`, escalate to a
 * seat halt; otherwise the classification passes through unchanged. Every
 * other code passes through unchanged regardless of count.
 */
export function escalateProviderRateLimit(
  c: UnipileClassification,
  recentSameCodeCount: number,
): UnipileClassification {
  if (c.code === "rate_limit_provider" && recentSameCodeCount >= PROVIDER_RATE_LIMIT_HALT_THRESHOLD) {
    return { ...c, disposition: "halt_seat", reason: "send:checkpoint" };
  }
  return c;
}

// Failure dispositions that close the step on a certainly-not-delivered
// send: the outbox row ends `failed`, not `needs_human` (2026-10-23).
// halt_seat/halt_campaign/defer stay `needs_human`: the row still blocks
// something a person has to look at.
export const CLOSED_NOT_SENT_DISPOSITIONS: ReadonlySet<string> = new Set(["terminate", "terminate_step", "transition"]);
