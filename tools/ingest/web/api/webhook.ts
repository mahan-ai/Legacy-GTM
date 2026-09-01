import { callLambda, type Req, type Res } from './_lambda.js'

/**
 * Event ingress from Instantly and HeyReach.
 *
 * Deliberately NOT behind `guard()` — neither provider can send a custom
 * header, so they authenticate with `?k=<WEBHOOK_SECRET>` in the URL instead.
 * That secret is separate from APP_PASSWORD because a webhook URL is pasted
 * into third-party dashboards and shows up in their logs; leaking it must not
 * expose the dispatch API.
 *
 *   POST /api/webhook?source=instantly&k=…
 *   POST /api/webhook?source=heyreach&k=…
 *
 * Always answers 200, even on a bad payload. A 5xx makes the provider retry
 * forever on something we will never parse.
 */
export default async function handler(req: Req, res: Res) {
  const q = (req.query ?? {}) as Record<string, string | undefined>
  const source = q.source
  if (source !== 'instantly' && source !== 'heyreach') {
    res.status(400).json({ error: 'source must be instantly or heyreach' })
    return
  }
  const secret = process.env.WEBHOOK_SECRET
  if (!secret || q.k !== secret) {
    res.status(401).json({ error: 'unauthorized' })
    return
  }
  const body = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body ?? {})
  try {
    const { body: out } = await callLambda(`/webhook/${source}`, 'POST', body, { k: secret })
    res.status(200).json(out)
  } catch (e) {
    res.status(200).json({ ok: false, error: (e as Error).message.slice(0, 300) })
  }
}
