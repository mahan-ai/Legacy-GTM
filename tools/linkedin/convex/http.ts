// convex/http.ts — the webhook ingress and the ten guarded facade routes
// (WPU6 built the webhook route and the ten 501 stubs; WPU9, this pass,
// replaces every stub with a real handler — PRD §3.5 "The webhook path",
// §3.2 "Components and the Python/Convex boundary", note 08 §3.1-3.9 &
// §9.3, review F8/F9; re-cut to Unipile v1 by WPU3c U4, decisions.md
// 2026-09-18 14:20 "Wire contract is Unipile v1").
//
// TWO THINGS LIVE IN THIS FILE AND NOTHING ELSE.
//
// 1. `POST /unipile` — Unipile's own webhook, authenticated by a
//    shared-secret header WE set on the registration, because v1 deliveries
//    are unsigned. It carries NO `x-engine-key`: this route holds no secret
//    of ours in that sense — the secret it does hold is `WEBHOOK_SECRET_HEADER`
//    (PRD §3.2, "A refinement of note 08 §9.6, flagged" — note 08 counted
//    `/unipile` among the five facade routes; this PRD separates them).
// 2. Ten guarded facade routes, one per PRD §3.2's method-to-endpoint
//    contract row. This file owns auth (the constant-time x-engine-key
//    check), routing, request parsing and HTTP status mapping; every
//    route's actual transaction is served by orders.ts (WPU9's other new
//    module), which this file calls into but never duplicates.
//
// KNOWN CONSEQUENCE OF THIS PASS, OUTSIDE THIS UNIT'S FILES: http.test.ts
// (WPU6/U3's file, not in this unit's allowed list) asserts the OLD stub
// behaviour — a correct x-engine-key returning 501 "not_implemented/WPU9"
// on every facade route. That assertion is now stale by design: this file
// no longer stubs those routes, it serves them. Updating http.test.ts to
// match is outside this unit's file scope and is flagged in this package's
// result as an open item for whichever pass owns that file next.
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
import type { ActionCtx } from "./_generated/server";
import { internal } from "./_generated/api";
import type { CampaignWithCapacity, CancelResult, CreateResult, OrderInput, OrderState } from "./orders";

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
// The ten real facade routes (PRD §3.2's method-to-endpoint contract),
// WPU9. Every one of them is served by orders.ts, which owns the whole
// order/campaign transaction; this file's job is auth, routing, request
// parsing and status mapping — never a database read of its own.
//
// orders.ts is a NEW module this same package adds, so
// `_generated/api.d.ts` (committed, regenerated by `npx convex dev`, not in
// this unit's allowed files) does not list it yet — exactly the situation
// this file's own header already documents for `events.ts` above. Every
// call into orders.ts below therefore goes through a local
// `makeFunctionReference`, the same convention `reconcile.ts` and its
// tests already use for the same reason, rather than `internal.orders.*`.
// `internal.control.recordSuppression` and `internal.report.daily` ARE
// already in the generated api (both files predate this one), so those two
// calls use `internal` directly.
// ---------------------------------------------------------------------------

const JSON_HEADERS = { "content-type": "application/json" } as const;

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: JSON_HEADERS });
}

function badRequest(detail: string): Response {
  return jsonResponse(400, { error: "order:malformed", detail });
}

// Self-reference handles to orders.ts's registered functions — the exact
// wire references `internal.orders.*` will resolve to once `_generated/` is
// regenerated (see the block comment above).
type CampaignUpsertResult = { campaign: Record<string, unknown>; changed: boolean };
type CampaignActivateResult = { campaign: Record<string, unknown>; changed: boolean };
type CampaignUpsertArgs = {
  campaignId: string;
  name: string;
  channel: string;
  seatId: string;
  live: boolean;
  sendWindow?: { startLocal: string; endLocal: string; days: number[] };
  steps: { stepId: string; delayAfterDays: number }[];
  variant: "note" | "no-note";
  noteRequiresHook: boolean;
  copyApprovedAt?: number;
  updatedBy: string;
  now: number;
};

const ORDERS_CAMPAIGN_LIST_REF = makeFunctionReference<"query", { now: number }, CampaignWithCapacity[]>(
  "orders:campaignList",
);
const ORDERS_CAMPAIGN_GET_REF = makeFunctionReference<"query", { campaignId: string; now: number }, CampaignWithCapacity | null>(
  "orders:campaignGet",
);
const ORDERS_CAMPAIGN_UPSERT_REF = makeFunctionReference<"mutation", CampaignUpsertArgs, CampaignUpsertResult>(
  "orders:campaignUpsert",
);
const ORDERS_CAMPAIGN_ACTIVATE_REF = makeFunctionReference<
  "mutation",
  { campaignId: string; live: boolean; by: string; reason?: string; now: number },
  CampaignActivateResult
>("orders:campaignActivate");
const ORDERS_CREATE_REF = makeFunctionReference<"mutation", { order: OrderInput; now: number }, CreateResult>(
  "orders:create",
);
const ORDERS_LOOKUP_REF = makeFunctionReference<"query", { orderKey: string }, OrderState | null>("orders:lookup");
const ORDERS_HOLDING_REF = makeFunctionReference<"query", { personIds: string[] }, Record<string, string[]>>(
  "orders:holding",
);
const ORDERS_CANCEL_REF = makeFunctionReference<
  "mutation",
  { orderKey?: string; enrollmentId?: string; code: string; by: string; detail?: string; now: number },
  CancelResult
>("orders:cancel");

// ---------------------------------------------------------------------------
// Request parsing. `await request.json()` is `unknown`; every field is
// narrowed before use and a body that fails narrowing is a 400, never a
// guess (Convex guidelines).
// ---------------------------------------------------------------------------

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

async function readJsonBody(request: Request): Promise<{ ok: true; body: unknown } | { ok: false }> {
  let text: string;
  try {
    text = await request.text();
  } catch {
    return { ok: false };
  }
  if (text.length === 0) return { ok: true, body: {} };
  try {
    return { ok: true, body: JSON.parse(text) };
  } catch {
    return { ok: false };
  }
}

function parseStepsInput(x: unknown): { stepId: string; text: string; bodyHash: string }[] | null {
  if (!Array.isArray(x)) return null;
  const out: { stepId: string; text: string; bodyHash: string }[] = [];
  for (const raw of x) {
    if (!isRecord(raw)) return null;
    if (typeof raw.stepId !== "string" || typeof raw.text !== "string" || typeof raw.bodyHash !== "string") return null;
    out.push({ stepId: raw.stepId, text: raw.text, bodyHash: raw.bodyHash });
  }
  return out;
}

function parseCampaignWindow(
  x: unknown,
): { startLocal: string; endLocal: string; days: number[]; source: "tab" | "default" } | null {
  if (!isRecord(x)) return null;
  if (typeof x.startLocal !== "string" || typeof x.endLocal !== "string") return null;
  if (!Array.isArray(x.days) || !x.days.every((d) => typeof d === "number")) return null;
  if (x.source !== "tab" && x.source !== "default") return null;
  return { startLocal: x.startLocal, endLocal: x.endLocal, days: x.days as number[], source: x.source };
}

/** Narrows a POST /orders body into orderValidator's shape. Returns null on
 * ANY mismatch — the caller turns that into a 400 order:malformed. */
function parseOrderInput(body: unknown): OrderInput | null {
  if (!isRecord(body)) return null;
  const required: Record<string, string> = {
    orderKey: "string",
    orderImmutableHash: "string",
    campaignId: "string",
    personId: "string",
    seatId: "string",
    attioRecordId: "string",
    publicIdentifier: "string",
    profileUrl: "string",
    recipientTimezone: "string",
  };
  for (const [field, kind] of Object.entries(required)) {
    if (typeof body[field] !== kind) return null;
  }
  if (typeof body.noteRequiresHook !== "boolean") return null;
  if (typeof body.variantIndex !== "number") return null;
  if (typeof body.orderedAt !== "number") return null;
  if (body.recipientTzSource !== "state" && body.recipientTzSource !== "default") return null;
  if (body.recipientState !== undefined && typeof body.recipientState !== "string") return null;
  const steps = parseStepsInput(body.steps);
  if (!steps) return null;
  const campaignWindow = parseCampaignWindow(body.campaignWindow);
  if (!campaignWindow) return null;

  return {
    orderKey: body.orderKey as string,
    orderImmutableHash: body.orderImmutableHash as string,
    campaignId: body.campaignId as string,
    personId: body.personId as string,
    seatId: body.seatId as string,
    attioRecordId: body.attioRecordId as string,
    publicIdentifier: body.publicIdentifier as string,
    profileUrl: body.profileUrl as string,
    steps,
    noteRequiresHook: body.noteRequiresHook,
    variantIndex: body.variantIndex,
    recipientTimezone: body.recipientTimezone as string,
    recipientTzSource: body.recipientTzSource,
    recipientState: body.recipientState as string | undefined,
    campaignWindow,
    orderedAt: body.orderedAt,
  };
}

function parseCampaignUpsertBody(campaignId: string, now: number, body: unknown): CampaignUpsertArgs | null {
  if (!isRecord(body)) return null;
  if (typeof body.name !== "string" || typeof body.channel !== "string") return null;
  if (typeof body.seatId !== "string") return null;
  if (typeof body.live !== "boolean") return null;
  const steps = Array.isArray(body.steps)
    ? body.steps.every((s) => isRecord(s) && typeof s.stepId === "string" && typeof s.delayAfterDays === "number")
      ? (body.steps as { stepId: string; delayAfterDays: number }[])
      : null
    : null;
  if (!steps) return null;
  if (body.variant !== "note" && body.variant !== "no-note") return null;
  if (typeof body.noteRequiresHook !== "boolean") return null;
  if (body.copyApprovedAt !== undefined && typeof body.copyApprovedAt !== "number") return null;
  if (typeof body.updatedBy !== "string") return null;

  let sendWindow: { startLocal: string; endLocal: string; days: number[] } | undefined;
  if (body.sendWindow !== undefined) {
    if (!isRecord(body.sendWindow)) return null;
    const sw = body.sendWindow;
    if (typeof sw.startLocal !== "string" || typeof sw.endLocal !== "string") return null;
    if (!Array.isArray(sw.days) || !sw.days.every((d) => typeof d === "number")) return null;
    sendWindow = { startLocal: sw.startLocal, endLocal: sw.endLocal, days: sw.days as number[] };
  }

  return {
    campaignId,
    name: body.name,
    channel: body.channel,
    seatId: body.seatId,
    live: body.live,
    sendWindow,
    steps,
    variant: body.variant,
    noteRequiresHook: body.noteRequiresHook,
    copyApprovedAt: body.copyApprovedAt as number | undefined,
    updatedBy: body.updatedBy,
    now,
  };
}

// `events.suppression_verdicts` (tools/ingest/events.py) emits each verdict
// as `{personId, state, reasons, emailWindowOpenUntil: <int|None>,
// observedAt, source}` — pinned verbatim by fixtures/unipile/
// suppression_push.json — never a per-verdict `asOf` (that name is the
// PUSH's own top-level moment, read separately below) and never a bare
// `emailWindowOpenUntil` that rejects `null` (a "not open" verdict sends
// `null`, not "field absent": `typeof null` is `"object"`, so the old
// `!== undefined` check refused every clear verdict too). Both were a 400
// `order:malformed` on every real push (review finding, WPU9).
type SuppressionVerdictInput = {
  personId: string;
  state: "clear" | "suppressed";
  reasons: string[];
  emailWindowOpenUntil: number | null;
  observedAt: number;
};

function parseSuppressionVerdict(x: unknown): SuppressionVerdictInput | null {
  if (!isRecord(x)) return null;
  if (typeof x.personId !== "string") return null;
  if (x.state !== "clear" && x.state !== "suppressed") return null;
  if (!Array.isArray(x.reasons) || !x.reasons.every((r) => typeof r === "string")) return null;
  if (x.emailWindowOpenUntil != null && typeof x.emailWindowOpenUntil !== "number") return null;
  if (typeof x.observedAt !== "number") return null;
  return {
    personId: x.personId,
    state: x.state,
    reasons: x.reasons as string[],
    emailWindowOpenUntil: (x.emailWindowOpenUntil ?? null) as number | null,
    observedAt: x.observedAt,
  };
}

const SUPPRESSION_MAX_PER_REQUEST = 200;

// ---------------------------------------------------------------------------
// Path helpers. Convex's httpRouter gives the handler only the raw
// Request; every `{campaignId}`/`{orderKey}` segment is pulled out of
// `new URL(request.url).pathname` here, once per route.
// ---------------------------------------------------------------------------

function segmentAfter(pathname: string, prefix: string): string {
  return decodeURIComponent(pathname.slice(prefix.length));
}

// ---------------------------------------------------------------------------
// One handler per FACADE_ROUTES row.
// ---------------------------------------------------------------------------

async function handleCampaigns(ctx: ActionCtx, _request: Request, now: number): Promise<Response> {
  const rows = await ctx.runQuery(ORDERS_CAMPAIGN_LIST_REF, { now });
  // `{campaigns, asOf}`, never a bare array — `EngineClient.list_campaigns`
  // (tools/linkedin/engine_client.py) hands the parsed body straight
  // through, and `UnipileProvider.campaigns()` (tools/ingest/
  // unipile_provider.py) does `result.get("campaigns")` on it, exactly the
  // shape the repo's own fixture (fixtures/unipile/campaigns.json) pins. A
  // bare array here answers `.get` with an AttributeError on the very
  // first real run (review finding, WPU9).
  return jsonResponse(200, { campaigns: rows, asOf: now });
}

async function handleCampaign(ctx: ActionCtx, request: Request, now: number): Promise<Response> {
  const campaignId = segmentAfter(new URL(request.url).pathname, "/campaigns/").split("/")[0];
  const row = await ctx.runQuery(ORDERS_CAMPAIGN_GET_REF, { campaignId, now });
  if (!row) return jsonResponse(404, { error: "not_found" });
  return jsonResponse(200, row);
}

async function handleCampaignUpsert(ctx: ActionCtx, request: Request, now: number): Promise<Response> {
  const campaignId = segmentAfter(new URL(request.url).pathname, "/campaigns/").split("/")[0];
  const parsedBody = await readJsonBody(request);
  if (!parsedBody.ok) return badRequest("invalid JSON body");
  const args = parseCampaignUpsertBody(campaignId, now, parsedBody.body);
  if (!args) return badRequest("body does not match the Campaigns-tab row shape");
  try {
    const result = await ctx.runMutation(ORDERS_CAMPAIGN_UPSERT_REF, args);
    return jsonResponse(200, result);
  } catch (e) {
    if (String(e).includes("unknown seat")) return jsonResponse(400, { error: "order:malformed", detail: "unknown seat" });
    throw e;
  }
}

async function handleActivate(ctx: ActionCtx, request: Request, now: number): Promise<Response> {
  const pathname = new URL(request.url).pathname;
  const rest = segmentAfter(pathname, "/campaigns/"); // "<campaignId>/activate"
  const campaignId = rest.slice(0, rest.length - "/activate".length);
  const parsedBody = await readJsonBody(request);
  if (!parsedBody.ok) return badRequest("invalid JSON body");
  const body = parsedBody.body;
  if (!isRecord(body) || typeof body.live !== "boolean" || typeof body.by !== "string") {
    return badRequest("expected { live, by, reason? }");
  }
  if (body.reason !== undefined && typeof body.reason !== "string") return badRequest("reason must be a string");
  try {
    const result = await ctx.runMutation(ORDERS_CAMPAIGN_ACTIVATE_REF, {
      campaignId,
      live: body.live,
      by: body.by,
      reason: body.reason as string | undefined,
      now,
    });
    return jsonResponse(200, result);
  } catch (e) {
    if (String(e).includes("unknown campaign")) return jsonResponse(404, { error: "not_found" });
    throw e;
  }
}

// Status mapping per the unit brief: created -> 201, existing -> 200,
// order:key_conflict -> 409, order:malformed -> 400, every other refusal
// code -> 422. An unexpected throw is caught by the outer factory as 500,
// which the client reads as UNKNOWN and holds (never a rejection).
function statusForCreateResult(result: CreateResult): number {
  if (result.outcome === "created") return 201;
  if (result.outcome === "existing") return 200;
  if (result.code === "order:key_conflict") return 409;
  if (result.code === "order:malformed") return 400;
  return 422;
}

async function handleOrdersCreate(ctx: ActionCtx, request: Request, now: number): Promise<Response> {
  const parsedBody = await readJsonBody(request);
  if (!parsedBody.ok) return badRequest("invalid JSON body");
  const order = parseOrderInput(parsedBody.body);
  if (!order) return badRequest("body does not match the order shape");
  const result = await ctx.runMutation(ORDERS_CREATE_REF, { order, now });
  return jsonResponse(statusForCreateResult(result), result);
}

async function handleOrdersHolding(ctx: ActionCtx, request: Request): Promise<Response> {
  // `engine_client.holding` (unit 1, tools/linkedin/engine_client.py) sends
  // repeated singular `personId=` keys — "&".join(f"personId={quote(pid)}")
  // — never a comma-joined `personIds=` list (pinned by
  // test_engine_client.py's own request-shape assertion). Reading anything
  // else here always sees zero ids and answers `{}`, which silently
  // disables cross-campaign exclusion and unsubscribe on the Python side
  // (review finding, WPU9).
  const personIds = new URL(request.url).searchParams.getAll("personId").map((s) => s.trim()).filter((s) => s.length > 0);
  if (personIds.length > 100) return jsonResponse(400, { error: "order:malformed", detail: "too many personIds" });
  const result = await ctx.runQuery(ORDERS_HOLDING_REF, { personIds });
  return jsonResponse(200, result);
}

async function handleOrderLookup(ctx: ActionCtx, request: Request): Promise<Response> {
  const orderKey = segmentAfter(new URL(request.url).pathname, "/orders/");
  // Defensive per the unit brief: GET /orders/holding is registered as an
  // exact path ahead of this prefix route, but this handler refuses the
  // literal orderKey "holding" too (orders.lookup does the same).
  if (orderKey === "holding") return jsonResponse(404, { error: "not_present_yet" });
  const result = await ctx.runQuery(ORDERS_LOOKUP_REF, { orderKey });
  if (!result) return jsonResponse(404, { error: "not_present_yet" });
  return jsonResponse(200, result);
}

async function handleOrdersCancel(ctx: ActionCtx, request: Request, now: number): Promise<Response> {
  const parsedBody = await readJsonBody(request);
  if (!parsedBody.ok) return badRequest("invalid JSON body");
  const body = parsedBody.body;
  if (!isRecord(body) || typeof body.code !== "string" || typeof body.by !== "string") {
    return badRequest("expected { orderKey|enrollmentId, code, by, detail? }");
  }
  if (typeof body.orderKey !== "string" && typeof body.enrollmentId !== "string") {
    return badRequest("requires orderKey or enrollmentId");
  }
  if (body.detail !== undefined && typeof body.detail !== "string") return badRequest("detail must be a string");
  const result = await ctx.runMutation(ORDERS_CANCEL_REF, {
    orderKey: body.orderKey as string | undefined,
    enrollmentId: body.enrollmentId as string | undefined,
    code: body.code,
    by: body.by,
    detail: body.detail as string | undefined,
    now,
  });
  return jsonResponse(200, result);
}

async function handleSuppression(ctx: ActionCtx, request: Request, now: number): Promise<Response> {
  const parsedBody = await readJsonBody(request);
  if (!parsedBody.ok) return badRequest("invalid JSON body");
  const body = parsedBody.body;
  if (!isRecord(body) || !Array.isArray(body.verdicts)) {
    return badRequest("expected { verdicts: [...] }");
  }
  if (body.verdicts.length > SUPPRESSION_MAX_PER_REQUEST) {
    return jsonResponse(413, { error: "too_many_verdicts", max: SUPPRESSION_MAX_PER_REQUEST });
  }
  const verdicts: SuppressionVerdictInput[] = [];
  for (const raw of body.verdicts) {
    const parsed = parseSuppressionVerdict(raw);
    if (!parsed) return badRequest("malformed verdict");
    verdicts.push(parsed);
  }

  let applied = 0;
  let rejectedAsStale = 0;
  for (const verdict of verdicts) {
    const result = await ctx.runMutation(internal.control.recordSuppression, {
      personId: verdict.personId,
      state: verdict.state,
      reasons: verdict.reasons,
      // `recordSuppression`'s own validator is `v.optional(v.number())` —
      // strictly "absent or a number", never `null` — so a `null` verdict
      // value (the normal "not applicable" case) is coalesced to
      // `undefined` here, not forwarded raw.
      emailWindowOpenUntil: verdict.emailWindowOpenUntil ?? undefined,
      observedAt: verdict.observedAt,
      source: "push",
    });
    if (result.applied) applied++;
    if (result.rejected === "stale_observation") rejectedAsStale++;
  }

  return jsonResponse(200, { accepted: verdicts.length, applied, rejectedAsStale, asOf: now });
}

async function handleReportDaily(ctx: ActionCtx, request: Request): Promise<Response> {
  const date = new URL(request.url).searchParams.get("date") ?? undefined;
  const result = await ctx.runMutation(internal.report.daily, { date });
  return jsonResponse(200, result);
}

// ---------------------------------------------------------------------------
// The shared factory. (a) The x-engine-key guard runs BEFORE anything else,
// so an unauthenticated prober learns nothing about which routes exist.
// (b) A suffix-scoped route (`activate`) 404s off-suffix rather than
// silently answering every method-matching path under its prefix. (c) The
// clock is read ONCE per request and passed as `now` to every query/
// mutation the handler makes, so a single facade request never straddles
// two different `now` values. (d) An unexpected throw past this point is a
// 500, which the client reads as UNKNOWN and holds (never a rejection).
// ---------------------------------------------------------------------------

const ROUTE_HANDLERS: Readonly<Record<string, (ctx: ActionCtx, request: Request, now: number) => Promise<Response>>> = {
  campaigns: handleCampaigns,
  campaign: handleCampaign,
  campaign_upsert: handleCampaignUpsert,
  activate: handleActivate,
  orders_create: handleOrdersCreate,
  orders_holding: (ctx, request) => handleOrdersHolding(ctx, request),
  order_lookup: (ctx, request) => handleOrderLookup(ctx, request),
  orders_cancel: handleOrdersCancel,
  suppression_push: handleSuppression,
  report_daily: (ctx, request) => handleReportDaily(ctx, request),
};

function facadeRoute(name: string, opts?: { requireSuffix?: string }) {
  const fn = ROUTE_HANDLERS[name];
  return httpAction(async (ctx, request) => {
    const key = request.headers.get(ENGINE_KEY_HEADER);
    if (!key || !constantTimeEqual(key, env.ENGINE_FACADE_KEY)) {
      return new Response("unauthorized", { status: 401 });
    }
    if (opts?.requireSuffix && !new URL(request.url).pathname.endsWith(opts.requireSuffix)) {
      return new Response(null, { status: 404 });
    }
    const now = Date.now();
    try {
      return await fn(ctx, request, now);
    } catch (e) {
      console.error(JSON.stringify({ at: `http.${name}`, outcome: "handler_error", message: String(e) }));
      return jsonResponse(500, { error: "internal_error" });
    }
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
  const handler = facadeRoute(route.name, { requireSuffix: REQUIRE_SUFFIX[route.name] });
  if (route.path !== undefined) {
    http.route({ path: route.path, method: route.method, handler });
  } else if (route.pathPrefix !== undefined) {
    http.route({ pathPrefix: route.pathPrefix, method: route.method, handler });
  }
}

export default http;
