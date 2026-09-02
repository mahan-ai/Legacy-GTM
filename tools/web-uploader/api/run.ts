import { callLambda, guard, type Req } from './_lambda.js'

/**
 * Start a run. `apply` must be sent explicitly — a missing flag is a dry run,
 * the same default the CLI and the Lambda use.
 */
export default guard(async (req: Req) => {
  const body = (typeof req.body === 'string' ? JSON.parse(req.body) : req.body) as
    | { job?: string; apply?: boolean; filename?: string }
    | undefined
  if (!body?.job) return { status: 400, body: { error: 'job id required' } }
  return callLambda('/run', 'POST', {
    job: body.job,
    apply: body.apply === true,
    filename: body.filename ?? 'upload.csv',
  })
})
