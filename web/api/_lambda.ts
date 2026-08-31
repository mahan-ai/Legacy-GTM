/**
 * Server-side proxy to the ingest Lambda.
 *
 * The browser never talks to AWS. It calls these Vercel functions, which hold
 * the AWS credentials and the shared password and invoke the Lambda directly.
 *
 * This is not just a workaround for the account's public-Function-URL guardrail
 * — it's the better shape. The Lambda has no public endpoint at all, so the only
 * way to reach the CRM writer is through a route that has already checked the
 * password.
 */
import { InvokeCommand, LambdaClient } from '@aws-sdk/client-lambda'

const lambda = new LambdaClient({ region: process.env.AWS_REGION || 'us-east-1' })
const FUNCTION = process.env.INGEST_FUNCTION || 'gtm-ingest'

export type Req = {
  method?: string
  headers: Record<string, string | string[] | undefined>
  body?: unknown
  query?: Record<string, string | string[] | undefined>
}
export type Res = {
  status: (code: number) => Res
  json: (body: unknown) => void
}

/** Constant-time-ish comparison so the password can't be probed by timing. */
function matches(given: string, expected: string): boolean {
  if (given.length !== expected.length) return false
  let diff = 0
  for (let i = 0; i < given.length; i++) diff |= given.charCodeAt(i) ^ expected.charCodeAt(i)
  return diff === 0
}

export function authorized(req: Req): boolean {
  const expected = process.env.APP_PASSWORD
  if (!expected) return false
  const raw = req.headers['x-auth']
  const given = Array.isArray(raw) ? raw[0] : raw
  return typeof given === 'string' && matches(given, expected)
}

/** Call the Lambda in the shape its Function-URL handler expects. */
export async function callLambda(
  path: string,
  method: 'GET' | 'POST',
  body?: unknown,
  query?: Record<string, string>,
): Promise<{ status: number; body: unknown }> {
  const event = {
    requestContext: { http: { method, path } },
    // Webhook routes are checked before this header is read, so a call that
    // authenticates by query secret still passes it harmlessly.
    headers: { 'x-auth': process.env.APP_PASSWORD },
    queryStringParameters: query ?? null,
    body: body === undefined ? null : JSON.stringify(body),
  }
  const out = await lambda.send(
    new InvokeCommand({
      FunctionName: FUNCTION,
      InvocationType: 'RequestResponse',
      Payload: Buffer.from(JSON.stringify(event)),
    }),
  )
  if (out.FunctionError) {
    return { status: 502, body: { error: 'ingest function failed', detail: out.FunctionError } }
  }
  const parsed = JSON.parse(Buffer.from(out.Payload ?? new Uint8Array()).toString() || '{}')
  return {
    status: parsed.statusCode ?? 500,
    body: parsed.body ? JSON.parse(parsed.body) : {},
  }
}

/** Wrap a handler with the password gate and a uniform error shape. */
export function guard(
  fn: (req: Req) => Promise<{ status: number; body: unknown }>,
) {
  return async (req: Req, res: Res) => {
    if (!authorized(req)) {
      res.status(401).json({ error: 'unauthorized' })
      return
    }
    try {
      const { status, body } = await fn(req)
      res.status(status).json(body)
    } catch (e) {
      res.status(500).json({ error: (e as Error).message })
    }
  }
}
