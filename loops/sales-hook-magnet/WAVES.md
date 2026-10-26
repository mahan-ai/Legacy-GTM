# WAVES: how every build wave runs (dynamic workflow per wave)

The main session is the ORCHESTRATOR. It never writes feature code. Every implementation item runs inside a Workflow script (load the `workflow-authoring` skill once at kickoff). The orchestrator plans each wave, launches its workflow, reads the results, merges verified work, runs the live steps (the one-way doors, see LOOP.md BOUNDARIES), and pastes evidence.

## The loop of one wave
1. **Launch.** The orchestrator launches `WAVE_SCRIPT` below with `args.items`, one item per worker in CONTEXT.md §7.2. Each item has a W-id, a worktree, a branch, its owned files (§7.4), its deliverables, its features and its verify commands.
2. **Build.** Inside the workflow, every item runs through `pipeline()`: no barrier, so a fast item doesn't wait for a slow one.
   - **Build:** one worker agent per item, working only in its own pre-created worktree and branch.
   - **Verify:** a FRESH agent that did not write the code checks out the branch, runs the item's verify commands, tries to refute the claims, and returns pass/fail with the exact output.
   - **Fix:** a failed item goes back to a builder once, with the verifier's findings, and is verified again by another fresh agent.
3. **Merge.** The orchestrator reads the returned verdicts. It merges only items with `pass` into `sales-magnet`, one at a time in the CONTEXT.md §7.3 order. It runs `python3 -m tools.test_all --fast` after each merge, pastes the output, and writes the LEDGER line. A failed item goes back to the next wave's pool with its notes; it never blocks the wave.
4. **Promote.** After wave 3, the orchestrator runs the full `test_all` plus `test_sales_chain`, merges `sales-magnet` into main (sha C), and pushes.
5. **Verify live stages.** For the live stages (Step 1 setup, stages 1-3), the orchestrator runs each step itself, in order. Where a stage has many independent checks (READBACK per lead, thread reads, digest lines), it may fan them out with a small read-only verify workflow. Every write to a live system stays with the orchestrator.

Models: W4 and W6 (the send path and the reply turn) build on `opus`; the others may build on `sonnet`. Verifiers always run on `opus`.

## WAVE_SCRIPT (pass items via `args`; iterate by editing the persisted script)

```js
export const meta = {
  name: 'shm-wave',
  description: 'sales-hook-magnet: build one wave, one worker per item in its own worktree, fresh adversarial verifier per item, one fix retry',
  phases: [{ title: 'Build' }, { title: 'Verify' }, { title: 'Fix' }],
}
const REPO = '/Users/lukaeric/.superset/projects'
const RULES = `Read loops/sales-hook-magnet/CONTEXT.md §3 (contracts) and §7.5 (worker brief) in your worktree first. Build only your deliverables, edit only your owned files, stub other workers' modules by contract. Never --apply, never touch a live system (Smartlead, Attio, Sheets, S3, Lambda, Slack), never git add -A, never print .env values, never merge. Commit only owned paths with the trailer 'Loop: sales-hook-magnet' and push your branch (git push origin HEAD:<branch>). Shell commands under 60 seconds each.`
const BUILT = { type: 'object', properties: {
  commit: { type: 'string' }, deliverables_done: { type: 'array', items: { type: 'string' } },
  evidence: { type: 'string', description: 'each verify command and its exact trimmed output' },
  claude_md_lines: { type: 'string' }, problems: { type: 'string' } },
  required: ['commit', 'deliverables_done', 'evidence', 'claude_md_lines', 'problems'] }
const VERDICT = { type: 'object', properties: {
  pass: { type: 'boolean' }, ran: { type: 'string', description: 'commands run and exact output' },
  findings: { type: 'array', items: { type: 'string' } } }, required: ['pass', 'ran', 'findings'] }
const build = (it, extra = '') => agent(
  `You are worker ${it.w}. Worktree: ${REPO}/${it.worktree.replace('../','')} on branch ${it.branch}. cd there first.\nDeliverables: ${it.deliverables}\nFeatures: ${it.features}\nOwned files: ${it.owned.join(', ')}\nVerify commands: ${it.checks}\n${RULES}\n${extra}`,
  { label: `build:${it.w}`, phase: 'Build', model: it.model || 'sonnet', schema: BUILT })
const verify = (it, b) => agent(
  `You are a fresh adversarial verifier for ${it.w}; you did not write this code. In a NEW scratch worktree of branch ${it.branch} at commit ${b.commit} (git worktree add), run: ${it.checks}. Also check that only owned files changed (${it.owned.join(', ')}), that the CONTEXT.md §3 contracts are followed, and that the tests really test the claim (try one mutation of a guard; the named test must fail). Default pass=false if anything can't be reproduced. Remove your scratch worktree when done. Report exact outputs.`,
  { label: `verify:${it.w}`, phase: 'Verify', model: 'opus', schema: VERDICT })
const results = await pipeline(args.items,
  it => build(it),
  (b, it) => b && verify(it, b).then(v => ({ it, b, v })),
  async (r) => {
    if (!r || r.v.pass) return r
    const b2 = await build(r.it, `A verifier FAILED your work. Fix exactly these findings, then re-run the verify commands:\n${r.v.findings.join('\n')}`)
    const v2 = b2 && await verify(r.it, b2)
    return { it: r.it, b: b2 || r.b, v: v2 || r.v, retried: true }
  })
return results.filter(Boolean).map(r => ({ w: r.it.w, pass: r.v.pass, commit: r.b.commit, retried: !!r.retried, findings: r.v.findings, verify_output: r.v.ran, claude_md_lines: r.b.claude_md_lines }))
```

## What the orchestrator pastes after each wave
- the table: W-id | pass/fail | commit | retried;
- for each merged item, the `test_all --fast` output after its merge;
- one LEDGER.md line per item, with WHY for every failure.
