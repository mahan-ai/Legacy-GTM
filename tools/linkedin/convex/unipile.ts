// convex/unipile.ts — the fourteen-method transport (WPU3c-U2, PRD §3.2 "Transport"),
// re-cut from Unipile v2 to Unipile v1.
//
// WHAT THIS FILE IS.
//
// 1. This is a Unipile **v1** transport, a thin `fetch` wrapper in the DEFAULT Convex
//    runtime. The base URL every call is built from is
//    `normalizeBaseUrl(UNIPILE_DSN) + API_PREFIX`, `API_PREFIX = "/api/v1"`.
//    Authority: `context/process/decisions.md` 2026-09-18 13:43 ("Wire contract is
//    Unipile v1; D2's v2 is not reachable with our key") and 14:23 ("WPU3c design
//    questions, answered"), settled against `tools/linkedin/runs/2026-09-18-wpu3b-30.json`
//    (the newest --apply report, the authority on which routes answered what). The prior
//    version of this file claimed "v2 is a docs label for object shapes, not a URL" —
//    run 23 disproved that live: `GET https://api.unipile.com/v2/accounts` with our key
//    returns `401 api/invalid_credentials`, and every account-in-path route this file used
//    to build (`/api/v1/{account_id}/users/…`) 404s with a bare Nest "Cannot GET" — those
//    are v2 paths glued onto the v1 prefix. Only the org-level routes (`/accounts`,
//    `/webhooks`, `/chats`) happened to exist under both versions, which is what made the
//    old conclusion look true until a genuinely account-scoped v2 path was tried live.
//
// 2. **The account-selection rule, stated once:** `account_id` is a QUERY param on every
//    GET and DELETE, a BODY field on every POST, and NEVER a path segment. No
//    `https://api.unipile.com` host and no `${cfg.accountId}` path segment may survive
//    anywhere in this file.
//
// 3. **The renamed-field table**, v2 name → v1 name, so WPU4/WPU5/WPU7/WPU9 specs can be
//    re-read against it:
//      - `SentInvitation`: `user.id` → `invited_user_id`; `user.public_identifier` →
//        `invited_user_public_id`; `message` → `invitation_text`; `created_at` (a number)
//        → `parsed_datetime` (an ISO string) — PLUS a new human-prose `date` field
//        ("Sent 1 month ago") that must NEVER be parsed as a timestamp.
//      - `UserRelation`: `user.id` → `member_id`; `user.public_identifier` →
//        `public_identifier`; `member_urn` and `connection_urn` are now present at the
//        TOP LEVEL (v2 nested everything under `user`, and `UserRelation` had no
//        `member_urn` at all).
//      - `Message`: `is_sender` — a boolean on v2 — is an **int `0 | 1`** on v1.
//      - `Account`: top-level `status` → `sources[].status` (an array, one entry per
//        provider connection); `is_locked` → **gone, no v1 equivalent at all**.
//    The nested `UnipileRelationUser` type v2 needed is deleted outright: v1 has no
//    nested `user` object anywhere.
//
// 4. **The probe-disagreement section** — every place this file and
//    `tools/linkedin/probe/http.py` differ, and which run report settled it:
//      (a) the probe always sends `notify=true|false` explicitly on the profile route,
//          and run 30 issued `notify=false`; this file now sends `notify` UNCONDITIONALLY,
//          defaulting to `false`, instead of omitting it the way the old v2 version did.
//      (b) `listSentInvitations` LOSES its `offset` argument. v1 is cursor-only, `limit`
//          1–250 (`userscontroller_listalluserinvitationssent.md`); `offset` was a
//          v2-only convention the old header cited from note 05 §1.2, and it has no v1
//          meaning on this route.
//      (c) `createHostedAuthLink`, `listWebhooks` and `createWebhook` exist in this file
//          with NO probe route builder — the probe never needed to create a seat or a
//          webhook subscription. Settled by `2026-09-18-wpu3b-part-a.json` and run 30's
//          `read:webhooks:1` row, both of which exercised these routes directly against
//          the reference rather than through the probe's route table.
//      (d) Unipile's reference documents the invite-success response as HTTP 200; both
//          real invites in run 30 came back **201**. This file accepts any 2xx on every
//          write and never keys behaviour off the exact success code.
//
// 5. `requestId` is **always null on v1**: none of the 21 sanitised real responses under
//    `fixtures/unipile/real/` carried an `x-request-id` header (nor `x-ratelimit-*`, nor
//    `retry-after` — PRD Q10 stays open; the governor is the rate limiter of record, not
//    this transport). The field stays on `UnipileOk` for shape stability across the v1/v2
//    cut, but nothing anywhere may branch on it.
//
// 6. The unchanged invariants, kept verbatim in spirit: this file registers NO Convex
//    function (no `query`, `mutation` or `action` — a registered `action` would put a
//    LinkedIn write on the public internet); no `ctx`, no `ctx.db`; no retries, no
//    backoff, no sleeps, no jitter (the 400–1500 ms per-call jitter is send.ts/WPU4's job,
//    never this file's); every method returns a discriminated `UnipileResult` and NEVER
//    throws, not even on a network failure; this file never logs `cfg.apiKey`, any
//    `X-API-KEY` header value, a hosted-auth `url`, or the `headers` array passed to
//    `createWebhook` (all bearer-token-grade secrets); and this file never adds
//    `"use node"` — `fetch` and `FormData` are both in the default Convex runtime (note
//    08 §4.3), and Node would cut this function's memory ceiling from 512 MiB to 64 MiB,
//    add cold starts, and double the compute rate, for no capability this transport needs.

import { env } from "./_generated/server";
import {
  classifyResponse,
  classifyNetworkError,
  type UnipileClassification,
  type CallCategory,
} from "./errors";

// ---------------------------------------------------------------------------
// Shared types. `UnipileConfig` is what WPU4/WPU5 construct (directly, or through
// `loadConfigFromEnv`) and pass into every method below — the transport itself never
// reads `env` except inside `loadConfigFromEnv`, which is the one bridge. Kept
// byte-identical in shape across the v1 cut, same as `UnipileOk`, `UnipileFail`,
// `UnipileResult` and `Page` below.
// ---------------------------------------------------------------------------

export type UnipileConfig = {
  baseUrl: string;
  apiKey: string;
  accountId: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
};

export type UnipileOk<T> = {
  ok: true;
  status: number;
  data: T;
  usagePercent: number | null;
  // ALWAYS null on v1 — see file header point 5. Kept for shape stability; never
  // branched on.
  requestId: string | null;
};

export type UnipileFail = {
  ok: false;
  status: number | null;
  error: UnipileClassification;
  body: unknown;
};

export type UnipileResult<T> = UnipileOk<T> | UnipileFail;

export type Page<T> = {
  items: T[];
  cursor: string | null;
  // `/accounts` is the one list route evidenced to carry these
  // (fixtures/unipile/real/accounts_list.json: `total_count`, `status_counts`).
  // `null` on every other route — nothing evidences these fields existing anywhere
  // else on v1 either.
  totalCount: number | null;
  statusCounts: Record<string, number> | null;
};

// Single source of truth for the wire prefix. Every URL in this file is built from
// this constant, and every test asserts against the same constant, so a future
// prefix change is still a one-line fix and no test hardcodes it.
export const API_PREFIX = "/api/v1";

// ---------------------------------------------------------------------------
// Domain types returned by the fourteen methods. Field names are Unipile's own
// snake_case on every read. Re-cut to the v1 shapes the real fixtures show
// (`fixtures/unipile/real/`, WPU3b run 30) — see the evidence file cited on each type.
// ---------------------------------------------------------------------------

/**
 * v1 `UserProfile` (evidence: `fixtures/unipile/real/profile_recipient_a.json`,
 * `profile_recipient_b.json`). `member_urn` is REQUIRED — PRD Q14 answered yes in run
 * 30, observed present on both a profile read and a relation-list item; the old v2
 * type left it optional because note 05 could not confirm it on every v2 object, and
 * that uncertainty is gone on v1.
 *
 * `network_distance` stays a bare `string`, NOT narrowed to a union: the WPU3b live
 * probe observed exactly `"SECOND_DEGREE"` on the wire in run 30's contract sweep.
 * Unipile's own reference documents several other values (`FIRST_DEGREE`, `SELF`,
 * `OUT_OF_NETWORK`, …) that this tenant has never actually sent us — narrowing to a
 * union of values nobody has enumerated live would be a guess wearing a type's
 * clothes, exactly what note 05's own methodology forbids.
 */
export type UnipileProfile = {
  object: "UserProfile";
  provider: string;
  provider_id: string;
  public_identifier: string;
  member_urn: string;
  first_name: string;
  last_name: string;
  headline?: string;
  network_distance: string;
  is_relationship: boolean;
  is_self: boolean;
  [k: string]: unknown;
};

/**
 * v1 `InvitationSent` (evidence: `fixtures/unipile/real/invitations_sent_page.json`,
 * `invite_ok_no_note.json`). FLAT — no nested `user` object, unlike v2's
 * `RelationRequest`. See the file header's renamed-field table for the full
 * v2→v1 mapping.
 *
 * `date` carries provider prose ("Sent 1 month ago", "Sent today") — it must NEVER
 * be parsed as a timestamp. `parsed_datetime` (an ISO string) is the only field on
 * this type a caller may read as a timestamp.
 */
export type SentInvitation = {
  object: "InvitationSent";
  id: string;
  date: string;
  parsed_datetime: string;
  invitation_text: string | null;
  invited_user: string;
  // null on some live rows (2026-10-19 S1); poll.ts skips those.
  invited_user_id: string | null;
  invited_user_public_id: string;
  invited_user_profile_picture_url?: string;
  invited_user_description?: string;
  [k: string]: unknown;
};

/**
 * v1 `UserRelation` (evidence: `fixtures/unipile/real/relations_page.json`). FLAT —
 * `member_id`/`member_urn`/`connection_urn`/`public_identifier` are all top-level;
 * v2 nested the equivalent fields under a `user` object and exposed no `member_urn`
 * at all. `member_id` is the join key against `UnipileProfile.provider_id` — the
 * same identifier space, per note 05's "identifiers that persist" analysis, now
 * carried under a different field name on this object.
 *
 * `created_at` is a NUMBER (epoch millis) here, unlike `SentInvitation.parsed_datetime`
 * (an ISO string) — the two list types do not share a timestamp convention.
 */
export type UserRelation = {
  object: "UserRelation";
  connection_urn: string;
  created_at: number;
  first_name: string;
  last_name: string;
  member_id: string;
  member_urn: string;
  headline?: string;
  public_identifier: string;
  public_profile_url?: string;
  profile_picture_url?: string;
  [k: string]: unknown;
};

/** v1 `Chat` (evidence: `fixtures/unipile/real/chats_list.json`). */
export type Chat = {
  object: "Chat";
  id: string;
  account_id: string;
  account_type: string;
  provider_id: string;
  attendee_provider_id: string;
  timestamp: string;
  type: number;
  folder: string[];
  name: string | null;
  muted_until: string | null;
  unread: number;
  unread_count: number;
  archived: number;
  read_only: number;
  pinned: number;
  [k: string]: unknown;
};

/**
 * v1 `Message` (evidence: `fixtures/unipile/real/chat_messages_page.json`).
 * `is_sender` is an **int `0 | 1`**, not a boolean — see the file header's
 * renamed-field table. Never write `if (message.is_sender)` against this type:
 * `0` is falsy and `1` is truthy in plain JS, so a naive truthiness test happens to
 * work today, but `is_sender` arriving as the STRING `"0"` from any future provider
 * quirk would be truthy and silently wrong — always compare with `=== 1`, which is
 * exactly what `isFromUs` below does and the only reason it exists as a named
 * export instead of an inline check at every call site.
 */
export type Message = {
  object: "Message";
  id: string;
  chat_id: string;
  account_id: string;
  is_sender: number;
  message_type:
    | "MESSAGE"
    | "INVITATION"
    | "INMAIL"
    | "INMAIL_REPLY"
    | "INMAIL_DECLINE"
    | "INMAIL_ACCEPT"
    | null;
  sender_id?: string;
  sender_attendee_id?: string;
  attendee_type?: string;
  attendee_distance?: number;
  text?: string;
  timestamp?: string;
  seen: number;
  delivered: number;
  hidden: number;
  deleted: number;
  edited: number;
  is_event: number;
  [k: string]: unknown;
};

/**
 * The one correct way to ask "did we send this message?" on v1. `is_sender` is an
 * int on the wire (`0 | 1`), not a boolean — a bare `if (m.is_sender)` is a defect
 * waiting for `0` to be falsy in one branch and a stringly-typed `"0"` to be truthy
 * in another. Every caller holding a typed `Message` (WPU4, WPU5's reconciler) uses
 * this function instead of reading the field directly. WPU6's webhook ingress
 * (events.ts) works from an untyped JSON payload, not a parsed `Message`, so it
 * cannot call this function directly — it duplicates the identical `=== 1`/`=== 0`
 * comparison inline instead of a truthiness check.
 */
export function isFromUs(m: Message): boolean {
  return m.is_sender === 1;
}

/** One entry of `UnipileAccount.sources`. `accountscontroller_getaccountbyid.md`
 * documents this as the per-provider-connection health record — v1 replaces the old
 * top-level `status`/`is_locked` pair with this array entirely. */
export type UnipileAccountSource = {
  id: string;
  status: "OK" | "STOPPED" | "ERROR" | "CREDENTIALS" | "PERMISSIONS" | "CONNECTING";
};

/**
 * v1 `Account` (evidence: `fixtures/unipile/real/account_get.json`,
 * `accounts_list.json`). The v2 `status`, `is_locked`, `auto_proxy_country` and
 * `metadata` fields are DELETED — none of them are on the live v1 body. Health now
 * lives entirely in `sources[]`; see `seatPresenceOf` below, the one place that
 * array is turned into a single presence value.
 */
export type UnipileAccount = {
  object: "Account";
  id: string;
  name: string;
  type: string;
  created_at: string;
  sources: UnipileAccountSource[];
  groups: string[];
  connection_params: {
    im?: {
      id?: string;
      publicIdentifier?: string;
      username?: string;
      connection_method?: string;
      premiumFeatures?: string[];
      organizations?: unknown[];
      proxy?: { country?: string };
    };
  };
  [k: string]: unknown;
};

/**
 * The closed set of seat-presence values `seatPresenceOf` can return. Deliberately
 * NOT the raw `sources[].status` vocabulary: this is the single collapsed value
 * WPU7's seat-health poll reads, and giving it its own name keeps the collapsing
 * rule in exactly one place (this function) rather than re-implemented at every
 * caller.
 */
export type SeatPresence = "running" | "connecting" | "credentials" | "stopped" | "errored" | "unknown";

/**
 * The ONLY place the `sources[]` → single-presence mapping lives (decisions.md
 * 2026-09-18 14:23). Precedence, most severe first: any source `ERROR` → `"errored"`;
 * else any `CREDENTIALS` or `PERMISSIONS` → `"credentials"`; else any `STOPPED` →
 * `"stopped"`; else any `CONNECTING` → `"connecting"`; else at least one source and
 * every source `OK` → `"running"`; an empty or unreadable `sources` array →
 * `"unknown"`.
 *
 * v1 exposes NO lock signal at all — `is_locked` has no v1 source. `govern:seat_locked`
 * can therefore only ever be set by a human (through the control verbs) or by a
 * webhook/error-taxonomy `halt_seat` disposition, never by a poll of this function's
 * result. This is an open item in the plan (decisions.md 2026-09-18 14:23); this
 * function does not invent a substitute signal.
 */
export function seatPresenceOf(account: UnipileAccount): SeatPresence {
  const sources = Array.isArray(account.sources) ? account.sources : [];
  if (sources.length === 0) return "unknown";

  const statuses = sources.map((s) => s?.status);
  if (statuses.some((s) => s === "ERROR")) return "errored";
  if (statuses.some((s) => s === "CREDENTIALS" || s === "PERMISSIONS")) return "credentials";
  if (statuses.some((s) => s === "STOPPED")) return "stopped";
  if (statuses.some((s) => s === "CONNECTING")) return "connecting";
  if (statuses.every((s) => s === "OK")) return "running";
  return "unknown";
}

// ---------------------------------------------------------------------------
// Config loading. Every method below takes an explicit `UnipileConfig`, so the
// tests never need `env` at all — this function is the ONLY place this module reads
// the environment. Unchanged across the v1 cut.
// ---------------------------------------------------------------------------

/**
 * Accepts a DSN as either a bare `host:port` ("api64.unipile.com:19404") or a
 * value that already carries a scheme ("https://api64.unipile.com:19404"), and
 * never doubles the scheme either way. The real `.env` value of `UNIPILE_DSN`
 * already includes "https://" — building the base URL by unconditionally
 * prepending "https://" builds `https://https://…` and fails every call outright.
 */
export function normalizeBaseUrl(dsn: string): string {
  const trimmed = dsn.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
}

export function loadConfigFromEnv(
  accountId: string,
  overrides?: Partial<UnipileConfig>,
): UnipileConfig {
  return {
    baseUrl: overrides?.baseUrl ?? normalizeBaseUrl(env.UNIPILE_DSN),
    apiKey: overrides?.apiKey ?? env.UNIPILE_API_KEY,
    accountId: overrides?.accountId ?? accountId,
    timeoutMs: overrides?.timeoutMs,
    fetchImpl: overrides?.fetchImpl,
  };
}

// ---------------------------------------------------------------------------
// Logging. NEVER LOG: cfg.apiKey, the X-API-KEY header, a hosted-auth `url`, the
// `headers` array passed to `createWebhook`, or any outbound note/message text.
// `redact` is the one gate every log line in this file goes through.
// ---------------------------------------------------------------------------

function redact(text: string, secrets: Array<string | undefined>): string {
  let out = text;
  for (const secret of secrets) {
    if (secret) out = out.split(secret).join("[redacted]");
  }
  return out;
}

// ---------------------------------------------------------------------------
// The one shared request helper. Every method below calls this and nothing else
// talks to `fetch`.
// ---------------------------------------------------------------------------

/**
 * A `multipart/form-data` body marker. `POST /chats` and `POST /chats/{id}/messages`
 * are the only two v1 write routes that take multipart instead of JSON (their
 * reference pages declare no JSON variant and accept binary attachments this
 * transport never sends). Constructing one through `multipart()` rather than a bare
 * object keeps `request()`'s JSON-vs-multipart branch exhaustive and typo-proof —
 * nothing can accidentally look like a `MultipartBody` by having the wrong shape.
 */
export type MultipartBody = { __multipart: true; fields: Record<string, string | string[]> };

export function multipart(fields: Record<string, string | string[]>): MultipartBody {
  return { __multipart: true, fields };
}

function isMultipartBody(body: unknown): body is MultipartBody {
  return (
    typeof body === "object" &&
    body !== null &&
    (body as Record<string, unknown>).__multipart === true
  );
}

type RequestArgs = {
  method: "GET" | "POST" | "DELETE";
  path: string;
  query?: Record<string, string | number | boolean | undefined>;
  body?: unknown;
  category: CallCategory;
};

function buildUrl(baseUrl: string, path: string, query?: RequestArgs["query"]): string {
  let url = `${baseUrl}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

async function request<T>(cfg: UnipileConfig, args: RequestArgs): Promise<UnipileResult<T>> {
  const { method, path, query, body, category } = args;
  const url = buildUrl(cfg.baseUrl, path, query);

  const headers: Record<string, string> = {
    "X-API-KEY": cfg.apiKey,
    accept: "application/json",
    // A bare, browser-less request is exactly what tripped the finder's vendors
    // (tools/finder). A real User-Agent stays on every call.
    "User-Agent": "nairon-linkedin-engine/1.0",
  };

  const hasBody = body !== undefined;
  let fetchBody: BodyInit | undefined;

  if (hasBody && isMultipartBody(body)) {
    // NEVER set content-type ourselves for a multipart body — `fetch` has to
    // generate the boundary from the `FormData` instance, and a hand-set header
    // here would carry no boundary and break every multipart write. One `append`
    // per element of an array value, the repeated-part encoding
    // `tools/linkedin/probe/http.py`'s `encode_multipart` used and that run 30
    // proved reaches LinkedIn (`POST /chats` came back 422 about the recipient,
    // not 400 about the field shape).
    const form = new FormData();
    for (const [key, value] of Object.entries(body.fields)) {
      const values = Array.isArray(value) ? value : [value];
      for (const v of values) form.append(key, v);
    }
    fetchBody = form;
  } else if (hasBody) {
    headers["content-type"] = "application/json";
    fetchBody = JSON.stringify(body);
  }

  const timeoutMs = cfg.timeoutMs ?? 30_000;
  // Resolved PER CALL, never captured at module scope, or vi.stubGlobal will not take.
  const fetchImpl = cfg.fetchImpl ?? globalThis.fetch;

  let signal: AbortSignal;
  let fallbackTimer: ReturnType<typeof setTimeout> | undefined;
  if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
    signal = AbortSignal.timeout(timeoutMs);
  } else {
    // Edge-runtime fallback: AbortController + setTimeout, for an environment
    // where AbortSignal.timeout is absent.
    const controller = new AbortController();
    fallbackTimer = setTimeout(() => controller.abort(), timeoutMs);
    signal = controller.signal;
  }

  // Catch absolutely everything so this function can never reject.
  try {
    const res = await fetchImpl(url, {
      method,
      headers,
      body: fetchBody,
      signal,
    });
    if (fallbackTimer) clearTimeout(fallbackTimer);

    // Read the body honestly: a body we could NOT read is what makes `delivered`
    // "unknown" rather than "no" downstream in errors.ts, and that distinction is
    // load-bearing (PRD §5.5).
    let rawText: string | null = null;
    try {
      rawText = await res.text();
    } catch {
      rawText = null;
    }
    const bodyRead = rawText !== null;

    let parsedBody: unknown = null;
    if (bodyRead && rawText!.length > 0) {
      try {
        parsedBody = JSON.parse(rawText!);
      } catch {
        parsedBody = rawText;
      }
    }

    if (!res.ok) {
      const error = classifyResponse({
        status: res.status,
        body: parsedBody,
        bodyRead,
        headers: Object.fromEntries(res.headers),
        category,
      });
      return { ok: false, status: res.status, error, body: parsedBody };
    }

    return {
      ok: true,
      status: res.status,
      data: parsedBody as T,
      usagePercent: null,
      // ALWAYS null on v1 (file header point 5) — no sanitised real response ever
      // carried this header. Read honestly rather than hardcoded, so a future
      // Unipile change that starts sending it is picked up without a code change.
      requestId: res.headers.get("x-request-id") ?? null,
    };
  } catch (err) {
    if (fallbackTimer) clearTimeout(fallbackTimer);
    const error = classifyNetworkError(err, category);
    return { ok: false, status: null, error, body: null };
  }
}

/**
 * Wraps `request` for every list route, normalising the `{object, items, cursor}`
 * page envelope (evidence: every `real/*_page.json` and `*_list.json` fixture).
 * `total_count`/`status_counts` are read opportunistically for every list route
 * and come back `null` on any route besides `/accounts`, the only one that sends
 * them (`Page<T>`'s own doc comment).
 *
 * A body that could not be read, that read as non-JSON text, or that arrived in
 * any other envelope all lack a real `items` array on the parsed object —
 * indistinguishable from `?? []` unless checked explicitly. PRD §5.5 makes
 * absence from a list load-bearing evidence (an invitation no longer on the sent
 * list means accepted OR declined OR withdrawn, never simply "not sent"), so an
 * unreadable page is treated as malformed, never as an empty one (round-one
 * review F6). A genuinely empty final page (`{items: [], cursor: null}`) still
 * passes, since `Array.isArray([])` is true.
 */
async function requestPage<T>(cfg: UnipileConfig, args: RequestArgs): Promise<UnipileResult<Page<T>>> {
  const result = await request<Record<string, unknown>>(cfg, args);
  if (!result.ok) return result;

  const body = result.data;
  const items = body !== null && typeof body === "object" ? (body as Record<string, unknown>).items : undefined;
  if (!Array.isArray(items)) {
    return malformedOkBody(result.status, args.category, body);
  }
  const cursorField = (body as Record<string, unknown>).cursor;
  const cursor = typeof cursorField === "string" ? cursorField : null;

  const totalCountField = (body as Record<string, unknown>).total_count;
  const totalCount = typeof totalCountField === "number" ? totalCountField : null;

  const statusCountsField = (body as Record<string, unknown>).status_counts;
  const statusCounts = isUsableObject(statusCountsField) ? (statusCountsField as Record<string, number>) : null;

  return { ...result, data: { items: items as T[], cursor, totalCount, statusCounts } };
}

/**
 * A local guard for the "2xx, but the body is empty, non-object, or missing the
 * field(s) the caller depends on" case. `request()` has already returned `ok: true`
 * here — nothing HTTP failed — so this exists purely to keep the write methods below
 * from dereferencing a field on a `null`/malformed body, which is what breaks this
 * file's own "never throws" contract. `classifyResponse` with `bodyRead: false` and no
 * `type` always falls through to `UNKNOWN_TYPE_ROW` (`delivered: "unknown"`,
 * `disposition: "needs_human"`) — the same fail-safe-to-a-human outcome PRD §5.5 wants
 * for any outcome this file cannot read cleanly, reusing the closed taxonomy rather
 * than inventing a new code for it.
 */
function malformedOkBody(status: number, category: CallCategory, body: unknown): UnipileFail {
  const error = classifyResponse({ status, body: null, bodyRead: false, headers: {}, category });
  return { ok: false, status, error, body };
}

/** Reads one field off a parsed response body without ever throwing on a `null` or
 * non-object body. */
function fieldOf(body: unknown, key: string): unknown {
  return body !== null && typeof body === "object" ? (body as Record<string, unknown>)[key] : undefined;
}

/** True for a body a caller can safely read fields off. `request()` returns
 * `ok: true` with `data` set to `null` (an unreadable or empty 2xx body) or to the
 * raw string (a non-JSON 2xx body), and neither shape is the object type the
 * declared return type promises. */
function isUsableObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * A local guard that never reaches Unipile: builds a classifyResponse-shaped
 * failure from a synthetic 400, so a caller-side precondition failure comes back
 * through the exact same `UnipileFail` shape as a real one, using an error type
 * already in the closed RFC 7807 table (errors.ts) rather than inventing a new one.
 *
 * The type string is `"errors/invalid_parameters"` — the v1-documented spelling
 * (400 on every write page), not the old v2-era `"api/invalid_parameters"`. U3 owns
 * `errors.ts` and guarantees that key exists in `UNIPILE_TYPE_TABLE` with the same
 * `TypeRow` the old key had; this file only changes the string it passes in.
 */
function localGuardFailure(category: CallCategory, type: string, detail: string): UnipileFail {
  const error = classifyResponse({
    status: 400,
    body: { type, detail },
    bodyRead: true,
    headers: {},
    category,
  });
  return { ok: false, status: 400, error, body: { type, detail } };
}

// A genuine LinkedIn provider id (note 05 §6.4) is a single alphanumeric token with
// no separators. A URL contains "://" or "linkedin.com" or a "/"; a public-identifier
// vanity slug is lowercase, hyphen-separated. Either shape is a caller mistake this
// transport refuses locally rather than sending on to Unipile.
function looksLikeUrlOrSlug(value: string): boolean {
  const looksLikeUrl =
    /^https?:\/\//i.test(value) || value.includes("linkedin.com") || value.includes("/");
  const looksLikeSlug = /^[a-z0-9]+(-[a-z0-9]+)+$/.test(value);
  return looksLikeUrl || looksLikeSlug;
}

/**
 * True for a provider id of ANOTHER LinkedIn product: Sales Navigator `ACw…`
 * or Recruiter `AE…` (Unipile docs/users-overview: "Each user has a multiple
 * fixed provider ID for Classic, Recruiter and Sales Navigator ... Sales
 * Navigator: ACw... Recruiter: AE... Classic: ACo...(and since few time
 * ADo...)"). Our seats send on classic, where such an id is not the
 * person's id: an invite with it fails, and the accept join (relations
 * `member_id`, classic) would never match it. The finder's Short-mode
 * profile URLs carry exactly these `ACw…` ids, so the invite path
 * (send.ts `run`) refuses one coming back from a profile fetch rather than
 * storing it as the enrollment's provider id.
 */
export function isNonClassicProviderId(value: string): boolean {
  return value.startsWith("ACw") || value.startsWith("AE");
}

// ---------------------------------------------------------------------------
// The fourteen methods (`enc = encodeURIComponent`).
// ---------------------------------------------------------------------------

/**
 * The profile fetch IS the profile view (note 03 §(b.8)): there is no separate
 * "view a profile" step. `notify` is sent UNCONDITIONALLY (file header point 4a),
 * defaulting to `false` when the caller omits it — the old v2 version omitted the
 * param entirely on that path, which the probe never does.
 */
export async function getProfile(
  cfg: UnipileConfig,
  args: { identifier: string; notify?: boolean },
): Promise<UnipileResult<UnipileProfile>> {
  const result = await request<UnipileProfile>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/users/${encodeURIComponent(args.identifier)}`,
    query: { account_id: cfg.accountId, notify: args.notify ?? false },
    category: "profile_read",
  });
  if (!result.ok) return result;
  // A 2xx with a null/non-object/non-JSON body (see `isUsableObject`) is not a
  // real profile: return it through the same malformed-body path the write
  // methods already use, rather than handing back an object whose fields
  // (`network_distance` etc., WPU5's accept check) throw on first read.
  //
  // `provider_id` specifically is required, not merely presence-checked: it
  // is the join key WPU5's accept check and every downstream caller
  // (`sendInvitation`'s `looksLikeUrlOrSlug` guard included) reads off this
  // result without re-validating it. A `{}` 2xx body passed `isUsableObject`
  // alone and came back `ok: true` with `provider_id: undefined` typed as
  // `string` — the declared type lying to every caller. Same convention as
  // `startChat`/`sendMessage`/`createWebhook`, which all require their own
  // id field the same way.
  if (!isUsableObject(result.data) || typeof result.data.provider_id !== "string") {
    return malformedOkBody(result.status, "profile_read", result.data);
  }
  return result;
}

export async function sendInvitation(
  cfg: UnipileConfig,
  args: { userId: string; message?: string },
): Promise<UnipileResult<{ invitationId: string }>> {
  if (looksLikeUrlOrSlug(args.userId)) {
    // This is OUR bug, or the caller's — a real profile fetch never returns a slug or
    // URL as a provider id. It must never resolve to `terminate`/`sequence:unreachable`
    // (that verdict says "LinkedIn refused this real, reachable person" and stops the
    // lead forever); `errors/invalid_parameters` already carries the right family for a
    // malformed request — `halt_campaign`/`send:rejected` — so the campaign
    // stops for a human to look at the caller, not the lead.
    return localGuardFailure(
      "invitation_write",
      "errors/invalid_parameters",
      "userId must be the provider_id from a profile fetch, never a public identifier or a profile URL",
    );
  }

  // The body OMITS `message` entirely when it is absent or empty. An empty string
  // is not the same as omission, and there is no "send blank" flag (PRD §7.1).
  const body: Record<string, unknown> = { account_id: cfg.accountId, provider_id: args.userId };
  if (args.message) body.message = args.message;

  const result = await request<{ invitation_id: string; usage?: number }>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/users/invite`,
    body,
    category: "invitation_write",
  });
  if (!result.ok) return result;

  const invitationId = fieldOf(result.data, "invitation_id");
  if (typeof invitationId !== "string") {
    return malformedOkBody(result.status, "invitation_write", result.data);
  }

  // The usage log, unconditional from the first send. Unipile only emits `usage`
  // when a new landing (50, 75, 90, 95) is passed, so a missing field means "no
  // landing crossed", never "zero" — usagePercent stays null in that case, and
  // nothing is logged (evidence: real/invite_ok_no_note.json carries no `usage`
  // field at all on a first send, HTTP 201).
  const usageField = fieldOf(result.data, "usage");
  const usagePercent = typeof usageField === "number" ? usageField : null;
  if (usagePercent !== null) {
    const line = JSON.stringify({
      event: "unipile.invite.usage",
      accountId: cfg.accountId,
      usagePercent,
    });
    console.log(redact(line, [cfg.apiKey]));
  }

  return {
    ok: true,
    status: result.status,
    data: { invitationId },
    usagePercent,
    requestId: result.requestId,
  };
}

export async function withdrawInvitation(
  cfg: UnipileConfig,
  args: { requestId: string },
): Promise<UnipileResult<{ withdrawn: true }>> {
  const result = await request<unknown>(cfg, {
    method: "DELETE",
    path: `${API_PREFIX}/users/invite/sent/${encodeURIComponent(args.requestId)}`,
    query: { account_id: cfg.accountId },
    category: "withdraw_write",
  });
  if (!result.ok) return result;
  // Success body is `{object: "InvitationCanceled"}` (v1 reference); the transport
  // hands back its own small camelCase shape rather than echoing that object, same
  // convention every other write method here follows.
  return { ...result, data: { withdrawn: true } };
}

/**
 * PENDING ONLY. §5.5's verifier depends on knowing that absence from this list
 * means accepted OR declined OR withdrawn, never simply "not sent".
 *
 * `offset` is REMOVED from the argument type (file header point 4b): v1 is
 * cursor-only on this route, `limit` 1–250
 * (`userscontroller_listalluserinvitationssent.md`); the old v2 version carried an
 * `offset` argument sourced from note 05 §1.2, which was a v2-only convention with
 * no v1 meaning here.
 */
export async function listSentInvitations(
  cfg: UnipileConfig,
  args: { limit?: number; cursor?: string },
): Promise<UnipileResult<Page<SentInvitation>>> {
  return requestPage<SentInvitation>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/users/invite/sent`,
    query: { account_id: cfg.accountId, limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

/**
 * One classic people-search result (`POST /linkedin/search`, `api: "classic"`,
 * `category: "people"`). Evidence: the 2026-11-12 hand run on luka-main
 * (Ishwinder Bawa's one mutual connection came back as one item with
 * `network_distance: "DISTANCE_1"`). Flat; ten items a page at most.
 */
export type SearchPerson = {
  type?: string;
  id: string;
  name: string;
  headline?: string;
  public_identifier?: string;
  profile_url?: string;
  network_distance?: string;
  [k: string]: unknown;
};

/**
 * Classic LinkedIn people search, read-only (the network lookup, network.ts).
 * The one POST whose `account_id` rides in the QUERY string, not the body:
 * Unipile's search route requires it there (verified live 2026-11-12, run by
 * hand on luka-main). Paged by `cursor` (query), ten results a page.
 */
export async function searchPeople(
  cfg: UnipileConfig,
  args: { body: Record<string, unknown>; cursor?: string },
): Promise<UnipileResult<Page<SearchPerson>>> {
  return requestPage<SearchPerson>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/linkedin/search`,
    query: { account_id: cfg.accountId, limit: 10, cursor: args.cursor },
    body: { api: "classic", category: "people", ...args.body },
    category: "list_read",
  });
}

export async function listRelations(
  cfg: UnipileConfig,
  args: { limit?: number; cursor?: string },
): Promise<UnipileResult<Page<UserRelation>>> {
  return requestPage<UserRelation>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/users/relations`,
    query: { account_id: cfg.accountId, limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

/**
 * Renamed from `startChatFromInbox`; the `inboxId` argument is DELETED — v1 has no
 * inbox segment for LinkedIn (`tools/linkedin/probe/http.py`'s `route_start_chat`
 * posts bare to `/chats`, no `/inboxes/{id}` anywhere in the v1 route table).
 *
 * Multipart `{account_id, attendees_ids, text}` — repeated `attendees_ids` parts,
 * one per recipient (run 30/32 proved this live: `POST /chats` came back 201
 * `ChatStarted`, not a 4xx naming the field). Keeps the `userIds.length !== 1`
 * local guard: passing more than one id creates ONE GROUP CHAT, a caller-side
 * argument mistake this transport refuses locally rather than sending on.
 *
 * The v1 schema declares `chat_id` and `message_id` as `string | null`
 * (`chatscontroller_startnewchat.md`) — evidence: `real/start_chat_ok.json` returns
 * both as populated strings on a 201, but the schema allows either to come back
 * `null`. A `null` id is therefore a VALID 201 and must NOT go through
 * `malformedOkBody`; only a body missing the field entirely, or a non-object body,
 * does.
 */
export async function startChat(
  cfg: UnipileConfig,
  args: { userIds: string[]; text: string },
): Promise<UnipileResult<{ chatId: string | null; messageId: string | null }>> {
  if (args.userIds.length !== 1) {
    return localGuardFailure(
      "message_write",
      "errors/invalid_parameters",
      `startChat takes exactly one recipient; got ${args.userIds.length}`,
    );
  }

  const result = await request<{ chat_id: string | null; message_id: string | null }>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/chats`,
    body: multipart({
      account_id: cfg.accountId,
      attendees_ids: [args.userIds[0]],
      text: args.text,
    }),
    category: "message_write",
  });
  if (!result.ok) return result;

  if (
    !isUsableObject(result.data) ||
    !("chat_id" in result.data) ||
    !("message_id" in result.data)
  ) {
    return malformedOkBody(result.status, "message_write", result.data);
  }

  const chatIdField = (result.data as Record<string, unknown>).chat_id;
  const messageIdField = (result.data as Record<string, unknown>).message_id;
  const chatId = typeof chatIdField === "string" ? chatIdField : null;
  const messageId = typeof messageIdField === "string" ? messageIdField : null;

  return { ...result, data: { chatId, messageId } };
}

/**
 * Multipart `{text}` — NO `account_id` on this route: the chat id already names
 * the account (`route_send_message` in the probe carries the same asymmetry).
 * Same `string | null` nullability rule as `startChat`: a missing field is
 * malformed, a present-but-`null` field is a valid send.
 */
export async function sendMessage(
  cfg: UnipileConfig,
  args: { chatId: string; text: string },
): Promise<UnipileResult<{ messageId: string | null }>> {
  const result = await request<{ message_id: string | null }>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/chats/${encodeURIComponent(args.chatId)}/messages`,
    body: multipart({ text: args.text }),
    category: "message_write",
  });
  if (!result.ok) return result;

  if (!isUsableObject(result.data) || !("message_id" in result.data)) {
    return malformedOkBody(result.status, "message_write", result.data);
  }

  const messageIdField = (result.data as Record<string, unknown>).message_id;
  const messageId = typeof messageIdField === "string" ? messageIdField : null;

  return { ...result, data: { messageId } };
}

/**
 * PITFALL (WPU3b live probe, run 2026-09-18): `/chats` does NOT validate
 * `account_id`. A bogus or nonexistent account_id still comes back 200 with an
 * ordinary empty page, not a 404 — unlike `GET /accounts/{id}`, which does 404
 * properly on a bad id. An empty result from this method is therefore NOT
 * evidence a seat has zero conversations; it is equally consistent with the
 * caller having passed a dead or mistyped account_id. WPU5's reconciler must
 * never infer seat presence (or absence) from an empty `listChats` page alone —
 * presence has to be established through `getAccount`/`GET /accounts/{id}` first.
 */
export async function listChats(
  cfg: UnipileConfig,
  args: { limit?: number; cursor?: string; after?: string },
): Promise<UnipileResult<Page<Chat>>> {
  return requestPage<Chat>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/chats`,
    query: { account_id: cfg.accountId, limit: args.limit, cursor: args.cursor, after: args.after },
    category: "list_read",
  });
}

/** NO `account_id` on this route at all — the `chat_id` path segment already
 * names the account, and the v1 reference does not accept the param here. */
export async function listChatMessages(
  cfg: UnipileConfig,
  args: { chatId: string; limit?: number; cursor?: string },
): Promise<UnipileResult<Page<Message>>> {
  return requestPage<Message>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/chats/${encodeURIComponent(args.chatId)}/messages`,
    query: { limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

/**
 * Account reads are NOT scoped under `cfg.accountId` in the path: `args.accountId`
 * is the specific Unipile account being inspected, an admin-style route distinct
 * from the `account_id`-query-param user routes every other method here uses.
 *
 * A locked-out or degraded account comes back 200 with `sources[]` carrying the
 * bad status — this method returns `ok: true` and lets `seatPresenceOf`/WPU7
 * decide; the transport carries no policy.
 */
export async function getAccount(
  cfg: UnipileConfig,
  args: { accountId: string },
): Promise<UnipileResult<UnipileAccount>> {
  const result = await request<UnipileAccount>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/accounts/${encodeURIComponent(args.accountId)}`,
    category: "account_read",
  });
  if (!result.ok) return result;
  // Same guard as getProfile: WPU7's seat-health check reads `data.sources`
  // straight off this result, which throws on a null/malformed body instead of
  // the "NEVER throws" this file promises. `sources` is required to actually be
  // an array, not merely present-or-absent — a `{}` 2xx body passed a bare
  // `isUsableObject` check and came back `ok: true` with `sources: undefined`
  // typed as `UnipileAccountSource[]`, which `seatPresenceOf` would iterate
  // (`.find`/`.map`) and throw on. Same convention as `startChat`/`sendMessage`/
  // `createWebhook`, which all require their own id field the same way.
  if (!isUsableObject(result.data) || !Array.isArray(result.data.sources)) {
    return malformedOkBody(result.status, "account_read", result.data);
  }
  return result;
}

/** The one route that fills `totalCount`/`statusCounts` (evidence:
 * `real/accounts_list.json`'s `total_count`/`status_counts`). */
export async function listAccounts(
  cfg: UnipileConfig,
  args: { limit?: number; cursor?: string },
): Promise<UnipileResult<Page<UnipileAccount>>> {
  return requestPage<UnipileAccount>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/accounts`,
    query: { limit: args.limit, cursor: args.cursor },
    category: "account_read",
  });
}

// The pinned wire shape from the one live call this run made (WPU3b run
// 2026-09-18, fixtures/unipile/live/hosted_accounts_link_created.json,
// sanitised): `{object: "HostedAuthUrl", url: <bearer-token link>}`. No id, no
// echoed expiry, no confirmation the proxy/country config was accepted — the
// only way to confirm that later is `getAccount` once the account exists.
export type HostedAuthUrl = { object: "HostedAuthUrl"; url: string };

export type HostedAuthLinkArgs = {
  providers: string[];
  expiresOn: string;
  successRedirectUrl: string;
  proxyCountry?: string;
};

/**
 * UNCHANGED across the v1 cut, verified in part A (file header point 4c): creates
 * a one-time hosted-auth link Unipile serves for a human to complete a LinkedIn
 * login/checkpoint outside our own UI (WPU7, seat lifecycle) — this is how a
 * brand-new seat gets created in the first place. Account-INDEPENDENT: unlike
 * every other method in this file, there is no `cfg.accountId` to scope the path
 * with (none exists yet), so the request goes to the bare `/hosted/accounts/link`
 * route. `api_url` in the body is `cfg.baseUrl` itself — confirmed 201 on the
 * first live attempt with no retries needed. `proxyCountry`, when given, nests
 * under `config.linkedin.auto_proxy_config.country`, the exact field path the
 * live probe posted and got a 201 back for; omitted entirely when absent rather
 * than sent as `null`/empty, same convention as `sendInvitation`'s optional
 * `message`.
 *
 * THE RETURNED `url` IS A BEARER-TOKEN SECRET, on the same footing as
 * `cfg.apiKey`: anyone holding it can complete the seat's login. This function
 * NEVER logs it, and any caller building a run report from this result MUST
 * redact `data.url` before writing it anywhere.
 */
export async function createHostedAuthLink(
  cfg: UnipileConfig,
  args: HostedAuthLinkArgs,
): Promise<UnipileResult<HostedAuthUrl>> {
  const body: Record<string, unknown> = {
    type: "create",
    providers: args.providers,
    api_url: cfg.baseUrl,
    expiresOn: args.expiresOn,
    success_redirect_url: args.successRedirectUrl,
  };
  if (args.proxyCountry) {
    body.config = { linkedin: { auto_proxy_config: { country: args.proxyCountry } } };
  }

  const result = await request<HostedAuthUrl>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/hosted/accounts/link`,
    body,
    category: "account_write",
  });
  if (!result.ok) return result;

  if (
    !isUsableObject(result.data) ||
    (result.data as Record<string, unknown>).object !== "HostedAuthUrl" ||
    typeof (result.data as Record<string, unknown>).url !== "string"
  ) {
    return malformedOkBody(result.status, "account_write", result.data);
  }
  return result;
}

/** A registered webhook subscription (evidence: `real/webhooks_list.json`, an
 * empty `WebhookList` before any registration exists). */
export type UnipileWebhook = {
  id: string;
  request_url: string;
  source: string;
  name?: string;
  enabled?: boolean;
  [k: string]: unknown;
};

/**
 * NEW (file header point 4c): needed so our own webhook registration carries the
 * shared secret WPU6/U4's ingress verifies. Has no probe route builder — settled
 * by `2026-09-18-wpu3b-part-a.json` and run 30's `read:webhooks:1` row.
 * Organisation-level, no `account_id` anywhere in it.
 */
export async function listWebhooks(
  cfg: UnipileConfig,
  args: { limit?: number; cursor?: string },
): Promise<UnipileResult<Page<UnipileWebhook>>> {
  return requestPage<UnipileWebhook>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/webhooks`,
    query: { limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

export type CreateWebhookArgs = {
  requestUrl: string;
  source: "messaging" | "users" | "account_status";
  events?: string[];
  name?: string;
  format?: "json" | "form";
  enabled?: boolean;
  accountIds?: string[];
  headers?: Array<{ key: string; value: string }>;
};

/**
 * The pinned wire shape (verified live against
 * https://developer.unipile.com/reference/webhookscontroller_createwebhook.md,
 * confirmed 2026-09-18): a 201 returns ONLY `{object: "WebhookCreated",
 * webhook_id}` — the same "confirm the id, never echo the full resource"
 * convention every other v1 write in this file follows (`UserInvitationSent`,
 * `ChatStarted`, `MessageSent`, `InvitationCanceled`). It does NOT return the
 * full `UnipileWebhook` object; `listWebhooks` is the only route that ever
 * returns one.
 */
export type WebhookCreated = { object: "WebhookCreated"; webhook_id: string };

/**
 * JSON body, field names snake_cased (`request_url`, `account_ids`, `headers`).
 * `headers` is verified on the same reference page: an optional array of
 * `{key, value}` string pairs attached to every delivery — this is how
 * `UNIPILE_WEBHOOK_SECRET` reaches our own webhook ingress (WPU6/U4), since v1
 * deliveries carry no HMAC signature. This method NEVER logs `args.headers` —
 * same rule as `cfg.apiKey` and a hosted-auth `url`, all bearer-token-grade
 * secrets.
 *
 * The v1 event vocabulary per `source` is NOT the v2 one:
 *   - `"users"` → `new_relation`
 *   - `"messaging"` → `message_received`, `message_read`, `message_reaction`,
 *     `message_edited`, `message_deleted`, `message_delivered`
 *   - `"account_status"` → `creation_success`, `creation_fail`, `deleted`,
 *     `reconnected`, `sync_success`, `stopped`, `ok`, `connecting`, `error`,
 *     `credentials`, `permissions`
 */
export async function createWebhook(
  cfg: UnipileConfig,
  args: CreateWebhookArgs,
): Promise<UnipileResult<WebhookCreated>> {
  const body: Record<string, unknown> = {
    request_url: args.requestUrl,
    source: args.source,
  };
  if (args.events) body.events = args.events;
  if (args.name) body.name = args.name;
  if (args.format) body.format = args.format;
  if (args.enabled !== undefined) body.enabled = args.enabled;
  if (args.accountIds) body.account_ids = args.accountIds;
  if (args.headers) body.headers = args.headers;

  const result = await request<WebhookCreated>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/webhooks`,
    body,
    category: "account_write",
  });
  if (!result.ok) return result;

  const webhookId = fieldOf(result.data, "webhook_id");
  if (typeof webhookId !== "string") {
    return malformedOkBody(result.status, "account_write", result.data);
  }
  return result;
}
