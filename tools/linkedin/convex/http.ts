// convex/http.ts — the webhook ingress and the ten guarded facade stubs
// (WPU6, PRD §3.5 "The webhook path", §3.2 "Components and the Python/Convex
// boundary", note 08 §3.1-3.9 & §9.3, review F9; re-cut to Unipile v1 by
// WPU3c U4, decisions.md 2026-09-18 14:20 "Wire contract is Unipile v1").
//
// TWO THINGS LIVE IN THIS FILE AND NOTHING ELSE.
//
// 1. `POST /unipile` — Unipile's own webhook, authenticated by a
//    shared-secret header WE set on the registration, because v1 deliveries
//    are unsigned. It carries NO `x-engine-key`: this route holds no secret
//    of ours in that sense — the secret it does hold is `WEBHOOK_SECRET_HEADER`
//    (PRD §3.2, "A refinement of note 08 §9.6, flagged" — note 08 counted
//    `/unipile` among the five facade routes; this PRD separates them).
// 2. Ten guarded 501 stubs, one per PRD §3.2's method-to-endpoint contract
//    row, so the router's shape exists and is assertable before WPU9 fills
//    every one of them in.
//
// THE X-ENGINE-KEY SURFACE IS EXACTLY THESE TEN ROUTES, NO MORE. The shared
// secret can read, create, look up, cancel and activate orders and
// campaigns. IT CAN NEVER PAUSE, RESUME, HALT OR RELEASE A SEAT, WRITE THE
// CONTROL DOCUMENT, OR DEPLOY ANYTHING (PRD §3.2 "What the facade credential
// can and cannot do", review F9). The control surface is
// `npx convex run control:<verb>` from a human's own machine, and no route
// ever added to this file may reach a control verb, a seat pause, a halt,
// a release or a deploy. A future package that wants to expose one of those
// through `x-engine-key` is wrong, not this comment.
//
// WHY NO HMAC. Unipile v1 webhook deliveries carry no signature and no
// secret field anywhere in the wire format (the v1 webhook reference
// documents none). What v1 does offer is `headers`, an optional array of
// `{key, value}` pairs on `POST /webhooks` that Unipile attaches to every
// delivery it makes. `createWebhook` (U2's, unipile.ts) is BUILT to carry
// one such header, named by `WEBHOOK_SECRET_HEADER` below, in its
// `headers` arg — but nothing in this codebase calls it yet: grep finds no
// production call site anywhere outside `unipile.test.ts`. That
// registration call is a gap outside this file's scope (no file that could
// hold a one-time setup/deploy call site is in this unit's allowed list),
// tracked here so a later reader does not assume the header is actually
// arriving: until something calls `createWebhook` against the real
// tenant, no Unipile subscription carries this header and every real
// delivery 401s below. This route verifies the header, once registration
// exists, constant-time against `env.UNIPILE_WEBHOOK_SECRET`. There is
// no per-delivery timestamp in v1, so there is nothing to bind a replay
// window to — and none is needed: dedupe on `webhookReceipts.eventId`
// already makes a replayed delivery a no-op, and the poll-first rule
// (invariant I16) means a webhook can only ever accelerate state the poll
// would reach anyway. The former HMAC path (a v2 assumption) is REMOVED,
// not left dead — there is no signature to verify against v1's wire format.
//
// WHAT THIS FILE IS NOT. No `"use node"`: Web Crypto and `fetch` are both in
// the default Convex runtime (note 08 §3.9, §4.3), and an httpAction may not
// use the Node runtime here regardless of what it needs. This file never
// imports from `events.ts` — U1 owns that file and the two are built to
// stay parallel — so the receipt mutation is called by name through
// `makeFunctionReference`, not through `internal.events.receive`, until
// `_generated/` is regenerated against U1's landed file.

import { httpRouter, makeFunctionReference } from "convex/server";
import { httpAction, env } from "./_generated/server";

// ---------------------------------------------------------------------------
// Constants. http.test.ts imports every one of these by name — do not rename.
// ---------------------------------------------------------------------------

export const WEBHOOK_PATH = "/unipile";

/**
 * The header name our own webhook registration sets, and the one this route
 * verifies. Lowercase, chosen by us — v1 lets the registrant pick the header
 * name freely via `createWebhook`'s `headers: [{key, value}]` array (U2's
 * registration method). The two are a matched pair: this constant here and
 * the header set at registration time must always agree. Change one without
 * the other and every delivery starts 401-ing.
 */
export const WEBHOOK_SECRET_HEADER = "x-nairon-webhook-secret";

// A Unipile event is kilobytes (note 08 §3.3); a larger body is refused
// before any crypto runs.
export const MAX_RAW_BYTES = 128 * 1024;
export const ENGINE_KEY_HEADER = "x-engine-key";

// ---------------------------------------------------------------------------
// Constant-time compare.
// ---------------------------------------------------------------------------

/**
 * Hand-written because `node:crypto`'s `timingSafeEqual` is not in the
 * default runtime (note 08 §3.9). Unequal length returns false immediately
 * — the length of a hex signature or a shared secret is not itself secret —
 * and every character of an equal-length pair is XOR-accumulated so the
 * comparison takes the same number of steps regardless of where the two
 * strings first differ.
 */
export function constantTimeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

// ---------------------------------------------------------------------------
// The Event Object envelope, narrowed from `unknown` per the guidelines.
// Ground truth is note 05 §3, the live doc read: `id`, `type`, `account_id`
// on every event type. Note 08 §9.3's sketch reads `event_id`/`event`
// instead — that disagreement is pinned here as an open issue (below), not
// guessed away.
// ---------------------------------------------------------------------------

type UnipileEnvelope = { eventId: string; type: string; accountId: string };

function isNonEmptyStringWithin(value: unknown, maxLength: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= maxLength;
}

function parseEnvelope(parsed: unknown): UnipileEnvelope | null {
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return null;
  const body = parsed as Record<string, unknown>;
  if (!isNonEmptyStringWithin(body.id, 256)) return null;
  if (!isNonEmptyStringWithin(body.type, 128)) return null;
  if (!isNonEmptyStringWithin(body.account_id, 128)) return null;
  return { eventId: body.id, type: body.type, accountId: body.account_id };
}

// ---------------------------------------------------------------------------
// The receipt mutation, referenced by name (U1 owns events.ts; this file
// must not import it). Once `_generated/` is regenerated against U1's
// landed file, this becomes `internal.events.receive`.
// ---------------------------------------------------------------------------

const RECEIVE_REF = makeFunctionReference<
  "mutation",
  { eventId: string; type: string; accountId: string; raw: string; receivedAt: number },
  { fresh: boolean; receiptId: string | null }
>("events:receive");

function logDelivery(fields: Record<string, unknown>): void {
  // §6.6's ack-headroom dataset: every delivery we receive, successful or
  // not, with its event id, type, account id, our outcome, and latency.
  console.log(JSON.stringify({ at: "http.unipile", ...fields }));
}

const http = httpRouter();

http.route({
  path: WEBHOOK_PATH,
  method: "POST",
  handler: httpAction(async (ctx, request) => {
    // Step 1.
    const receivedAt = Date.now();

    // Step 2. Raw bytes first, always. `request.json()` must never appear
    // in this file: with `raw` feeding both the auth check and the parser
    // there is no second serialisation to disagree with the bytes Unipile
    // sent.
    const raw = await request.text();

    // Step 3. The size gate runs before anything else.
    if (new TextEncoder().encode(raw).byteLength > MAX_RAW_BYTES) {
      logDelivery({
        reason: "envelope_rejected",
        outcome: "rejected",
        eventId: null,
        type: null,
        accountId: null,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response("too_large", { status: 400 });
    }

    // Step 4. Read the shared-secret header. A missing, empty, or
    // non-matching value is a 401 and NOTHING is written. `events:bad_signature`
    // is reused verbatim here (not renamed to something like
    // `events:bad_secret`): reasons.ts is the closed source-of-truth mirror
    // shared with the Python side and is not in this unit's allowed file
    // list, so the existing code stands in for "the shared-secret compare
    // failed" exactly as it used to stand in for "the HMAC compare failed".
    const header = request.headers.get(WEBHOOK_SECRET_HEADER);
    if (!header) {
      logDelivery({
        reason: "events:bad_signature",
        outcome: "rejected",
        eventId: null,
        type: null,
        accountId: null,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response("unauthorized", { status: 401 });
    }

    // Step 5. Constant-time compare — never `===`, and the length check
    // inside `constantTimeEqual` never short-circuits before comparing at
    // least one full equal-length pair when lengths do match.
    if (!constantTimeEqual(header, env.UNIPILE_WEBHOOK_SECRET)) {
      logDelivery({
        reason: "events:bad_signature",
        outcome: "rejected",
        eventId: null,
        type: null,
        accountId: null,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response("invalid", { status: 401 });
    }

    // Step 6. Parse and narrow. Anything that fails is a 400 and nothing is
    // written.
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      logDelivery({
        reason: "envelope_rejected",
        outcome: "rejected",
        eventId: null,
        type: null,
        accountId: null,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response("malformed", { status: 400 });
    }
    const envelope = parseEnvelope(parsed);
    if (!envelope) {
      logDelivery({
        reason: "envelope_rejected",
        outcome: "rejected",
        eventId: null,
        type: null,
        accountId: null,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response("invalid", { status: 400 });
    }

    // Step 7. The one write. A handler exception past the auth check still
    // returns 2xx: a retry cannot help, and invariant I16 makes a lost
    // event safe because the poll is the source of truth.
    try {
      const r = await ctx.runMutation(RECEIVE_REF, {
        eventId: envelope.eventId,
        type: envelope.type,
        accountId: envelope.accountId,
        raw,
        receivedAt,
      });
      logDelivery({
        outcome: r.fresh ? "fresh" : "duplicate",
        eventId: envelope.eventId,
        type: envelope.type,
        accountId: envelope.accountId,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response(null, { status: r.fresh ? 202 : 200 });
    } catch (e) {
      console.error(JSON.stringify({ at: "http.unipile", outcome: "handler_error", message: String(e) }));
      return new Response(null, { status: 202 });
    }
  }),
});

// ---------------------------------------------------------------------------
// The ten guarded 501 facade stubs (PRD §3.2's method-to-endpoint contract).
// WPU9 replaces every one of them; nothing else may touch this file's route
// table in the same wave.
// ---------------------------------------------------------------------------

/**
 * One shared factory for every facade stub. (a) The guard runs BEFORE
 * anything else, so an unauthenticated prober learns nothing about which
 * routes exist. (b) A suffix-scoped route (`activate`) 404s off-suffix
 * rather than silently answering every method-matching path under its
 * prefix. (c) Otherwise the router shape exists and WPU9 fills it in.
 */
function guardedStub(name: string, opts?: { requireSuffix?: string }) {
  return httpAction(async (_ctx, request) => {
    const key = request.headers.get(ENGINE_KEY_HEADER);
    if (!key || !constantTimeEqual(key, env.ENGINE_FACADE_KEY)) {
      return new Response("unauthorized", { status: 401 });
    }
    if (opts?.requireSuffix && !new URL(request.url).pathname.endsWith(opts.requireSuffix)) {
      return new Response(null, { status: 404 });
    }
    return new Response(JSON.stringify({ error: "not_implemented", route: name, owner: "WPU9" }), {
      status: 501,
      headers: { "content-type": "application/json" },
    });
  });
}

// The suffix restriction lives here, not on FACADE_ROUTES's exported shape
// (that type is the router-shape contract the test asserts; requireSuffix is
// this file's own routing detail).
const REQUIRE_SUFFIX: Readonly<Record<string, string>> = { activate: "/activate" };

export const FACADE_ROUTES: ReadonlyArray<{
  name: string;
  protocolMethod: string;
  method: "GET" | "POST" | "PUT";
  path?: string;
  pathPrefix?: string;
}> = [
  { name: "campaigns", protocolMethod: "campaigns", method: "GET", path: "/campaigns" },
  { name: "campaign", protocolMethod: "campaign", method: "GET", pathPrefix: "/campaigns/" },
  {
    name: "campaign_upsert",
    protocolMethod: "create_campaign/rename_campaign/update_campaign/set_sequence",
    method: "PUT",
    pathPrefix: "/campaigns/",
  },
  { name: "activate", protocolMethod: "activate", method: "POST", pathPrefix: "/campaigns/" },
  { name: "orders_create", protocolMethod: "add_lead/add_leads", method: "POST", path: "/orders" },
  { name: "orders_holding", protocolMethod: "campaigns_holding", method: "GET", path: "/orders/holding" },
  { name: "order_lookup", protocolMethod: "(resolve an unknown)", method: "GET", pathPrefix: "/orders/" },
  {
    name: "orders_cancel",
    protocolMethod: "pause_lead/unsubscribe_lead/(abandon an uncertain submission)",
    method: "POST",
    path: "/orders/cancel",
  },
  { name: "suppression_push", protocolMethod: "suppression push", method: "POST", path: "/suppression" },
  { name: "report_daily", protocolMethod: "analytics", method: "GET", path: "/report/daily" },
] as const;

for (const route of FACADE_ROUTES) {
  const stub = guardedStub(route.name, { requireSuffix: REQUIRE_SUFFIX[route.name] });
  if (route.path !== undefined) {
    http.route({ path: route.path, method: route.method, handler: stub });
  } else if (route.pathPrefix !== undefined) {
    http.route({ pathPrefix: route.pathPrefix, method: route.method, handler: stub });
  }
}

export default http;
