import { callLambda, guard } from './_lambda.js'

/**
 * Start a dispatch prepare job — sweep the Campaign queue into segment cards.
 * Called by the Hive dispatch agent, not the browser UI. Returns a job id;
 * poll /api/status?job= for the payload.
 */
export default guard(async () => callLambda('/dispatch/prepare', 'POST', {}))
