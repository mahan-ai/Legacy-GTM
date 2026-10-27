# Sales hook x lead-magnet system, phase 1 (plumbing)

## GOAL
The dynamic sales email system runs end to end in production on TEST hooks and magnets. The Outreach Copy sheet exports to a validated YAML file in git and S3. Each sales pick gets a hook and magnet by an even split, filtered by fit and level. Subscription agents write and verify email 1, Luka approves it in Attio, and one dispatch sends the round to 4 new per-level Smartlead campaigns with per-lead email variables. The reply agent reads each magnet's Reply context: a yes gets an "on it" reply, the lead goes on Magnet needed, and the chase drafts the delivery. All of this is proven on Claude Code in dev, on Claude Code in prod, then on Grok in prod. Podcast, advice, content and LinkedIn are unchanged. Phase 2 (real hooks and magnets) is out of scope.

Done when ALL of these are true. Only a passing check flips a box, never your judgment or a worker's claim. Exact checks and evidence: `spec/done-statements.md`.
- [x] DS1 Safe base on origin/main (Step 0). Check: DS1 block. Independent.
- [ ] DS2 Code on main sha C; test_all 0 new failed vs the BASE-0 pin; guard mutants fail; no new API calls. Depends on 1.
- [x] DS3 Config FRESH on TEST rows only (H90-H93, magnets 90-91); Luka's cells changed 0; S3 matches; L4-L1 covered. Depends on 2.
- [ ] DS4 4 campaigns DRAFTED; legacy baseline; dev legs pass; cursor-oct23a cleared. Depends on 2.
- [ ] DS5 Deploys rehearsed in dev; both prod Lambdas on the dev-run main sha. Depends on 2 and 4.
- [ ] DS6 Stage 1: one dev Claude Code batch of 10; every Live pair verified and threaded; 0 prospect sends; archived. Depends on 3, 4 and 5.
- [ ] DS7 Stage 2a: prod Claude Code round of 10; one dispatch after Luka's approval; READBACK equal; campaigns ACTIVE. Depends on 6.
- [ ] DS8 Stage 2b: canary yes gets "on it" SENT; the alert card shows Hook and Magnet; Magnet needed; delivery Send refused, then sent; canaries cleaned. Depends on 7.
- [ ] DS9 Swap H90/H91 to H93/H92, FRESH; prod Grok round of 10 dispatched once as approved; hiring spend <= $0.05. Depends on 8.
- [ ] DS10 Go-live: Luka's final OK; HOLD banners kept; "Phase 1 live" recorded; digest FAIL 0. Depends on 9.

NOT your job (Luka reviews by eye): the wording and quality of the TEST copy and the rendered email 1s.

## PARALLELISM
- **You are the ORCHESTRATOR; you never write feature code yourself.** Every build item runs inside a dynamic Workflow, one per wave, exactly as `WAVES.md` describes. Load the `workflow-authoring` skill at kickoff. Wave plan and file ownership: CONTEXT.md §7.2 and §7.4. Up to 6 workers per wave, each in its own worktree and branch, and no file shared inside a wave.
- **Inside each wave workflow:**
  - a worker builds the item;
  - a FRESH verifier agent that did not write the code re-runs the checks and tries to refute them;
  - a failed item gets one fix retry and is verified again by another fresh agent.
- **Workers and verifiers never flip boxes, never write the ledger, never merge, and never touch a live system.**
- **You own merges and live work:**
  - merge only items that passed, one at a time in CONTEXT.md §7.3 order, with `test_all --fast` after each merge, pasted;
  - every live-system step and one-way door (BOUNDARIES);
  - the e2e stages, which you run in order yourself (you may fan out read-only verification of many independent checks with a small workflow);
  - every pasted proof.
- **Ordered items wait until their dependencies are VERIFIED done.** A failed item goes back to the pool with its notes and doesn't block the wave. A merge conflict resolves toward the already-verified item.

## EVIDENCE
Every progress claim needs the exact command, its trimmed output and the VERIFY block, pasted into the conversation. Add one line to `LEDGER.md`: item, outcome, evidence ref, and for a failure, WHY. Keep copies under `evidence/<item>/`, but the conversation is the record: the evaluator cannot read files or follow links. Every turn ends with `bash loops/sales-hook-magnet/digest.sh` pasted once it exists. A claim without an artifact is a broken loop.

## IF BLOCKED
At a Luka door (spec/done-statements.md "Luka doors") or when stuck, write `## BLOCKED: waiting on Luka for D<n>` to LEDGER.md. Include what was tried and why each attempt failed, your best theory, and the ONE thing you need from Luka (the exact line he should say), what is done and what runs next. Post the same in the conversation and stop working. For a vendor clock, write `## WAITING: <system> until <UTC>` with how you computed the time and what resumes.

## BOUNDARIES
- **Never touch:**
  - Luka's sheet rows (H1-H8, magnets 1-24) or the matrix ticks he set.
  - Podcast, advice, content or LinkedIn copy and paths, and the Convex code.
  - The paused legacy sales campaigns, except the F14.8 probe's resume rule.
  - `assets.json` beyond what the PRD allows. Never unsubscribe anyone. Never delete sheet rows, Attio records or lists.
  - No new API model calls in prospecting. No new paid API without Luka.
- **Never without Luka (BLOCKED):**
  - D8 (the magnet rows Live, the legacy rows Archived).
  - D9 (his launch line for each round).
  - D10 (his dispatch approval).
  - Any dispatch to real prospects.
  - Lifting the HOLD (it stays after go-live).
  - The final go-live OK.
- **Loop may do alone:**
  - Dev deploys.
  - DRAFT campaigns, and activating the 4 new prod campaigns after READBACK and his first approved dispatch.
  - Add-only Attio fields and lists.
  - Prod deploys of both Lambdas from a clean origin/main sha that already ran in dev (`deploy-clean.sh`, rollback zips first).
  - Merging to main and pushing after each verified item.
  - The TEST rows: create, flip Live, export, swap.
  - Test-day P. Canaries under "Nairon E2E Canary".
- **Work happens in:** worktrees off origin/main. Rounds run from `../gtm-hub-live` (CONTEXT.md §5). Never the shared laptop checkout: it is 689 commits behind and holds other sessions' uncommitted work.
