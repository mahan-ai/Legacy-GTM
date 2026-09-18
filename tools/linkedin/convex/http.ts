// convex/http.ts — the webhook ingress and the ten guarded facade stubs
// (WPU6, PRD §3.5 "The webhook path", §3.2 "Components and the Python/Convex
// boundary", note 08 §3.1-3.9 & §9.3, review F9).
//
// TWO THINGS LIVE IN THIS FILE AND NOTHING ELSE.
//
// 1. `POST /unipile` — Unipile's own webhook, verified on raw bytes against
//    UNIPILE_WEBHOOK_SECRET's HMAC. It carries NO `x-engine-key`: Unipile
//    signs its own deliveries and this route holds no secret of ours (PRD
//    §3.2, "A refinement of note 08 §9.6, flagged" — note 08 counted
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
export const SIGNATURE_HEADER = "unipile-signature";
export const SIGNATURE_MAX_AGE_SECONDS = 300;
// A Unipile event is kilobytes (note 08 §3.3); a larger body is refused
// before any crypto runs.
export const MAX_RAW_BYTES = 128 * 1024;
export const ENGINE_KEY_HEADER = "x-engine-key";

// ---------------------------------------------------------------------------
// Signature parsing, constant-time compare, and the HMAC itself.
// ---------------------------------------------------------------------------

/**
 * Parses `unipile-signature: t=<unix>,v0=<hex>`. Anything that does not
 * match exactly returns null: two comma-separated parts, keys `t` then `v0`
 * in that order, `t` a 1-19 digit decimal string, `v0` a 64-character hex
 * string. `t` is kept as the literal string it arrived as — it is what the
 * HMAC message is built from, and re-formatting it through a number would
 * risk disagreeing with the bytes Unipile signed. `v0` is lowercased.
 */
export function parseUnipileSignature(header: string | null): { t: string; v0: string } | null {
  if (header === null) return null;
  const parts = header.split(",");
  if (parts.length !== 2) return null;
  const tMatch = parts[0].match(/^t=(.+)$/);
  const v0Match = parts[1].match(/^v0=(.+)$/);
  if (!tMatch || !v0Match) return null;
  const t = tMatch[1];
  const v0 = v0Match[1];
  if (!/^\d{1,19}$/.test(t)) return null;
  if (!/^[0-9a-fA-F]{64}$/.test(v0)) return null;
  return { t, v0: v0.toLowerCase() };
}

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

/** `crypto.subtle` HMAC-SHA256 over `message`, hex-encoded lowercase. */
export async function hmacSha256Hex(secret: string, message: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(message));
  return Array.from(new Uint8Array(signature))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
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
    // in this file: with `raw` feeding both the HMAC and the parser there
    // is no second serialisation to disagree with the bytes Unipile signed.
    const raw = await request.text();

    // Step 3. The size gate runs before any crypto.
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

    // Step 4. Parse the signature header.
    const sig = parseUnipileSignature(request.headers.get(SIGNATURE_HEADER));
    if (!sig) {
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

    // Step 5. Absolute value, so a future-dated timestamp is refused too.
    if (Math.abs(Math.floor(receivedAt / 1000) - Number(sig.t)) > SIGNATURE_MAX_AGE_SECONDS) {
      logDelivery({
        reason: "events:bad_signature",
        outcome: "rejected",
        eventId: null,
        type: null,
        accountId: null,
        latencyMs: Date.now() - receivedAt,
      });
      return new Response("stale", { status: 401 });
    }

    // Step 6. A bad signature is a 401 and NOTHING is written.
    const expected = await hmacSha256Hex(env.UNIPILE_WEBHOOK_SECRET, `${sig.t}.${raw}`);
    if (!constantTimeEqual(expected, sig.v0)) {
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

    // Step 7. Parse and narrow. Anything that fails is a 400 and nothing is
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

    // Step 8. The one write. A handler exception past the signature check
    // still returns 2xx: a retry cannot help, and invariant I16 makes a
    // lost event safe because the poll is the source of truth.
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
