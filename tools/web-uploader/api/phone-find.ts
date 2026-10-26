import { callLambda, guard, type Req } from './_lambda.js'

/**
 * The mobile-number button (Luka, 2026-10-21). An Attio Record action
 * workflow's HTTP Request block calls this — the Lambda itself has no
 * public endpoint (the account's Function URL is blocked), so every path
 * reaches it through a Vercel route like this one, same as /run and
 * /dispatch-execute. Attio authenticates with `x-auth: <APP_PASSWORD>`,
 * a custom header its HTTP Request block supports.
 */
export default guard(async (req: Req) => {
  const body = (typeof req.body === 'string' ? JSON.parse(req.body) : req.body) as
    | { record_id?: string; email?: string; linkedin_url?: string; full_name?: string }
    | undefined
  if (!body?.record_id || !(body.email || body.linkedin_url)) {
    return { status: 400, body: { error: 'record_id and (email or linkedin_url) required' } }
  }
  return callLambda('/phone/find', 'POST', {
    record_id: body.record_id,
    email: body.email ?? null,
    linkedin_url: body.linkedin_url ?? null,
    full_name: body.full_name ?? null,
  })
})
