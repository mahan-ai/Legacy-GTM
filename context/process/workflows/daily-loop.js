export const meta = {
  name: 'daily-loop',
  description: 'Run the outbound day as batches of 25 accounts on the persona chain: sweep → plan → find never-searched accounts → bank → plan → emails for picks → re-plan for failed lookups → openers → stamp → dispatch → activate → KPI → one Slack summary',
  phases: [{ title: 'Batch' }, { title: 'Find' }, { title: 'Contact' }, { title: 'Hooks' }, { title: 'Dispatch' }, { title: 'KPI' }, { title: 'Summary' }],
}
// args: { repo, date, apply: boolean, max_batches: number, label: string, cohort?: path to a tab-separated cohort file (record id, domain, name) — when given the day is exactly one batch on those accounts, max_push?: integer — decisions.md 2026-09-16 "Pilot plan" cap; when set, appends --max-push to the dispatch step only, what_if_live?: boolean — dry runs only; passes --what-if-live to every plan (Planning rows treated as Live in memory), post_summary?: boolean — posts the day's Slack summary; defaults to apply, find_cap_usd?: number — vendor cap per searched account on APPROVED apply runs; default 2 (a dry run always uses --cap-usd 0) }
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
// Every other arg that reaches a shell command is checked here too.
if (args.max_push !== undefined && !(Number.isInteger(args.max_push) && args.max_push > 0)) throw new Error('max_push must be a positive integer')
if (args.find_cap_usd !== undefined && !(Number.isFinite(Number(args.find_cap_usd)) && Number(args.find_cap_usd) >= 0)) throw new Error('find_cap_usd must be a number >= 0')
if (args.cohort && !/^[A-Za-z0-9._\/-]+$/.test(String(args.cohort))) throw new Error('cohort must be a plain relative path')

const R = args.repo
const APPLY = args.apply ? '--apply' : ''
const MAX_PUSH = args.max_push ? ` --max-push ${args.max_push}` : ''   // decisions.md 2026-09-16 "Pilot plan": dispatch step only
// On a LinkedIn day the cap IS the day's quota (decisions.md 18:16, "Load exactly the day's quota"); the pilot is max_push: 10.
const env = 'set -a && . ./.env && set +a'

const D = args.date
const B = (n) => `loop-${args.label}-b${n}`
const WHAT_IF = !args.apply && !!args.what_if_live
const WHATIF = WHAT_IF ? ' --what-if-live' : ''
const POST = args.post_summary === undefined ? !!args.apply : !!args.post_summary
// find and contact bill their vendors with or without --apply (tools/finder/
// contact.py: "dry is not free"). A dry run therefore passes --cap-usd 0:
// every paid call (Apify, Exa, the cheap model, Findymail, Prospeo,
// Anymailfinder, vulnv) stops at the budget gate before it fires, and the
// run still exercises the reads, the stations and the ledgers.
const FIND_CAP = args.apply ? (args.find_cap_usd === undefined ? 2 : Number(args.find_cap_usd)) : 0
const FIND_MAX = 25   // the batch; free in a dry run (cap 0)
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
const SAFE_ID = /^[A-Za-z0-9-]+$/                       // Attio record ids
const SAFE_RUN_ID = /^\d{4}-\d{2}-\d{2}-[a-z0-9-]+$/    // a planner run id
const SAFE_REPORT = /^(\/[A-Za-z0-9._\/-]+\/)?tools\/ingest\/runs\/[A-Za-z0-9._-]+-dispatch(-\d+)?\.json$/
// The planner's own file names (tools/planner/run.py), built here rather
// than taken from an agent: `<date>-<kind>.json` for plan, routing, research
// and refill (a what-if run: `<date>-whatif-<label>-<kind>.json`, never the
// day's names) and always `<date>-<label>-contact.json`. Every plan passes
// --date so <date> is the loop's date.
const planFile = (n, tag, kind) => kind === 'contact'
  ? `tools/planner/runs/${D}-${B(n)}-${tag}-contact.json`
  : (WHAT_IF ? `tools/planner/runs/${D}-whatif-${B(n)}-${tag}-${kind}.json` : `tools/planner/runs/${D}-${kind}.json`)

const PLAN = { type: 'object', required: ['run_id', 'report_path', 'balanced', 'accounts', 'supply_left', 'picks', 'needs_contact_ids', 'find_domains', 'routed', 'routed_email', 'routed_linkedin', 'research_people', 'plan_doc_path', 'notes'], properties: {
  run_id: { type: 'string' }, report_path: { type: 'string' }, balanced: { type: 'boolean' },
  accounts: { type: 'integer' }, supply_left: { type: 'boolean' }, picks: { type: 'integer' },
  needs_contact_ids: { type: 'array', items: { type: 'string' } },
  find_domains: { type: 'array', items: { type: 'string' } },
  routed: { type: 'integer' }, routed_email: { type: 'integer' }, routed_linkedin: { type: 'integer' },   // routed stays the total of both blocks
  research_people: { type: 'integer' }, plan_doc_path: { type: 'string' }, notes: { type: 'string' } } }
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
const PROMPTS = { type: 'object', required: ['run_id', 'stage', 'prompts'], properties: { run_id: { type: 'string' }, stage: { type: 'string' }, prompts: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } } }
const RINGEST = { type: 'object', required: ['run_id', 'stage', 'balanced', 'notes'], properties: { run_id: { type: 'string' }, stage: { type: 'string' }, balanced: { type: 'boolean' }, notes: { type: 'string' } } }
const RESP = { type: 'object', required: ['response_path', 'written'], properties: { response_path: { type: 'string' }, written: { type: 'boolean' }, notes: { type: 'string' } } }
const DISPATCH = { type: 'object', required: ['pushed', 'held', 'failed', 'balanced', 'report'], properties: { pushed: { type: 'integer' }, held: { type: 'integer' }, failed: { type: 'integer' }, balanced: { type: 'boolean' }, report: { type: 'string' }, by_campaign: { type: 'object' } } }
const PE = { type: 'object', required: ['P', 'E'], properties: { P: { type: 'integer' }, E: { type: 'integer' } } }
const KPI = { type: 'object', required: ['channels', 'met'], properties: {
  channels: { type: 'object', required: ['email', 'linkedin'], properties: { email: PE, linkedin: PE } },
  met: { type: 'boolean' } } }

const guard = `Work only inside ${R}. Secrets come from .env via "${env}" and are never printed. Batches are 25 accounts, never more (context/process/decisions.md). ${args.apply ? 'This run is APPROVED for --apply: the go is in the ledger.' : 'DRY RUN: never pass --apply to any command, and never run tools.finder find or contact without the --cap-usd 0 the command carries (they pay vendors even without --apply).'} Never change or drop a --cap-usd value in a command you were given. Never activate a campaign (the one exception: the activation step of an APPROVED apply run, which activates only the campaigns named in that batch's dispatch report under needs_activation), never delete anything in the sending provider, never bypass a pre-flight failure. Instantly is history — no write of any kind goes there again (decisions.md rule 12). LinkedIn campaigns are activated only through the unipile provider's own \`activate\` (the LinkedIn engine: Unipile + Convex, tools/linkedin/, provider unipile); never push to the LinkedIn engine outside dispatch, and never outside an approved apply run with the go row in loop-ledger.md. Every command you run is a ledger: read its run report, and if a stage does not balance, stop and report it instead of continuing. Do not commit. --what-if-live is a dry-run flag and never appears next to --apply. Never pass --post unless the command you were given contains it. Never run tools.finder find or tools.finder contact on an account or person outside this batch.`

// One planner run per call. p1 picks and pins the batch; every later tag
// plans the pinned cohort, so no step can drift onto other accounts.
const plan = (n, tag) => {
  const sel = tag === 'p1' && !args.cohort ? '--accounts 25' : `--cohort ${cohortPath(n)}`
  const cmd = `${env} && python3 -m tools.planner plan ${sel} --date ${D} --label ${B(n)}-${tag}${tag === 'final' ? (args.apply ? ' --apply' : '') : ''}${WHATIF}`
  const pin = tag === 'p1' && !args.cohort
    ? ` Then write the batch pin ${cohortPath(n)} from the plan doc's "accounts" list (the picked accounts, in order): one line per account, tab-separated record_id, domain, name (the cohort format tools/planner/accounts.py read_cohort reads); return accounts = its line count.`
    : ` Return accounts = the run report's report.accounts_picked.`
  const snap = tag === 'final'
    ? ` Then cp the plan doc to tools/planner/runs/${D}-${B(n)}-picks.json (a verbatim copy) and return that path as plan_doc_path. Run no other plan after this one: dispatch's write-back reads ${D}-plan.json.`
    : ' Return the plan doc path as plan_doc_path.'
  return agent(`You run the plan step "${tag}" of batch ${n} of the day (${D}) in ${R}. Read tools/planner/CLAUDE.md and context/process/15-process-upgrade-build.md (contract C3) first. Run exactly: ${cmd}
Never pass --apply unless it is in that command. The CLI prints the path of each file it wrote (plan:, routing:, research:, refill:, contact:); they are ${planFile(n, tag, 'plan')}, ${planFile(n, tag, 'routing')}, ${planFile(n, tag, 'research')}, ${planFile(n, tag, 'refill')} and ${planFile(n, tag, 'contact')}; if the CLI exited non-zero it printed no paths: return balanced=false and stop. Read the persisted run report tools/planner/runs/<UTC date the run started, normally ${D}>-${B(n)}-${tag}.json (on a collision the highest -N suffix); below, report.X means the field X under that file's top-level "report" key. Return: run_id (the file's top-level run_id) and report_path; balanced = the file's top-level balanced; supply_left = report.accounts_picked >= report.accounts_requested (false when the Available universe ran short of the batch); picks = the number of entries in the plan doc's "picks"; needs_contact_ids = the record_id of every entry in the contact file ${planFile(n, tag, 'contact')} (a JSON list of picks; the contact step's input, C3); find_domains = the "domain" of every entry in the refill file's "refill_accounts" (picked accounts never searched, people_found_at empty); routed = report.routed; routed_linkedin = the number of entries in the routing file's "person_channel" map whose value is LinkedIn; routed_email = routed - routed_linkedin; research_people = the number of entries in the research file (a JSON list; 0 when empty).${pin}${snap} Put the report's "note" (if any) and anything odd in notes. ${guard}`,
    { label: `batch-${n}:plan-${tag}`, phase: 'Batch', model: 'sonnet', effort: 'medium', schema: PLAN })
}

// C1: one find per never-searched account, 6 at a time; then one merged
// people CSV and accounts CSV for the bank step (C2). A dry run runs at
// --cap-usd 0 (see FIND_CAP): no vendor is paid, every account stops at the
// budget gate and lands in the report as result:source_failed.
const find = (n, domains) => {
  const cmds = domains.map(d => `${env} && python3 -u -m tools.finder find --account ${d} --label ${B(n)}-find-${dslug(d)} --cap-usd ${FIND_CAP}`)
  return agent(`You run the find step of batch ${n} of the day (${D}) in ${R}. Read tools/finder/CLAUDE.md and context/process/15-process-upgrade-build.md (contract C1) first. Run these ${cmds.length} commands from ${R}, 6 at a time (for example xargs -P 6), each exactly as written (find has no --apply; the vendors bill either way, which is why the cap is part of the command):
${cmds.join('\n')}
Each run writes its report tools/finder/runs/<UTC date the run started, normally ${D}>-<its label>.json; the report's report.people_csv and report.accounts_csv name its two CSVs (null when its ledger broke). With python3's csv module, concatenate every run's people CSV into tools/finder/runs/${D}-${B(n)}-people.csv and every run's accounts CSV into tools/finder/runs/${D}-${B(n)}-accounts.csv: header once (the header even when there are no rows), rows in the domain order above. Return: searched = rows in the merged accounts CSV (accounts fully or partly searched; an account where every source failed is left out by find itself); people = rows in the merged people CSV; people_csv and accounts_csv = those two paths; reports = every per-account run report path; failed_domains = the domains whose command exited non-zero; balanced = every command exited 0 AND every per-account run report exists AND has balanced true; spend_usd = the sum of each report's cost.total_usd. ${guard}`,
    { label: `batch-${n}:find`, phase: 'Find', model: 'sonnet', effort: 'medium', schema: FIND })
}

// C2: banks the batch's people without emails and stamps people_found_at.
const bank = (n) => agent(`You run the bank step of batch ${n} of the day (${D}) in ${R}. Read context/process/15-process-upgrade-build.md (contract C2) first. Run exactly: ${env} && python3 -u -m tools.ingest.run run tools/finder/runs/${D}-${B(n)}-people.csv --source finder --accounts-file tools/finder/runs/${D}-${B(n)}-accounts.csv --label ${B(n)}-bank${APPLY ? ' ' + APPLY : ''}
Read its run report (tools/ingest/runs/${D}-${B(n)}-bank.json, or the highest -N suffix). Return report = that path, balanced = every stage balances, banked = rows passing the report's write stage. ${guard}`,
  { label: `batch-${n}:bank`, phase: 'Find', model: 'sonnet', effort: 'medium', schema: BANK })

// C4: emails for picks only. Soft cap $0.10 per person looked up
// (09-agent-operator.md) on an approved apply run; --cap-usd 0 on a dry run,
// because contact pays its vendors with or without --apply. Round 1 reads
// the plan's own contact.json; a replacement round reads only the picks no
// earlier round tried (a pick that ended api_error or over budget wrote
// nothing, so the re-plan returns it; it is not paid for twice in a day).
const contact = (n, k, src, ids) => {
  const cap = args.apply ? (Math.max(1, ids.length) * 0.10).toFixed(2) : '0'
  const input = k === 1 ? src : `tools/planner/runs/${D}-${B(n)}-c${k}-input.json`
  const prep = k === 1 ? '' : `First write ${input}, exactly: python3 -c "import json,sys; src,dst=sys.argv[1],sys.argv[2]; keep=set(sys.argv[3:]); d=json.load(open(src)); d=d.get('picks',[]) if isinstance(d,dict) else d; json.dump([p for p in d if p.get('record_id') in keep],open(dst,'w'),indent=1)" ${src} ${input} ${ids.join(' ')}
`
  return agent(`You run contact round ${k} of batch ${n} of the day (${D}) in ${R}. Read context/process/15-process-upgrade-build.md (contract C4) first. ${prep}Run exactly: ${env} && python3 -u -m tools.finder contact --picks ${input} --label ${B(n)}-c${k} --cap-usd ${cap}${APPLY ? ' ' + APPLY : ''}
Read its report tools/finder/runs/<UTC date the run started, normally ${D}>-${B(n)}-c${k}-contact.json (on a collision the highest -N suffix); its outcome counts are under report.outcome_counts. Return: report = that path; balanced = the report's balanced AND the command exited 0; found = found_verified + found_catch_all; failed = not_found + invalid + catch_all_cap; errors = api_error plus any other outcome; spend_usd = the report's cost.total_usd. ${guard}`,
    { label: `batch-${n}:contact-c${k}`, phase: 'Contact', model: 'sonnet', effort: 'medium', schema: CONTACT })
}

// The research tool names a run <date>-<label>; every --run below must use
// that full id (the first dry day of 2026-09-15 passed the bare label and the
// hook chain silently did nothing after identify).
const RUN = (n) => `${args.date}-loop-${args.label}-b${n}`
// A dry run prepares identify --offline: Exa is a paid vendor, and a dry
// run pays none (the hooks it shows are then evidence-free drafts).
const prepare = (n, stage, from) => agent(`In ${R}: ${env} && python3 -m tools.research prepare ${stage} ${from ? `--from ${from} --label loop-${args.label}-b${n}` : `--run ${RUN(n)}`} ${stage === 'identify' && from ? `--max-searches 600 --batch-size 5${args.apply ? '' : ' --offline'}` : '--batch-size 10'}. The run id is ${RUN(n)}. Return the run id, the stage, and the absolute paths of ONLY this stage's prompt files, named ${stage}-NN.md under tools/research/runs/${RUN(n)}/prompts/ (never another stage's files; the second dry day re-ran identify because prepare-write returned identify-01.md too). If it printed a stop table and exited 1, return an empty prompts list and put the table in notes. ${guard}`,
  { label: `batch-${n}:prepare-${stage}`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: PROMPTS })

const write = (n, stage, p) => agent(`You are one worker of the research tool's model tail (tools/research/CLAUDE.md). Stage ${stage}. Read ~/.claude/skills/human-copy/SKILL.md and ~/.claude/skills/outreach-hooks/SKILL.md, then the prompt file ${p} in full, and do exactly what it asks: one JSON object of the shape it specifies, written to the exact response path it names. Never invent facts; if the evidence does not support a hook, say so in the field the prompt provides. No em dashes, no data recital, curiosity over claims. Return written=true only after the file exists and parses. ${guard}`,
  { label: `batch-${n}:${stage}:${p.split('/').pop()}`, phase: 'Hooks', model: stage === 'judge' ? 'opus' : 'sonnet', effort: 'high', schema: RESP })

const ingestStage = (n, stage) => agent(`In ${R}: ${env} && python3 -m tools.research ingest ${stage} tools/research/runs/${RUN(n)}/responses/${stage}-*.json --run ${RUN(n)}. Return the run id ${RUN(n)}, stage, balanced = the command exited 0 and the run report it wrote (or printed) balances, and notes with the stage's arrived/passed/stopped. ${guard}`,
  { label: `batch-${n}:ingest-${stage}`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: RINGEST })

const stamp = (n) => agent(`In ${R}: ${env} && python3 -m tools.research stamp --run ${RUN(n)} ${APPLY}. Return pushed=approved hooks stamped, held=drafts not approved, failed=errors, balanced = the command exited 0 and its run report balances, report path. ${guard}`,
  { label: `batch-${n}:stamp`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const dispatch = (n, routing, planRun) => agent(`In ${R}: ${env} && python3 -m tools.ingest.dispatch execute ${routing} --label ${B(n)}-dispatch ${APPLY} --planner-run ${planRun}${MAX_PUSH}. Pre-flight runs inside; a lead held by gate:hook_not_approved is expected until its hook is approved. Return pushed, held (gated), failed, balanced (the report's balanced AND the command exited 0), the report path (tools/ingest/runs/<UTC date the run started, normally ${D}>-${B(n)}-dispatch.json, or the highest -N suffix), and by_campaign counts. ${guard}`,
  { label: `batch-${n}:dispatch`, phase: 'Dispatch', model: 'opus', effort: 'high', schema: DISPATCH })

const activate = (n, dispatchReport, routingPath) => agent(`In ${R}: the dispatch report ${dispatchReport} carries needs_activation: the Draft campaigns that just received leads, each entry {campaign_id, name, pushed, channel}. For each entry, decide the provider from ITS OWN channel field: channel 'LinkedIn' -> build the provider as \`P.get(dry_run=False, name='unipile')\`; channel 'Email' or absent-but-resolvable -> \`P.get(dry_run=False)\` exactly as before. When an entry carries no channel at all, look the campaign id up in this batch's routing file ${routingPath} (its "channels" map, \`tools.ingest.dispatch.routing_channels\`) instead of guessing. When NEITHER the entry nor the routing file says, DO NOT activate it — record it under held with the refusal text 'channel unknown'; activating a campaign on the wrong provider is unrecoverable. For every campaign whose channel IS resolved, with ${env}: run
python3 -c "import sys; from tools.ingest import provider as P; p = P.get(dry_run=False, name='unipile') if sys.argv[2] == 'LinkedIn' else P.get(dry_run=False); cid = sys.argv[1]; p.activate(cid); c = p.campaign(cid); print(cid, c.status if c else 'unknown')" <id> <channel>
then confirm the printed status is our own normalised word 'active' — never a vendor int or string; Campaign.status is our vocabulary (draft|active|paused|completed|stopped|unhealthy|unknown), the same on every provider. If activation is refused (for example no leads landed), record the refusal text. Activate ONLY campaigns listed in needs_activation of THIS report; never touch any other campaign; never PATCH anything — editing a campaign pauses it on the email providers (Instantly, Smartlead). Return pushed = campaigns activated, held = refused OR channel-unknown, failed = errors, balanced = true when every listed campaign was attempted exactly once, report = the dispatch report path, by_campaign = {id: {name, status_after}}. Append one line per activation to context/process/loop-ledger.md's log table (date, "activation", campaign name and id, status after). ${guard}`,
  { label: `batch-${n}:activate`, phase: 'Dispatch', model: 'sonnet', effort: 'medium', schema: DISPATCH })

// C5: the day's total per channel lives in the month tab's Total rows, found
// by label and header so a sheet edit that moves rows cannot misread it.
const kpi = (n, carry) => agent(`In ${R}: read today's P and E per channel from the Outreach Planner sheet: ~/bin/gsheets get 1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90 "'${monthTab}'!A1:BM30". Locate the date column by the header cell equal to '${dayHeader}': P is that column, E the next one. Locate rows by their column-A label, trimmed and case-insensitive: 'Total' is email, 'LinkedIn total' is LinkedIn; never 'Total all Platforms', never fixed row numbers. P and E come from those two rows; if a total row's E cell is blank, E = the sum of the E cells of the lane rows in that block. A blank P is 0. met = every channel with P > 0 has E >= P; a channel with P of 0 is not counted at all, and when no channel has P > 0, met is true. Return channels {email: {P, E}, linkedin: {P, E}} as integers, and met. ${args.apply ? '' : `DRY RUN: E in the sheet does not move; add ${carry.email} to the email E and ${carry.linkedin} to the LinkedIn E in memory (the would-be pushes of this day's batches so far) before deciding met.`} ${guard}`,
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

const sweep = () => agent(`In ${R}: ${env} && python3 -m tools.ingest.sweep_completed ${APPLY}. This is step 0 of every day: the completion sweep closes enrollments whose last step is past due and starts the 14-day cooldown on their accounts (tools/ingest/sweep_completed.py; the sweep is deterministic because Smartlead sends no campaign_completed event). LinkedIn stragglers close on a fixed 21-day horizon from first_sent (request + 3 + 7 + the 7-day reply window) — never a resolved campaign's own steps; 21 days is the LinkedIn engine's withdrawal age (context/process/12-linkedin-engine-prd.md §2.3 and §8.5); email rows keep using their own campaign's step durations plus the 7-day reply window, exactly as before. Return pushed = enrollments closed, held = enrollments still running, failed = errors, balanced = the command exited 0 and its run report balances, report = the run report path, by_campaign = closures per campaign. ${guard}`,
  { label: 'day:sweep', phase: 'Batch', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const summary = []
let emptyStreak = 0
let lastKpi = null
let lastStopText = 'max batches'
let stopped = false
const carry = { email: 0, linkedin: 0 }
const halt = (n, text) => { summary.push(n ? { batch: n, stop: text } : { stop: text }); lastStopText = text; stopped = true }
const planOk = (pl) => pl && pl.balanced && SAFE_RUN_ID.test(pl.run_id || '')

const sw = await sweep()
summary.push({ sweep: sw && { closed: sw.pushed, running: sw.held, failed: sw.failed, report: sw.report, balanced: sw && sw.balanced } })
log(`sweep: closed ${sw && sw.pushed} running ${sw && sw.held}`)
if (!sw || !sw.balanced) halt(0, 'sweep unbalanced or missing')

batches:
for (let n = 1; !stopped && n <= (args.max_batches || 20); n++) {
  // 1. Plan 25 and pin the batch.
  let p = await plan(n, 'p1')
  if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break }
  if (p.accounts === 0) { halt(n, 'no accounts picked (no Available accounts, or no daily total left)'); break }
  const accounts = p.accounts
  const supplyLeft = p.supply_left

  // 2. Find never-searched accounts once, bank them, plan again.
  let f = null
  let bk = null
  if (p.find_domains && p.find_domains.length) {
    const domains = p.find_domains.filter(d => SAFE_DOMAIN.test(d))
    if (domains.length < p.find_domains.length) log(`batch ${n}: skipped unsafe domains ${p.find_domains.filter(d => !SAFE_DOMAIN.test(d)).join(', ')}`)
    if (domains.length) {
      f = await find(n, domains.slice(0, FIND_MAX))
      if (!f || !f.balanced) { halt(n, 'find unbalanced or missing'); break }
      // Nothing searched and nobody found (every account's sources failed,
      // as on every dry run at cap 0): nothing to bank, nothing new to plan.
      if (f.searched > 0 || f.people > 0) {
        bk = await bank(n)
        if (!bk || !bk.balanced) { halt(n, 'bank unbalanced or missing'); break }
        p = await plan(n, 'p2')
        if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break }
      }
    }
  }

  // 3. Emails for picks; re-plan to replace failed lookups.
  const contacts = []
  const tried = new Set()
  let roundStop
  let tag = bk ? 'p2' : 'p1'   // the plan whose contact.json round 1 reads
  for (let k = 1; k <= CONTACT_ROUNDS; k++) {
    const ids = p.needs_contact_ids || []
    if (ids.some(id => !SAFE_ID.test(id))) { halt(n, 'plan returned an unsafe record id'); break batches }
    const fresh = ids.filter(id => !tried.has(id))
    if (!ids.length) { roundStop = 'no_needs_contact'; break }
    if (!fresh.length) { roundStop = 'nothing_new'; break }
    const c = await contact(n, k, planFile(n, tag, 'contact'), fresh)
    fresh.forEach(id => tried.add(id))
    if (!c || !c.balanced) { halt(n, 'contact unbalanced or missing'); break batches }
    contacts.push(c)
    if (k === CONTACT_ROUNDS) { roundStop = args.apply ? 'max_rounds' : 'dry_single_round'; break }
    tag = `r${k}`
    p = await plan(n, tag)
    if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break batches }
  }

  // 4. The final plan: nothing may plan between this and dispatch, because
  //    dispatch's write-back reads <date>-plan.json.
  const fin = await plan(n, 'final')
  if (!planOk(fin)) { halt(n, 'plan unbalanced or missing'); break }

  // 5. Openers, dispatch, activation, KPI.
  if (fin.research_people > 0) {
    let prompts = await prepare(n, 'identify', planFile(n, 'final', 'research'))
    for (const stage of ['identify', 'write', 'judge']) {
      if (stage !== 'identify') prompts = await prepare(n, stage, null)
      if (prompts && prompts.prompts.length) {
        await parallel(prompts.prompts.map(p => () => write(n, stage, p)))
        const ing = await ingestStage(n, stage)
        if (!ing || !ing.balanced) { halt(n, `openers ${stage} unbalanced or missing`); break batches }
      }
    }
    const st = await stamp(n)
    if (!st || !st.balanced) { halt(n, 'stamp unbalanced or missing'); break }
  }
  // A what-if routing file carries placeholder campaign ids
  // (`whatif-row-<n>`) and is never a dispatch input (tools/planner/CLAUDE.md).
  let d = null
  let act = null
  if (!WHAT_IF) {
    d = await dispatch(n, planFile(n, 'final', 'routing'), fin.run_id)
    if (!d || !d.balanced) { halt(n, 'dispatch unbalanced or missing'); break }
    if (args.apply && d.pushed > 0) {
      if (!SAFE_REPORT.test(d.report || '')) { halt(n, 'dispatch report path not recognised; activation not attempted'); break }
      act = await activate(n, d.report, planFile(n, 'final', 'routing'))
      if (!act || !act.balanced || act.failed > 0) { halt(n, 'activation incomplete; read the ledger'); break }
    }
  }
  carry.email += fin.routed_email || 0
  carry.linkedin += fin.routed_linkedin || 0
  const k = await kpi(n, carry)
  if (k) lastKpi = k

  // 6. Record the batch, then the stop rules.
  const sum = (key) => contacts.reduce((t, c) => t + (c[key] || 0), 0)
  const row = { batch: n, accounts, searched: f ? f.searched : 0, banked: bk ? bk.banked : 0, picks: fin.picks,
    contact_rounds: contacts.length, round_stop: roundStop, emails_found: sum('found'), emails_failed: sum('failed'),
    routed: fin.routed, dispatch: WHAT_IF ? 'skipped (what-if)' : undefined, pushed: d && d.pushed, held: d && d.held, failed: d && d.failed,
    activated: act ? act.pushed : undefined, channels: k && k.channels }
  summary.push(row)
  log(`batch ${n}: accounts ${accounts} searched ${row.searched} banked ${row.banked} picks ${fin.picks} emails ${row.emails_found}/${row.emails_found + row.emails_failed} (${contacts.length} rounds, ${roundStop}) routed ${fin.routed} pushed ${d && d.pushed} held ${d && d.held}; KPI met ${k && k.met}`)
  if (!k) { halt(n, 'KPI read failed'); break }
  emptyStreak = fin.routed === 0 ? emptyStreak + 1 : 0
  if (args.cohort) { halt(0, 'cohort done (one batch by definition)'); break }
  if (k.met) { halt(0, 'KPI met'); break }
  // A dry run writes nothing, so the next batch would pick the same 25
  // accounts and the same people again: one batch is the whole dry day.
  if (!args.apply) { halt(0, 'dry run: one batch (nothing written, the next batch would repeat it)'); break }
  if (emptyStreak >= 2 || !supplyLeft) { halt(0, 'supply exhausted'); break }
}
if (!stopped) summary.push({ stop: 'max batches' })

const s = await summaryStep(lastKpi && lastKpi.channels, lastStopText)
summary.push({ slack: s && { posted: s.posted, report: s.report, balanced: s.balanced } })
return summary
