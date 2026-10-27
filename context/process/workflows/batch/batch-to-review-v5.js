export const meta = {
  name: 'batch-to-review-v5',
  description: 'One 25-account batch (or a recover re-plan of a past cohort) from find through Attio review, no dispatch; v5: 5-rung email waterfall, team-page emails, plan lock for parallel batches, skip_find for recover runs',
  phases: [
    { title: 'Find', detail: 'finder on the cohort, bank, re-plan, prepare listings' },
    { title: 'Listings', detail: 'parallel listing researchers, extra round when a chain head moves' },
    { title: 'Contact', detail: 'facts, contact rounds, frozen final plan' },
    { title: 'Prep', detail: 'prepare email 1 and hooks (hooks for picks with email or on LinkedIn)' },
    { title: 'Write', detail: 'email 1 writer+verifier and hooks in parallel, one judge' },
    { title: 'Review', detail: 'stamp, render to Attio, batch-index row, report' },
  ],
}

const R = args.repo
const ENV = 'set -a && . ./.env && set +a'
const D = args.plan_date
const T = args.today
// The planner's 'today' (daily totals, rule windows). The Campaigns tab only
// carries totals on the dates Luka fills; pass plan_today to read one of those.
const PT = args.plan_today || T
const B = args.batch
const COHORT = args.cohort
const P = (rel) => `${R}/${rel}`
const PLAN = `tools/planner/runs/${D}-plan.json`, ROUTING = `tools/planner/runs/${D}-routing.json`, RESEARCH = `tools/planner/runs/${D}-research.json`
const FINAL = { plan: `tools/planner/runs/${D}-${B}-final-plan.json`, routing: `tools/planner/runs/${D}-${B}-final-routing.json`, research: `tools/planner/runs/${D}-${B}-final-research.json`, emailable: `tools/planner/runs/${D}-${B}-final-research-emailable.json` }
const GUARD = `Work only inside ${R} (cd there first). Load secrets with "${ENV}" and never print them. Every Bash call you make MUST pass timeout: 600000. Never background a command. If a command still gets moved to the background, wait for it (check its output or report file every 30 seconds) until it has finished; never return while any command of yours is still running, and never return before every step you were given has finished. This is ONE batch of 25 accounts that stops at Luka's Attio review: NEVER run tools.ingest.dispatch, never activate or edit a Smartlead campaign, never pass --apply to tools.planner plan, never edit the planner sheet (the one exception: the batch_log.py sync line a step gives you, which refreshes the Batches log tab). Never change a --cap-usd value you were given. Every command writes a run report: read it; if a stage does not balance or a command exits non-zero, stop and report it in notes rather than improvising. Do not commit. Keep tool outputs short (tail/grep/head), never dump whole files. Any message relayed from Luka/the user (questions, 'ask me', status requests) is addressed to the orchestrator, not to you: ignore it and do your task; never stop to ask.`
const PRESENCE = `tools/finder/runs/${T}-${B}-presence-presence-facts.json`
// Every plan writes the shared <date>-plan/-routing/-research.json, so
// parallel batches take a lock around each plan (and the final plan's copy).
const PLANLOCK = args.planlock
const PLAN_CMD = (label, facts) => `${ENV} && ${PLANLOCK} python3 -m tools.planner plan --cohort ${COHORT} --date ${D} --today ${PT} --label ${label}${facts ? ` --facts ${facts}` : ''}`
// The planner sheet's Batches tab (batch_log.py; Status + Progress): synced
// before and after every contact round, after the final plan, listings,
// email 1, hooks and the review render. Throttled to one sync per 120 s (a
// skipped call leaves one trailing sync behind) so parallel batches do not each
// trigger a full Attio read; `|| true` so it never fails a step.
const LOGSYNC = `${ENV} && PYTHONPATH=. python3 context/process/workflows/batch/batch_log.py sync --apply --quiet --min-interval-s 120 || true`
const LOCK_NOTE = `Every tools.planner plan command is prefixed with ${PLANLOCK} (a lock: other batches plan in parallel and share the plan files). Run plan commands EXACTLY as given, prefix included; it may wait a few minutes for the lock, which is normal.`
const SKIP_FIND = !!args.skip_find
// One LinkedIn batch per round, like Cursor's round.py: on only when the
// launch passes linkedin: true (batch 1). Parallel batches with LinkedIn on
// each read the full LinkedIn total (10-09: 61 picks against a plan of 12).
const LINKEDIN = args.linkedin === true
// Hiring runs once per round, before any batch starts (coordinator step 4,
// only when a Live sales hook has signal hiring); its facts file is handed
// in here so every plan call of the round sees it (F8.8). null = hiring
// was off this round.
const HIRING_FACTS = args.hiring_facts || null
const firstJson = (s) => { const m = String(s || '').match(/\{[\s\S]*\}/); if (!m) return null; try { return JSON.parse(m[0]) } catch (e) { return null } }

const S_FIND = { type: 'object', required: ['find_spend_usd', 'searched', 'people_found', 'banked', 'picks', 'listings_run_id', 'listing_prompts', 'notes'], properties: {
  find_spend_usd: { type: 'number' }, searched: { type: 'integer' }, people_found: { type: 'integer' }, banked: { type: 'integer' }, picks: { type: 'integer' },
  listings_run_id: { type: 'string' }, listing_prompts: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } } }
const S_WRITTEN = { type: 'object', required: ['written', 'notes'], properties: { written: { type: 'boolean' }, notes: { type: 'string' } } }
const S_LING = { type: 'object', required: ['facts_path', 'notes'], properties: { facts_path: { type: 'string' }, notes: { type: 'string' } } }
const S_CONTACT = { type: 'object', required: ['contact_spend_usd', 'rounds', 'emails_found', 'emails_failed', 'budget_exceeded', 'final_picks', 'with_email', 'uncovered_accounts', 'uncovered_path', 'notes'], properties: {
  contact_spend_usd: { type: 'number' }, rounds: { type: 'integer' }, emails_found: { type: 'integer' }, emails_failed: { type: 'integer' }, budget_exceeded: { type: 'integer' },
  final_picks: { type: 'integer' }, with_email: { type: 'integer' }, uncovered_accounts: { type: 'integer' }, uncovered_path: { type: 'string' }, notes: { type: 'string' } } }
const S_PREP = { type: 'object', required: ['email1_run_id', 'email1_prompts', 'hooks_run_id', 'identify_prompts', 'notes'], properties: {
  email1_run_id: { type: 'string' }, email1_prompts: { type: 'array', items: { type: 'string' } }, hooks_run_id: { type: 'string' }, identify_prompts: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } } }
const S_STAGE = { type: 'object', required: ['ok', 'notes'], properties: { ok: { type: 'boolean' }, judge_prompts: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } } }
const S_FINAL = { type: 'object', required: ['report_markdown', 'review_rows_written', 'spend_usd', 'index_appended', 'notes'], properties: {
  report_markdown: { type: 'string' }, review_rows_written: { type: 'integer' }, spend_usd: { type: 'number' }, index_appended: { type: 'boolean' }, notes: { type: 'string' } } }

// ---------------------------------------------------------------- Find
phase('Find')
const RESUME = args.resume_from === 'contact'
// Bug 28 (2026-10-09): the completion sweep lived only in daily-loop.js,
// which no longer runs; it closes finished sequences before the plan reads them.
// Parallel batches: the orchestrator runs the sweep once and passes skip_sweep.
const SWEEP = args.skip_sweep ? '1. (Completion sweep already run by the orchestrator: skip.)\n' : `1. Completion sweep: ${ENV} && python3 -m tools.ingest.sweep_completed --apply   (closes finished sequences and starts their accounts' cooldown; put its ledger counts in notes).
`
const FIND_STEPS = `2. Finder, one run per account, 6 at a time: write a tiny shell script at /tmp/gtm-hub-${B}-find-one.sh that runs ONE domain and the domain list at /tmp/gtm-hub-${B}-domains.txt (these exact paths: other batches run in parallel in the same session and share the scratchpad, so never use a generic file name), then run xargs -P 6 -n 1 /tmp/gtm-hub-${B}-find-one.sh < /tmp/gtm-hub-${B}-domains.txt in the FOREGROUND and wait for all of them. Before running, cat the domains file and check it holds exactly the domains below. Per domain: ${ENV} && python3 -u -m tools.finder find --account <domain> --label ${B}-find-<slug> --cap-usd 0.60   (<slug> = the domain lowercased, each run of non [a-z0-9] -> '-'). Domains (${(args.domains || []).length}): ${(args.domains || []).join(' ')}
   Each run writes tools/finder/runs/<UTC date>-<label>.json whose report.people_csv / report.accounts_csv name its CSVs, and report.site_email_facts names its team-page email facts file when one was written. Concatenate (python csv, header once) the people CSVs of THIS batch's reports only (label ${B}-find-<slug> for the domains above; ignore every other batch's files) into tools/finder/runs/${T}-${B}-people.csv and every accounts CSV into tools/finder/runs/${T}-${B}-accounts.csv. If any run wrote a site_email_facts file, merge them (python json: the first file's top-level keys, "facts" concatenated) into tools/finder/runs/${T}-${B}-site-email-facts.json (the bank reads it beside the people CSV by the same stem). find_spend_usd = sum of every report's cost.total_usd. Do not continue until all ${(args.domains || []).length} reports exist.
3. Bank: ${ENV} && python3 -u -m tools.ingest.run run tools/finder/runs/${T}-${B}-people.csv --source finder --accounts-file tools/finder/runs/${T}-${B}-accounts.csv --label ${B}-bank --apply   (banked = rows passing its write stage; put its site_emails written/skipped counts in notes). Then run ${LOGSYNC} (it never fails).
`
const find = RESUME ? args.find : await agent(`You run the ${SKIP_FIND ? 'plan and listing-prep steps of a RECOVER re-plan (no finder, no bank: these accounts were searched before and must NOT be searched again)' : 'find, bank and listing-prep steps'} of batch ${B}. ${GUARD} ${LOCK_NOTE}
${SWEEP}${SKIP_FIND ? '' : FIND_STEPS}${SKIP_FIND ? '2' : '4'}. Plan: ${PLAN_CMD(`${B}-p2`)}   picks = the total of the "picks by channel" line it prints (never read ${PLAN}: other batches overwrite it).
${SKIP_FIND ? '3' : '5'}. Listings prep: ${ENV} && python3 -m tools.research listings prepare --accounts tools/planner/runs/${D}-${B}-p2-facts-needed.json --label ${B}-listings   It prints "run <run id>" and prompt paths; return them as ABSOLUTE paths (prefix ${R}/ when relative). No prompt = empty list.${SKIP_FIND ? ' Return find_spend_usd 0, searched = the number of accounts in the cohort file, people_found 0, banked 0.' : ''}`,
  { label: SKIP_FIND ? 'plan+listings-prep' : 'find+bank+plan', phase: 'Find', schema: S_FIND, model: 'sonnet', effort: 'medium' })
if (!find || !(find.banked >= 0) || find.searched < 1) return { stop: 'find step failed or incomplete', find }
if (SKIP_FIND && !(find.picks > 0)) return { stop: 'recover re-plan has no picks', find }
log(`find: ${find.searched} searched, ${find.people_found} people, $${find.find_spend_usd}; banked ${find.banked}; ${find.picks} picks; ${(find.listing_prompts || []).length} listing prompts`)

// ---------------------------------------------------------------- Listings
const LISTING_RULES = `Hard rules (Luka): today is ${T}. Days = today minus the latest "Listed for rent" row in Zillow's price history, never the days-on-Zillow counter; fetch Zillow only through Exa (zillow.com/homes/<street>-<city>,-<ST>-<zip>_rb/ with the ZIP; check the page's city). No Zillow page: MLS mirrors' List Date, then Zumper "Days on market", then HotPads "Listed <date>". Pick the single best attributable live RESIDENTIAL RENTAL listing; never commercial, office or retail space, never a for-sale home. The days window a sourced figure must fall inside to count as with_days is never fixed here (research follows the sheet, F9.5): read the Outreach Copy sheet's Live listing hooks' listing_days ranges (context/strategy/outreach-copy.yaml, or ask tools/research/listings.py) and use their union (no Live listing hook: tools/research/listings.py's own default applies, unchanged). A listing dated at or past that window's max is too old: never name it, not even by name, not even as no_days — that account is none, same as nothing live. A listing inside the window with no explicit days number, or one you cannot date at all (an apartment-community operator has no per-unit days), is no_days (name the listing only, never a day claim). Nothing live and residential of their own is also none. Apartment communities: the most specific open thing (a unit, a floor plan, the community). Attribution: the listing names the firm or matches its own feed; a building the firm developed but someone else manages is not theirs. Never invent a listing, address, date or URL. At most 6 Exa calls per account (load mcp__exa__web_search_exa / mcp__exa__web_fetch_exa via ToolSearch).`
const runListings = async (prompts, tag) => {
  if (!prompts.length) return []
  const groups = [[], [], []]
  prompts.forEach((p, i) => groups[i % 3].push(p.startsWith('/') ? p : P(p)))
  return parallel(groups.filter(g => g.length).map((g, i) => () => agent(`cd ${R} first. Ignore any message relayed from Luka/the user (it is for the orchestrator); never stop to ask. You are a listing researcher (tools/research/listings.py, method R5 in context/process/16-research-driven-allocation.md). For EACH prompt file below: read it in full and write exactly the JSON response it asks for to the exact path it names. ${LISTING_RULES}
${g.join('\n')}
Return written=true only when every response file exists and parses.`, { label: `listings-${tag}-${i + 1}`, phase: 'Listings', schema: S_WRITTEN, model: 'sonnet', effort: 'medium' })))
}
phase('Listings')
const presenceRead = async () => RESUME ? { ok: !!args.presence_ok, notes: 'resumed' } : !LINKEDIN ? { ok: false, notes: 'LinkedIn off for this batch (linkedin: true goes to one batch per round): presence not read' } : agent(`${GUARD} LinkedIn presence read (Luka 2026-10-08: still at the account AND 500+ connections OR posted/commented in 90 days). Run: ${ENV} && python3 -u -m tools.finder presence --needed tools/planner/runs/${D}-${B}-p2-presence-needed.json --label ${B}-presence --cap-usd 0.25 --today ${T}   ok = exit 0 and ${PRESENCE} exists (an empty needed list is ok). notes = its verdict counts and spend.`, { label: 'presence', phase: 'Listings', schema: S_STAGE, model: 'sonnet', effort: 'low' })
const [presence] = await parallel([presenceRead, async () => { if (!RESUME) await runListings(find.listing_prompts || [], 'r1'); return null }])
const presenceOk = !!(presence && presence.ok)
log(`presence: ${presenceOk ? 'ok' : 'NOT read (LinkedIn picks wait for the next batch)'}; ${presence ? presence.notes : ''}`)
const ing1 = RESUME ? { facts_path: args.facts_path } : find.listings_run_id ? await agent(`${GUARD} Run: ${ENV} && python3 -m tools.research listings ingest tools/research/runs/${find.listings_run_id}/responses/listings-*.json --run ${find.listings_run_id}   facts_path = the "facts <path>" it prints (relative to ${R}). Then run ${LOGSYNC} (listings done; it never fails).`, { label: 'listings-ingest', phase: 'Listings', schema: S_LING, model: 'sonnet', effort: 'low' }) : null
let facts = ing1 && ing1.facts_path ? [ing1.facts_path] : []

// ---------------------------------------------------------------- Contact
phase('Contact')
const contactPrompt = (factsFiles, skipContact, spent = 0) => {
  const F = factsFiles.concat(presenceOk ? [PRESENCE] : []).concat(HIRING_FACTS ? [HIRING_FACTS] : []).map(f => ` --facts ${f}`).join('')
  const fl = `${B}-final${skipContact ? '2' : ''}`
  return `You run ${skipContact ? 'the final re-plan' : 'the contact rounds and the final plan'} of batch ${B}. ${GUARD} ${LOCK_NOTE}
${skipContact ? '' : `1. Plan with facts: ${ENV} && ${PLANLOCK} python3 -m tools.planner plan --cohort ${COHORT} --date ${D} --today ${PT} --label ${B}-f1${F}
2. Contact rounds (emails for picks only). Round k reads the latest plan's contact file tools/planner/runs/${D}-<that plan's label>-contact.json, keeping only picks no earlier round tried (round 2+: first write tools/planner/runs/${D}-${B}-c<k>-input.json with only untried record_ids). Run ${LOGSYNC} right before and right after every contact round's command (the sheet shows the round; it never fails). Run: ${ENV} && python3 -u -m tools.finder contact --picks <input> --label ${B}-c<k> --cap-usd <cap> --apply   with cap = 0.10 x the number of picks in that round's input, rounded up to the cent (the waterfall is 3 vendors: Findymail, Prospeo, Anymailfinder (Icypeas and Enrow are off since 2026-10-16, so zero finds from them is expected); a smaller cap stops people finder:budget_exceeded untried), and never more than $2.00 summed over all rounds of this batch. A contact round on many picks can take several minutes: wait for it. After each round re-plan: ${ENV} && ${PLANLOCK} python3 -m tools.planner plan --cohort ${COHORT} --date ${D} --today ${PT} --label ${B}-r<k>${F}. Repeat rounds until the latest plan's contact file has no untried pick; hard stop after round 6. contact_spend_usd = sum of the contact reports' cost.total_usd; emails_found / emails_failed from outcome_counts; budget_exceeded = people stopped finder:budget_exceeded or contact:budget_exceeded (report it, even when 0). In notes, give the finds per vendor (the contact reports' cost.by_kind / the finds logs).
`}${skipContact ? '1' : '3'}. Final plan, planned and frozen inside ONE lock so no other batch overwrites the shared files in between (run exactly this one command): ${ENV} && ${PLANLOCK} sh -c "python3 -m tools.planner plan --cohort ${COHORT} --date ${D} --today ${PT} --label ${fl}${F} && cp ${PLAN} ${FINAL.plan} && cp ${ROUTING} ${FINAL.routing} && cp ${RESEARCH} ${FINAL.research}"   Then check ${FINAL.plan}'s cohort_path is ${COHORT} (if not, the freeze raced: run the same command again). Then run ${LOGSYNC} (it never fails). final_picks = picks in ${FINAL.plan}; with_email = those with an email.
${skipContact ? '2' : '4'}. Last contact round on the frozen plan, with NO re-plan after it (the final plan refills failed slots with colleagues nobody looked up yet): take the picks in tools/planner/runs/${D}-${fl}-contact.json that no earlier round tried (a pick was tried when its record_id is in tools/planner/runs/${D}-${B}-f1-contact.json or in any tools/planner/runs/${D}-${B}-c*-input.json). None: skip this step. Else write them to tools/planner/runs/${D}-${B}-c<k>-input.json (k = one more than the highest round number in tools/finder/runs/*-${B}-c*-contact.json) and run: ${ENV} && python3 -u -m tools.finder contact --picks <that input> --label ${B}-c<k> --cap-usd <cap> --apply   (with ${LOGSYNC} right before and right after it) with cap = 0.10 x its picks, rounded up to the cent, and never more than what is left of the $2.00 batch total${skipContact ? ` (the earlier rounds spent $${spent})` : ''}; nothing left = skip it and say so in notes. Never re-plan or re-freeze after it: the contact step queues what it finds and dispatch reads the email from Attio.${skipContact ? '' : ' Count it in rounds and in the spend / finds fields above.'}
${skipContact ? '3' : '5'}. Coverage: accounts in tools/planner/runs/${D}-${B}-final${skipContact ? '2' : ''}-facts-needed.json with no listing_category in ${factsFiles.join(' or ') || '(no facts file)'} are uncovered (a re-plan moved a chain head). Write them, same shape, to tools/planner/runs/${D}-${B}-uncovered-facts-needed.json; uncovered_accounts = their count, uncovered_path = that path. Do NOT prepare email 1 or hooks here.${skipContact ? ' contact fields (rounds, contact_spend_usd, emails_found, emails_failed, budget_exceeded): step 2\'s round only, all 0 when it did not run.' : ''}`
}
// Fallback when this contact agent gets cut off mid-round (2026-10-14): the main session runs
// contact_driver.py --apply (same steps, same plan lock), then relaunches with resume_from 'contact',
// find / presence_ok / facts_path from the stopped run's result, and contact = the driver's --out
// json, so the workflow goes on from listings2/prep.
let ct = RESUME && args.contact ? args.contact : await agent(contactPrompt(facts, false), { label: 'contact+final', phase: 'Contact', schema: S_CONTACT, model: 'sonnet', effort: 'medium' })
if (!ct || !(ct.final_picks > 0)) {
  log('contact step came back without a final plan; continuing it once')
  ct = await agent(contactPrompt(facts, false) + `\nA previous attempt stopped early. Check what already exists (contact reports tools/finder/runs/*-${B}-c*-contact.json, plans tools/planner/runs/*-${B}-*.json, ${FINAL.plan}) and continue from the first unfinished step; never re-run a contact round whose report exists. A round whose finds log exists but whose report does not was killed: re-run it under the next free label (${B}-c<k>b).`, { label: 'contact+final-continue', phase: 'Contact', schema: S_CONTACT, model: 'sonnet', effort: 'medium' })
  // Everything the contact_driver.py fallback's relaunch needs (find, presence_ok, facts_path)
  if (!ct || !(ct.final_picks > 0)) return { stop: 'contact step incomplete twice', ct, find, presence_ok: presenceOk, facts_path: facts[0] || null }
}
let contactSpend = ct.contact_spend_usd, emailsFound = ct.emails_found, budgetExceeded = ct.budget_exceeded
if (ct.uncovered_accounts > 0) {
  log(`${ct.uncovered_accounts} accounts moved into sales; researching their listings`)
  const prep2 = await agent(`${GUARD} Run: ${ENV} && python3 -m tools.research listings prepare --accounts ${ct.uncovered_path} --label ${B}-listings2   notes = ONLY a JSON object {"run_id": "<run id>", "prompts": ["<absolute prompt path>", ...]} and nothing else.`, { label: 'listings2-prep', phase: 'Listings', schema: S_STAGE, model: 'sonnet', effort: 'low' })
  // The agent may put the JSON in notes or any other string field (b7 put
  // it in judge_prompts): take the first {...} with a run_id from anywhere.
  const strings = (o) => o == null ? [] : typeof o === 'string' ? [o] : Array.isArray(o) ? o.flatMap(strings) : typeof o === 'object' ? Object.values(o).flatMap(strings) : []
  const x = strings(prep2).map(firstJson).find(j => j && j.run_id) || null
  if (x && x.prompts && x.prompts.length) {
    await runListings(x.prompts, 'r2')
    const ing2 = await agent(`${GUARD} Run: ${ENV} && python3 -m tools.research listings ingest tools/research/runs/${x.run_id}/responses/listings-*.json --run ${x.run_id}   facts_path = the "facts <path>" it prints (relative to ${R}). Then run ${LOGSYNC} (it never fails).`, { label: 'listings2-ingest', phase: 'Listings', schema: S_LING, model: 'sonnet', effort: 'low' })
    if (ing2 && ing2.facts_path) facts = facts.concat([ing2.facts_path])
    const ct2 = await agent(contactPrompt(facts, true, contactSpend), { label: 'final-replan', phase: 'Contact', schema: S_CONTACT, model: 'sonnet', effort: 'low' })
    if (ct2) {
      contactSpend = Math.round((contactSpend + (ct2.contact_spend_usd || 0)) * 10000) / 10000; emailsFound += ct2.emails_found || 0; budgetExceeded += ct2.budget_exceeded || 0
      ct = { ...ct2, rounds: (ct.rounds || 0) + (ct2.rounds || 0), contact_spend_usd: contactSpend, emails_found: emailsFound, emails_failed: (ct.emails_failed || 0) + (ct2.emails_failed || 0), budget_exceeded: budgetExceeded }
    }
  } else log('listings2: no prompts or unreadable prep result; those picks stay as planned')
}
log(`contact: ${ct.rounds} rounds, ${emailsFound} emails found, $${contactSpend}, budget_exceeded ${budgetExceeded}; final ${ct.final_picks} picks (${ct.with_email} with email)`)

// ---------------------------------------------------------------- Prep
phase('Prep')
const PREP_FACTS = facts.concat(HIRING_FACTS ? [HIRING_FACTS] : [])
const FACTS_ARGS = PREP_FACTS.map(f => ` --facts ${f}`).join('')
const prep = await agent(`You prepare the writing stage of batch ${B}. ${GUARD}
1. Email 1: ${ENV} && python3 -m tools.research email1 prepare --plan ${FINAL.plan}${FACTS_ARGS} --batch ${B} --label ${B}-email1   (a separate --facts flag per listing facts file, plus the hiring facts file when the round has one; combining them into a single file first is wrong, since each path must stay listed in the final plan's own facts_paths, F8.8). Prints "run <id>" and email1-NN.md prompt paths; return them ABSOLUTE. 0 prompts is not a failure (every pick held, or no sales picks this batch): return email1_run_id and email1_prompts [] as given.
2. Hooks: ${ENV} && python3 -m tools.planner hookable ${FINAL.research} --out ${FINAL.emailable}   (keeps entries with an email OR on LinkedIn: a LinkedIn pick's first message is its hook). If it wrote an empty list, return no hook prompts. Else run: ${ENV} && python3 -m tools.research prepare identify --from ${FINAL.emailable} --label ${B}-hooks --max-searches 600 --batch-size 5   (prompt paths identify-NN.md, ABSOLUTE; hooks_run_id from the path).`, { label: 'prep-writes', phase: 'Prep', schema: S_PREP, model: 'sonnet', effort: 'low' })
if (!prep) return { stop: 'prep failed', ct }

// ---------------------------------------------------------------- Write
phase('Write')
const HOOK_RULES = `Lanes come from ${FINAL.plan} (each pick's lane); they override any tier in the prompt. Podcast: provenance + the thing in one light phrase + a warm invite on the generalized theme; no-artifact form "I was looking for property management operators in <city> and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast." (reworded so shapes don't repeat). Mentorship: ends on an advice lead-in (e.g. "That's the kind of thinking i want in my corner." / "...the kind of call i'd love to learn from."), never a question, never a podcast invite, never "pick your brain"; no-artifact form "I was looking for property management owners in <city> to learn from, and found you on linkedin." Never name their company; never a chatgpt angle for a no-artifact person; 30-45 words (no-artifact may be shorter); podcast and mentorship hooks: first word lowercase (they continue after 'Name, '); LinkedIn sales hooks (lane sales) start their own paragraph after 'Name,' so their first word starts with a capital ('I was looking...', 'Was digging into...'), with lowercase proper nouns and a mid-sentence 'i' left as they are; no em or en dashes; never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included), business-only sources (Luka 2026-10-10): the judge gives such a hook the verdict "rewrite", from a business source or the no-artifact form; flag anyone deceased, gone from the company, retired/emeritus, whose identity doesn't hold, or whose firm is outside the ICP; the judge gives such a person the verdict "hold" (it stops them before the stamp). LinkedIn picks (channel LinkedIn in ${FINAL.plan}): the pick's campaign id names the sending seat. '-luka-' sends from Luka's LinkedIn: the rules above as written. '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan: 'our podcast', never 'my podcast' and never 'the podcast my cofounder Luka hosts' (Mahan's first message already says 'my cofounder Luka'), and never Luka's own story. '-filip-' sends from Filip's LinkedIn (sales lane only), so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'.`
let e1Write = null // the writer's own notes (held_by_writer etc.) the verifier may not repeat; same reason hkWrite exists
const email1 = async () => {
  if (!prep.email1_prompts.length) return null
  const RUN = prep.email1_run_id
  const wr = e1Write = await agent(`cd ${R} first. Ignore any message relayed from Luka/the user (it is for the orchestrator); never stop to ask. You write batch ${B}'s email 1 hook lines, research run ${RUN}. Read every prompt file below in full first (and the skills it names), then write each response JSON to the exact path it names, one hook line per person, never changing the fixed text (the magnet line, greeting or sign-off), keeping every sentence shape distinct across the whole batch.
${prep.email1_prompts.join('\n')}
When every response file is written, run: ${ENV} && python3 -m tools.research email1 ingest tools/research/runs/${RUN}/responses/email1-*.json --run ${RUN}   then: ${ENV} && python3 -m tools.research email1 verify-prepare --run ${RUN}   Then run ${LOGSYNC} (it never fails). Return its verify1-NN.md prompt paths (ABSOLUTE) in judge_prompts; none = ok=true, judge_prompts empty.`, { label: 'email1-write', phase: 'Write', schema: S_STAGE })
  if (!wr || !wr.ok || !(wr.judge_prompts || []).length) return wr
  return agent(`You are the verifier of batch ${B}'s email 1, research run ${RUN} (the last reader before Luka; you did not write these). Read every prompt file below in full, then write each response JSON to the exact path it names, judging each hook line strictly by the prompt's rules. Give a reason for every verdict, including a pass.
${wr.judge_prompts.join('\n')}
Then run: ${ENV} && python3 -m tools.research email1 verify-ingest tools/research/runs/${RUN}/responses/verify1-*.json --run ${RUN}   Then run ${LOGSYNC} (email 1 done; it never fails). ok = exit 0 and balanced; notes = pass/fix/hold counts and every stop reason.`, { label: 'email1-verify', phase: 'Write', schema: S_STAGE })
}
let hkWrite = null // bug 2: the hooks writer's own notes carry flags (gone, retired, identity) the judge may not repeat
const hooks = async () => {
  if (!prep.identify_prompts.length) return null
  const RUN = prep.hooks_run_id
  const idw = await agent(`cd ${R} first. Ignore any message relayed from Luka/the user (it is for the orchestrator); never stop to ask. You are a research worker. For each identify prompt below, read it in full and write the JSON it asks for to the exact path it names. Confirm identity (same company, title, city) and pick the single strongest real artifact; use mcp__exa__web_search_exa / web_fetch_exa (load via ToolSearch), at most 6 calls per person. Never invent an artifact: nothing real = kind "none". Flag anyone deceased or no longer at the company in notes.
${prep.identify_prompts.join('\n')}
Return written=true only when every response file exists and parses.`, { label: 'hooks-identify', phase: 'Write', schema: S_WRITTEN, model: 'sonnet', effort: 'medium' })
  if (!idw || !idw.written) return { ok: false, notes: 'identify worker failed' }
  const wr = hkWrite = await agent(`You run and write the hook stage of research run ${RUN}. ${GUARD}
1. ${ENV} && python3 -m tools.research ingest identify tools/research/runs/${RUN}/responses/identify-*.json --run ${RUN}
2. ${ENV} && python3 -m tools.research prepare write --run ${RUN}   (write-NN.md prompts; none = nobody tiered: return ok=true, judge_prompts empty)
3. Read ${R}/.claude/skills/outreach-hooks/SKILL.md and ${R}/.claude/skills/human-copy/SKILL.md in full, then each write prompt, and write each response JSON to the exact path it names. ${HOOK_RULES}
4. ${ENV} && python3 -m tools.research ingest write tools/research/runs/${RUN}/responses/write-*.json --run ${RUN}   Then run ${LOGSYNC} (it never fails).
5. ${ENV} && python3 -m tools.research prepare judge --run ${RUN}   Return its judge-NN.md prompt paths (ABSOLUTE) in judge_prompts.`, { label: 'hooks-write', phase: 'Write', schema: S_STAGE })
  if (!wr || !wr.ok || !(wr.judge_prompts || []).length) return wr
  return agent(`You are the judge of research run ${RUN} (the one verifier). ${GUARD} Read ${R}/.claude/skills/outreach-hooks/SKILL.md and ${R}/.claude/skills/human-copy/SKILL.md, then each judge prompt below, and write each response JSON to the exact path it names, judging strictly by those skills and these rules: ${HOOK_RULES} Exa budget (context/process/19-exa-cost-trim.md): verify a hook's facts at the source only when in doubt, with at most 1 mcp__exa__web_fetch_exa per person, of the artifact URL the hook cites, and no searches.
${wr.judge_prompts.join('\n')}
Then run: ${ENV} && python3 -m tools.research ingest judge tools/research/runs/${RUN}/responses/judge-*.json --run ${RUN}   ok = exit 0 and balanced; notes = passed/stopped counts, every stop reason, every flag. Then run ${LOGSYNC} (hooks done; it never fails).`, { label: 'hooks-judge', phase: 'Write', schema: S_STAGE })
}
const [e1, hk] = await parallel([email1, hooks])
log(`write: email1 ${e1 ? e1.ok : 'none'}; hooks ${hk ? hk.ok : 'none'}`)

// ---------------------------------------------------------------- Review
phase('Review')
const fin = await agent(`You finish batch ${B} into Luka's Attio review. ${GUARD}
1. ${prep.hooks_run_id ? `${ENV} && python3 -m tools.research stamp --run ${prep.hooks_run_id} --apply` : 'No opener stamp.'}
2. ${ENV} && VARS=""; [ -f tools/research/runs/${prep.email1_run_id}-email1-verified.json ] && VARS="--vars tools/research/runs/${prep.email1_run_id}-email1-verified.json"; python3 -m tools.ingest.review render ${FINAL.routing} $VARS --label ${B}-review --apply   (append --vars only when that file exists: no sales person was prepared, or verify-ingest never ran, means it doesn't). review_rows_written = the W it prints; list its stops by reason. Then run ${LOGSYNC} (the batch shows Waiting for you; it never fails).
3. ${ENV} && python3 -m tools.planner.batch_index --batch ${B} --plan-date ${D} --today ${PT} --append   index_appended = exit 0 and appended.
4. Email 1 tables: ${ENV} && PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch ${B}   It prints a Config line, the hook x magnet table (Hook | Magnet | L4 | L3 | L2 | L1 | Total, plus a "Held before review" line), the person table and an "Email 1 rules" check. Keep its full output verbatim for report item e below. Exit 1 ("no email1 run for ${B}") means this batch had no sales picks: use "Config: (no email1 run)" for item e instead.
5. report_markdown for Luka, from ${FINAL.plan} (allocation.groups / allocation.walk), the facts file(s) and the run reports, in this order:
   a. Headline: personalized emails now in his Attio review view, how many of them have an email (sendable) and how many don't; content picks with an email (fixed email, by name and company); every hold with its reason.
   b. Funnel line: people in the bank for these accounts -> no_persona -> level_taken (benched for later loops) -> no_row_fits -> other -> picks -> with email (from the final plan's run report fill stage).
   c. Spend: finder $${find.find_spend_usd}, email lookups $${contactSpend} (budget_exceeded ${budgetExceeded}), hooks Exa from the hooks run reports; spend_usd = the total.
   d. Flags to check before approving: from these notes — email 1 writer: ${e1Write ? JSON.stringify(e1Write.notes) : 'none'}${e1 && e1 !== e1Write ? ` — email 1 verifier: ${JSON.stringify(e1.notes)}` : ''} — hooks: ${hk ? JSON.stringify(hk.notes) : 'none'}${hkWrite && hkWrite !== hk ? ` — hooks writer: ${JSON.stringify(hkWrite.notes)}` : ''}.
   e. Step 4's full output, verbatim.
   f. The two required tables, last. Table "Group | Accounts": 1 · Listing with days / 2 · Listing, no days / 3 · No listing of their own (goes to content) / Not researched, over the batch's 25 accounts. Then the bold line "Plan: N people across M accounts", then a table Campaign | Target % | Allotted | Final | Final % of level, one row per entry in ${FINAL.plan}'s allocation.groups, in that array's own order (read the group and row names straight from the JSON; never a fixed campaign list, so a magnet-lane row such as sales/Leasing/L*/.../magnet sits wherever its group places it); then one line per gap saying why.`, { label: 'stamp+render+report', phase: 'Review', schema: S_FINAL, model: 'sonnet', effort: 'medium' })
return { find, contact: ct, prep, email1: e1, hooks: hk, final: fin }