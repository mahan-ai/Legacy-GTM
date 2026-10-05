export const meta = {
  name: 'daily-loop',
  description: 'Run the outbound day as batches of 25 accounts on the persona chain: sweep → plan → find never-searched accounts → bank → plan → emails for picks → re-plan for failed lookups → openers → stamp → dispatch → activate → KPI → one Slack summary',
  phases: [{ title: 'Batch' }, { title: 'Find' }, { title: 'Contact' }, { title: 'Hooks' }, { title: 'Dispatch' }, { title: 'KPI' }, { title: 'Summary' }],
}
// args: { repo, date, apply: boolean, max_batches: number, label: string, cohort?: path to a tab-separated cohort file (record id, domain, name) — when given the day is exactly one batch on those accounts, max_push?: integer — decisions.md 2026-09-16 "Pilot plan" cap; when set, appends --max-push to the dispatch step only, what_if_live?: boolean — dry runs only; passes --what-if-live to every plan (Planning rows treated as Live in memory), post_summary?: boolean — posts the day's Slack summary; defaults to apply, find_cap_usd?: number — vendor cap per searched account; default 2 }
// The operator is a Claude Code session. Everything deterministic runs through
// the tools' CLIs (each a ledger with a run report); only the hook writing and
// judging are model work, done by subagents reading the research tool's prompt
// files (tools/research/CLAUDE.md, "the model tail"). `apply` is false unless
// the day's go is recorded in context/process/loop-ledger.md.
// The chain and its contracts C1-C7: context/process/15-process-upgrade-build.md.
// Control flow is this script's alone: agents run one command each and report
// numbers; they never decide whether the day goes on.

// Refused before any agent runs: a what-if plan must never write, and the
// label and date become file names in every step below.
if (args.apply && args.what_if_live) throw new Error('what_if_live is dry-only; refusing --apply')
if (!/^[a-z0-9][a-z0-9-]*$/.test(String(args.label || ''))) throw new Error('label must be lowercase letters, digits and hyphens (it names every run file)')
if (!/^\d{4}-\d{2}-\d{2}$/.test(String(args.date || ''))) throw new Error('date must be YYYY-MM-DD')

const R = args.repo
const APPLY = args.apply ? '--apply' : ''
const MAX_PUSH = args.max_push ? ` --max-push ${args.max_push}` : ''   // decisions.md 2026-09-16 "Pilot plan": dispatch step only
// On a LinkedIn day the cap IS the day's quota (decisions.md 18:16, "Load exactly the day's quota"); the pilot is max_push: 10.
const env = 'set -a && . ./.env && set +a'

const D = args.date
const B = (n) => `loop-${args.label}-b${n}`
const WHATIF = (!args.apply && args.what_if_live) ? ' --what-if-live' : ''
const POST = args.post_summary === undefined ? !!args.apply : !!args.post_summary
const FIND_CAP = args.find_cap_usd || 2
// The finder's vendors bill with or without --apply, so a dry run searches
// only the first 5 accounts (the same rule as the old refill).
const FIND_MAX = args.apply ? 25 : 5
// c1 plus up to 3 replacement rounds; a dry run writes nothing, so no
// replacement person can appear and one round is all it can show.
const CONTACT_ROUNDS = args.apply ? 4 : 1
const dslug = (d) => d.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
const cohortPath = (n) => args.cohort || `tools/planner/runs/${D}-${B(n)}-cohort.txt`
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const [YYYY, MM, DD] = D.split('-')
const monthTab = `${MONTHS[Number(MM) - 1]} ${YYYY}`
const dayHeader = `${MONTHS[Number(MM) - 1]} ${Number(DD)}`
// Paths an agent hands back are spliced into shell commands; only the
// shapes the naming contract produces are accepted.
const SAFE_DOMAIN = /^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$/i
const SAFE_CONTACT = /^tools\/planner\/runs\/[A-Za-z0-9._-]+-contact\.json$/

const PLAN = { type: 'object', required: ['run_id', 'report_path', 'balanced', 'accounts', 'picks', 'needs_contact_ids', 'contact_path', 'find_domains', 'routed', 'routed_email', 'routed_linkedin', 'routing_path', 'research_path', 'research_people', 'plan_doc_path', 'notes'], properties: {
  run_id: { type: 'string' }, report_path: { type: 'string' }, balanced: { type: 'boolean' },
  accounts: { type: 'integer' }, picks: { type: 'integer' },
  needs_contact_ids: { type: 'array', items: { type: 'string' } }, contact_path: { type: 'string' },
  find_domains: { type: 'array', items: { type: 'string' } },
  routed: { type: 'integer' }, routed_email: { type: 'integer' }, routed_linkedin: { type: 'integer' },   // routed stays the total of both blocks
  routing_path: { type: 'string' }, research_path: { type: 'string' }, research_people: { type: 'integer' },
  plan_doc_path: { type: 'string' }, notes: { type: 'string' } } }
const FIND = { type: 'object', required: ['searched', 'people', 'people_csv', 'accounts_csv', 'reports', 'failed_domains', 'balanced', 'spend_usd', 'notes'], properties: {
  searched: { type: 'integer' }, people: { type: 'integer' }, people_csv: { type: 'string' }, accounts_csv: { type: 'string' },
  reports: { type: 'array', items: { type: 'string' } }, failed_domains: { type: 'array', items: { type: 'string' } },
  balanced: { type: 'boolean' }, spend_usd: { type: 'number' }, notes: { type: 'string' } } }
const BANK = { type: 'object', required: ['report', 'balanced', 'banked', 'notes'], properties: {
  report: { type: 'string' }, balanced: { type: 'boolean' }, banked: { type: 'integer' }, notes: { type: 'string' } } }
const CONTACT = { type: 'object', required: ['report', 'balanced', 'found', 'failed', 'errors', 'spend_usd', 'notes'], properties: {
  report: { type: 'string' }, balanced: { type: 'boolean' }, found: { type: 'integer' }, failed: { type: 'integer' },
  errors: { type: 'integer' }, spend_usd: { type: 'number' }, notes: { type: 'string' } } }
const SUMMARY = { type: 'object', required: ['posted', 'text', 'report', 'balanced', 'notes'], properties: {
  posted: { type: 'boolean' }, text: { type: 'string' }, report: { type: 'string' }, balanced: { type: 'boolean' }, notes: { type: 'string' } } }
const PROMPTS = { type: 'object', required: ['run_id', 'stage', 'prompts'], properties: { run_id: { type: 'string' }, stage: { type: 'string' }, prompts: { type: 'array', items: { type: 'string' } } } }
const RESP = { type: 'object', required: ['response_path', 'written'], properties: { response_path: { type: 'string' }, written: { type: 'boolean' }, notes: { type: 'string' } } }
const DISPATCH = { type: 'object', required: ['pushed', 'held', 'failed', 'balanced', 'report'], properties: { pushed: { type: 'integer' }, held: { type: 'integer' }, failed: { type: 'integer' }, balanced: { type: 'boolean' }, report: { type: 'string' }, by_campaign: { type: 'object' } } }
const PE = { type: 'object', required: ['P', 'E'], properties: { P: { type: 'integer' }, E: { type: 'integer' } } }
const KPI = { type: 'object', required: ['channels', 'met', 'supply_left'], properties: {
  channels: { type: 'object', required: ['email', 'linkedin'], properties: { email: PE, linkedin: PE } },
  met: { type: 'boolean' }, supply_left: { type: 'boolean' } } }

const guard = `Work only inside ${R}. Secrets come from .env via "${env}" and are never printed. Batches are 25 accounts, never more (context/process/decisions.md). ${args.apply ? 'This run is APPROVED for --apply: the go is in the ledger.' : 'DRY RUN: never pass --apply to any command.'} Never activate a campaign (the one exception: the activation step of an APPROVED apply run, which activates only the campaigns named in that batch's dispatch report under needs_activation), never delete anything in the sending provider, never bypass a pre-flight failure. Instantly is history — no write of any kind goes there again (decisions.md rule 12). LinkedIn campaigns are activated only through the unipile provider's own \`activate\` (the LinkedIn engine: Unipile + Convex, tools/linkedin/, provider unipile); never push to the LinkedIn engine outside dispatch, and never outside an approved apply run with the go row in loop-ledger.md. Every command you run is a ledger: read its run report, and if a stage does not balance, stop and report it instead of continuing. Do not commit. --what-if-live is a dry-run flag and never appears next to --apply. Never pass --post unless the command you were given contains it. Never run tools.finder find or tools.finder contact on an account or person outside this batch.`

// One planner run per call. p1 picks and pins the batch; every later tag
// plans the pinned cohort, so no step can drift onto other accounts.
const plan = (n, tag) => {
  const sel = tag === 'p1' && !args.cohort ? '--accounts 25' : `--cohort ${cohortPath(n)}`
  const cmd = `${env} && python3 -m tools.planner plan ${sel} --label ${B(n)}-${tag}${tag === 'final' ? (args.apply ? ' --apply' : '') : ''}${WHATIF}`
  const pin = tag === 'p1' && !args.cohort
    ? ` Then write the batch pin ${cohortPath(n)} from the plan doc's picked accounts: one line per account, tab-separated record id, domain, name, plan order (the existing cohort format, read by tools/planner/accounts.py read_cohort); return accounts = its line count.`
    : ` Return accounts = the number of accounts this plan took from the cohort (${cohortPath(n)}).`
  const snap = tag === 'final'
    ? ` Then cp the plan doc to tools/planner/runs/${D}-${B(n)}-picks.json (a verbatim copy) and return that path as plan_doc_path. Run no other plan after this one: dispatch's write-back reads ${D}-plan.json.`
    : ' Return the plan doc path as plan_doc_path.'
  return agent(`You run the plan step "${tag}" of batch ${n} of the day (${D}) in ${R}. Read tools/planner/CLAUDE.md and context/process/15-process-upgrade-build.md (contract C3) first. Run exactly: ${cmd}
Never pass --apply unless it is in that command. Then read the persisted run report tools/planner/runs/${D}-${B(n)}-${tag}.json (if a collision gave it a -N suffix, the highest one) and the plan doc it wrote (tools/planner/runs/${D}-plan.json unless the CLI printed another path). The plan reads BOTH channel blocks of the planner sheet, and the routing file it writes carries a channel per campaign row (Campaigns-tab column L, Email or LinkedIn) via routing["channels"]. Return: run_id and report_path of this run; balanced (every stage of the report balances); picks = the number of picks; needs_contact_ids = the record_id of every pick with needs_contact true; contact_path = tools/planner/runs/${D}-${B(n)}-${tag}-contact.json if that file exists (or its -N variant the CLI printed), else ''; find_domains = the domains of the accounts the refill output lists as needing a find run (C3: people_found_at empty), only accounts of this batch; routed, and the routed split by channel: routed_email (routed count for campaign rows whose channel is Email or blank) and routed_linkedin (routed count for campaign rows whose channel is LinkedIn) — routed_email + routed_linkedin must equal routed; routing_path; research_path and research_people (people the research step needs openers for, 0 if none).${pin}${snap} Put anything odd in notes. ${guard}`,
    { label: `batch-${n}:plan-${tag}`, phase: 'Batch', model: 'sonnet', effort: 'medium', schema: PLAN })
}

// C1: one find per never-searched account, 6 at a time; then one merged
// people CSV and accounts CSV for the bank step (C2).
const find = (n, domains) => {
  const cmds = domains.map(d => `${env} && python3 -u -m tools.finder find --account ${d} --label ${B(n)}-find-${dslug(d)} --cap-usd ${FIND_CAP}`)
  return agent(`You run the find step of batch ${n} of the day (${D}) in ${R}. Read tools/finder/CLAUDE.md and context/process/15-process-upgrade-build.md (contract C1) first. Run these ${cmds.length} commands from ${R}, 6 at a time (for example xargs -P 6), each exactly as written (find has no --apply; the vendors bill either way):
${cmds.join('\n')}
Then, with python3's csv module, concatenate every tools/finder/runs/${D}-${B(n)}-find-*-people.csv into tools/finder/runs/${D}-${B(n)}-people.csv and every tools/finder/runs/${D}-${B(n)}-find-*-accounts.csv into tools/finder/runs/${D}-${B(n)}-accounts.csv: header once, rows in the domain order above. Return: searched = rows in the merged accounts CSV; people = rows in the merged people CSV; people_csv and accounts_csv = those two paths; reports = every per-account run report path; failed_domains = the domains whose command exited non-zero; balanced = every per-account run report exists and has balanced true; spend_usd = the sum of each report's cost.total_usd. ${guard}`,
    { label: `batch-${n}:find`, phase: 'Find', model: 'sonnet', effort: 'medium', schema: FIND })
}

// C2: banks the batch's people without emails and stamps people_found_at.
const bank = (n) => agent(`You run the bank step of batch ${n} of the day (${D}) in ${R}. Read context/process/15-process-upgrade-build.md (contract C2) first. Run exactly: ${env} && python3 -u -m tools.ingest.run run tools/finder/runs/${D}-${B(n)}-people.csv --source finder --accounts-file tools/finder/runs/${D}-${B(n)}-accounts.csv --label ${B(n)}-bank${APPLY ? ' ' + APPLY : ''}
Read its run report (tools/ingest/runs/${D}-${B(n)}-bank.json, or the highest -N suffix). Return report = that path, balanced = every stage balances, banked = rows passing the report's write stage. ${guard}`,
  { label: `batch-${n}:bank`, phase: 'Find', model: 'sonnet', effort: 'medium', schema: BANK })

// C4: emails for picks only. Soft cap $0.10 per person looked up
// (09-agent-operator.md); a dry run looks up the first 5 picks.
const contact = (n, k, path, count) => {
  const cap = (Math.max(1, args.apply ? count : Math.min(count, 5)) * 0.10).toFixed(2)
  const dry5 = `tools/planner/runs/${D}-${B(n)}-c1-dry5.json`
  const file = args.apply ? path : dry5
  const prep = args.apply ? '' : `First write ${dry5}: the contact file ${path} with its picks list cut to the first 5 entries, every other key unchanged (same structure). `
  return agent(`You run contact round ${k} of batch ${n} of the day (${D}) in ${R}. Read context/process/15-process-upgrade-build.md (contract C4) first. ${prep}Run exactly: ${env} && python3 -u -m tools.finder contact --picks ${file} --label ${B(n)}-c${k} --cap-usd ${cap}${APPLY ? ' ' + APPLY : ''}
Read its report tools/finder/runs/${D}-${B(n)}-c${k}-contact.json (or the highest -N suffix). Return report = that path; balanced = every stage balances; found = found_verified + found_catch_all; failed = not_found + invalid + catch_all_cap; errors = api_error plus any other outcome; spend_usd = the report's total cost. ${guard}`,
    { label: `batch-${n}:contact-c${k}`, phase: 'Contact', model: 'sonnet', effort: 'medium', schema: CONTACT })
}

// The research tool names a run <date>-<label>; every --run below must use
// that full id (the first dry day of 2026-09-15 passed the bare label and the
// hook chain silently did nothing after identify).
const RUN = (n) => `${args.date}-loop-${args.label}-b${n}`
const prepare = (n, stage, from) => agent(`In ${R}: ${env} && python3 -m tools.research prepare ${stage} ${from ? `--from ${from} --label loop-${args.label}-b${n}` : `--run ${RUN(n)}`} ${stage === 'identify' && from ? '--max-searches 600 --batch-size 5' : '--batch-size 10'}. The run id is ${RUN(n)}. Return the run id, the stage, and the absolute paths of ONLY this stage's prompt files, named ${stage}-NN.md under tools/research/runs/${RUN(n)}/prompts/ (never another stage's files; the second dry day re-ran identify because prepare-write returned identify-01.md too). If it printed a stop table and exited 1, return an empty prompts list and put the table in notes. ${guard}`,
  { label: `batch-${n}:prepare-${stage}`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: PROMPTS })

const write = (n, stage, p) => agent(`You are one worker of the research tool's model tail (tools/research/CLAUDE.md). Stage ${stage}. Read ~/.claude/skills/human-copy/SKILL.md and ~/.claude/skills/outreach-hooks/SKILL.md, then the prompt file ${p} in full, and do exactly what it asks: one JSON object of the shape it specifies, written to the exact response path it names. Never invent facts; if the evidence does not support a hook, say so in the field the prompt provides. No em dashes, no data recital, curiosity over claims. Return written=true only after the file exists and parses. ${guard}`,
  { label: `batch-${n}:${stage}:${p.split('/').pop()}`, phase: 'Hooks', model: stage === 'judge' ? 'opus' : 'sonnet', effort: 'high', schema: RESP })

const ingestStage = (n, stage) => agent(`In ${R}: ${env} && python3 -m tools.research ingest ${stage} tools/research/runs/${RUN(n)}/responses/${stage}-*.json --run ${RUN(n)}. Return the run id ${RUN(n)}, stage, and an empty prompts list plus notes with the stage's arrived/passed/stopped. ${guard}`,
  { label: `batch-${n}:ingest-${stage}`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: PROMPTS })

const stamp = (n) => agent(`In ${R}: ${env} && python3 -m tools.research stamp --run ${RUN(n)} ${APPLY}. Return pushed=approved hooks stamped, held=drafts not approved, failed=errors, balanced, report path. ${guard}`,
  { label: `batch-${n}:stamp`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const dispatch = (n, routing, planRun) => agent(`In ${R}: ${env} && python3 -m tools.ingest.dispatch execute ${routing} --label ${B(n)}-dispatch ${APPLY} --planner-run ${planRun}${MAX_PUSH}. Pre-flight runs inside; a lead held by gate:hook_not_approved is expected until its hook is approved. Return pushed, held (gated), failed, balanced, the report path (tools/ingest/runs/${D}-${B(n)}-dispatch.json, or the highest -N suffix), and by_campaign counts. ${guard}`,
  { label: `batch-${n}:dispatch`, phase: 'Dispatch', model: 'opus', effort: 'high', schema: DISPATCH })

const activate = (n, dispatchReport, routingPath) => agent(`In ${R}: the dispatch report ${dispatchReport} carries needs_activation: the Draft campaigns that just received leads, each entry {campaign_id, name, pushed, channel}. For each entry, decide the provider from ITS OWN channel field: channel 'LinkedIn' -> build the provider as \`P.get(dry_run=False, name='unipile')\`; channel 'Email' or absent-but-resolvable -> \`P.get(dry_run=False)\` exactly as before. When an entry carries no channel at all, look the campaign id up in this batch's routing file ${routingPath} (its "channels" map, \`tools.ingest.dispatch.routing_channels\`) instead of guessing. When NEITHER the entry nor the routing file says, DO NOT activate it — record it under held with the refusal text 'channel unknown'; activating a campaign on the wrong provider is unrecoverable. For every campaign whose channel IS resolved, with ${env}: run
python3 -c "import sys; from tools.ingest import provider as P; p = P.get(dry_run=False, name='unipile') if sys.argv[2] == 'LinkedIn' else P.get(dry_run=False); cid = sys.argv[1]; p.activate(cid); c = p.campaign(cid); print(cid, c.status if c else 'unknown')" <id> <channel>
then confirm the printed status is our own normalised word 'active' — never a vendor int or string; Campaign.status is our vocabulary (draft|active|paused|completed|stopped|unhealthy|unknown), the same on every provider. If activation is refused (for example no leads landed), record the refusal text. Activate ONLY campaigns listed in needs_activation of THIS report; never touch any other campaign; never PATCH anything — editing a campaign pauses it on the email providers (Instantly, Smartlead). Return pushed = campaigns activated, held = refused OR channel-unknown, failed = errors, balanced = true when every listed campaign was attempted exactly once, report = the dispatch report path, by_campaign = {id: {name, status_after}}. Append one line per activation to context/process/loop-ledger.md's log table (date, "activation", campaign name and id, status after). ${guard}`,
  { label: `batch-${n}:activate`, phase: 'Dispatch', model: 'sonnet', effort: 'medium', schema: DISPATCH })

// C5: the day's total per channel lives in the month tab's Total rows, found
// by label and header so a sheet edit that moves rows cannot misread it.
const kpi = (n, carry) => agent(`In ${R}: read today's P and E per channel from the Outreach Planner sheet: ~/bin/gsheets get 1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90 "'${monthTab}'!A1:BM30". Locate the date column by the header cell equal to '${dayHeader}': P is that column, E the next one. Locate rows by their column-A label, trimmed and case-insensitive: 'Total' is email, 'LinkedIn total' is LinkedIn; never 'Total all Platforms', never fixed row numbers. P and E come from those two rows; if a total row's E cell is blank, E = the sum of the E cells of the lane rows in that block. A blank P is 0. met = every channel with P > 0 has E >= P; a channel with P of 0 is not counted at all, and when no channel has P > 0, met is true. supply_left = whether Available accounts remain, from the newest plan run report of this batch (tools/planner/runs/${D}-${B(n)}-*.json, the -final one when present). Return channels {email: {P, E}, linkedin: {P, E}} as integers, met, supply_left. ${args.apply ? '' : `DRY RUN: E in the sheet does not move; add ${carry.email} to the email E and ${carry.linkedin} to the LinkedIn E in memory (the would-be pushes of this day's batches so far) before deciding met.`} ${guard}`,
  { label: `batch-${n}:kpi`, phase: 'KPI', model: 'sonnet', effort: 'medium', schema: KPI })

// The hand-back: one Slack message per run, built by tools/planner/summary.py
// from the day's run reports. KPI numbers are rebuilt as plain integers so
// nothing an agent returned can break the shell quoting.
const summaryStep = (kpiChannels, stopText) => {
  const pe = (c) => ({ P: Number(c && c.P) || 0, E: Number(c && c.E) || 0 })
  const kpiArg = kpiChannels ? ` --kpi '${JSON.stringify({ email: pe(kpiChannels.email), linkedin: pe(kpiChannels.linkedin) })}'` : ''
  const cmd = `${env} && python3 -m tools.planner.summary --date ${D} --label ${args.label}${kpiArg} --stop '${stopText}'${POST ? ' --post' : ''}`
  return agent(`In ${R}: run exactly: ${cmd}
Return text = the summary text it printed (verbatim), posted = true only when --post is in that command AND the CLI exited 0, report = the summary report path it printed (tools/planner/runs/${D}-loop-${args.label}-summary.json, or its -N variant), balanced = the summary report balances. Put stderr lines (slack: NOT delivered, UNBALANCED) in notes. ${guard}`,
    { label: 'day:summary', phase: 'Summary', model: 'sonnet', effort: 'medium', schema: SUMMARY })
}

const sweep = () => agent(`In ${R}: ${env} && python3 -m tools.ingest.sweep_completed ${APPLY}. This is step 0 of every day: the completion sweep closes enrollments whose last step is past due and starts the 14-day cooldown on their accounts (tools/ingest/sweep_completed.py; the sweep is deterministic because Smartlead sends no campaign_completed event). LinkedIn stragglers close on a fixed 21-day horizon from first_sent (request + 3 + 7 + the 7-day reply window) — never a resolved campaign's own steps; 21 days is the LinkedIn engine's withdrawal age (context/process/12-linkedin-engine-prd.md §2.3 and §8.5); email rows keep using their own campaign's step durations plus the 7-day reply window, exactly as before. Return pushed = enrollments closed, held = enrollments still running, failed = errors, balanced, report = the run report path, by_campaign = closures per campaign. ${guard}`,
  { label: 'day:sweep', phase: 'Batch', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const summary = []
const sw = await sweep()
summary.push({ sweep: sw && { closed: sw.pushed, running: sw.held, failed: sw.failed, report: sw.report } })
log(`sweep: closed ${sw && sw.pushed} running ${sw && sw.held}`)

let emptyStreak = 0
let lastKpi = null
let lastStopText = 'max batches'
let stopped = false
const carry = { email: 0, linkedin: 0 }
const halt = (n, text) => { summary.push(n ? { batch: n, stop: text } : { stop: text }); lastStopText = text; stopped = true }
const planOk = (pl) => pl && pl.balanced

batches:
for (let n = 1; n <= (args.max_batches || 20); n++) {
  // 1. Plan 25 and pin the batch.
  let p = await plan(n, 'p1')
  if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break }
  if (p.accounts === 0) { halt(n, 'no available accounts'); break }
  const accounts = p.accounts

  // 2. Find never-searched accounts once, bank them, plan again.
  let f = null
  let bk = null
  if (p.find_domains && p.find_domains.length) {
    const domains = p.find_domains.filter(d => SAFE_DOMAIN.test(d))
    if (domains.length < p.find_domains.length) log(`batch ${n}: skipped unsafe domains ${p.find_domains.filter(d => !SAFE_DOMAIN.test(d)).join(', ')}`)
    if (domains.length) {
      f = await find(n, domains.slice(0, FIND_MAX))
      if (!f || !f.balanced) { halt(n, 'find unbalanced or missing'); break }
      bk = await bank(n)
      if (!bk || !bk.balanced) { halt(n, 'bank unbalanced or missing'); break }
      p = await plan(n, 'p2')
      if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break }
    }
  }

  // 3. Emails for picks; re-plan to replace failed lookups.
  const contacts = []
  const tried = new Set()
  let roundStop
  for (let k = 1; k <= CONTACT_ROUNDS; k++) {
    const ids = p.needs_contact_ids || []
    if (!ids.length) { roundStop = 'no_needs_contact'; break }
    if (ids.every(id => tried.has(id))) { roundStop = 'nothing_new'; break }
    if (!SAFE_CONTACT.test(p.contact_path || '')) { halt(n, 'plan unbalanced or missing'); break batches }
    const c = await contact(n, k, p.contact_path, ids.length)
    ids.forEach(id => tried.add(id))
    if (!c || !c.balanced) { halt(n, 'contact unbalanced or missing'); break batches }
    contacts.push(c)
    if (k === CONTACT_ROUNDS) { roundStop = args.apply ? 'max_rounds' : 'dry_single_round'; break }
    p = await plan(n, `r${k}`)
    if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break batches }
  }

  // 4. The final plan: nothing may plan between this and dispatch, because
  //    dispatch's write-back reads <date>-plan.json.
  const fin = await plan(n, 'final')
  if (!planOk(fin)) { halt(n, 'plan unbalanced or missing'); break }

  // 5. Openers, dispatch, activation, KPI.
  if (fin.research_people > 0) {
    let prompts = await prepare(n, 'identify', fin.research_path)
    for (const stage of ['identify', 'write', 'judge']) {
      if (stage !== 'identify') prompts = await prepare(n, stage, null)
      if (prompts && prompts.prompts.length) {
        await parallel(prompts.prompts.map(p => () => write(n, stage, p)))
        await ingestStage(n, stage)
      }
    }
    await stamp(n)
  }
  const d = await dispatch(n, fin.routing_path, fin.run_id)
  if (args.apply && d && d.balanced && d.pushed > 0) await activate(n, d.report, fin.routing_path)
  carry.email += fin.routed_email || 0
  carry.linkedin += fin.routed_linkedin || 0
  const k = await kpi(n, carry)
  if (k) lastKpi = k

  // 6. Record the batch, then the stop rules.
  const sum = (key) => contacts.reduce((t, c) => t + (c[key] || 0), 0)
  const row = { batch: n, accounts, searched: f ? f.searched : 0, banked: bk ? bk.banked : 0, picks: fin.picks,
    contact_rounds: contacts.length, round_stop: roundStop, emails_found: sum('found'), emails_failed: sum('failed'),
    routed: fin.routed, pushed: d && d.pushed, held: d && d.held, failed: d && d.failed, channels: k && k.channels }
  summary.push(row)
  log(`batch ${n}: accounts ${accounts} searched ${row.searched} banked ${row.banked} picks ${fin.picks} emails ${row.emails_found}/${row.emails_found + row.emails_failed} (${contacts.length} rounds, ${roundStop}) routed ${fin.routed} pushed ${d && d.pushed} held ${d && d.held}; KPI met ${k && k.met}`)
  if (!d || !d.balanced) { halt(n, 'dispatch unbalanced'); break }
  emptyStreak = fin.routed === 0 ? emptyStreak + 1 : 0
  if (args.cohort) { halt(0, 'cohort done (one batch by definition)'); break }
  if (k && k.met) { halt(0, 'KPI met'); break }
  if (emptyStreak >= 2 || (k && !k.supply_left)) { halt(0, 'supply exhausted'); break }
}
if (!stopped) summary.push({ stop: 'max batches' })

const s = await summaryStep(lastKpi && lastKpi.channels, lastStopText)
summary.push({ slack: s && { posted: s.posted, report: s.report, balanced: s.balanced } })
return summary
