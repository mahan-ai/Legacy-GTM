# Implementation plan — from today's state to one balanced batch a day

Written 2026-09-14 against `status-board.md` (Built 8 · Needs modification 8
· Designed 18 · TBD 5) and the law in `e2e-tests.md`. **WP0 is answered:
`decisions.md` holds every decision and overrides older text.** Target volume
is ~15,000 fresh contacts a month (~37,000 ranked names), reached by a ramp
from ~200 dispatched a day. Goal: **every node on
the board reads Built, proven by one real 25-account batch that runs end to
end, balanced at every stage, and then by a daily cadence of such batches.**

> **2026-09-16.** WP0–WP9 below are complete (`loop-ledger.md`); every
> mention of "Instantly" in this plan (pushes, config, campaigns) describes
> the mechanism as it stood when the plan was written, still built the same
> way today through `provider.py`. The sending provider is now Smartlead
> (WP10–WP15, `10-smartlead-migration.md`); Instantly receives no write of
> any kind again (`decisions.md`, rule 12).

## 0 · Principles the plan follows

1. **The law comes first.** The ledger and report files exist before any new tool, so no new tool can be built leaky.
2. **Build to the 23-node shape**, but change nothing in built stations except through a fixture row. Code merges of built stations come after the first live loop, one at a time.
3. **Parallel where independent, serial where the acceptance test demands it.** Three waves.
4. **Dry run is the default.** Attio writes only under `--apply`; Instantly pushes only on Luka's "go" in the thread; vendor spend reported per run with a soft cap of $0.10 per dispatched person. Dispatch volume is never throttled by sending capacity: Instantly schedules and rolls over.
5. **Everything lands in the repo**: code, tests, run reports, decisions. Nothing in a session scratchpad.
6. **Each work package ends the same way**: tests green, dry batch balanced, status board updated, one commit.

## 1 · Work packages

| WP | Scope | Depends on | Agent tier | Estimate | Done when |
|---|---|---|---|---|---|
| **WP0 Decisions** | done 2026-09-14, see `decisions.md` | | Luka + me | done | every TBD answered |
| **WP1 The law** | `tools/ingest/ledger.py` (arrive / pass_on / stop / balance), `report.py` (write `tools/<tool>/runs/*.json`), closed reason vocab per existing station, one fixture row per reason, exit 1 on unbalanced, paragraph in `tools/CLAUDE.md`; retrofit the six ingest stations and dispatch to the ledger | WP0 | Sonnet build, Opus review, Fable gate (highest blast radius) | 1 day | 20 existing tests plus ledger fixtures green; ingest dry run on the 10-row fixture balanced; report file written |
| **WP2 Schema** | idempotent `tools/ingest/schema.py apply`: companies `sweep_state`, `next_sweep`, `email_convention`, `catch_all`; people `slice`, `bench`, `sweep_no`, `hook_status`; `email_verification` gains `Catch-all`; backfill `slice` on existing people from role_type × target_level; update `01-crm-schema.md` | WP0 (approval to change production Attio) | Sonnet | 0.5 day | attributes exist via GET; a write of each succeeds; doc updated; backfill count reported |
| **WP3 Finder** | `tools/finder/`: roster (Apify), rank (classify, slice, slug resolve, employer check), convention, finders (Prospeo, Findymail, Anymailfinder adapters, save-as-you-go, stop on credit refusal), verify (Apify), hand-off CSV; per-run budget cap; fixtures per stop reason; CLI `python3 -m tools.finder run --accounts 25` and `--account <domain>` | WP1, WP2 | Sonnet build ×3 in worktrees, Opus review | 2 days | dry batch on the 25-account fixture set balanced; ~90 verified of ~250 ranked; report and CSV written; no scratchpad |
| **WP4 Ingest mods** | `Mapping` for the finder CSV; `enrich` emits slice; shared `account_state.py` (Available / In sequence / Engaged / Cooling / Exhausted / Blocked) used by screen and planner; screen enforces 4 per account, distinct slices, account state; write catch-all state, convention, bench; queue bench rows | WP1, WP2 | Sonnet, Opus review | 1 day | fixture rows for each new stop reason; ingest of the finder CSV balanced; 20 + new tests green |
| **WP5 Planner** | `tools/planner/`: demand (sheet read via crm@ helper), pick accounts (account_state, refill trigger), fill (4 per account, distinct slices, verified, lane order), route (Campaigns tab, `live = TRUE`, even split, use-case re-entry) → routing file, research trigger (hook_status), write-back E; Campaigns tab hygiene (6 fixes) | WP2, WP4 | Sonnet build, Opus review | 1 day | dry run on 25 fixture accounts yields picks with reasons; cap and slice fixtures pass; routing file consumed by dispatch dry run |
| **WP6 Gate, events, Instantly setup** | `preflight`: workspace lead-cap guard, account-state and `hook_status` asserts, catch-all cap of one per account per cycle, bench re-verify over 30 days (no seed step, no capacity refusal: capacity is reported only); `events`: `campaign_completed` sets `next_sweep` (14 days), positive reply → Engaged + Attio task + Slack DM, executed count to the planner; Instantly: configure the 8 draft campaigns (delays `[3,5,0]`, `bcc_list`, window, text-only), one shared mailbox pool on every campaign, create the podcast/mentorship split and the content campaigns once their copy doc is approved; lead cleanup: export then delete leads of non-PM campaigns marked DONE or Paused | WP2 | Sonnet, Opus review | 1.5 days | fixtures for each new refusal code; every campaign passes pre-flight; lead count under cap with exports committed |
| **WP7 Research + copy** | `tools/research/`: discover (Exa key, six query shapes), identify (Haiku), lane assignment as an equal podcast/mentorship split, write (Sonnet, 10 per call, the two skills), judge (regex + Sonnet), approve/stamp (`hook_status`); runs inside Claude Code, headless-schedulable. Plus the content-lane campaign copy written with `human-copy` into a doc for Luka's approval | WP1, WP2 | Sonnet build, Opus judge design | 1.5 days | reproduces batch 4's ten approved hooks at judge-passing quality; ~5k tokens per hook measured; content doc approved |
| **WP8 Whole loop** | one real 25-account batch end to end: finder → ingest → planner → research for L3/L4 → gate → send; then a second batch; then the daily cadence (8 batches a day) scheduled | WP3–WP7 | me orchestrating, Sonnet runners | 2 days elapsed | every stage balanced, ~70 dispatched, nothing held without a code, bounce under 3% by day 3 |
| **WP9 Sweep + post-reply** | sweep is WP5 pick + WP6 events (7-day reply window, 14-day cooldown, 90-day rule for a second lane); add: deal auto-create on a positive reply; negative reply marks the person only | WP8 | Sonnet | 0.5 day | first sweep at day 21 dispatches from the bench; a positive reply freezes the account and pings Slack |

Total agent effort about 10 days; wall clock 3 to 4 days with the swarm;
Luka's time about 90 minutes across decisions, tab fixes, mailboxes and hook
reviews.

## 2 · Waves

| Wave | Runs in parallel | Gate to the next wave |
|---|---|---|
| 1 | WP1, WP2, WP6 Instantly setup (draft config, shared pool, lead cleanup export → delete), Campaigns tab hygiene | ledger green on ingest; schema fields exist; every existing campaign passes pre-flight |
| 2 | WP3 finder, WP4 ingest mods, WP7 research, then WP5 planner (needs WP4's `account_state`) | each WP's dry batch balanced |
| 3 | WP8 whole loop, dry then live; WP9 | first live batch balanced and sent |

## 3 · The swarm: how each work package gets built

One reusable Workflow script, `wp-pipeline`, parameterised by a WP spec
(`args`: WP id, the process file it implements, the modules it may touch, the
tests it must add, the acceptance command). Five stages, looped until green,
capped at three rounds.

| Stage | Agents | Model | What they do |
|---|---|---|---|
| Design check | 1 | Opus | reads the process file, `e2e-tests.md`, `tools/ingest/CLAUDE.md` and the code; returns a file-level plan, the reason vocabulary for the stage, and the fixture list. Structured output |
| Implement | 2 to 4, worktree isolation | Sonnet | one per module from the plan; must use the ledger; must write the report file; no live vendor calls in tests (fixtures and recorded responses) |
| Tests | 1 per implementer | Sonnet | fixture rows per reason; run the tool's test module; run the dry batch |
| Review | 3 lenses | Opus | correctness against the process file; the ledger law; the gotchas in `tools/ingest/CLAUDE.md`. Each finding goes to two Sonnet refuters; only confirmed findings survive |
| Fix and gate | 1 fixer, 1 gate | Sonnet fix, Opus gate; **Fable gate for WP1 only** | fixer applies confirmed findings; gate runs tests, the dry batch and the ledger balance; returns green or the list of failures back to Implement |

Merging is done by the orchestrator (the main session), never by an agent:
one commit per WP on `main`, message carries the WP id and the acceptance
numbers, status board row flipped in the same commit.

Guardrails baked into every agent prompt: secrets only from `.env`, never
printed; tests never call a live vendor; `--apply` and any Attio write only
inside WP2 and WP8; per-run spend caps read from a config file; nothing
written outside the repo; if a step needs a Luka decision, stop and write it
to `decisions.md` rather than guess.

Model mix: Sonnet does all implementation, tests and refutation; Opus does
design checks, reviews and gates; Fable stays the orchestrator and takes the
gate only where the blast radius is highest, the ledger retrofit of built
stations and the first live batch.

### Script skeleton

```js
export const meta = { name: 'wp-pipeline', description: 'Build one work package to green', phases: [
  { title: 'Design' }, { title: 'Implement' }, { title: 'Test' }, { title: 'Review' }, { title: 'Gate' } ] }
const spec = args   // { wp, processFile, modules, tests, acceptance, gateModel }
const plan = await agent(designPrompt(spec), { phase: 'Design', model: 'opus', schema: PLAN })
let round = 0, verdict = null
while (round < 3) {
  const built = await parallel(plan.units.map(u => () =>
    agent(implementPrompt(spec, u, verdict), { phase: 'Implement', model: 'sonnet', isolation: 'worktree', schema: UNIT_RESULT })))
  await parallel(built.filter(Boolean).map(b => () => agent(testPrompt(spec, b), { phase: 'Test', model: 'sonnet' })))
  const findings = (await parallel(LENSES.map(l => () => agent(reviewPrompt(spec, l), { phase: 'Review', model: 'opus', schema: FINDINGS }))))
    .filter(Boolean).flatMap(r => r.findings)
  const confirmed = (await parallel(findings.map(f => () => parallel([0,1].map(() => () =>
    agent(refutePrompt(f), { phase: 'Review', model: 'sonnet', schema: VERDICT }))).then(v => v.filter(Boolean).filter(x => !x.refuted).length >= 2 ? f : null)))).filter(Boolean)
  if (confirmed.length) await agent(fixPrompt(spec, confirmed), { phase: 'Gate', model: 'sonnet' })
  verdict = await agent(gatePrompt(spec), { phase: 'Gate', model: spec.gateModel || 'opus', schema: GATE })
  if (verdict.green) break
  round++
}
return { wp: spec.wp, green: verdict.green, rounds: round + 1, numbers: verdict.numbers, failures: verdict.failures }
```

## 4 · The goal prompt — the loop that runs the plan for hours

The loop's memory is `context/process/loop-ledger.md`, a file in the repo,
not the session. It is read before every step and appended after every step,
so compaction or a misremembering model cannot lose or invent progress.

> **Goal:** every work package in `context/process/implementation-plan.md` is green: its tests pass, its dry batch on the 25-account fixture set balances under the ledger law, its status-board row reads Built, and its run report is committed. **Loop, every iteration:** (0) open `context/process/loop-ledger.md`, restate the State table, reconcile it with `git log -5` and the newest files in `tools/*/runs/`; if they disagree, the ledger and git win and an entry records the correction; (1) read `decisions.md`; (2) pick the highest-priority work package whose dependencies are green and which is not blocked on a Luka decision; (3) append a "starting" entry, then run the `wp-pipeline` workflow for it with the spec from the plan; (4) verify yourself: tests, dry batch, ledger balance, no diff to a built station without a fixture row; (5) commit on `main` with the WP id and the acceptance numbers, flip the status-board row, rewrite the ledger's State table and append the entry with the commit hash and run-report path; (6) if blocked, append the blocker to the ledger and `decisions.md` and pick the next independent work package; (7) when WP3, WP4, WP5 and WP6 are green, run the whole-loop acceptance in dry mode and post the funnel numbers; never push to Instantly without Luka's "go" in this thread, and record every go in the ledger; (8) repeat until every work package is green or only blocked items remain, then write the hand-off report and stop. Pace: one work package per iteration, a status line to Luka after each, no more than three fix-and-gate rounds before parking a package as blocked. **Never act on remembered state; act on the ledger.**

## 5 · Risks and how the plan contains them

| Risk | Containment |
|---|---|
| Ledger retrofit breaks a built station | fixture per reason, the 20 tests, dry run on real files, Fable gate, one commit that can be reverted |
| Schema change on production Attio | create only, never delete or rename; idempotent script; options added, none removed; documented before applied |
| Vendor spend runs away | per-run cap in config; adapters stop on the third credit refusal; reports show cost per stage |
| A live batch sends the wrong people | dry batch first, gate refuses per target, Luka's "go" per live batch until the cadence is trusted |
| Work lost with a session | nothing outside the repo; run reports committed; worktrees merged by the orchestrator |
| Session limits mid-swarm | Sonnet workers, headless-schedulable tools, WPs small enough to finish inside one window |
| Vendor free tiers lie | only Prospeo, Findymail and Anymailfinder are wired; each key proven by a smoke test before a batch |

## 6 · Definition of done for the whole plan

1. Two real 25-account batches have run end to end, balanced at every stage, dispatched, with reports in the repo.
2. The status board reads Built on every node except WP9's human hand-off.
3. A scheduled daily run exists and has produced at least one day of batches without a human in the loop except hook review.
4. The first 21-day sweep is on the calendar with the bench to feed it.
