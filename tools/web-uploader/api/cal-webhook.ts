import { createHmac, timingSafeEqual } from 'node:crypto'
import { InvokeCommand, LambdaClient } from '@aws-sdk/client-lambda'
import type { Req, Res } from './_lambda.js'

/**
 * Cal.com webhook (Luka, 2026-10-19: "i'd expect the cal.com event booked to
 * have logged ... very dangerous to send follow ups when meetings are
 * booked"): every booking, reschedule and cancellation reaches the reply
 * agent, which records it on the lead's thread, stops the chase, posts in
 * Slack and updates Attio (Booked conversations, the meeting's links).
 *
 *   POST /api/cal-webhook      (Cal.com → Settings → Developer → Webhooks)
 *
 * 1. Verify `X-Cal-Signature-256`: hex HMAC-SHA256 of the RAW body with
 *    CAL_WEBHOOK_SECRET, compared in constant time. No secret → 500.
 * 2. Hand the parsed body to the reply-agent Lambda (async, kind "booking")
 *    and answer 200 at once.
 */
export const config = { api: { bodyParser: false } }

const lambda = new LambdaClient({ region: process.env.AWS_REGION || 'us-east-1' })

type FullRes = Res & { end?: (body?: string) => void }

async function readRawBody(req: Req): Promise<Buffer | null> {
  const streamable = req as unknown as Partial<AsyncIterable<Buffer>>
  if (typeof streamable[Symbol.asyncIterator] !== 'function') return null
  try {
    const chunks: Buffer[] = []
    for await (const chunk of req as unknown as AsyncIterable<Buffer>) {
      chunks.push(typeof chunk === 'string' ? Buffer.from(chunk) : chunk)
    }
    return Buffer.concat(chunks)
  } catch {
    return null
  }
}

/** True only for a body Cal.com signed with our secret. */
export function verifyCalSignature(secret: string, signature: string | undefined, raw: Buffer): boolean {
  if (!signature) return false
  const expected = createHmac('sha256', secret).update(raw).digest('hex')
  const a = Buffer.from(expected, 'utf8')
  const b = Buffer.from(signature.trim(), 'utf8')
  return a.length === b.length && timingSafeEqual(a, b)
}

function ok(res: Res): void {
  const full = res as FullRes
  full.status(200)
  if (typeof full.end === 'function') full.end()
  else full.json({})
}

export default async function handler(req: Req, res: Res) {
  if (req.method !== 'POST') {
    res.status(405).json({ error: 'POST only' })
    return
  }
  const secret = process.env.CAL_WEBHOOK_SECRET
  const fn = process.env.REPLY_AGENT_FUNCTION
  if (!secret || !fn) {
    console.error('cal-webhook: CAL_WEBHOOK_SECRET or REPLY_AGENT_FUNCTION is not set')
    res.status(500).json({ error: 'not configured' })
    return
  }
  const raw = await readRawBody(req)
  if (raw === null) {
    res.status(400).json({ error: 'raw_body_unavailable' })
    return
  }
  const header = req.headers['x-cal-signature-256']
  const signature = Array.isArray(header) ? header[0] : header
  if (!verifyCalSignature(secret, signature, raw)) {
    console.error(`cal-webhook: bad signature (present: ${Boolean(signature)})`)
    res.status(401).json({ error: 'bad signature' })
    return
  }
  let body: Record<string, unknown>
  try {
    body = JSON.parse(raw.toString('utf8')) as Record<string, unknown>
  } catch {
    res.status(400).json({ error: 'body must be JSON' })
    return
  }
  try {
    await lambda.send(
      new InvokeCommand({
        FunctionName: fn,
        InvocationType: 'Event',
        Payload: Buffer.from(JSON.stringify({ kind: 'booking', body })),
      }),
    )
  } catch (e) {
    console.error(`cal-webhook: invoke failed: ${(e as Error).name}`)
    res.status(500).json({ error: 'invoke failed' })
    return
  }
  console.log(`cal-webhook: handed off ${String(body.triggerEvent || '')}`)
  ok(res)
}
