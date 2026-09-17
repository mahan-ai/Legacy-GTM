// convex/unipile.ts — the eleven-method transport (WPU3-U3, PRD §3.2 "Transport").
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

export type Page<T> = { items: T[]; cursor: string | null };

// PRD §7.1 writes the v2 routes as `/v2/{account_id}/…` while the DSN is a host:port
// (`api64.unipile.com:19404`), and whether the live prefix is `/v2` or `/api/v2` is
// not settled in the bundle — WPU3b's live probe settles it with a one-line change
// here. Every URL in this file is built from this constant, and every test asserts
// against the same constant, so the fix is one line and no test hardcodes it.
export const API_PREFIX = "/api/v2";

// ---------------------------------------------------------------------------
// Domain types returned by the eleven methods. Field names are Unipile's own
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
 * exist on a v2 response and this file's own `requestPage` doc comment
 * already insists the v1 `items`/`cursor` envelope is "NEVER what a v2
 * deployment sends" — the items inside a v2 envelope must not be v1-shaped
 * either). `created_at` is a NUMBER on every v2 list item this file reads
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

export function loadConfigFromEnv(
  accountId: string,
  overrides?: Partial<UnipileConfig>,
): UnipileConfig {
  return {
    baseUrl: overrides?.baseUrl ?? `https://${env.UNIPILE_DSN}`,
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
 * Wraps `request` for the five list routes, normalising the page envelope. Unipile
 * v2's own wire shape is `data[]` / `next_cursor` (research note 05 §1.1: "Response
 * `data[]` is a `UserRelation`" / §1.2: "Response `data[]` is a `RelationRequest`",
 * both instructing "Use `next_cursor` from the previous page") — `items`/`cursor` is
 * the v1 envelope (note 03 lines 377-378) and is NEVER what a v2 deployment sends.
 * `Page<T>.items`/`.cursor` stays the transport's own internal field naming for every
 * caller of this file; only the wire parsing below needs to match v2.
 *
 * A body that could not be read (`request()`'s `parsedBody` is `null`), that read as
 * non-JSON text, or that arrived in the v1 `items`/`cursor` envelope instead of v2's
 * `data`/`next_cursor` ALL lack a `data` array on the parsed object — indistinguishable
 * from `?? []` unless checked explicitly. PRD §5.5 makes absence from a list (e.g.
 * `relation-requests?type=sent`) load-bearing evidence that an invitation was sent and
 * accepted; treating an unreadable page as an empty one would read as "every pending
 * invitation resolved" and clear the withdrawal sweep's targets right along with it
 * (round-one review F6: "incomplete invitation snapshots are unknown, not
 * disappearance"). So this checks for a real `data` array before trusting it, the same
 * way the write methods already guard a malformed 2xx via `malformedOkBody` below — a
 * genuinely empty final page (`{ data: [], next_cursor: null }`) still passes, since
 * `Array.isArray([])` is true.
 */
async function requestPage<T>(cfg: UnipileConfig, args: RequestArgs): Promise<UnipileResult<Page<T>>> {
  const result = await request<{ data?: T[]; next_cursor?: string | null }>(cfg, args);
  if (!result.ok) return result;

  const body = result.data;
  const items =
    body !== null && typeof body === "object" ? (body as Record<string, unknown>).data : undefined;
  if (!Array.isArray(items)) {
    return malformedOkBody(result.status, args.category, body);
  }
  const cursorField = (body as Record<string, unknown>).next_cursor;
  const cursor = typeof cursorField === "string" ? cursorField : null;

  return { ...result, data: { items: items as T[], cursor } };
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
// The eleven methods.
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
