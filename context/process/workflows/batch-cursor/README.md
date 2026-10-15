## v3 round (one cloud agent, 4 batches) — read this first if you're running a round

`round.py` runs a whole round (4 batches) inside ONE Cursor cloud agent, instead of one
agent per batch (below). Start with `DESIGN-v3.md` for the why, then:
- the Cursor agent follows `AGENT-round.md`
- what Luka pastes to Grok Bot is `prompt-for-grok-round.md`
- dispatch needs Grok's one approval line, `Luka approved round <L>, batches b1,b2,b4: "<his
  words>"`, and `--batches` with exactly that list; anything else is REFUSED
- a lost VM is relaunched only when Cursor shows the agent terminated; `round.py init` then
  needs `--takeover` while the old VM was active in the last 30 minutes
- **two systems, one round at a time:** the Claude Code system (`batch-runbook.md`,
  `box-batch-prompt.md`, `workflows/batch/`) runs on the same tools and the same accounts.
  Never launch while the planner sheet's Batches tab shows a round open on either system
  (`prompt-for-grok-round.md` §1), and never dispatch while the other system is dispatching
- writeback and the LinkedIn batch (batch 1) both run on the Cursor VM in v3 (`AGENT-round.md`)

**Everything below this point is the v1 single-batch design: SUPERSEDED, never use it for a
round.** v1 had each batch pick its own accounts (the 10-13 duplicate picks). Kept for
history; its setup notes are corrected where they would mislead.

---

# Batch on Cursor cloud agents with Grok (EXPERIMENTAL, 2026-10-13)

One 25-account batch, from fresh accounts to Luka's Attio review, run by a **Cursor cloud
agent on a Grok model**, launched and watched by Grok Bot. Production is unchanged:
`context/process/box-batch-prompt.md`, `batch-runbook.md` and `workflows/batch/` (Claude
Code on Grok's box). Nothing here is used by them.

## Why (Luka, 2026-10-13)

The 10-12 round ran Grok Bot → Claude Code on Grok's box. It took about 9 hours for 4
batches, against about 3 h 10 on 10-09. The causes:

- **The box slept.** It sleeps a few minutes after the Bot stops working, and background
  processes don't keep it awake (Cursor staff, forum thread 174272).
- **Lookup rounds were killed.** Claude Code's agents returned while email-lookup rounds were
  still running, and the rounds died. This hit 5 of 7 batches.
- **Grok relays added confusion.** Grok answered from memory and approved too fast.

A Cursor cloud agent runs on Cursor's own VM, so Grok's box can sleep. Grok Bot launches and
watches cloud agents natively, and Grok 4.7 is billed from the Cursor plan's included pool.

## What the research found (sources, 2026-10-13)

| Topic | Finding | Source |
|---|---|---|
| Billing | Cloud agents, CLI and SDK all draw from the plan's pools. Grok 4.7 / 4.6 / 4.5 and Composer use the "Cursor Models" pool ($2/$6 per M tokens, Fast $4/$12). Third-party models (Claude, GPT) use "Other Models". Overflow happens only if on-demand is on. | cursor.com/docs/models; cursor.com/help/models-and-usage/usage-limits |
| Hidden spend | Subagents can run third-party models, billed to Other Models, even when the parent agent is on Grok. | cursor.com/docs/subagents.md#parent-model-and-usage-pools |
| The X Subscription | Launched 2026-10-12: Grok, Grok Bot and Cursor share one weekly pool. Existing plans stay as they are until you switch. | x.ai/news/x-subscription |
| Orchestration | Subagents live in `.cursor/agents/*.md` (`.claude/agents` also loads) and run in parallel, two levels deep. There is **no equivalent of Claude Code's Workflow tool**. | cursor.com/docs/subagents.md |
| Skills / rules | Cursor loads `.claude/skills`, AGENTS.md and `.cursor/rules`. | cursor.com/docs/skills.md |
| Long commands | A foreground command is waited on for about 30 s unless `block_until_ms` is set. The VM stays up while the agent is ACTIVE. VMs have been lost mid-run: only pushed git state survives. | forum.cursor.com/t/172103, /t/166123, /t/164007 |
| Git | Pushes to a `cursor/...` branch by default. With `workOnCurrentBranch` it pushes to `startingRef`, which can be main. | cursor.com/docs/cloud-agent/api/endpoints.md |
| Secrets | Dashboard Secrets (environment variable type). API `envVars` is in beta. | cursor.com/docs/cloud-agent/setup |
| Grok Bot | Bots can create cloud agents, read their transcripts, queue follow-ups and interrupt. The agents bill to the user's Cursor plan. | x.ai/bot/guides/grok-bot-for-engineering |
| Quality risk | Grok 4.7 scores 37.6% on Terminal-Bench 4.0 against Opus 5.5's 66.4% (vendor-reported). | respan.ai/articles/grok-4.7-vs-opus-5.5 |

## Design: code does the fixed steps, Grok does the judgment

`batch.py` runs the fixed steps in six stages:
- `prepare`: completion sweep, pick, find, bank, plan, listings prepare
- `contact`: listings ingest, the email-lookup rounds, freeze the plan, the last round, coverage
- `contact2`: only when uncovered accounts need a second listings round
- `hooks-write`
- `hooks-judge`
- `finish`: stamp and render to Attio review, batch-index row

Each stage is idempotent, records its state, and **commits and pushes this batch's run
files** when it ends. That gives a log on GitHub, and a lost VM loses nothing that was pushed.

The cloud agent (`AGENT.md`) loops `go <stage>` → `wait`. Between stages it does the
judgment tasks through the five subagents in `.cursor/agents/batch-*.md`:
- listings research
- openers
- hook research (identify)
- hook writing
- the judge

It also writes the report. The subagents' rules are copied from `batch-to-review-v5.js`.

What this fixes:
- The lookup rounds run in code, not in an agent's turn, so nothing can abandon them.
- A round lost with the VM is adopted from its report if it wrote one, otherwise re-run under
  the same label. The same label reuses the lookups already paid for.
- `pick` runs `--apply` once, with no dry run, which used to burn the pre-check label.

## Code changes (all new files; no production file touched)

| File | What |
|---|---|
| `batch.py` | The stage runner: `check`, `init`, `go`, `wait`, `run`, `status`, `commit`, `snapshot-sheet` |
| `test_batch.py` | Offline tests: a simulated contact stage (round order, $2 budget, resume after a VM loss mid-round or between round and re-plan), which files get committed, and the prepare exit rules |
| `gsheets_replay.py` | A read-only stand-in for `~/bin/gsheets`. It serves a sheet snapshot (the 3 ranges the planner reads), so the cloud VM needs no crm@ Google login, and it refuses writes |
| `exa_cli.py` | Exa search / fetch from the terminal, for when the Exa MCP isn't configured |
| `AGENT.md` | The cloud agent's procedure, rules, tasks, report format and the approved-dispatch steps |
| `.cursor/agents/batch-*.md` | The 5 judgment subagents, `model: inherit` (stays on the parent's Grok) |

## One-time setup (Luka, about 15 minutes)

1. **Cursor plan and spend:** at cursor.com/dashboard/spending:
   - check which plan you're on (old Pro/Ultra pools or The X Subscription)
   - set on-demand to **$0**, so nothing bills past the included pool
2. **Cloud agent default model:** Grok 4.7, at cursor.com/agents → settings.
3. **Secrets:** at cursor.com/agents → Secrets, type "environment variable": the 15 names
   listed at the end of `prompt-for-grok-round.md` (Attio, Apify, OpenRouter, the five email
   finders, Exa, Smartlead, `GSHEETS_*`, `ENGINE_*`). `SENDING_PROVIDER` and
   `OPENROUTER_MODEL` are settings, not secrets: `batch.py` defaults them (as Secrets they
   blocked commits on 10-13).
4. **GitHub:** Cursor already has access to Nairon-AI/gtm-hub (it opened PR #3). The agent
   must be allowed to push to `main`. `batch.py check` tests this.
5. **Exa MCP is optional:** `exa_cli.py` covers it.

## Before each run

- The box's earlier batches must be on GitHub (their cohort and finder accounts files), so
  `pick.py` skips those accounts.
- Take a sheet snapshot where the real gsheets helper works, and push it:
  `batch.py snapshot-sheet --out tools/planner/runs/<date>-<label>-sheet-snapshot.json --month 'Oct 2026'`.

## What v1 couldn't do (2026-10-13; v3 does the first two)

- **Writeback** needed the crm@ login, so it ran on the box or the laptop. v3: the agent runs
  it with the `GSHEETS_*` oauth helper.
- **LinkedIn** was off (no engine keys in the cloud). v3: on, in batch 1, with `ENGINE_*`.
- **One batch per agent:** the plan files are shared within a checkout. v3 runs 4 batches in
  one agent under the plan lock.

## How we judge the experiment (against 10-09 and 10-12)

| | Pass mark |
|---|---|
| Time from launch to Attio review | ≤ 2.5 h |
| Manual saves (anyone fixing a stuck step) | 0 |
| Quality bars | same as the box prompt §3: picks ≥ 48, verified ≥ 38, drafts ≥ 20, spend ≤ $4.50 |
| Copy quality | Luka's read of the drafts, side by side with b25 |
| Cost | Cursor usage page shows Grok pool only, $0 on-demand |
