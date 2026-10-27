import { callLambda, guard, type Req } from './_lambda.js'

/**
 * The LinkedIn-URL button (Luka, 2026-10-22). Same shape as
 * /api/phone-find: backfills `linkedin` so the phone waterfall's
 * `parvenu` step has something to work with on people banked without one.
 */
export default guard(async (req: Req) => {
  const body = (typeof req.body === 'string' ? JSON.parse(req.body) : req.body) as
    | { record_id?: string; email?: string }
    | undefined
  if (!body?.record_id || !body.email) {
    return { status: 400, body: { error: 'record_id and email required' } }
  }
  return callLambda('/linkedin/find', 'POST', {
    record_id: body.record_id,
    email: body.email,
  })
})
