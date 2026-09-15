export const meta = {
  name: 'catch-all-alternatives',
  description: 'Research how to safely reach more people at catch-all domains: verification vendors that resolve catch-all, alternative channels, and a per-account recommendation',
  phases: [{ title: 'Research' }, { title: 'Verify' }, { title: 'Synthesize' }],
}
const FINDINGS = { type: 'object', required: ['question', 'findings', 'sources'], properties: {
  question: { type: 'string' },
  findings: { type: 'array', items: { type: 'object', required: ['option', 'how_it_works', 'evidence', 'price', 'api', 'confidence'], properties: {
    option: { type: 'string' }, how_it_works: { type: 'string' }, evidence: { type: 'string' }, price: { type: 'string' }, api: { type: 'string' }, confidence: { type: 'string' } } } },
  sources: { type: 'array', items: { type: 'string' } } } }
const VERDICT = { type: 'object', required: ['option', 'holds', 'reason'], properties: { option: { type: 'string' }, holds: { type: 'boolean' }, reason: { type: 'string' } } }
const PLAN = { type: 'object', required: ['ranked_options', 'per_account', 'first_experiment'], properties: {
  ranked_options: { type: 'array', items: { type: 'object', required: ['option', 'why', 'cost_per_contact', 'risk'], properties: { option: { type: 'string' }, why: { type: 'string' }, cost_per_contact: { type: 'string' }, risk: { type: 'string' } } } },
  per_account: { type: 'array', items: { type: 'object', required: ['domain', 'recommendation'], properties: { domain: { type: 'string' }, recommendation: { type: 'string' } } } },
  first_experiment: { type: 'string' } } }
const QUESTIONS = [
  'Email verification services that claim to resolve catch-all (accept-all) domains with a real deliverability signal (e.g. BounceBan, MillionVerifier catch-all verification, Reoon, ZeroBounce AI scoring, NeverBounce, Bouncer, EmailListVerify, Findymail verifier, Prospeo): what method do they use, what accuracy do they publish or third parties measured, price per verification, pay-as-you-go availability, API. Prefer primary sources (vendor docs, pricing pages) and independent tests.',
  'Ways to reach a named person at a catch-all domain without email verification risk: LinkedIn outreach through HeyReach (limits, safety, cost), warm-up-safe low-volume sends with strict bounce monitoring, using a second channel to confirm the address (reply-based confirmation, calendar links), phone/switchboard, personal-domain emails from data vendors. For each: how cold-email teams actually do it, evidence, cost, risk to the sending pool.',
  'Deliverability math for catch-all sending from a shared 57-inbox pool: what bounce rate threshold hurts Gmail/Outlook reputation (published guidance from Google, Microsoft, Instantly, Smartlead), how teams isolate catch-all sends on separate inboxes/domains, and whether a dedicated small catch-all pool is standard practice. Cite sources.',
]
const research = (q) => agent(`Research this question using web search (prefer Exa or WebSearch/WebFetch; primary sources first, then independent measurements; no vendor marketing as evidence). Context: ${args.context}. Question: ${q}. Return 4 to 8 concrete options/findings with evidence quotes or numbers, prices, API availability, and a confidence (high/medium/low). Do not recommend yet.`, { label: 'research', phase: 'Research', model: 'opus', effort: 'high', schema: FINDINGS })
const verify = (f) => agent(`Adversarially verify this claim with one or two independent sources: option "${f.option}": ${f.how_it_works}; evidence given: ${f.evidence}; price: ${f.price}; api: ${f.api}. Does it hold for a pay-per-use API user in 2026? Answer holds=true only if you found corroboration.`, { label: `verify:${f.option.slice(0, 18)}`, phase: 'Verify', model: 'sonnet', effort: 'medium', schema: VERDICT })
const results = await parallel(QUESTIONS.map(q => () => research(q)))
const findings = results.filter(Boolean).flatMap(r => r.findings.map(f => ({ ...f, question: r.question })))
const verdicts = await parallel(findings.slice(0, 16).map(f => () => verify(f).then(v => ({ ...f, holds: v && v.holds, verify_reason: v && v.reason }))))
const plan = await agent(`You are advising Nairon AI. Context: ${args.context}. Accounts: ${JSON.stringify(args.accounts)}. Verified findings: ${JSON.stringify(verdicts).slice(0, 14000)}. Produce: ranked options (best first) for safely reaching 3 more people at each catch-all account, each with why, cost per contact, and risk to the 57-inbox pool; a per-account recommendation; and ONE first experiment we can run this week with a measurable outcome (what to send/verify, how many, what number decides). Be concrete and sceptical; if the honest answer is "one per cycle is right until bounce data exists", say so.`, { label: 'synthesize', phase: 'Synthesize', model: 'opus', effort: 'high', schema: PLAN })
return { verified: verdicts, plan }