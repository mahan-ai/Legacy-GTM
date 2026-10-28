import { createHmac, timingSafeEqual } from 'node:crypto'
import { InvokeCommand, LambdaClient } from '@aws-sdk/client-lambda'
import type { Req, Res } from './_lambda.js'

/**
 * Slack interactivity for fast reply (2026-10-08): the Send button under a
 * draft reply in a lead's Slack thread.
 *
 *   POST /api/slack-action      (Slack app → Interactivity → Request URL)
 *
 * 1. Verify Slack's signature over the RAW body: `X-Slack-Signature` must be
 *    `v0=` + hex HMAC-SHA256 of `v0:{X-Slack-Request-Timestamp}:{raw body}`
 *    with SLACK_SIGNING_SECRET, the timestamp within 5 minutes, compared in
 *    constant time. No secret configured → 500 and a log line; an unsigned
 *    or badly signed request is never processed.
 * 2. Parse the form field `payload`; act only on `block_actions` carrying
 *    one of ACTION_IDS (the draft's Send, a referral card's Approve / Skip /
 *    level, the "Unsubscribe?" card's two buttons); the "Open in Smartlead" link button also calls here, and is
 *    acknowledged and ignored.
 * 3. Hand a trimmed payload to the reply-agent Lambda as an async invoke
 *    (REPLY_AGENT_FUNCTION) and answer 200 inside Slack's 3-second window.
 *    The agent sends through Smartlead and updates the Slack message itself.
 * 4. Edit (Luka, 2026-10-13): the draft's Edit button. Slack's trigger_id
 *    lives 3 seconds, longer than a cold agent, so this route opens a
 *    "Loading" modal itself (views.open, SLACK_BOT_TOKEN) and hands the
 *    agent its view id; the agent fills in the draft's text (views.update).
 *    The modal's Save comes back here as a `view_submission`: an empty text
 *    is refused in the modal, anything else goes to the agent (draft id +
 *    text) and the 200 closes the modal.
 *
 * The raw-body read mirrors webhook.ts (same @vercel/node stream caveat and
 * the same Content-Length guard); kept local so the prod webhook route is
 * untouched.
 */
export const config = { api: { bodyParser: false } }

const lambda = new LambdaClient({ region: process.env.AWS_REGION || 'us-east-1' })
const MAX_SKEW_SECONDS = 60 * 5
// The draft's Send button, its Book it button (a time the lead named with
// no time zone, REPLY_AUTOBOOK), the referral card's Approve / Skip /
// level buttons (referral follow-up, 2026-10-08), and the "Unsubscribe?"
// card's Unsubscribe / Not an opt-out (systematic unsubscribe, 2026-10-09;
// value = the lead's address). No new card is posted since Luka's "no
// unsubscribe alerts in slack" (2026-10-09); kept so an old card still works.
const ACTION_IDS = new Set([
  'fastreply_send',
  'fastreply_book',
  'fastreply_ref_approve',
  'fastreply_ref_skip',
  'fastreply_ref_level',
  'fastreply_unsub',
  'fastreply_unsub_no',
  'fastreply_edit',
  // Kill / Not a real reply on every draft (2026-10-27).
  'fastreply_kill',
  'fastreply_not_real',
])
const EDIT_ACTION_ID = 'fastreply_edit'
const EDIT_CALLBACK_ID = 'fastreply_edit'
const EDIT_BLOCK_ID = 'draft_text'
const EDIT_INPUT_ID = 'text'

/** The modal Slack shows at once; the agent replaces it with the draft. */
export function loadingView(draftId: string): Record<string, unknown> {
  return {
    type: 'modal',
    callback_id: EDIT_CALLBACK_ID,
    private_metadata: draftId,
    title: { type: 'plain_text', text: 'Edit draft' },
    close: { type: 'plain_text', text: 'Cancel' },
    blocks: [{ type: 'section', text: { type: 'mrkdwn', text: 'Loading the draft…' } }],
  }
}

type SlackView = {
  id?: string
  callback_id?: string
  private_metadata?: string
  state?: { values?: Record<string, Record<string, { value?: string | null }>> }
}

/** The Edit modal's Save: (draft id, text), or null when it is not ours. */
export function editSubmission(view: SlackView | undefined): { draftId: string; text: string } | null {
  if (!view || view.callback_id !== EDIT_CALLBACK_ID || !view.private_metadata) return null
  const text = view.state?.values?.[EDIT_BLOCK_ID]?.[EDIT_INPUT_ID]?.value ?? ''
  return { draftId: view.private_metadata, text }
}

async function openLoadingView(token: string, triggerId: string, draftId: string): Promise<string | null> {
  const r = await fetch('https://slack.com/api/views.open', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json; charset=utf-8' },
    body: JSON.stringify({ trigger_id: triggerId, view: loadingView(draftId) }),
  })
  const body = (await r.json()) as { ok?: boolean; error?: string; view?: { id?: string } }
  if (!body.ok || !body.view?.id) {
    console.error(`slack-action: views.open failed: ${body.error ?? r.status}`)
    return null
  }
  return body.view.id
}
// A referral card's level buttons carry one action_id each
// (`fastreply_ref_level_L1`..`_L4`: Slack refuses duplicate ids with
// invalid_blocks), and the agent's Block Kit check may suffix `__2`.
export function isAgentAction(actionId: string | undefined): boolean {
  const id = (actionId ?? '').replace(/__\d+$/, '')
  return ACTION_IDS.has(id) || /^fastreply_ref_level_L[1-4]$/.test(id)
}

type FullRes = Res & { end?: (body?: string) => void }

async function readRawBody(req: Req): Promise<Buffer | null> {
  const streamable = req as unknown as Partial<AsyncIterable<Buffer>>
  if (typeof streamable[Symbol.asyncIterator] !== 'function') return null
  try {
    const chunks: Buffer[] = []
    for await (const chunk of req as unknown as AsyncIterable<Buffer>) {
      chunks.push(typeof chunk === 'string' ? Buffer.from(chunk) : chunk)
    }
    return Buffer.concat(chunks)
  } catch {
    return null
  }
}

function headerString(v: string | string[] | undefined): string | undefined {
  return Array.isArray(v) ? v[0] : v
}

function ok(res: Res): void {
  const full = res as FullRes
  full.status(200)
  if (typeof full.end === 'function') full.end()
  else full.json({})
}

/** True only for a request Slack signed with our secret, recently. */
export function verifySlackSignature(
  secret: string,
  timestamp: string | undefined,
  signature: string | undefined,
  raw: Buffer,
  nowSeconds: number = Math.floor(Date.now() / 1000),
): boolean {
  if (!timestamp || !signature || !/^\d+$/.test(timestamp)) return false
  if (Math.abs(nowSeconds - Number(timestamp)) > MAX_SKEW_SECONDS) return false
  const expected =
    'v0=' +
    createHmac('sha256', secret)
      .update(Buffer.concat([Buffer.from(`v0:${timestamp}:`, 'utf8'), raw]))
      .digest('hex')
  const a = Buffer.from(expected, 'utf8')
  const b = Buffer.from(signature, 'utf8')
  return a.length === b.length && timingSafeEqual(a, b)
}

type SlackAction = { action_id?: string; value?: string }
type SlackPayload = {
  type?: string
  trigger_id?: string
  view?: SlackView
  user?: { id?: string; name?: string; username?: string }
  actions?: SlackAction[]
  container?: { channel_id?: string; message_ts?: string; thread_ts?: string }
  channel?: { id?: string }
}

export default async function handler(req: Req, res: Res) {
  if (req.method !== 'POST') {
    res.status(405).json({ error: 'POST only' })
    return
  }
  const secret = process.env.SLACK_SIGNING_SECRET
  if (!secret) {
    console.error('slack-action: SLACK_SIGNING_SECRET is not set; refusing to process')
    res.status(500).json({ error: 'not configured' })
    return
  }

  const raw = await readRawBody(req)
  const declared = Number(headerString(req.headers['content-length']) ?? 'NaN')
  if (raw === null || (raw.length === 0 && Number.isFinite(declared) && declared > 0)) {
    console.error('slack-action: raw_body_unavailable')
    res.status(400).json({ error: 'raw_body_unavailable' })
    return
  }

  const timestamp = headerString(req.headers['x-slack-request-timestamp'])
  const signature = headerString(req.headers['x-slack-signature'])
  if (!verifySlackSignature(secret, timestamp, signature, raw)) {
    console.error(`slack-action: bad signature (signature present: ${Boolean(signature)})`)
    res.status(401).json({ error: 'bad signature' })
    return
  }

  let payload: SlackPayload
  try {
    payload = JSON.parse(new URLSearchParams(raw.toString('utf8')).get('payload') ?? '') as SlackPayload
  } catch {
    res.status(400).json({ error: 'payload must be JSON' })
    return
  }

  const fn = process.env.REPLY_AGENT_FUNCTION
  const user = { id: payload.user?.id, name: payload.user?.name, username: payload.user?.username }

  if (payload.type === 'view_submission') {
    const edit = editSubmission(payload.view)
    if (!edit) {
      ok(res)
      return
    }
    if (!edit.text.trim()) {
      res.status(200).json({ response_action: 'errors', errors: { [EDIT_BLOCK_ID]: "The email can't be empty." } })
      return
    }
    if (!fn) {
      console.error('slack-action: REPLY_AGENT_FUNCTION is not set')
      res.status(500).json({ error: 'not configured' })
      return
    }
    try {
      await lambda.send(
        new InvokeCommand({
          FunctionName: fn,
          InvocationType: 'Event',
          Payload: Buffer.from(
            JSON.stringify({
              kind: 'slack_action',
              payload: { type: 'view_submission', user, draft_id: edit.draftId, text: edit.text },
            }),
          ),
        }),
      )
    } catch (e) {
      console.error(`slack-action: invoke failed: ${(e as Error).name}`)
      res.status(500).json({ error: 'invoke failed' })
      return
    }
    console.log('slack-action: handed off edit save')
    ok(res) // closes the modal; the agent re-renders the draft
    return
  }

  const send = (payload.actions ?? []).find((a) => isAgentAction(a.action_id) && a.value)
  if (payload.type !== 'block_actions' || !send) {
    ok(res) // e.g. the Open in Smartlead link button: acknowledged, nothing to do
    return
  }

  if (!fn) {
    console.error('slack-action: REPLY_AGENT_FUNCTION is not set')
    res.status(500).json({ error: 'not configured' })
    return
  }

  let viewId: string | undefined
  if (send.action_id === EDIT_ACTION_ID) {
    const token = process.env.SLACK_BOT_TOKEN
    if (!token || !payload.trigger_id) {
      console.error(`slack-action: edit needs SLACK_BOT_TOKEN and a trigger_id (token set: ${Boolean(token)})`)
      ok(res)
      return
    }
    viewId = (await openLoadingView(token, payload.trigger_id, send.value ?? '')) ?? undefined
    if (!viewId) {
      ok(res)
      return
    }
  }

  // Only what the agent needs: never forward Slack's response_url or tokens.
  const trimmed = {
    type: payload.type,
    user,
    actions: [{ action_id: send.action_id, value: send.value }],
    container: payload.container,
    channel: { id: payload.channel?.id },
    ...(viewId ? { view_id: viewId } : {}),
  }
  try {
    await lambda.send(
      new InvokeCommand({
        FunctionName: fn,
        InvocationType: 'Event',
        Payload: Buffer.from(JSON.stringify({ kind: 'slack_action', payload: trimmed })),
      }),
    )
  } catch (e) {
    console.error(`slack-action: invoke failed: ${(e as Error).name}`)
    res.status(500).json({ error: 'invoke failed' })
    return
  }
  console.log(`slack-action: handed off ${send.action_id}`)
  ok(res)
}
