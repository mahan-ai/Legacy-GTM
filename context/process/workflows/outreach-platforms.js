export const meta = {
  name: 'outreach-platforms',
  description: 'Compare cold-email sending platforms against Nairon\'s actual requirements (mailbox pool, API lead push, webhooks, BCC, per-campaign sequences) with verified pricing and limits, and a migration-effort estimate',
  phases: [{ title: 'Research' }, { title: 'Verify' }, { title: 'Synthesize' }],
}
const F = { type: 'object', required: ['question', 'vendors', 'sources'], properties: {
  question: { type: 'string' },
  vendors: { type: 'array', items: { type: 'object', required: ['vendor', 'fit', 'api', 'webhooks', 'mailboxes_and_warmup', 'pricing', 'limits', 'evidence', 'confidence'], properties: {
    vendor: { type: 'string' }, fit: { type: 'string' }, api: { type: 'string' }, webhooks: { type: 'string' }, mailboxes_and_warmup: { type: 'string' }, pricing: { type: 'string' }, limits: { type: 'string' }, evidence: { type: 'string' }, confidence: { type: 'string' } } } },
  sources: { type: 'array', items: { type: 'string' } } } }
const V = { type: 'object', required: ['vendor', 'claim', 'holds', 'reason'], properties: { vendor: { type: 'string' }, claim: { type: 'string' }, holds: { type: 'boolean' }, reason: { type: 'string' } } }
const PLAN = { type: 'object', required: ['shortlist', 'stay_or_move', 'migration', 'first_step'], properties: {
  shortlist: { type: 'array', items: { type: 'object', required: ['rank', 'vendor', 'why', 'monthly_cost_at_our_volume', 'risks'], properties: { rank: { type: 'integer' }, vendor: { type: 'string' }, why: { type: 'string' }, monthly_cost_at_our_volume: { type: 'string' }, risks: { type: 'string' } } } },
  stay_or_move: { type: 'string' },
  migration: { type: 'string' },
  first_step: { type: 'string' } } }
const QUESTIONS = [
  'API depth for our exact surface: create/update campaigns with multi-step sequences and delays, assign sender accounts to a campaign, add leads with custom variables, pause/stop a lead, activate/pause a campaign, read analytics and lead status. For each candidate: which of these exist in the public API, rate limits, whether updating a campaign pauses it, quality of API docs. Primary sources only (official API docs).',
  'Pricing and limits at our volume (150-220 mailboxes, 35 campaigns, 30k emails/month, 5-15k new leads/month): plan needed, monthly price, what is capped (active leads, uploaded contacts, emails, mailboxes, users, campaigns), overage or add-on rules, monthly vs annual, and any separate credit products. Official pricing pages; quote the cap wording verbatim.',
  'Deliverability and operations: unlimited mailbox connections and warmup included or extra, BCC per campaign, per-campaign sender pools, webhook events available (reply, bounce, unsubscribe, sent, campaign completed) with payload identity fields, reliability reputation in 2025-2026 (outages, sudden limit changes, support quality) from independent sources (G2/Capterra trends, Reddit r/coldemail, practitioner blogs). Note any vendor that recently changed pricing or limits abruptly.',
]
const research = (q) => agent(`Research using web search (Exa or WebSearch/WebFetch; official docs and pricing pages first, independent reviews second). Context: ${args.context}. Candidates: ${args.candidates.join(', ')}. Question: ${q}. Cover every candidate you can find evidence for; mark unknowns as unknown, never guess. Return one entry per vendor with evidence quotes and a confidence.`, { label: 'research', phase: 'Research', model: 'opus', effort: 'high', schema: F })
const verify = (vendor, claim) => agent(`Verify against a primary source: vendor ${vendor}: "${claim}". holds=true only if an official page or API doc corroborates it as of 2026; give the URL in reason.`, { label: `verify:${vendor.slice(0, 14)}`, phase: 'Verify', model: 'sonnet', effort: 'medium', schema: V })
const results = await parallel(QUESTIONS.map(q => () => research(q)))
const entries = results.filter(Boolean).flatMap(r => r.vendors.map(v => ({ ...v, question: r.question })))
const toVerify = entries.filter(e => /smartlead|lemlist|reply|woodpecker|saleshandy|quickmail|plusvibe|emailbison|instantly/i.test(e.vendor)).slice(0, 18)
const verdicts = await parallel(toVerify.map(e => () => verify(e.vendor, `${e.pricing}; ${e.limits}; ${e.api}`.slice(0, 600)).then(v => ({ ...e, holds: v && v.holds, verify_reason: v && v.reason }))))
const plan = await agent(`You advise Nairon AI. Context: ${args.context}. Verified vendor entries: ${JSON.stringify(verdicts).slice(0, 16000)}. Produce a ranked shortlist (max 5) with why, monthly cost at our volume, and risks; a clear stay-or-move verdict versus Instantly Hypergrowth (~$97/mo, 25k active leads); a migration estimate for a small Python integration that today uses POST /leads, campaign create/update, analytics and four webhooks (what changes, what stays, a time estimate in days); and ONE first step for this week. No bells and whistles: judge on the requirements only.`, { label: 'synthesize', phase: 'Synthesize', model: 'opus', effort: 'high', schema: PLAN })
return { verified: verdicts, plan }