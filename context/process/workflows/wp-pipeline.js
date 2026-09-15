export const meta = {
  name: 'wp-pipeline',
  description: 'Build the work packages passed in args.specs (from context/process/wp-specs.json), each through Opus design → Sonnet implement → Sonnet tests → Opus two-lens review with Sonnet refuters → Sonnet fix → Opus gate, at most three rounds',
  phases: [
    { title: 'Design' }, { title: 'Implement' }, { title: 'Test' }, { title: 'Review' }, { title: 'Gate' },
  ],
}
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

const guard = (s) => `GUARDRAILS (non-negotiable): work only inside ${R}; touch only these files or directories: ${s.files_allowed.join(', ')}; never write to a session scratchpad or /tmp for anything that must survive; secrets come from ${R}/.env via "set -a && . ./.env && set +a" and are never printed; tests make no network calls; ${s.apply_allowed ? 'writes with --apply are approved for this package exactly as the scope says' : 'never pass --apply'}; never run git commit or git push, the orchestrator commits; constraints: ${s.constraints.join('; ')}. The ledger law from tools/CLAUDE.md and context/process/e2e-tests.md applies: arrived = passed + stopped, every stop with a reason from that tool's closed list, keep the row not the tally, persist a run report with tools/ingest/report.py. Python 3.14, standard library only. Reuse tools/ingest/attio.py, tools/ingest/account_state.py and the Instantly client in tools/ingest/dispatch.py. Another package is being built in parallel in the same working tree: never touch files outside your allowed list even if they look related; when several units of your own package share a file, the design must give that file to exactly one unit. If something needs a decision only Luka can make, stop and write it in your result as an open issue; never guess.`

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