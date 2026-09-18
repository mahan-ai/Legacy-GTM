export const meta = {
  name: 'wave-linkedin-engine-4f',
  description: 'Build the work packages passed in args.specs (from context/process/wp-specs.json), each through Opus design → Sonnet implement → Sonnet tests → Opus two-lens review with Sonnet refuters → Sonnet fix → Opus gate, at most three rounds',
  phases: [
    { title: 'Design' }, { title: 'Implement' }, { title: 'Test' }, { title: 'Review' }, { title: 'Gate' },
  ],
}
const args = {"repo": "/Users/lukaeric/.superset/projects/gtm-hub", "date": "2026-09-18", "common_reads": ["context/process/README.md", "context/process/decisions.md", "context/process/12-linkedin-engine-prd.md", "context/process/review/linkedin-engine-review-findings-2026-09-17.json", "context/process/review/linkedin-engine-review-round-2-findings-2026-09-17.json", "context/process/loop-ledger.md", "tools/CLAUDE.md", "tools/linkedin/CLAUDE.md", "tools/linkedin/convex/_generated/ai/guidelines.md"], "specs": [{"wp": "WPU4f", "title": "Send-path follow-up: record writes its ledger row, reconcile picks up indeterminate rows, detection schedules the Attio mirror", "process_files": ["context/process/12-linkedin-engine-prd.md", "context/process/decisions.md", "tools/linkedin/convex/_generated/ai/guidelines.md", "tools/CLAUDE.md", "tools/linkedin/convex/sendpath.test.ts", "tools/linkedin/convex/attio.ts"], "depends_on": ["WPU4", "WPU5", "WPU4i", "WPU8"], "scope": "Ground truth: decisions.md 2026-09-18 (wave 4a answers naming this package), PRD §5.5 (late evidence), §12 F3, tools/CLAUDE.md (the ledger law), reasons.ts (closed vocabularies per stage), and WPU4i's committed sendpath.test.ts (68de1c1): 11 scenarios, 4 green, 7 red, each red a filed finding. Fix the modules so the 7 reds turn green WITHOUT editing any assertion in sendpath.test.ts (fixture plumbing only). Root causes, from the WPU4i gate: (1) send.ts writeSendRun files sequence:reply_state_stale, sequence:suppression_stale and sequence:copy_invalid under the `send` stage, whose closed list does not carry them — file each stop under the stage whose closed list owns it (or add the reasons to the right list in reasons.ts, never both); (2) reconcile.selectAttempts selects only outbox `sending` rows and `reserved` action events, so a row send.record already moved to needs_human/indeterminate is never reconciled — also select rows with an unresolved attempt (activeAttemptState uncertain) and resolve them from the sent-invitations page: delivery evidence promotes and clears the lane, non-delivery evidence releases, no evidence leaves it held for a human, never a retry; (3) send.record writes no record-stage `runs` row — write one, balanced (arrived 1 = passed + stops), with the closed record:*/send:* reasons; (4) tick.writeSlotRun files outbox:seat_attempt_in_flight under stage `select` keyed by seat id — file it under the outbox/reserve stage keyed by the enrollment/outbox row, per the ledger law; (5) detect.ts schedules attio:mirrorEvent (WPU8's declared signature, attio.ts) on Accepted, Replied and Withdrawn transitions, idempotent on provider_event_id. Every changed module keeps its own suite green and gains a test per change; the whole project suite must be green at the end (no red left in sendpath.test.ts).", "files_allowed": ["tools/linkedin/convex/send.ts", "tools/linkedin/convex/send.test.ts", "tools/linkedin/convex/reconcile.ts", "tools/linkedin/convex/reconcile.test.ts", "tools/linkedin/convex/detect.ts", "tools/linkedin/convex/detect.test.ts", "tools/linkedin/convex/sendpath.test.ts", "tools/linkedin/convex/tick.ts", "tools/linkedin/convex/tick.test.ts", "tools/linkedin/convex/reasons.ts"], "acceptance": ["npx vitest run --config tools/linkedin/vitest.config.ts send", "npx vitest run --config tools/linkedin/vitest.config.ts reconcile", "npx vitest run --config tools/linkedin/vitest.config.ts detect", "npx vitest run --config tools/linkedin/vitest.config.ts tick", "npx vitest run --config tools/linkedin/vitest.config.ts sendpath", "cd /Users/lukaeric/.superset/projects/gtm-hub && npx vitest run --config tools/linkedin/vitest.config.ts", "cd /Users/lukaeric/.superset/projects/gtm-hub && npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json"], "constraints": ["No assertion in sendpath.test.ts is weakened; scenarios (d) and (f) pass on the fixed modules", "An ambiguous send is never retried automatically; the lane clears only on evidence (PRD F3)", "Every runs row balances: arrived = passed + stops.length; reasons come from the closed vocabularies in reasons.ts", "No network, no deployment; FakeUnipile only", "Follow tools/linkedin/convex/_generated/ai/guidelines.md"], "apply_allowed": false, "estimate_days": 1.0}]}
const R = args.repo
const reads = args.common_reads.map(f => `${R}/${f}`).join(', ')
const PLAN = { type: 'object', required: ['units', 'reasons', 'fixtures', 'risks'], properties: {
  units: { type: 'array', items: { type: 'object', required: ['name', 'files', 'instructions'], properties: { name: { type: 'string' }, files: { type: 'array', items: { type: 'string' } }, instructions: { type: 'string' } } } },
  reasons: { type: 'array', items: { type: 'string' } },
  fixtures: { type: 'array', items: { type: 'string' } },
  risks: { type: 'array', items: { type: 'string' } } } }
const UNIT = { type: 'object', required: ['unit', 'files_changed', 'summary', 'open_issues'], properties: { unit: { type: 'string' }, files_changed: { type: 'array', items: { type: 'string' } }, summary: { type: 'string' }, open_issues: { type: 'array', items: { type: 'string' } } } }
const TESTS = { type: 'object', required: ['commands_run', 'passed', 'failures'], properties: { commands_run: { type: 'array', items: { type: 'string' } }, passed: { type: 'boolean' }, failures: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } } }
const FINDINGS = { type: 'object', required: ['findings'], properties: { findings: { type: 'array', items: { type: 'object', required: ['title', 'file', 'severity', 'detail'], properties: { title: { type: 'string' }, file: { type: 'string' }, severity: { type: 'string' }, detail: { type: 'string' } } } } } }
const VERDICT = { type: 'object', required: ['refuted', 'reason'], properties: { refuted: { type: 'boolean' }, reason: { type: 'string' } } }
const GATE = { type: 'object', required: ['green', 'acceptance_results', 'failures', 'numbers'], properties: { green: { type: 'boolean' }, acceptance_results: { type: 'array', items: { type: 'string' } }, failures: { type: 'array', items: { type: 'string' } }, numbers: { type: 'string' } } }

const guard = (s) => `GUARDRAILS (non-negotiable): work only inside ${R}; touch only these files or directories: ${s.files_allowed.join(', ')}; never write to a session scratchpad or /tmp for anything that must survive; secrets come from ${R}/.env via "set -a && . ./.env && set +a" and are never printed; tests make no network calls; ${s.apply_allowed ? 'writes with --apply are approved for this package exactly as the scope says' : 'never pass --apply'}; never run git commit or git push, the orchestrator commits; constraints: ${s.constraints.join('; ')}. The ledger law from tools/CLAUDE.md and context/process/e2e-tests.md applies: arrived = passed + stopped, every stop with a reason from that tool's closed list, keep the row not the tally, persist a run report with tools/ingest/report.py. TypeScript under tools/linkedin/convex must follow tools/linkedin/convex/_generated/ai/guidelines.md (object-form functions, validators, indexes, no Node runtime unless the spec says so) and is tested with vitest + convex-test from the repo root; Python under tools/ingest and tools/linkedin stays Python 3.14 standard library only; Reuse tools/ingest/attio.py, tools/ingest/account_state.py and the Instantly client in tools/ingest/dispatch.py. Another package is being built in parallel in the same working tree: never touch files outside your allowed list even if they look related; when several units of your own package share a file, the design must give that file to exactly one unit. If something needs a decision only Luka can make, stop and write it in your result as an open issue; never guess.`

const design = (s) => agent(`You are the design check for ${s.wp}: ${s.title}. Today is ${args.date}.
Read first, in this order: ${reads}, then ${s.process_files.map(f => `${R}/${f}`).join(', ')}, then tools/ingest/ledger.py, tools/ingest/report.py, tools/ingest/reasons.py and the code the scope touches.
SCOPE: ${s.scope}
${guard(s)}
Produce a file-level plan: 2 to 4 units that touch DISJOINT files so they can run in parallel in the same working tree (one owner per file, no exceptions); each unit's instructions must be precise enough for another agent to implement without re-deriving the design, including the exact function signatures the units share; the closed reason vocabulary this package introduces; the fixture rows the tests must contain; and the risks. Do not write code.`, { label: `${s.wp}:design`, phase: 'Design', model: 'opus', effort: 'high', schema: PLAN })

const implement = (s, u, prior) => agent(`You are implementing unit "${u.name}" of ${s.wp}: ${s.title}. Today is ${args.date}.
Read first: ${reads}, then ${s.process_files.map(f => `${R}/${f}`).join(', ')}, then tools/ingest/ledger.py and tools/ingest/report.py.
UNIT FILES (you own these and only these): ${u.files.join(', ')}
UNIT INSTRUCTIONS: ${u.instructions}
PACKAGE SCOPE (for context): ${s.scope}
${prior ? `PREVIOUS GATE FAILURES TO FIX: ${prior}` : ''}
${guard(s)}
Match the existing code style in tools/ingest (docstrings that explain why, small functions, no dependencies). Run python3 -m py_compile on every file you touch.`, { label: `${s.wp}:impl:${u.name.slice(0, 20)}`, phase: 'Implement', model: 'sonnet', effort: 'high', schema: UNIT })

const test = (s, plan) => agent(`You are the test writer and runner for ${s.wp}: ${s.title}. Today is ${args.date}.
Read: ${reads}, then the files just changed for this package.
FIXTURES REQUIRED: ${plan.fixtures.join(' | ')}
REASON VOCABULARY: ${plan.reasons.join(', ')}
${guard(s)}
Write or extend the tests so every fixture row exists and each lands in exactly one bucket with the expected reason; then run: ${s.acceptance.map(c => `\`${c}\``).join(' ; ')}. Report exactly which passed and paste the failing output verbatim for any that failed. Do not weaken a test to make it pass.`, { label: `${s.wp}:test`, phase: 'Test', model: 'sonnet', effort: 'high', schema: TESTS })

const LENSES = [
  'correctness against the process file and decisions.md: does the code do what the design says, are the reasons closed and complete, does a stopped row keep its identity, are the account rules exact (4 per account, distinct slices, 7-day window, 14-day cooldown, catch-all one per account per cycle, live = TRUE only)',
  'the gotchas in tools/ingest/CLAUDE.md and the law in tools/CLAUDE.md: PUT vs PATCH on Attio, multiselect wholesale replace, Instantly delay semantics and bcc_list, dry-run default, no scratchpad, reports persisted, existing pre-flight checks untouched, no row counted twice across stages',
]
const review = (s, lens) => agent(`You are reviewing ${s.wp}: ${s.title} through one lens: ${lens}. Today is ${args.date}.
Read: ${reads}, ${s.process_files.map(f => `${R}/${f}`).join(', ')}, then run \`cd ${R} && git status --short && git diff -- ${s.files_allowed.join(' ')}\` and read the changed and new files for this package in full.
Report only real defects with file and line, severity high/medium/low, and the concrete failure. No style notes. At most 12 findings, the most important first.`, { label: `${s.wp}:review`, phase: 'Review', model: 'opus', effort: 'high', schema: FINDINGS })
const refute = (s, f) => agent(`Try to REFUTE this review finding against the actual code in ${R}: "${f.title}" in ${f.file}: ${f.detail}. Read the file and any test that covers it. Default to refuted=true if you cannot reproduce or demonstrate the defect concretely.`, { label: `${s.wp}:refute`, phase: 'Review', model: 'sonnet', effort: 'medium', schema: VERDICT })
const fix = (s, confirmed) => agent(`Fix these confirmed review findings in ${s.wp} (${s.title}) inside ${R}: ${JSON.stringify(confirmed).slice(0, 6000)}. ${guard(s)} Re-run the affected tests after fixing.`, { label: `${s.wp}:fix`, phase: 'Gate', model: 'sonnet', effort: 'high' })
const gate = (s) => agent(`You are the gate for ${s.wp}: ${s.title}. Run each acceptance command exactly and record its exit code and last lines: ${s.acceptance.map(c => `\`${c}\``).join(' ; ')}. Then check: every file changed for this package is inside the allowed list (${s.files_allowed.join(', ')}); a run report file exists where the scope requires one; no scratchpad paths are referenced; nothing was written with --apply; no git commit was made by an agent. green=true only if every acceptance command exits 0 (or as the command itself allows) and every check holds. numbers: the key measured numbers from the run (tests passed, rows balanced per stage, accounts picked, people filled, routed, benched by reason).`, { label: `${s.wp}:gate`, phase: 'Gate', model: 'opus', effort: 'high', schema: GATE })

async function buildWP(s) {
  const plan = await design(s)
  if (!plan) return { wp: s.wp, green: false, failures: ['design agent returned nothing'] }
  log(`${s.wp}: ${plan.units.length} units, ${plan.reasons.length} reasons, ${plan.fixtures.length} fixtures`)
  let prior = null, verdict = null
  for (let round = 0; round < 3; round++) {
    const built = await parallel(plan.units.map(u => () => implement(s, u, prior)))
    const t = await test(s, plan)
    const findings = (await parallel(LENSES.map(l => () => review(s, l)))).filter(Boolean).flatMap(r => r.findings).filter(f => f.severity !== 'low').slice(0, 16)
    const confirmed = (await parallel(findings.map(f => () => parallel([0, 1].map(() => () => refute(s, f))).then(v => v.filter(Boolean).filter(x => !x.refuted).length >= 2 ? f : null)))).filter(Boolean)
    if (confirmed.length) await fix(s, confirmed)
    verdict = await gate(s)
    log(`${s.wp} round ${round + 1}: tests ${t && t.passed ? 'pass' : 'FAIL'}, findings ${findings.length}, confirmed ${confirmed.length}, gate ${verdict && verdict.green ? 'GREEN' : 'red'}`)
    if (verdict && verdict.green) return { wp: s.wp, green: true, rounds: round + 1, numbers: verdict.numbers, units: built.filter(Boolean).map(b => b.unit), open_issues: built.filter(Boolean).flatMap(b => b.open_issues) }
    prior = ((verdict && verdict.failures) || []).concat(t && !t.passed ? t.failures : []).join(' | ')
  }
  return { wp: s.wp, green: false, rounds: 3, failures: (verdict && verdict.failures) || ['no verdict'], numbers: verdict && verdict.numbers }
}
const results = await parallel(args.specs.map(s => () => buildWP(s)))
return results.filter(Boolean)