import { callLambda, guard, type Req } from './_lambda.js'

/** Hand the browser a short-lived S3 PUT so the CSV never passes through here. */
export default guard(async (_req: Req) => callLambda('/presign', 'POST', {}))
