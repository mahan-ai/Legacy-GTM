import { guard } from './_lambda.js'

/**
 * Exists for Hive's direct-toolkit connect flow, which validates a new account
 * with `GET {baseUrl}{healthCheckPath}` and requires a 2xx. Behind the same
 * password guard as everything else, so a 200 here proves the key end to end.
 */
export default guard(async () => ({ status: 200, body: { ok: true } }))
