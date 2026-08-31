import { callLambda, guard, type Req } from './_lambda.js'

/**
 * Start a dispatch execute job — the agent's routing table becomes enrollment
 * rows and Instantly pushes. `apply` must be sent explicitly; a missing flag
 * is a dry run, the same default as everywhere else in this system.
 */
export default guard(async (req: Req) => {
  const body = (typeof req.body === 'string' ? JSON.parse(req.body) : req.body) as
    | { routing?: Record<string, string[]>; apply?: boolean }
    | undefined
  if (!body?.routing || typeof body.routing !== 'object' || Array.isArray(body.routing)) {
    return {
      status: 400,
      body: { error: 'routing required: {segment key: [instantly campaign ids]}' },
    }
  }
  return callLambda('/dispatch/execute', 'POST', {
    routing: body.routing,
    apply: body.apply === true,
  })
})
