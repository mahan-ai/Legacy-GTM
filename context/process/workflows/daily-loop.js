export const meta = {
  name: 'daily-loop',
  description: 'Run the outbound day as batches of 25 accounts on the persona chain: sweep → plan → find never-searched accounts → bank → plan → listing facts for the accounts that need them (reused while unexpired) → plan with facts (chains walked) → emails for picks → re-plan for failed lookups (and research any account a moved chain head needs) → openers → stamp → render personalized emails for approval → dispatch → activate → KPI → one Slack summary',
  phases: [{ title: 'Batch' }, { title: 'Find' }, { title: 'Listings' }, { title: 'Contact' }, { title: 'Hooks' }, { title: 'Review' }, { title: 'Dispatch' }, { title: 'KPI' }, { title: 'Summary' }],
}
// args: { repo, date, apply: boolean, max_batches: number, label: string, cohort?: path to a tab-separated cohort file (record id, domain, name) — when given the day is exactly one batch on those accounts, max_push?: integer — decisions.md 2026-09-16 "Pilot plan" cap; when set, appends --max-push to the dispatch step only, what_if_live?: boolean — dry runs only; passes --what-if-live to every plan (Planning rows treated as Live in memory), post_summary?: boolean — posts the day's Slack summary; defaults to apply, find_cap_usd?: number — vendor cap per searched account on APPROVED apply runs; default 2 (a dry run always uses --cap-usd 0) }
// The operator is a Claude Code session. Everything deterministic runs through
// the tools' CLIs (each a ledger with a run report); only the hook writing and
// judging are model work, done by subagents reading the research tool's prompt
// files (tools/research/CLAUDE.md, "the model tail"). `apply` is false unless
// the day's go is recorded in context/process/loop-ledger.md.
// The chain and its contracts C1-C7: context/process/15-process-upgrade-build.md;
// research before allocation and the approval view, R1-R7:
// context/process/16-research-driven-allocation.md.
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
const SAFE_FACTS = /^tools\/research\/runs\/\d{4}-\d{2}-\d{2}-loop-[a-z0-9-]+-listings(-\d+)?-facts\.json$/   // a loop's R1 facts file
// The planner's own file names (tools/planner/run.py), built here rather
// than taken from an agent: `<date>-<kind>.json` for plan, routing, research
// and refill (a what-if run: `<date>-whatif-<label>-<kind>.json`, never the
// day's names) and always `<date>-<label>-contact.json` and
// `<date>-<label>-facts-needed.json`. Every plan passes --date so <date> is
// the loop's date.
const planFile = (n, tag, kind) => (kind === 'contact' || kind === 'facts-needed')
  ? `tools/planner/runs/${D}-${B(n)}-${tag}-${kind}.json`
  : (WHAT_IF ? `tools/planner/runs/${D}-whatif-${B(n)}-${tag}-${kind}.json` : `tools/planner/runs/${D}-${kind}.json`)

const PLAN = { type: 'object', required: ['run_id', 'report_path', 'balanced', 'accounts', 'supply_left', 'picks', 'facts_needed', 'needs_contact_ids', 'find_domains', 'routed', 'routed_email', 'routed_linkedin', 'research_people', 'plan_doc_path', 'notes'], properties: {
  run_id: { type: 'string' }, report_path: { type: 'string' }, balanced: { type: 'boolean' },
  accounts: { type: 'integer' }, supply_left: { type: 'boolean' }, picks: { type: 'integer' }, facts_needed: { type: 'integer' },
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
const LCHECK = { type: 'object', required: ['todo', 'reuse', 'notes'], properties: { todo: { type: 'integer' }, reuse: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } } }
const LINGEST = { type: 'object', required: ['run_id', 'balanced', 'facts_path', 'accounts', 'facts', 'unresearched', 'notes'], properties: { run_id: { type: 'string' }, balanced: { type: 'boolean' }, facts_path: { type: 'string' }, accounts: { type: 'integer' }, facts: { type: 'integer' }, unresearched: { type: 'integer' }, notes: { type: 'string' } } }
const REVIEW = { type: 'object', required: ['rendered', 'written', 'unrendered', 'balanced', 'report', 'notes'], properties: { rendered: { type: 'integer' }, written: { type: 'integer' }, unrendered: { type: 'integer' }, balanced: { type: 'boolean' }, report: { type: 'string' }, notes: { type: 'string' } } }
const DISPATCH = { type: 'object', required: ['pushed', 'held', 'failed', 'balanced', 'report'], properties: { pushed: { type: 'integer' }, held: { type: 'integer' }, failed: { type: 'integer' }, balanced: { type: 'boolean' }, report: { type: 'string' }, by_campaign: { type: 'object' } } }
const PE = { type: 'object', required: ['P', 'E'], properties: { P: { type: 'integer' }, E: { type: 'integer' } } }
const KPI = { type: 'object', required: ['channels', 'met'], properties: {
  channels: { type: 'object', required: ['email', 'linkedin'], properties: { email: PE, linkedin: PE } },
  met: { type: 'boolean' } } }

const guard = `Work only inside ${R}. Secrets come from .env via "${env}" and are never printed. Batches are 25 accounts, never more (context/process/decisions.md). ${args.apply ? 'This run is APPROVED for --apply: the go is in the ledger.' : 'DRY RUN: never pass --apply to any command, and never run tools.finder find or contact without the --cap-usd 0 the command carries (they pay vendors even without --apply).'} Never change or drop a --cap-usd value in a command you were given. Never activate a campaign (the one exception: the activation step of an APPROVED apply run, which activates only the campaigns named in that batch's dispatch report under needs_activation), never delete anything in the sending provider, never bypass a pre-flight failure. Instantly is history — no write of any kind goes there again (decisions.md rule 12). LinkedIn campaigns are activated only through the unipile provider's own \`activate\` (the LinkedIn engine: Unipile + Convex, tools/linkedin/, provider unipile); never push to the LinkedIn engine outside dispatch, and never outside an approved apply run with the go row in loop-ledger.md. Every command you run is a ledger: read its run report, and if a stage does not balance, stop and report it instead of continuing. Do not commit. --what-if-live is a dry-run flag and never appears next to --apply. Never pass --post unless the command you were given contains it. Never run tools.finder find or tools.finder contact on an account or person outside this batch.`

// One planner run per call. p1 picks and pins the batch; every later tag
// plans the pinned cohort, so no step can drift onto other accounts. Once
// the batch has listing facts (R1), every plan passes every facts file the
// batch holds and walks each pick's chain to the first row whose needs are
// met (R3).
const plan = (n, tag, facts = []) => {
  const sel = tag === 'p1' && !args.cohort ? '--accounts 25' : `--cohort ${cohortPath(n)}`
  const cmd = `${env} && python3 -m tools.planner plan ${sel} --date ${D} --label ${B(n)}-${tag}${facts.map(f => ` --facts ${f}`).join('')}${tag === 'final' ? (args.apply ? ' --apply' : '') : ''}${WHATIF}`
  const pin = tag === 'p1' && !args.cohort
    ? ` Then write the batch pin ${cohortPath(n)} from the plan doc's "accounts" list (the picked accounts, in order): one line per account, tab-separated record_id, domain, name (the cohort format tools/planner/accounts.py read_cohort reads); return accounts = its line count.`
    : ` Return accounts = the run report's report.accounts_picked.`
  const snap = tag === 'final'
    ? ` Then cp the plan doc to tools/planner/runs/${D}-${B(n)}-picks.json (a verbatim copy) and return that path as plan_doc_path. Run no other plan after this one: dispatch's write-back reads ${D}-plan.json.`
    : ' Return the plan doc path as plan_doc_path.'
  return agent(`You run the plan step "${tag}" of batch ${n} of the day (${D}) in ${R}. Read tools/planner/CLAUDE.md, context/process/15-process-upgrade-build.md (contract C3) and context/process/16-research-driven-allocation.md (R3) first. Run exactly: ${cmd}
Never pass --apply unless it is in that command. The CLI prints the path of each file it wrote (plan:, routing:, research:, refill:, contact:, facts-needed:); they are ${planFile(n, tag, 'plan')}, ${planFile(n, tag, 'routing')}, ${planFile(n, tag, 'research')}, ${planFile(n, tag, 'refill')}, ${planFile(n, tag, 'contact')} and ${planFile(n, tag, 'facts-needed')}; if the CLI exited non-zero it printed no paths: return balanced=false and stop. Every plan writes the facts-needed file (a JSON list of {account_id, domain, names}: the accounts whose picks could reach a row needing listing facts); return facts_needed = its number of entries, and if it does not exist, return balanced=false and say so in notes. Read the persisted run report tools/planner/runs/<UTC date the run started, normally ${D}>-${B(n)}-${tag}.json (on a collision the highest -N suffix); below, report.X means the field X under that file's top-level "report" key. Return: run_id (the file's top-level run_id) and report_path; balanced = the file's top-level balanced; supply_left = report.accounts_picked >= report.accounts_requested (false when the Available universe ran short of the batch); picks = the number of entries in the plan doc's "picks"; needs_contact_ids = the record_id of every entry in the contact file ${planFile(n, tag, 'contact')} (a JSON list of picks; the contact step's input, C3); find_domains = the "domain" of every entry in the refill file's "refill_accounts" (picked accounts never searched, people_found_at empty); routed = report.routed; routed_linkedin = the number of entries in the routing file's "person_channel" map whose value is LinkedIn; routed_email = routed - routed_linkedin; research_people = the number of entries in the research file (a JSON list; 0 when empty).${pin}${snap} Put the report's "note" (if any) and anything odd in notes. ${guard}`,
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
Each run writes its report tools/finder/runs/<UTC date the run started, normally ${D}>-<its label>.json; the report's report.people_csv and report.accounts_csv name its two CSVs (null when its ledger broke). With python3's csv module, concatenate every run's people CSV into tools/finder/runs/${D}-${B(n)}-people.csv and every run's accounts CSV into tools/finder/runs/${D}-${B(n)}-accounts.csv: header once (the header even when there are no rows), rows in the domain order above. Return: searched = rows in the merged accounts CSV (accounts fully searched; an account where any source could not run is left out by find itself, its people stay in the people CSV, and it comes back as never searched); put any "[find] WARNING" line a command printed in notes; people = rows in the merged people CSV; people_csv and accounts_csv = those two paths; reports = every per-account run report path; failed_domains = the domains whose command exited non-zero; balanced = every command exited 0 AND every per-account run report exists AND has balanced true; spend_usd = the sum of each report's cost.total_usd. ${guard}`,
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

const write = (n, stage, p) => agent(`You are one worker of the research tool's model tail (tools/research/CLAUDE.md). Stage ${stage}. Read ${R}/.claude/skills/human-copy/SKILL.md and ${R}/.claude/skills/outreach-hooks/SKILL.md, then the prompt file ${p} in full, and do exactly what it asks: one JSON object of the shape it specifies, written to the exact response path it names. Never invent facts; if the evidence does not support a hook, say so in the field the prompt provides. No em dashes, no data recital, curiosity over claims. Return written=true only after the file exists and parses. ${guard}`,
  { label: `batch-${n}:${stage}:${p.split('/').pop()}`, phase: 'Hooks', model: stage === 'judge' ? 'opus' : 'sonnet', effort: 'high', schema: RESP })

const ingestStage = (n, stage) => agent(`In ${R}: ${env} && python3 -m tools.research ingest ${stage} tools/research/runs/${RUN(n)}/responses/${stage}-*.json --run ${RUN(n)}. Return the run id ${RUN(n)}, stage, balanced = the command exited 0 and the run report it wrote (or printed) balances, and notes with the stage's arrived/passed/stopped. ${guard}`,
  { label: `batch-${n}:ingest-${stage}`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: RINGEST })

// R5: account facts (listing, days) before allocation, only for the
// accounts a plan's facts-needed file lists (cost) and only where no
// unexpired fact already exists. Listing facts expire 48 h after found_at
// (R1); until then any loop's facts file is reused, never researched again:
// a fresh run moves listing_days on by a day (or names another listing),
// the render changes, and an email Luka approved goes back to draft (R7).
// Coverage is judged by the planner's own reader (tools/planner/facts.py:
// valid while the plan's as-of is before expires_at), so the check and the
// walk agree. It writes the uncovered entries, the research input, to
// tools/planner/runs/<date>-<b>-l<k>-input.json.
const listingsInput = (n, k) => `tools/planner/runs/${D}-${B(n)}-l${k}-input.json`
const COVER = `import glob,json,sys; from datetime import date; from tools.planner.facts import as_of, load; src,dst=sys.argv[1],sys.argv[2]; when=as_of(date.fromisoformat('${D}')); need=json.load(open(src)); ids={r.get('account_id') for r in need}; have={f:{a for a,v in load([f],when).account.items() if 'listing_category' in v} for f in sorted(glob.glob('tools/research/runs/*-loop-*-listings*-facts.json'))}; todo=[r for r in need if not any(r.get('account_id') in s for s in have.values())]; json.dump(todo,open(dst,'w'),indent=1); [print('reuse',f) for f in have if have[f]&ids]; print('todo',len(todo))`
const listingsCheck = (n, tag, k) => agent(`In ${R}: run exactly: python3 -c "${COVER}" ${planFile(n, tag, 'facts-needed')} ${listingsInput(n, k)}
It reads that plan's facts-needed file, writes ${listingsInput(n, k)} with the entries no unexpired listing_category in a loop facts file covers yet (the accounts to research), and prints one "reuse <path>" line per loop facts file that covers one of the plan's accounts, then "todo <N>". Return todo = N and reuse = every reuse path exactly as printed. If it exited non-zero, return todo = -1, reuse = [] and its output in notes. ${guard}`,
  { label: `batch-${n}:listings-check-${k}`, phase: 'Listings', model: 'sonnet', effort: 'medium', schema: LCHECK })

// Each listings round is its own research run, labelled apart from the hook
// run: `listings prepare` always opens a fresh run (a later round in the
// batch gets a -N suffix) while hook `prepare --from` resumes a same-day run
// of its label, so a shared label would have the hooks resume the listings
// state.json. One prompt per batch of up to 5 accounts
// (tools/research/listings.py). The workers are the research (Exa), so a
// dry run spawns none; ingest still reads every prompt's response path,
// none exists, every account stops on its unread file, the facts file holds
// no facts, and every chain falls to the row that needs no listing fact.
const LISTING_PROMPT = /\/prompts\/listings-(\d+)\.md$/
const listingsRun = (n) => new RegExp(`^\\d{4}-\\d{2}-\\d{2}-${B(n)}-listings(-\\d+)?$`)
const listingsPrepare = (n, k) => agent(`In ${R}: ${env} && python3 -m tools.research listings prepare --accounts ${listingsInput(n, k)} --label ${B(n)}-listings. Read tools/research/CLAUDE.md and context/process/16-research-driven-allocation.md (R5) first. It prints "run <run id>" (<UTC date>-${B(n)}-listings, with a -N suffix when that run id is taken, as it is for every later listings round of the batch), then the path of each prompt file it wrote (prompts/listings-NN.md, one per batch of up to 5 accounts), then its ledger. Return run_id = that run id, stage = 'listings', prompts = the absolute prompt paths exactly as printed, notes = the ledger's stops by reason. If it exited non-zero (it does when it wrote no prompt), return the run id if it printed one, an empty prompts list, and its output in notes. ${guard}`,
  { label: `batch-${n}:listings-prepare-${k}`, phase: 'Listings', model: 'sonnet', effort: 'medium', schema: PROMPTS })

const listingsWrite = (n, p) => agent(`You are one worker of the listing researcher's model tail (tools/research/listings.py; the method is R5 in context/process/16-research-driven-allocation.md). Read the prompt file ${p} in full and do exactly what it asks for the accounts it lists: one JSON object of the shape it specifies, written to the exact response path it names. Never invent a listing, an address, a date, a day count or a URL: every value comes from a page you actually read, and what you cannot verify goes in "unknowns". Return written=true only after the file exists and parses, and response_path = that path. ${guard}`,
  { label: `batch-${n}:listings:${p.split('/').pop()}`, phase: 'Listings', model: 'sonnet', effort: 'high', schema: RESP })

const listingsIngest = (n, run, responses) => agent(`In ${R}: ${env} && python3 -m tools.research listings ingest ${responses.join(' ')} --run ${run}. ${args.apply ? 'An account whose response file is missing or unreadable stops listings:bad_shape, one in no response file stops listings:no_response; either gets no facts.' : 'DRY RUN: no worker ran, so none of these response files exists; every account stopping listings:bad_shape on an unreadable file is expected here, and the facts file is still written, with no facts.'} It prints "facts <path>  (<N> facts: with_days a, no_days b, none c)", its ledger, any flags and "report <path>". Return run_id = ${run}; balanced = the command exited 0 and that report balances; facts_path = the facts path it printed; accounts = the accounts that arrived; facts = N; unresearched = the number of accounts the report stopped listings:no_response, listings:bad_shape or listings:bad_input (each needed a listing fact and got none); notes = the category counts, stops by reason and flags. ${guard}`,
  { label: `batch-${n}:listings-ingest`, phase: 'Listings', model: 'sonnet', effort: 'medium', schema: LINGEST })

// R7: every personalized pick is rendered and written to Attio for Luka's
// approval; dispatch pushes only approved ones. A dry run renders without
// writing (no --apply), like every other step.
const review = (n, routing) => agent(`In ${R}: ${env} && python3 -m tools.ingest.review render ${routing} --label ${B(n)}-review${APPLY ? ' ' + APPLY : ''}. Read context/process/16-research-driven-allocation.md (R7) first. One row per person in the routing file's person_campaign: it renders every personalized pick's email (subject and step-1 body, vars filled) and ${args.apply ? 'writes send_vars and review_email to the person in Attio, and hook_status=draft when the text changed' : 'writes nothing (dry run)'}; review:not_personalized and review:not_email stops are normal. It prints "REVIEW <picks> picks, <R> personalized rendered, <W> written|would write; ..." then the stops by reason and "run report: <path>" (tools/ingest/runs/<UTC date the run started, normally ${D}>-${B(n)}-review.json, or the highest -N suffix). Return rendered = R, written = W on an apply run and 0 on a dry run, unrendered = the number of rows the report stopped review:failed or review:no_campaign_copy, balanced = the command exited 0 and that report balances, report = that path, notes = the stops by reason and the unchanged / reset-to-draft counts. ${guard}`,
  { label: `batch-${n}:review`, phase: 'Review', model: 'sonnet', effort: 'medium', schema: REVIEW })

const stamp = (n) => agent(`In ${R}: ${env} && python3 -m tools.research stamp --run ${RUN(n)} ${APPLY}. Return pushed=approved hooks stamped, held=drafts not approved, failed=errors, balanced = the command exited 0 and its run report balances, report path. ${guard}`,
  { label: `batch-${n}:stamp`, phase: 'Hooks', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const dispatch = (n, routing, planRun) => agent(`In ${R}: ${env} && python3 -m tools.ingest.dispatch execute ${routing} --label ${B(n)}-dispatch ${APPLY} --planner-run ${planRun}${MAX_PUSH}. Pre-flight runs inside; a lead held by gate:hook_not_approved is expected until its hook is approved, one held by push:review_pending is expected until Luka approves its rendered email in Attio's "To approve" view (R7 in context/process/16-research-driven-allocation.md), and one held by push:fact_expired re-researches next run; none of these is a failure. Return pushed, held (gated), failed, balanced (the report's balanced AND the command exited 0), the report path (tools/ingest/runs/<UTC date the run started, normally ${D}>-${B(n)}-dispatch.json, or the highest -N suffix), and by_campaign counts. ${guard}`,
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

// One listings round (R5) on the check's input file: prepare, one worker per
// prompt (approved apply runs only), ingest. Returns the facts file, or null
// after a halt. `lf` is the batch's listing state: { files, rounds,
// accounts, facts }.
const researchListings = async (n, k, lf) => {
  const lp = await listingsPrepare(n, k)
  const lrun = lp && listingsRun(n).test(lp.run_id || '') ? lp.run_id : null
  if (!lrun) { halt(n, 'listings prepare failed or returned no run id'); return null }
  const nums = (lp.prompts || []).map(q => (q.match(LISTING_PROMPT) || [])[1])
  if (!nums.length || nums.some(x => !x)) { halt(n, 'listings prepare wrote no prompt, or returned a path that is not one'); return null }
  // Built here, never taken from an agent: the response path each prompt
  // names, and the facts file ingest writes next to the run dir.
  const responses = nums.map(x => `tools/research/runs/${lrun}/responses/listings-${x}.json`)
  const factsFile = `tools/research/runs/${lrun}-facts.json`
  if (args.apply) {
    // One retry for a worker that crashed, timed out or wrote nothing.
    const res = await parallel(lp.prompts.map(q => () => listingsWrite(n, q)))
    const again = lp.prompts.filter((q, i) => !(res[i] && res[i].written))
    if (again.length) {
      log(`batch ${n}: ${again.length} of ${lp.prompts.length} listing workers wrote no response; retrying them once`)
      await parallel(again.map(q => () => listingsWrite(n, q)))
    }
  } else log(`batch ${n}: dry run, ${lp.prompts.length} listing prompts written, no worker spawned (no listing research)`)
  const li = await listingsIngest(n, lrun, responses)
  if (!li || !li.balanced || !String(li.facts_path || '').endsWith(factsFile)) { halt(n, 'listings unbalanced or missing'); return null }
  // The walk cannot tell an account research never answered (a failed
  // worker, a prompt left out of the list) from one with no listing: both
  // fall to content, which has no review hold, and the account then sits out
  // a whole cycle. On an apply run every researched account must come back
  // with its category.
  if (args.apply && li.unresearched !== 0) { halt(n, `listings: ${li.unresearched} accounts got no listing category (a worker failed or a prompt was missed); their picks would fall to content`); return null }
  lf.accounts += li.accounts || 0
  lf.facts += li.facts || 0
  return factsFile
}

// Listing facts for the plan `p` (tag `tag`): research every account its
// facts-needed file lists that no unexpired loop facts file covers, then
// re-plan with every facts file the batch now holds. Runs after the batch's
// first plan and after every re-plan: a failed lookup brings in the
// next-best person, Share % re-allots the chain heads
// (allocate._assign_group), and a head can land on an account nobody
// researched. Allotment never depends on facts, so the re-plan keeps the
// same heads and needs no second check. Returns { p, tag } (the plan to go
// on with), or null after a halt.
const listingFacts = async (n, p, tag, lf) => {
  if (!(p.facts_needed > 0)) return { p, tag }
  const k = lf.rounds + 1
  const chk = await listingsCheck(n, tag, k)
  if (!chk || !Number.isInteger(chk.todo) || chk.todo < 0) { halt(n, 'listings check failed or missing'); return null }
  const reuse = chk.reuse || []
  if (reuse.some(f => !SAFE_FACTS.test(f))) { halt(n, 'listings check returned a path that is not a loop facts file'); return null }
  const add = reuse.filter(f => !lf.files.includes(f))
  if (chk.todo > 0) {
    const file = await researchListings(n, k, lf)
    if (!file) return null
    add.push(file)
  }
  if (!add.length) return { p, tag }   // every account it needs is covered by a file this plan already read
  lf.files.push(...add)
  lf.rounds = k
  const fp = await plan(n, `f${k}`, lf.files)
  if (!planOk(fp)) { halt(n, 'plan unbalanced or missing'); return null }
  return { p: fp, tag: `f${k}` }
}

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

  // 3. Account facts before allocation (R5) for the accounts the latest
  //    plan needs them for, reused while unexpired; then plan again so every
  //    pick walks its chain (R3). Every later plan in the batch passes every
  //    facts file the batch holds.
  let tag = bk ? 'p2' : 'p1'   // the latest plan: listings and contact round 1 read its files
  const lf = { files: [], rounds: 0, accounts: 0, facts: 0 }
  let got = await listingFacts(n, p, tag, lf)
  if (!got) break
  ;({ p, tag } = got)

  // 4. Emails for picks; re-plan to replace failed lookups.
  const contacts = []
  const tried = new Set()
  let roundStop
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
    // A dry run wrote nothing: the latest plan still holds.
    if (!args.apply) { roundStop = 'dry_single_round'; break }
    // Re-plan after every round, the last one too, and research any account
    // a moved chain head now needs: the final plan allots exactly as the
    // latest plan does, so every account it needs is researched by then.
    tag = `r${k}`
    p = await plan(n, tag, lf.files)
    if (!planOk(p)) { halt(n, 'plan unbalanced or missing'); break batches }
    got = await listingFacts(n, p, tag, lf)
    if (!got) break batches
    ;({ p, tag } = got)
    if (k === CONTACT_ROUNDS) { roundStop = 'max_rounds'; break }
  }

  // 5. The final plan: nothing may plan between this and dispatch, because
  //    dispatch's write-back reads <date>-plan.json.
  const fin = await plan(n, 'final', lf.files)
  if (!planOk(fin)) { halt(n, 'plan unbalanced or missing'); break }

  // 6. Openers, approval render, dispatch, activation, KPI.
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
  // (`whatif-row-<n>`) and is never a review or dispatch input
  // (tools/planner/CLAUDE.md). Dispatch holds every personalized pick Luka
  // has not approved yet (push:review_pending): expected, not a failure.
  let rv = null
  let d = null
  let act = null
  if (!WHAT_IF) {
    rv = await review(n, planFile(n, 'final', 'routing'))
    if (!rv || !rv.balanced) { halt(n, 'review render unbalanced or missing'); break }
    // review:failed and review:no_campaign_copy leave a person's earlier
    // send_vars and review_email in place. Dispatch's gate re-renders and
    // holds a mismatch (approved means this exact text), so nothing unseen
    // can go out; halting here keeps the day honest about why nothing sent.
    if (rv.unrendered !== 0) { halt(n, `review render failed for ${rv.unrendered} picks (review:failed or review:no_campaign_copy); dispatch not run, those picks have no current text for Luka to approve`); break }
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

  // 7. Record the batch, then the stop rules.
  const sum = (key) => contacts.reduce((t, c) => t + (c[key] || 0), 0)
  const row = { batch: n, accounts, searched: f ? f.searched : 0, banked: bk ? bk.banked : 0,
    listing_rounds: lf.rounds, listing_accounts: lf.accounts, listing_facts: lf.facts, facts_files: lf.files.length ? lf.files : undefined, picks: fin.picks,
    contact_rounds: contacts.length, round_stop: roundStop, emails_found: sum('found'), emails_failed: sum('failed'),
    routed: fin.routed, reviewed: rv ? rv.rendered : undefined, dispatch: WHAT_IF ? 'skipped (what-if)' : undefined, pushed: d && d.pushed, held: d && d.held, failed: d && d.failed,
    activated: act ? act.pushed : undefined, channels: k && k.channels }
  summary.push(row)
  log(`batch ${n}: accounts ${accounts} searched ${row.searched} banked ${row.banked} listing facts ${row.listing_facts} (${row.listing_accounts} accounts researched, ${lf.files.length} facts files) picks ${fin.picks} emails ${row.emails_found}/${row.emails_found + row.emails_failed} (${contacts.length} rounds, ${roundStop}) routed ${fin.routed} rendered for review ${rv && rv.rendered} pushed ${d && d.pushed} held ${d && d.held}; KPI met ${k && k.met}`)
  if (!k) { halt(n, 'KPI read failed'); break }
  // Progress on an apply run is what went out. A pick held at dispatch
  // (approval, hook, email or fact pending) leaves its account Available and
  // first in line, so the next batch picks it again: two batches in a row
  // that push nobody end the day.
  emptyStreak = (args.apply ? (d && d.pushed) > 0 : fin.routed > 0) ? 0 : emptyStreak + 1
  if (args.cohort) { halt(0, 'cohort done (one batch by definition)'); break }
  if (k.met) { halt(0, 'KPI met'); break }
  // A dry run writes nothing, so the next batch would pick the same 25
  // accounts and the same people again: one batch is the whole dry day.
  if (!args.apply) { halt(0, 'dry run: one batch (nothing written, the next batch would repeat it)'); break }
  if (emptyStreak >= 2) { halt(0, 'no progress: two batches in a row pushed nobody (picks held for approval, hooks, emails or facts)'); break }
  if (!supplyLeft) { halt(0, 'supply exhausted'); break }
}
if (!stopped) summary.push({ stop: 'max batches' })

const s = await summaryStep(lastKpi && lastKpi.channels, lastStopText)
summary.push({ slack: s && { posted: s.posted, report: s.report, balanced: s.balanced } })
return summary
