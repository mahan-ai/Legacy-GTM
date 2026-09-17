export const meta = {
  name: 'daily-loop',
  description: 'Run the outbound day as batches of 25 accounts until every lane meets its KPI: plan → refill → hooks (Sonnet swarm, Opus judge) → stamp → dispatch, ledgered at every step',
  phases: [{ title: 'Batch' }, { title: 'Hooks' }, { title: 'Dispatch' }, { title: 'KPI' }],
}
// args: { repo, date, apply: boolean, max_batches: number, label: string, cohort?: path to a tab-separated cohort file (record id, domain, name) — when given the day is exactly one batch on those accounts, max_push?: integer — decisions.md 2026-09-16 "Pilot plan" cap; when set, appends --max-push to the dispatch step only }
// The operator is a Claude Code session. Everything deterministic runs through
// the tools' CLIs (each a ledger with a run report); only the hook writing and
// judging are model work, done by subagents reading the research tool's prompt
// files (tools/research/CLAUDE.md, "the model tail"). `apply` is false unless
// the day's go is recorded in context/process/loop-ledger.md.
const R = args.repo
const APPLY = args.apply ? '--apply' : ''
const MAX_PUSH = args.max_push ? ` --max-push ${args.max_push}` : ''   // decisions.md 2026-09-16 "Pilot plan": dispatch step only
// On a LinkedIn day the cap IS the day's quota (decisions.md 18:16, "Load exactly the day's quota"); the pilot is max_push: 10.
const env = 'set -a && . ./.env && set +a'
const BATCH = { type: 'object', required: ['batch', 'picked', 'filled', 'routed', 'plan_run', 'routing_path', 'research_path', 'research_people', 'balanced', 'notes'], properties: {
  batch: { type: 'integer' }, picked: { type: 'integer' }, filled: { type: 'integer' }, routed: { type: 'integer' },
  routed_email: { type: 'integer' }, routed_linkedin: { type: 'integer' },   // WPL4: routed stays the total of both blocks
  plan_run: { type: 'string' }, routing_path: { type: 'string' }, research_path: { type: 'string' }, research_people: { type: 'integer' },
  balanced: { type: 'boolean' }, notes: { type: 'string' } } }
const PROMPTS = { type: 'object', required: ['run_id', 'stage', 'prompts'], properties: { run_id: { type: 'string' }, stage: { type: 'string' }, prompts: { type: 'array', items: { type: 'string' } } } }
const RESP = { type: 'object', required: ['response_path', 'written'], properties: { response_path: { type: 'string' }, written: { type: 'boolean' }, notes: { type: 'string' } } }
const DISPATCH = { type: 'object', required: ['pushed', 'held', 'failed', 'balanced', 'report'], properties: { pushed: { type: 'integer' }, held: { type: 'integer' }, failed: { type: 'integer' }, balanced: { type: 'boolean' }, report: { type: 'string' }, by_campaign: { type: 'object' } } }
const KPI = { type: 'object', required: ['lanes', 'met', 'supply_left'], properties: { lanes: { type: 'object' }, met: { type: 'boolean' }, supply_left: { type: 'boolean' } } }

const guard = `Work only inside ${R}. Secrets come from .env via "${env}" and are never printed. Batches are 25 accounts, never more (context/process/decisions.md). ${args.apply ? 'This run is APPROVED for --apply: the go is in the ledger.' : 'DRY RUN: never pass --apply to any command.'} Never activate a campaign (the one exception: the activation step of an APPROVED apply run, which activates only the campaigns named in that batch's dispatch report under needs_activation), never delete anything in the sending provider, never bypass a pre-flight failure. Instantly is history — no write of any kind goes there again (decisions.md rule 12). HeyReach campaigns are activated only through the heyreach provider's own \`activate\`; never PATCH a HeyReach campaign; never push leads to HeyReach outside an approved apply run with the go row in loop-ledger.md. Every command you run is a ledger: read its run report, and if a stage does not balance, stop and report it instead of continuing. Do not commit.`

const runBatch = (n) => agent(`You run batch ${n} of the day (${args.date}) in ${R}. Read tools/planner/CLAUDE.md and context/process/08-whole-loop-run.md first. The plan reads BOTH channel blocks of the planner sheet — email lanes 'Sep 2026' rows 3–8 and the LinkedIn block rows 12–16 (Podcast/Mentorship/Sales/Content LinkedIn) — and the routing file it writes carries a channel per campaign row (Campaigns-tab column L, Email or LinkedIn) via routing["channels"]. Steps, in order, each through its CLI: (1) ${env} && python3 -m tools.planner plan ${args.cohort ? `--cohort ${args.cohort}` : '--accounts 25'} --label loop-${args.label}-b${n} → read the plan report (a cohort is the exact list of accounts for this batch; never pick outside it); (2) if its refill file lists any picked account with fewer than 4 benched emailable people (rule 11: four per account), run the finder on those accounts and only those (they are all inside the batch; at most 25; 6 in parallel; ${args.apply ? '--apply' : 'dry, first 5 only'}): python3 -u -m tools.finder run --account DOMAIN ${APPLY} --label loop-${args.label}-b${n}-DOMAIN --cap-usd 2; concatenate their *-people.csv (same header) to tools/finder/runs/${args.date}-loop-${args.label}-b${n}-people.csv and run python3 -u -m tools.ingest.run run THAT.csv --source finder --no-llm ${APPLY} --label loop-${args.label}-b${n}; then re-run the plan; (3) run the plan once more with ${APPLY || 'no --apply'} so derived slices and hook stamps ${args.apply ? 'are written' : 'would be written'}. Return the numbers and paths, AND the routed split by channel: routed_email (routed count for campaign rows whose channel is Email or blank) and routed_linkedin (routed count for campaign rows whose channel is LinkedIn) — routed_email + routed_linkedin must equal routed. ${guard}`,
  { label: `batch-${n}:plan`, phase: 'Batch', model: 'opus', effort: 'high', schema: BATCH })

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

const dispatch = (n, routing, planRun) => agent(`In ${R}: ${env} && python3 -m tools.ingest.dispatch execute ${routing} --label loop-${args.label}-b${n} ${APPLY} --planner-run ${planRun}${MAX_PUSH}. Pre-flight runs inside; a lead held by gate:hook_not_approved is expected until its hook is approved. Return pushed, held (gated), failed, balanced, the report path, and by_campaign counts. ${guard}`,
  { label: `batch-${n}:dispatch`, phase: 'Dispatch', model: 'opus', effort: 'high', schema: DISPATCH })

const activate = (n, dispatchReport, routingPath) => agent(`In ${R}: the dispatch report ${dispatchReport} carries needs_activation: the Draft campaigns that just received leads, each entry {campaign_id, name, pushed, channel}. For each entry, decide the provider from ITS OWN channel field: channel 'LinkedIn' -> build the provider as \`P.get(dry_run=False, name='heyreach')\`; channel 'Email' or absent-but-resolvable -> \`P.get(dry_run=False)\` exactly as before. When an entry carries no channel at all, look the campaign id up in this batch's routing file ${routingPath} (its "channels" map, \`tools.ingest.dispatch.routing_channels\`) instead of guessing. When NEITHER the entry nor the routing file says, DO NOT activate it — record it under held with the refusal text 'channel unknown'; activating a campaign on the wrong provider is unrecoverable. For every campaign whose channel IS resolved, with ${env}: run
python3 -c "import sys; from tools.ingest import provider as P; p = P.get(dry_run=False, name='heyreach') if sys.argv[2] == 'LinkedIn' else P.get(dry_run=False); cid = sys.argv[1]; p.activate(cid); c = p.campaign(cid); print(cid, c.status if c else 'unknown')" <id> <channel>
then confirm the printed status is our own normalised word 'active' — never a vendor int or string; Campaign.status is our vocabulary (draft|active|paused|completed|stopped|unhealthy|unknown), the same on every provider, HeyReach included. If activation is refused (for example no leads landed), record the refusal text. Activate ONLY campaigns listed in needs_activation of THIS report; never touch any other campaign; never PATCH anything — editing a campaign pauses it on every provider (Instantly, Smartlead) and reverts a SCHEDULED HeyReach campaign back to DRAFT as a side effect of any UpdateSettings/UpdateSequence call (research §9) — the same hazard class. Return pushed = campaigns activated, held = refused OR channel-unknown, failed = errors, balanced = true when every listed campaign was attempted exactly once, report = the dispatch report path, by_campaign = {id: {name, status_after}}. Append one line per activation to context/process/loop-ledger.md's log table (date, "activation", campaign name and id, status after). ${guard}`,
  { label: `batch-${n}:activate`, phase: 'Dispatch', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const kpi = (n) => agent(`In ${R}: read today's P and E per lane from the Outreach Planner sheet (~/bin/gsheets get 1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90 "'Sep 2026'!A1:BM16", the two columns under today's date) — this now covers BOTH blocks: the email lanes (rows 3–8) and the LinkedIn block (rows 12–16: Podcast/Mentorship/Sales/Content LinkedIn) — and the newest tools/planner/runs/${args.date}-*plan*.json to see whether Available accounts remain. Return lanes {lane: {P, E}} for every lane in BOTH blocks. Define met as: every lane whose P > 0 has E >= P; a lane with P = 0 is not counted at all (today: Sales LinkedIn is created but live = FALSE with P = 0, per the 18:18 amendment) — and the email block's P may legitimately be 0 today too, since the email rows are live = FALSE until mailboxes land. supply_left = accounts remain. ${args.apply ? '' : 'DRY RUN: E in the sheet will not move; add the would-be pushes from tools/ingest/runs/' + args.date + '-loop-' + args.label + '-b*.json to E in memory (routed_email to the email lanes, routed_linkedin to the LinkedIn lanes).'} ${guard}`,
  { label: `batch-${n}:kpi`, phase: 'KPI', model: 'sonnet', effort: 'medium', schema: KPI })

const sweep = () => agent(`In ${R}: ${env} && python3 -m tools.ingest.sweep_completed ${APPLY}. This is step 0 of every day: the completion sweep closes enrollments whose last step is past due and starts the 14-day cooldown on their accounts (tools/ingest/sweep_completed.py; the sweep is deterministic because Smartlead sends no campaign_completed event). LinkedIn stragglers close on a fixed 21-day horizon from first_sent (request + 3 + 7 + the 7-day reply window) — never a resolved campaign's own steps, since HeyReach's sequence is a branching tree with no single "this campaign takes N days" number; email rows keep using their own campaign's step durations plus the 7-day reply window, exactly as before. Return pushed = enrollments closed, held = enrollments still running, failed = errors, balanced, report = the run report path, by_campaign = closures per campaign. ${guard}`,
  { label: 'day:sweep', phase: 'Batch', model: 'sonnet', effort: 'medium', schema: DISPATCH })

const summary = []
const sw = await sweep()
summary.push({ sweep: sw && { closed: sw.pushed, running: sw.held, failed: sw.failed, report: sw.report } })
log(`sweep: closed ${sw && sw.pushed} running ${sw && sw.held}`)
let emptyStreak = 0
for (let n = 1; n <= (args.max_batches || 20); n++) {
  const b = await runBatch(n)
  if (!b || !b.balanced) { summary.push({ batch: n, stop: 'plan unbalanced or missing' }); break }
  if (b.research_people > 0) {
    let prompts = await prepare(n, 'identify', b.research_path)
    for (const stage of ['identify', 'write', 'judge']) {
      if (stage !== 'identify') prompts = await prepare(n, stage, null)
      if (prompts && prompts.prompts.length) {
        await parallel(prompts.prompts.map(p => () => write(n, stage, p)))
        await ingestStage(n, stage)
      }
    }
    await stamp(n)
  }
  const d = await dispatch(n, b.routing_path, b.plan_run)
  if (args.apply && d && d.balanced && d.pushed > 0) await activate(n, d.report, b.routing_path)
  const k = await kpi(n)
  summary.push({ batch: n, picked: b.picked, filled: b.filled, routed: b.routed, pushed: d && d.pushed, held: d && d.held, failed: d && d.failed, lanes: k && k.lanes })
  log(`batch ${n}: picked ${b.picked} filled ${b.filled} routed ${b.routed} pushed ${d && d.pushed} held ${d && d.held}; KPI met ${k && k.met}`)
  if (!d || !d.balanced) { summary.push({ batch: n, stop: 'dispatch unbalanced' }); break }
  emptyStreak = b.routed === 0 ? emptyStreak + 1 : 0
  if (args.cohort) { summary.push({ stop: 'cohort done (one batch by definition)' }); break }
  if (k && k.met) { summary.push({ stop: 'KPI met' }); break }
  if (emptyStreak >= 2 || (k && !k.supply_left)) { summary.push({ stop: 'supply exhausted' }); break }
}
return summary
