// convex/suppression.ts — the inline freshness refresh the send action calls
// (WPU4 unit U2, round two F1). Ground truth: PRD §3.4 step 3, §3.6 (the
// concurrency budget — "a few hundred milliseconds and no job"), §6.2 (the
// 15-minute suppression budget); research note 03 §(c); research note 08
// §1, §2, §9; `_generated/ai/guidelines.md`.
//
// WHY THIS FILE EXISTS. `suppressions` is a PUSH-ONLY interface (control.ts's
// `recordSuppression`, Python's `POST /suppression`). A push keeps the whole
// list warm cheaply, but it goes stale during an ordinary quiet hour, not
// only during a Python outage — nothing re-checks a person nobody has pushed
// for in a while. An `internalMutation` cannot fix this itself: a Convex
// mutation may never `fetch`. So the fix lives here, as a plain async helper
// the send ACTION calls inline, between the jitter and `beginSend` — never a
// scheduled job, so it spends none of PRD §3.6's eight concurrency slots.
//
// WHAT THIS FILE OWNS. The one Attio read for the one person `send.run` is
// about to write to, and the mapping from that Attio record to the verdict
// shape `control.ts` stores. Nothing else: no pacing decision, no local
// hold, no monotonic-write enforcement — those all live in `control.ts` and
// this file calls into them rather than re-deriving any of it
// (`readSuppressionVerdict`, `SUPPRESSION_MAX_AGE_MS`, `recordSuppression`
// are control.ts's, imported here, never copied).
//
// SELF-REFERENCE, ONE MORE TIME (same reason as `ops.ts`, `events.ts` and
// `http.ts`): `_generated/api.d.ts` is committed and lists only the modules
// that existed at its last regeneration. It has no `suppression` entry yet
// and this unit may not regenerate it (a real deployment is needed and this
// package may not reach one). So the one call this file makes back into
// itself — `refreshSuppressionIfStale` reading its own registered `verdict`
// query — goes through `makeFunctionReference` by wire name, exactly like
// `ops.ts`'s `STATE`/`CLAIM`/`RELEASE`/`TICK` and `http.ts`'s `RECEIVE_REF`.
// It becomes `internal.suppression.verdict` the moment the orchestrator
// regenerates `_generated/`; the wire name is identical either way.
// `internal.control.recordSuppression` is a DIFFERENT module (control.ts is
// already in `_generated/api.d.ts`), so that call goes through `internal`
// normally.
import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalQuery, env } from "./_generated/server";
import type { ActionCtx } from "./_generated/server";
import { internal } from "./_generated/api";
import {
  readSuppressionVerdict,
  SUPPRESSION_MAX_AGE_MS,
  type SuppressionVerdict,
} from "./control";

export const ATTIO_BASE = "https://api.attio.com/v2";
export const REFRESH_TIMEOUT_MS = 8_000;

// ---------------------------------------------------------------------------
// verdict — registered so the ACTION can read the stored verdict at all. An
// action has no `ctx.db`; this is the one hop that gets it one.
// ---------------------------------------------------------------------------

const suppressionVerdictValidator = v.object({
  state: v.union(v.literal("clear"), v.literal("suppressed"), v.literal("unknown")),
  reasons: v.array(v.string()),
  observedAt: v.union(v.number(), v.null()),
  ageMs: v.union(v.number(), v.null()),
  localHold: v.boolean(),
  emailWindowOpenUntil: v.union(v.number(), v.null()),
  hold: v.union(
    v.null(),
    v.literal("sequence:suppression_stale"),
    v.literal("sequence:do_not_contact"),
    v.literal("sequence:unsubscribed"),
    v.literal("sequence:channel_window_open"),
  ),
  holdDetail: v.union(v.string(), v.null()),
});

export const verdict = internalQuery({
  args: {
    personId: v.string(),
    now: v.number(),
    // Optional, and forwarded verbatim to readSuppressionVerdict's own
    // default parameter (SUPPRESSION_MAX_AGE_MS) when omitted. No caller in
    // this package passes a value other than the default today; it exists
    // so a future caller can ask "is this fresh under a DIFFERENT budget"
    // without this query re-deriving control.ts's freshness rule itself.
    maxAgeMs: v.optional(v.number()),
  },
  returns: suppressionVerdictValidator,
  handler: (ctx, a) => readSuppressionVerdict(ctx, a.personId, a.now, a.maxAgeMs),
});

const VERDICT_REF = makeFunctionReference<
  "query",
  { personId: string; now: number; maxAgeMs?: number },
  SuppressionVerdict
>("suppression:verdict");

// ---------------------------------------------------------------------------
// refreshSuppressionIfStale — the helper send.run calls inline.
// ---------------------------------------------------------------------------

export type RefreshResult =
  | { refreshed: false; reason: "fresh_clear"; verdict: SuppressionVerdict }
  | { refreshed: true; state: "clear" | "suppressed"; observedAt: number }
  | { refreshed: false; reason: "attio_error"; error: string };

/**
 * THE inline helper. `send.run` awaits this between the jitter and
 * `beginSend`. Never a scheduled job — see the file header.
 *
 * Six behaviours, in order, none of them optional:
 *   1. A stored EXPLICIT `clear` inside the freshness budget skips the
 *      network call entirely. NO ROW MEANS UNKNOWN AND UNKNOWN HOLDS THE
 *      WRITE: this function never manufactures a clear for a person nobody
 *      ever checked — everything else (no row, unknown, suppressed, a
 *      localHold, an open email window, or a clear older than the budget)
 *      falls through to the fetch.
 *   2. `observedAt` is taken immediately before the fetch — that instant is
 *      the asOf of the read, and it is what `recordSuppression`'s monotonic
 *      rule compares against.
 *   3. One Attio read, for this one person, under a hard timeout. Never
 *      logged: the bearer key touches nothing but the Authorization header.
 *   4. Mapped by the pure `verdictFromAttioRecord`.
 *   5. Written back through `control.recordSuppression`, carrying the
 *      email-channel window STRAIGHT THROUGH from the verdict this function
 *      already read in step 1 — this refresh reads Attio for the
 *      do-not-contact axis only, and knows nothing about the email
 *      channel's own window. Omitting it would silently clear the
 *      one-channel-per-person rule. `localHold` is never passed:
 *      `recordSuppression` already keeps it sticky on its own.
 *   6. A non-2xx, a network throw, or the timeout all take the SAME path:
 *      `recordSuppression` gets `state: "unknown"` (ignored by
 *      `recordSuppression` whenever `lastRefreshError` is set — the point
 *      is that the verdict is left exactly as it was) plus a short
 *      `lastRefreshError` code, and nothing else is written. The error is
 *      never swallowed, there is no fallback to the last known verdict, and
 *      there is no retry — `beginSend`'s own re-check is what refuses next.
 */
export async function refreshSuppressionIfStale(
  ctx: ActionCtx,
  args: {
    personId: string;
    attioRecordId: string;
    nowMs: number;
    maxAgeMs?: number;
    fetchImpl?: typeof fetch;
    apiKey?: string;
  },
): Promise<RefreshResult> {
  const current: SuppressionVerdict = await ctx.runQuery(VERDICT_REF, {
    personId: args.personId,
    now: args.nowMs,
    maxAgeMs: args.maxAgeMs,
  });

  // Step 1. hold === null means "explicit clear, inside budget, no open
  // email window, no local hold" — control.ts's own definition of the one
  // case that needs no refresh at all.
  if (current.hold === null) {
    return { refreshed: false, reason: "fresh_clear", verdict: current };
  }

  // Step 2. Real wall-clock time, taken right here — not args.nowMs, which
  // is the caller's notion of "now" for the freshness CHECK above, not the
  // asOf of the read this function is about to make.
  const observedAt = Date.now();

  const fetchImpl = args.fetchImpl ?? globalThis.fetch;
  const apiKey = args.apiKey ?? env.ATTIO_API_KEY;

  async function holdOnFailure(code: string): Promise<RefreshResult> {
    await ctx.runMutation(internal.control.recordSuppression, {
      personId: args.personId,
      // Ignored by recordSuppression whenever lastRefreshError is set (see
      // control.ts) — passed only because the args validator requires a
      // state. The write never carries a verdict this refresh did not
      // actually read.
      state: "unknown",
      reasons: [],
      observedAt,
      source: "engine_refresh",
      lastRefreshError: code,
    });
    return { refreshed: false, reason: "attio_error", error: code };
  }

  // Step 3. ONE record, one call. No paging, no query POST, no batch.
  let res: Response;
  try {
    res = await fetchImpl(
      `${ATTIO_BASE}/objects/people/records/${encodeURIComponent(args.attioRecordId)}`,
      {
        method: "GET",
        headers: {
          Authorization: `Bearer ${apiKey}`,
          Accept: "application/json",
        },
        signal: AbortSignal.timeout(REFRESH_TIMEOUT_MS),
      },
    );
  } catch (err) {
    // AbortSignal.timeout aborts with a DOMException named "TimeoutError";
    // anything else reaching here is a genuine network failure.
    const timedOut = err instanceof Error && err.name === "TimeoutError";
    return holdOnFailure(timedOut ? "timeout" : "network");
  }

  if (!res.ok) {
    return holdOnFailure(`http_${res.status}`);
  }

  let record: unknown;
  try {
    record = await res.json();
  } catch {
    return holdOnFailure("invalid_json");
  }

  // Step 4.
  const { state, reasons } = verdictFromAttioRecord(record);

  // Step 5. THE TRAP: this refresh knows nothing about the email-channel
  // window, so it passes the one it already read back through verbatim
  // rather than omitting it (which would silently clear the
  // one-channel-per-person rule) or inventing one. localHold is never
  // passed — recordSuppression's own stickiness rule owns it.
  await ctx.runMutation(internal.control.recordSuppression, {
    personId: args.personId,
    state,
    reasons,
    observedAt,
    source: "engine_refresh",
    emailWindowOpenUntil: current.emailWindowOpenUntil ?? undefined,
  });

  return { refreshed: true, state, observedAt };
}

// ---------------------------------------------------------------------------
// verdictFromAttioRecord — pure, exported for the test.
// ---------------------------------------------------------------------------

/**
 * Reads one attribute's first value off a raw Attio record JSON body,
 * following `tools/ingest/attio.py`'s `Attio.value()` shape exactly:
 * `record.data.values[slug][0].value`, falling back to `.option.title`.
 * `record` is `unknown` — the raw parsed body of a single-record GET
 * (`{data: {id, values}}`) — so every hop is guarded; a record that does not
 * match the expected shape reads as "no value" rather than throwing.
 */
function attioValue(record: unknown, slug: string): unknown {
  if (typeof record !== "object" || record === null) return undefined;
  const data = (record as Record<string, unknown>).data;
  if (typeof data !== "object" || data === null) return undefined;
  const values = (data as Record<string, unknown>).values;
  if (typeof values !== "object" || values === null) return undefined;
  const entries = (values as Record<string, unknown>)[slug];
  if (!Array.isArray(entries) || entries.length === 0) return undefined;
  const first = entries[0];
  if (typeof first !== "object" || first === null) return undefined;
  const firstObj = first as Record<string, unknown>;
  if (firstObj.value !== undefined && firstObj.value !== null) return firstObj.value;
  const option = firstObj.option;
  if (typeof option === "object" && option !== null) {
    return (option as Record<string, unknown>).title;
  }
  return undefined;
}

/**
 * Attio record JSON -> the verdict we store. Pure: no ctx, no clock, no
 * network. `do_not_contact === true` beats everything else; only then does
 * `contact_status === "Unsubscribed"` matter; anything else is `clear`.
 */
export function verdictFromAttioRecord(
  record: unknown,
): { state: "clear" | "suppressed"; reasons: string[] } {
  if (attioValue(record, "do_not_contact") === true) {
    return { state: "suppressed", reasons: ["do_not_contact"] };
  }
  if (attioValue(record, "contact_status") === "Unsubscribed") {
    return { state: "suppressed", reasons: ["unsubscribed"] };
  }
  return { state: "clear", reasons: [] };
}
