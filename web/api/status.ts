import { callLambda, guard, type Req } from './_lambda.js'

export default guard(async (req: Req) => {
  const raw = req.query?.job
  const job = Array.isArray(raw) ? raw[0] : raw
  if (!job) return { status: 400, body: { error: 'job id required' } }
  return callLambda('/status', 'GET', undefined, { job })
})
