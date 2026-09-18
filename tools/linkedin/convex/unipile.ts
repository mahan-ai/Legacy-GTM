// convex/unipile.ts — the twelve-method transport (WPU3-U3, PRD §3.2 "Transport").
//
// WHAT THIS FILE IS. A thin `fetch` wrapper over Unipile v2, in the DEFAULT Convex
// runtime. It exports PLAIN async module functions — it registers NO Convex function
// (no `query`, `mutation` or `action`). Do not wrap any of these in `action`: a
// registered `action` would put a LinkedIn write on the public internet. If a future
// package ever needs to call one of these from outside `convex/`, it must be an
// `internalAction` with argument validators wrapping this module, never a bare
// `action`. The one internalAction on the write path is send.ts (WPU4), which is what
// applies the 400–1500 ms per-call jitter documented in PRD §3.4 step 2 — that jitter
// belongs to the caller and is NEVER added here.
//
// WHAT THIS FILE IS NOT. `fetch` and Web Crypto are both in the default Convex
// runtime (note 08 §4.3), so this file NEVER adds `"use node"` — Node would cut this
// function's memory ceiling from 512 MiB to 64 MiB, add cold starts, and double the
// compute rate, for no capability the transport needs.
//
// Consequences of being a transport, not an engine: no `ctx`, no `ctx.db`, no
// retries, no backoff, no sleeps, no jitter, no policy of any kind. Every method
// returns a discriminated `UnipileResult` and NEVER throws, not even on a network
// failure — see `request()` below, which is the one place that guarantees this.

import { env } from "./_generated/server";
import {
  classifyResponse,
  classifyNetworkError,
  type UnipileClassification,
  type CallCategory,
} from "./errors";

// WPU2's convex.config.ts has landed and codegen has run against it: the generated
// Env type now carries UNIPILE_DSN and UNIPILE_API_KEY directly, so the temporary
// bridging cast this file used to need here is gone — `env` is read straight.

// ---------------------------------------------------------------------------
// Shared types. `UnipileConfig` is what WPU4/WPU5 construct (directly, or through
// `loadConfigFromEnv`) and pass into every method below — the transport itself never
// reads `env` except inside `loadConfigFromEnv`, which is the one bridge.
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
  // `/accounts` is the one list route evidenced to carry these (WPU3b live
  // probe, run 2026-09-18: fixtures/unipile/live/accounts_list_empty.json,
  // `total_count` and a per-status `status_counts` object). Modeled on every
  // `Page<T>` rather than a second parallel type — `requestPage()` computes
  // them uniformly for every list route anyway — and simply `null` on any
  // route besides `/accounts`, since nothing evidences these fields existing
  // anywhere else.
  totalCount: number | null;
  statusCounts: Record<string, number> | null;
};

// RESOLVED by WPU3b's live probe (run 2026-09-18, tools/linkedin/runs/2026-09-18-wpu3b-part-a.json):
// the live DSN answers 200 under "/api/v1" for every route this file calls and 404s
// (a generic Nest "Cannot GET …" body, not an RFC 7807 error) under "/api/v2" for the
// same routes. "v2" in Unipile's own docs is a label for the newer object shapes, not
// a literal URL path segment — the wire prefix is "/api/v1" regardless of which object
// vocabulary a given route returns. Every URL in this file is built from this constant,
// and every test asserts against the same constant, so a future prefix change is still
// a one-line fix and no test hardcodes it.
export const API_PREFIX = "/api/v1";

// ---------------------------------------------------------------------------
// Domain types returned by the twelve methods. Field names are Unipile's own
// snake_case on every read; the four write methods below translate Unipile's raw
// response into the small camelCase shape this file documents, because that shape
// (not Unipile's) is the transport's public contract.
// ---------------------------------------------------------------------------

export type UnipileProfile = {
  provider_id: string;
  public_identifier: string;
  // Confirmed present on v1, NOT confirmed present on every v2 object (note 05 §6.4).
  // WPU3b's live probe (Q14) pins whether it is reliably present; kept optional here
  // so a fixture that omits it does not fail a type check that assumes more than the
  // bundle actually documents.
  member_urn?: string | null;
  first_name: string;
  last_name: string;
  network_distance: string;
  is_relationship: boolean;
};

/**
 * The nested `user` object v2 carries on both `RelationRequest` (a sent
 * invitation) and `UserRelation` (a confirmed connection) — research note 05
 * §1.1/§1.2: "id = provider internal id, type, public_identifier,
 * display_name, first_name, last_name, profile_url". `id` here is the join
 * key note 05 §"Identifiers that persist" calls out (`RelationRequest.user.id`
 * / `UserRelation.user.id`, the same identifier space as `UserProfile.provider_id`)
 * — never assume this field is absent, only its siblings.
 */
export type UnipileRelationUser = {
  id: string;
  type?: string;
  public_identifier?: string;
  display_name?: string;
  first_name?: string;
  last_name?: string;
  profile_url?: string;
  [key: string]: unknown;
};

/**
 * A v2 `RelationRequest` (note 05 §1.2), the item shape `GET
 * /users/me/relation-requests?type=sent` actually returns: `id` (the
 * invitation, provider-internal), `type` (`sent`/`received`), `created_at`,
 * `message` (the note text, if any) and the nested `user` above — NOT the v1
 * `InvitationSent` object's flat `invited_user_id`/`invited_user_public_id`/
 * `date`/`parsed_datetime` (round-two review finding: those v1 fields do not
 * exist on a v2 response — the item SHAPE inside the page is still v2's
 * `RelationRequest`, independent of the `items`/`cursor` PAGE ENVELOPE
 * `requestPage`'s own doc comment covers; the two are different layers and a
 * fix to one is not evidence about the other). `created_at` is a NUMBER on
 * every v2 list item this file reads
 * (unit instructions, note 03 §(b.2)) — never a string, never re-parsed here.
 */
export type SentInvitation = {
  id: string;
  type?: "sent" | "received";
  created_at: number;
  message?: string | null;
  user: UnipileRelationUser;
  [key: string]: unknown;
};

/**
 * A v2 `UserRelation` (note 05 §1.1): `id` (provider-internal relation id),
 * `created_at`, and the nested `user` above — NOT the v1 object's flat
 * `member_id`/`member_urn`/`connection_urn`/`public_identifier` (round-two
 * review finding: v2's `UserRelation` does not expose `member_urn` at all
 * per note 05, and the rest of the v1 flat fields live under `user` here,
 * not at the top level).
 */
export type UserRelation = {
  id: string;
  // Unipile's own timestamp, a NUMBER (unit instructions, note 03 §(b.2)) — never a
  // string, never re-parsed here.
  created_at: number;
  user: UnipileRelationUser;
  // No documented `provider_id` at the top level of this object (note 03 §(a.4));
  // the join key lives at `user.id` instead.
  [key: string]: unknown;
};

export type Chat = {
  id: string;
  attendee_provider_id?: string;
  [key: string]: unknown;
};

export type Message = {
  id: string;
  is_sender: boolean;
  message_type:
    | "MESSAGE"
    | "INVITATION"
    | "INMAIL"
    | "INMAIL_REPLY"
    | "INMAIL_DECLINE"
    | "INMAIL_ACCEPT"
    | null;
  sender_id?: string;
  text?: string;
  timestamp?: string;
  [key: string]: unknown;
};

export type UnipileAccount = {
  id: string;
  // v2 vocabulary only (note 01 §1.5); NEVER the v1 OK/CREDENTIALS words.
  status: "running" | "errored" | "disconnected" | "degraded" | "partial";
  is_locked: boolean;
  auto_proxy_country?: string | null;
  metadata?: { products_connection_status?: unknown; [key: string]: unknown };
  [key: string]: unknown;
};

// ---------------------------------------------------------------------------
// Config loading. Every method below takes an explicit `UnipileConfig`, so the
// tests never need `env` at all — this function is the ONLY place this module reads
// the environment.
// ---------------------------------------------------------------------------

/**
 * Accepts a DSN as either a bare `host:port` ("api64.unipile.com:19404") or a
 * value that already carries a scheme ("https://api64.unipile.com:19404"), and
 * never doubles the scheme either way.
 *
 * WPU3b's live probe (run 2026-09-18) found the real `.env` value of
 * `UNIPILE_DSN` already includes "https://" — the probe's own curl calls used
 * the DSN verbatim, no scheme prepended. The prior version of this file
 * unconditionally prepended "https://" in `loadConfigFromEnv`, which against
 * that real value built `https://https://api64...` and failed every call
 * outright. This is the one place that ambiguity is resolved, and it resolves
 * it defensively rather than by picking one convention and trusting the env
 * value to match it.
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
// Logging. NEVER LOG: cfg.apiKey, the X-API-KEY header, any unipile-signature
// value, any cookie, or any outbound note/message text. `redact` is the one gate
// every log line in this file goes through, even though today there is only one.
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

type RequestArgs = {
  method: "GET" | "POST";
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
  if (hasBody) headers["content-type"] = "application/json";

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
      body: hasBody ? JSON.stringify(body) : undefined,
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
      requestId: res.headers.get("x-request-id") ?? null,
    };
  } catch (err) {
    if (fallbackTimer) clearTimeout(fallbackTimer);
    const error = classifyNetworkError(err, category);
    return { ok: false, status: null, error, body: null };
  }
}

/**
 * Wraps `request` for every list route, normalising the page envelope. RESOLVED by
 * WPU3b's live probe (run 2026-09-18): `GET /accounts`, `GET /webhooks` and
 * `GET /chats` all came back `{object: <TypeList discriminator>, items: [...],
 * cursor: <string|null>}` — field names `items`/`cursor`, never `data`/`next_cursor`.
 * The prior version of this file assumed the reverse (a `data[]`/`next_cursor` wire
 * shape sourced from the research bundle, not from a live call) and read `items`/
 * `cursor` as the thing to guard AGAINST; that assumption is now inverted by direct
 * evidence and this function reads the wire shape the live DSN actually sends.
 * `Page<T>.items`/`.cursor` was already this transport's own internal field naming
 * for every caller, so no caller-facing type changes — only the wire parsing below.
 *
 * There is no legacy `data`/`next_cursor` branch: nothing in this file's test suite
 * proves a live deployment ever sends that shape, and keeping a dead branch around
 * would just be an unverified guess wearing the same clothes as the last one. A body
 * shaped that way (or shaped in any other way this function does not recognise) falls
 * through the `Array.isArray(items)` check below and is treated as malformed, not
 * silently paged as empty.
 *
 * A body that could not be read (`request()`'s `parsedBody` is `null`), that read as
 * non-JSON text, or that arrived in any other envelope ALL lack an `items` array on
 * the parsed object — indistinguishable from `?? []` unless checked explicitly. PRD
 * §5.5 makes absence from a list (e.g. `relation-requests?type=sent`) load-bearing
 * evidence that an invitation was sent and accepted; treating an unreadable page as an
 * empty one would read as "every pending invitation resolved" and clear the
 * withdrawal sweep's targets right along with it (round-one review F6: "incomplete
 * invitation snapshots are unknown, not disappearance"). So this checks for a real
 * `items` array before trusting it, the same way the write methods already guard a
 * malformed 2xx via `malformedOkBody` below — a genuinely empty final page
 * (`{ items: [], cursor: null }`) still passes, since `Array.isArray([])` is true.
 *
 * `total_count` and `status_counts` are read opportunistically here for every list
 * route (see `Page<T>`'s own doc comment) and simply come back `null` on any route
 * that doesn't send them — `/accounts` is the only one that does.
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
 * raw string (a non-JSON 2xx body) — see the comment on `request()` above — and
 * neither shape is the `UnipileProfile`/`UnipileAccount` object type the declared
 * return type promises. */
function isUsableObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * A local guard that never reaches Unipile: builds a classifyResponse-shaped
 * failure from a synthetic 400, so a caller-side precondition failure comes back
 * through the exact same `UnipileFail` shape as a real one, using an error type
 * already in the closed RFC 7807 table (errors.ts) rather than inventing a new one.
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

// ---------------------------------------------------------------------------
// The twelve methods.
// ---------------------------------------------------------------------------

/**
 * The profile fetch IS the profile view (note 03 §(b.8)): there is no separate
 * "view a profile" step. `notify: false` keeps a background confirmation read from
 * spending a second visible profile view.
 */
export async function getProfile(
  cfg: UnipileConfig,
  args: { identifier: string; notify?: boolean },
): Promise<UnipileResult<UnipileProfile>> {
  const result = await request<UnipileProfile>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/${cfg.accountId}/users/${encodeURIComponent(args.identifier)}`,
    query: { notify: args.notify },
    category: "profile_read",
  });
  if (!result.ok) return result;
  // A 2xx with a null/non-object/non-JSON body (see `isUsableObject`) is not a
  // real profile: return it through the same malformed-body path the write
  // methods already use, rather than handing back an object whose fields
  // (`network_distance` etc., WPU5's accept check) throw on first read.
  if (!isUsableObject(result.data)) {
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
    // lead forever); `api/invalid_parameters` already carries the right family for a
    // malformed request — `halt_campaign`/`send:rejected` — so the campaign
    // stops for a human to look at the caller, not the lead.
    return localGuardFailure(
      "invitation_write",
      "api/invalid_parameters",
      "userId must be the ACo…/ADo… provider id from a profile fetch, never a public identifier or a profile URL",
    );
  }

  // The body OMITS `message` entirely when it is absent or empty. An empty string
  // is not the same as omission, and there is no "send blank" flag (PRD §7.1).
  const body: Record<string, unknown> = { user_id: args.userId };
  if (args.message) body.message = args.message;

  const result = await request<{ invitation_id: string; usage?: number }>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/${cfg.accountId}/users/me/relation-requests`,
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
  // nothing is logged.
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
    method: "POST",
    path: `${API_PREFIX}/${cfg.accountId}/users/me/relation-requests/${encodeURIComponent(args.requestId)}/cancel`,
    category: "withdraw_write",
  });
  if (!result.ok) return result;
  return { ...result, data: { withdrawn: true } };
}

/**
 * PENDING ONLY. §5.5's verifier depends on knowing that absence from this list
 * means accepted OR declined OR withdrawn, never simply "not sent".
 */
export async function listSentInvitations(
  cfg: UnipileConfig,
  // Note 05 §1.2: "The v2 guide states pagination for this endpoint works with
  // `offset` - the opposite convention from the relations list", which is cursor-only
  // (§1.1). Both are exposed here so the caller (the poll loop) picks the style this
  // endpoint actually uses instead of the transport assuming one for every list route.
  args: { limit?: number; cursor?: string; offset?: number },
): Promise<UnipileResult<Page<SentInvitation>>> {
  return requestPage<SentInvitation>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/${cfg.accountId}/users/me/relation-requests`,
    query: { type: "sent", limit: args.limit, cursor: args.cursor, offset: args.offset },
    category: "list_read",
  });
}

export async function listRelations(
  cfg: UnipileConfig,
  args: { limit?: number; cursor?: string },
): Promise<UnipileResult<Page<UserRelation>>> {
  return requestPage<UserRelation>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/${cfg.accountId}/users/me/relations`,
    query: { limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

export async function startChatFromInbox(
  cfg: UnipileConfig,
  args: { inboxId?: string; userIds: string[]; text: string },
): Promise<UnipileResult<{ chatId: string; messageId: string }>> {
  // Passing more than one id creates ONE GROUP CHAT. Refuse locally rather than
  // sending it. This is a caller-side argument mistake, not evidence the recipient is
  // unreachable, so it resolves to `halt_campaign`/`send:rejected` — never
  // `terminate`/`sequence:unreachable`, which would permanently stop a real, reachable
  // lead over a fill bug.
  if (args.userIds.length !== 1) {
    return localGuardFailure(
      "message_write",
      "api/invalid_parameters",
      `startChatFromInbox takes exactly one recipient; got ${args.userIds.length}`,
    );
  }

  const inboxId = args.inboxId ?? "CLASSIC_PRIMARY";
  const result = await request<{ chat_id: string; message_id: string }>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/${cfg.accountId}/inboxes/${encodeURIComponent(inboxId)}/chats/send`,
    body: { users_ids: args.userIds, text: args.text },
    category: "message_write",
  });
  if (!result.ok) return result;

  const chatId = fieldOf(result.data, "chat_id");
  const messageId = fieldOf(result.data, "message_id");
  if (typeof chatId !== "string" || typeof messageId !== "string") {
    return malformedOkBody(result.status, "message_write", result.data);
  }

  return { ...result, data: { chatId, messageId } };
}

export async function sendMessage(
  cfg: UnipileConfig,
  args: { chatId: string; text: string },
): Promise<UnipileResult<{ messageId: string }>> {
  const result = await request<{ message_id: string }>(cfg, {
    method: "POST",
    path: `${API_PREFIX}/${cfg.accountId}/chats/${encodeURIComponent(args.chatId)}/messages/send`,
    // No `quote_id`, no attachments (PRD §7.1): "always prefer the usage of chat_id".
    body: { text: args.text },
    category: "message_write",
  });
  if (!result.ok) return result;

  const messageId = fieldOf(result.data, "message_id");
  if (typeof messageId !== "string") {
    return malformedOkBody(result.status, "message_write", result.data);
  }

  return { ...result, data: { messageId } };
}

/**
 * PITFALL (WPU3b live probe, run 2026-09-18): `/chats` does NOT validate
 * `account_id`. A bogus or nonexistent account_id (as a path segment or as a
 * query param) still comes back 200 with an ordinary empty page, not a 404 —
 * unlike `GET /accounts/{id}` and `GET /users/me?account_id=...`, which both
 * 404 with a proper RFC 7807 body on the same bad id. An empty result from
 * this method is therefore NOT evidence a seat has zero conversations; it is
 * equally consistent with the caller having passed a dead or mistyped
 * account_id. WPU5's reconciler must never infer seat presence (or absence)
 * from an empty `listChats` page alone — presence has to be established
 * through `getAccount`/`GET /accounts/{id}`, which does fail loudly on a bad
 * id, before an empty chat list is trusted to mean anything.
 */
export async function listChats(
  cfg: UnipileConfig,
  args: { after?: string; limit?: number; cursor?: string },
): Promise<UnipileResult<Page<Chat>>> {
  return requestPage<Chat>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/${cfg.accountId}/chats`,
    query: { after: args.after, limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

export async function listChatMessages(
  cfg: UnipileConfig,
  args: { chatId: string; after?: string; limit?: number; cursor?: string },
): Promise<UnipileResult<Page<Message>>> {
  return requestPage<Message>(cfg, {
    method: "GET",
    path: `${API_PREFIX}/${cfg.accountId}/chats/${encodeURIComponent(args.chatId)}/messages`,
    query: { after: args.after, limit: args.limit, cursor: args.cursor },
    category: "list_read",
  });
}

/**
 * Account reads are NOT scoped under `cfg.accountId` in the path: `args.accountId`
 * is the specific Unipile account being inspected (per PRD build-plan WPU3b:
 * `GET /accounts` and `GET /accounts/{id}` are the admin-style routes, distinct
 * from the `{account_id}`-scoped user routes every other method here uses).
 *
 * A locked account comes back 200 with `is_locked: true` — this method returns
 * `ok: true` and lets WPU7 decide; the transport carries no policy.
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
  // Same guard as getProfile: WPU7's seat-health check reads `data.status` and
  // `data.is_locked` straight off this result, which throws on a null/malformed
  // body instead of the "NEVER throws" this file promises.
  if (!isUsableObject(result.data)) {
    return malformedOkBody(result.status, "account_read", result.data);
  }
  return result;
}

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
 * Creates a one-time hosted-auth link Unipile serves for a human to complete a
 * LinkedIn login/checkpoint outside our own UI (WPU7, seat lifecycle) — this
 * is how a brand-new seat gets created in the first place. Account-INDEPENDENT:
 * unlike every other method in this file, there is no `cfg.accountId` to scope
 * the path with (none exists yet), so the request goes to the bare
 * `/hosted/accounts/link` route. `api_url` in the body is `cfg.baseUrl` itself
 * (note 01 §2.1's documented field) — confirmed 201 on the first live attempt
 * with no retries needed. `proxyCountry`, when given, nests under
 * `config.linkedin.auto_proxy_config.country`, the exact field path the live
 * probe posted and got a 201 back for (WPU3b run 2026-09-18); omitted entirely
 * when absent rather than sent as `null`/empty, same convention as
 * `sendInvitation`'s optional `message`.
 *
 * THE RETURNED `url` IS A BEARER-TOKEN SECRET, on the same footing as
 * `cfg.apiKey`: anyone holding it can complete the seat's login. This
 * function NEVER logs it (there is no log line in this method at all), and
 * any caller building a run report from this result MUST redact `data.url`
 * before writing it anywhere — the live probe that pinned this fixture wrote
 * the real URL only to `.env` and reproduced it nowhere else, including its
 * own run report.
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
