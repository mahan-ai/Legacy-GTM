import { InvokeCommand, LambdaClient } from '@aws-sdk/client-lambda'
import { callLambda, type Req, type Res } from './_lambda.js'

/**
 * Event ingress from Instantly and Smartlead. LinkedIn activity never
 * comes through here: it reaches Attio through the LinkedIn engine's own
 * mirror (tools/linkedin/convex/attio.ts).
 *
 * Deliberately NOT behind `guard()` — neither vendor can send a custom
 * header for this app's own auth, so they authenticate with
 * `?k=<WEBHOOK_SECRET>` in the URL instead. That secret is separate from
 * APP_PASSWORD because a webhook URL is pasted into third-party dashboards
 * and shows up in their logs; leaking it must not expose the dispatch API.
 *
 *   POST /api/webhook?source=instantly&k=…
 *   POST /api/webhook?source=smartlead&k=…
 *
 * instantly keeps today's always-200 posture, unchanged: parse the
 * body, call the Lambda, answer 200 no matter what comes back — a 5xx would
 * make the provider retry forever on something we will never parse.
 *
 * smartlead is different: it SIGNS its webhooks, and a bad signature must
 * reach it as a 401 so Smartlead marks the delivery a permanent failure
 * instead of retrying forever. That signature is computed over the EXACT
 * request bytes, so the raw buffer is read by hand below. Never
 * re-serialise it (`JSON.stringify(JSON.parse(raw))` is not the same bytes
 * as `raw`) and never route smartlead through `callLambda`, which does
 * exactly that re-serialising for its own (JSON-object) callers.
 *
 * Review fix (2026-09-15, medium): the `config.api.bodyParser` export below
 * is a Next.js pages-router knob. This project has no next dependency and
 * ships plain `@vercel/node` functions (`vercel.json` sets `framework:
 * null`) — that runtime does not read this field at all, so it was always
 * a no-op here, not the safety property the comment above used to claim.
 * `@vercel/node`'s own request helper (`addHelpers`) drains the incoming
 * stream itself, unconditionally, before this handler ever runs, to build
 * its own lazy `req.body`; it then re-feeds the exact bytes back onto the
 * request through a small internal replay shim so a stream read in here
 * still sees them — which is what makes `readRawBody` below work at all.
 * But that replay is this runtime's own internal behaviour, not a
 * documented contract this code can lean on unconditionally: if a future
 * runtime revision (or a different code path) ever drains the stream
 * without replaying it, `readRawBody` would see zero bytes and this code
 * would treat a REAL, non-empty delivery as if it were legitimately empty
 * — silently 401-ing smartlead forever (an empty-body HMAC essentially
 * never matches) and silently forwarding `{}` for instantly with
 * a 200 that hides the loss completely. `declaredBodyLength` below is the
 * actual guard: `Content-Length` comes off the wire, independent of
 * whatever `@vercel/node` did or didn't do to the stream, so a real,
 * non-empty delivery that reads back as zero bytes is caught and answered
 * the same `raw_body_unavailable` way a null read already is — never
 * treated as a legitimate empty body. Left in place (harmless — an unknown
 * config key on this runtime) rather than removed, in case this ever moves
 * onto Next.js, where it would start meaning something.
 */
export const config = { api: { bodyParser: false } }

const lambda = new LambdaClient({ region: process.env.AWS_REGION || 'us-east-1' })
const FUNCTION = process.env.INGEST_FUNCTION || 'gtm-ingest'

// `Req` (declared in _lambda.ts, not ours to edit) carries no stream typing
// — Vercel's real request object is a Node Readable when bodyParser is
// off, but the shared type doesn't say so. This local alias is how this
// file reads it without touching the shared type other routes also use.
type StreamableReq = Req & AsyncIterable<Buffer>

/** The raw bytes of the request body, or null if this request cannot be
 * read as a stream (already consumed upstream, or never one to begin
 * with — only a pre-parsed `req.body`, if anything, survives). */
async function readRawBody(req: Req): Promise<Buffer | null> {
  const streamable = req as unknown as Partial<StreamableReq>
  if (typeof streamable[Symbol.asyncIterator] !== 'function') return null
  try {
    const chunks: Buffer[] = []
    for await (const chunk of req as unknown as AsyncIterable<Buffer>) {
      chunks.push(chunk)
    }
    return Buffer.concat(chunks)
  } catch {
    return null
  }
}

function headerString(v: string | string[] | undefined): string | undefined {
  return Array.isArray(v) ? v[0] : v
}

/** The `Content-Length` the SENDER declared, straight off the wire —
 * independent of anything `@vercel/node`'s own body-parsing helper did to
 * the request stream before this handler ran. Used only to catch the one
 * failure `readRawBody` cannot see for itself: a stream drained (by that
 * helper) without its bytes being replayed, which reads back here as an
 * ordinary empty Buffer indistinguishable from a genuinely empty body. */
function declaredBodyLength(req: Req): number | null {
  const raw = headerString(req.headers['content-length'])
  if (raw === undefined) return null
  const n = Number(raw)
  return Number.isFinite(n) ? n : null
}

export default async function handler(req: Req, res: Res) {
  const q = (req.query ?? {}) as Record<string, string | undefined>
  const source = q.source
  if (source !== 'instantly' && source !== 'smartlead') {
    res.status(400).json({ error: 'source must be instantly or smartlead' })
    return
  }
  const secret = process.env.WEBHOOK_SECRET
  if (!secret || q.k !== secret) {
    res.status(401).json({ error: 'unauthorized' })
    return
  }

  const raw = await readRawBody(req)
  if (raw === null) {
    // Never re-serialise req.body and call it "raw", and never skip
    // verification to route around this gap. A 4xx here is a permanent
    // failure in Smartlead's delivery log — visible, and recoverable with
    // POST /campaigns/{id}/webhooks/retrigger-failed-events — whereas a
    // 5xx would start a retry storm and a re-serialised body would 401
    // forever with a misleading cause.
    //
    // FLAG for the result: hitting this branch for real is the tell that
    // the Vercel hop cannot carry raw bytes for this request, and that
    // Smartlead's subscription should point at the Lambda Function URL
    // directly instead of through this route.
    console.error(`webhook ${source}: raw_body_unavailable`)
    res.status(400).json({ error: 'raw_body_unavailable' })
    return
  }

  // Review fix (2026-09-15, medium): `raw` came back as SOME buffer (not
  // null), but a zero-length one is only trustworthy as "genuinely empty
  // body" when the sender agreed — `Content-Length` is the sender's own
  // word for it, read off the wire, untouched by whatever `@vercel/node`
  // did internally to the stream. A declared non-zero length with zero
  // bytes actually read is the drained-without-replay failure this whole
  // function exists to catch; treat it exactly like the null case above
  // rather than silently proceeding with an empty buffer (a smartlead HMAC
  // over `b""` that permanently 401s, or a silent `{}` forwarded to
  // instantly behind a 200 that hides the loss).
  const declaredLength = declaredBodyLength(req)
  if (raw.length === 0 && declaredLength !== null && declaredLength > 0) {
    console.error(
      `webhook ${source}: raw_body_unavailable (Content-Length ${declaredLength}, read 0 bytes)`,
    )
    res.status(400).json({ error: 'raw_body_unavailable' })
    return
  }

  if (source === 'smartlead') {
    // Never callLambda here — it does JSON.stringify(body), which
    // re-serialises and breaks the HMAC. Invoke the Lambda directly with
    // the raw bytes, byte-for-byte, same client pattern as _lambda.ts.
    const signature = headerString(req.headers['x-smartlead-signature'])
    const requestId = headerString(req.headers['x-request-id'])
    const contentType = headerString(req.headers['content-type'])
    const event = {
      requestContext: { http: { method: 'POST', path: '/webhook/smartlead' } },
      // Header names are case-insensitive coming in (Node's http already
      // lowercases them); lowercase them again here on the way out so the
      // Lambda's own lowercasing lookup is guaranteed to find them.
      headers: {
        'x-smartlead-signature': signature,
        'x-request-id': requestId,
        'content-type': contentType,
        'x-auth': process.env.APP_PASSWORD,
      },
      queryStringParameters: { k: secret },
      body: raw.toString('base64'),
      isBase64Encoded: true,
    }
    try {
      const out = await lambda.send(
        new InvokeCommand({
          FunctionName: FUNCTION,
          InvocationType: 'RequestResponse',
          Payload: Buffer.from(JSON.stringify(event)),
        }),
      )
      if (out.FunctionError) {
        // The Lambda invocation itself crashed (not an HTTP response the
        // Lambda chose to return) — an infra failure, not a judgement
        // about this delivery. 500 so Smartlead retries, same reasoning
        // as the Lambda's own SMARTLEAD_WEBHOOK_SECRET-missing 500 below.
        res.status(500).json({ ok: false, error: 'ingest function failed' })
        return
      }
      const parsed = JSON.parse(Buffer.from(out.Payload ?? new Uint8Array()).toString() || '{}')
      const outBody = parsed.body ? JSON.parse(parsed.body) : {}
      // Review fix (2026-09-15, high): relay the Lambda's actual status
      // code instead of collapsing everything but 401 to 200. The Lambda
      // deliberately answers with more than {200, 401} on this route — a
      // 500 when SMARTLEAD_WEBHOOK_SECRET is missing from its environment
      // (lambda_handler.py's `http()`, `verify_webhook_request` returning
      // None) specifically so Smartlead retries once the secret comes
      // back, and a 400 when the body isn't valid JSON. The old
      // `parsed.statusCode === 401 ? 401 : 200` turned BOTH of those into
      // a 200 on this hop — Smartlead's own webhook subscription (per
      // tools/ingest/docs/webhooks.md §2, "The two hops") points at THIS route,
      // not the Lambda Function URL directly, so that 500 never reached
      // Smartlead: every delivery in the window `deploy.sh` wipes the
      // secret was silently marked delivered and never retried, with no
      // 4xx in Smartlead's own delivery log to show it. 401 still can
      // never slip through as anything else — a bad signature must always
      // reach Smartlead as a 401, never a 200 — so it is asserted
      // explicitly rather than left to fall out of the passthrough alone.
      const statusCode = typeof parsed.statusCode === 'number' ? parsed.statusCode : 200
      res.status(statusCode).json(outBody)
    } catch (e) {
      res.status(200).json({ ok: false, error: (e as Error).message.slice(0, 300) })
    }
    return
  }

  // instantly: unverified source by design (the vendor does not sign),
  // unchanged behaviour. bodyParser is off now, so parse the raw
  // buffer ourselves — same as `JSON.parse(req.body || '{}')` did before,
  // malformed JSON included — and keep calling callLambda with the parsed
  // object, so this stays byte-for-byte what it already is.
  const body: unknown = raw.length ? JSON.parse(raw.toString('utf8')) : {}
  try {
    const { body: out } = await callLambda(`/webhook/${source}`, 'POST', body, { k: secret })
    res.status(200).json(out)
  } catch (e) {
    res.status(200).json({ ok: false, error: (e as Error).message.slice(0, 300) })
  }
}
