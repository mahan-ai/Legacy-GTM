# Cursor round v3: a dynamic workflow inside ONE cloud agent (design, 2026-10-13)

Supersedes DESIGN-v2. Constraints from Luka (2026-10-13):
- Cursor runs **only through the subscription**: no Cursor API or SDK.
- **Grok Bot is the front door.**
- Output, volume and speed as good as Claude Code.

Status: built 2026-10-13, offline tests pass; first live test = one full round of 4 batches.

## Why Claude Code works: four properties, not the model

The 10-09 round (4 batches, 155 emails, about 3 h) worked because of how it ran:

1. **One machine, one checkout.** Shared files are protected by a plain file lock (`planlock.sh`).
2. **Shared steps run once.** One pick ranks all 4 batches, then one people search and one bank.
3. **A script is the workflow.** `batch-to-review-v5.js` decides what runs next, in code. Agents
   are only workers, and the script launches them in parallel and waits for them.
4. **The workers are narrow.** Each agent gets one bounded job (research these 5 accounts,
   write these openers) and returns.

The 10-13 Cursor runs broke properties 1 and 2:
- **Property 1 broke:** 5 batch agents on 5 VMs had no shared lock and no shared view, so
  they picked the same accounts and overloaded Attio together.
- **Property 2 broke:** every batch picked and banked by itself.
- **Property 3 half held:** `batch.py` was the script, but per batch only.

A single batch alone kept all four properties, and that's why b1 was clean and fast.

## The design: keep all four properties inside one Cursor cloud agent

```mermaid
flowchart TD
  L[Luka -> Grok Bot: run round L] --> A[Grok launches ONE Cursor cloud agent: Grok 4.7, repo on main]
  subgraph VM[One Cursor VM: the workflow engine is round.py]
    P[round.py prepare: check, sweep, pick 4 batches in one ranking, find 100 accounts 8-way, bank once]
    P --> N{round.py next}
    N -->|advances every batch in parallel: plans under the file lock, lookups, freezes, stamps, renders| N
    N -->|returns pending tasks: listings, openers, identify, write, judge| T[agent fans tasks out to Cursor subagents, up to 6 at a time]
    T --> N
    N -->|all 4 batches in review| R[round report + commit; agent ends: WAITING FOR APPROVAL]
  end
  A --> P
  R --> G[Grok is woken when the agent finishes, sends Luka the report]
  G --> AP[Luka: approved round L]
  AP --> F[Grok: follow-up to the SAME agent: the approval line, naming the batches]
  F --> D[round.py dispatch: approve, dry-run gate, the named batches one at a time, commit]
  D --> G2[Grok: report pushed counts; the agent runs writeback with the oauth helper]
```

### The pieces

1. **One cloud agent per round**, launched by Grok Bot through its built-in Cursor integration
   (subscription). One VM, one checkout, so property 1 holds again.
2. **`round.py` is the workflow engine**, in the role `batch-to-review-v5.js` played in
   Claude Code. In code, it:
   - runs the shared steps once (`prepare`: check, sweep, **one pick for 4 batches**, one
     `find.sh` over 100 accounts, **one bank**)
   - then drives the 4 batch pipelines **in parallel**, as 4 background `batch.py` processes
     in the same checkout. Each plan and freeze runs under the same file lock v5 used, so the
     shared plan files never collide and Attio sees at most one plan at a time.
   - holds the conditionals: the second listings round only when a re-plan uncovers
     accounts, the hooks branch only for podcast and mentorship picks with an email and
     LinkedIn picks of any lane (`tools.planner hookable`; LinkedIn's first message is the
     hook), retries
   - writes a self-contained prompt file for every judgment job it needs. Those are the
     dynamic `agent()` calls.
3. **The cloud agent is only the worker launcher.** Its whole loop:
   - run `round.py next`, which advances everything it can, waits up to 9 minutes, and
     prints the pending tasks
   - launch one Cursor subagent per task, in parallel (`.cursor/agents/batch-*.md`,
     `model: inherit`, so it stays in the Grok pool)
   - run `round.py next` again, and repeat until it prints DONE

   It never decides what comes next. `round.py` checks every response file and re-issues
   a task whose answer is missing or invalid (at most 2 retries, then it holds those picks
   and the stage runs with what exists). A `next` called again before any answer was
   written re-prints the task without counting it, for 20 minutes.
4. **Grok Bot is the front door only:**
   - it launches the round agent
   - it is woken automatically when the agent ends (Cursor staff, forum 172009)
   - if the agent ended early (its last line isn't `WAITING FOR APPROVAL` or `DISPATCHED`),
     it sends one follow-up, "continue the round", and every step is idempotent
   - it relays Luka's approval as a follow-up to the same agent, as one line naming the round
     and exactly the batches he approved: `Luka approved round L, batches b1,b2,b4: "<his
     words>"`. `round.py dispatch` refuses any other shape, a batch list that differs from
     `--batches`, and words that hold or negate ("not", "hold", "except")
   - it relaunches an agent only when Cursor shows it errored or terminated, never on silence
   - it never polls, runs commands or reports from memory

### Why one VM, and not a VM per batch

| | One VM (v3) | VM per batch (v1/v2) |
|---|---|---|
| Shared files and lock | a file lock works | no shared lock; needs the API or an external store |
| Pick and bank once | natural | needs a separate round agent plus hand-offs |
| Attio load | serialised by the lock | 4 at once, so 429s |
| Orchestration | code inside the VM | Grok or the API between VMs |
| Cost of a lost VM | the round resumes from its commits | one batch resumes |
| Speed ceiling | the VM's CPU (the work is I/O-bound) | higher in theory, but collisions ate it on 10-13 |

The claim to verify is that one Cursor VM can run 4 batch pipelines and 6 subagents at
once. The work is network-bound (vendors, Attio, Exa). The box and the laptop ran exactly
this load on one machine.

## How it maps to Claude Code's dynamic workflows

| Claude Code Workflow tool | v3 on Cursor (subscription only) |
|---|---|
| The JS workflow script | `round.py` (Python, deterministic, resumable) |
| `agent(prompt)` | a task file plus one Cursor subagent run on it |
| `parallel([...])` | the agent launching up to 6 subagents in one turn |
| `await` | `round.py next` blocking until progress or a pending task |
| A schema-checked agent result | `round.py` checking each response file (JSON, required keys) |
| Workflow journal and resume | round and batch state files, committed after every step |
| Its own background shells | `batch.py` processes started by `round.py`, never by an agent |

## Robustness

| Failure | Handling |
|---|---|
| The agent stops early (a known Grok 4.7 habit) | Grok is woken and sends "continue"; `round.py next` picks up where it stopped |
| VM lost (has happened on Cursor) | Grok relaunches only when Cursor shows the agent errored or terminated. The state on main, plus idempotent stages and re-issued tasks, means nothing paid is lost. `init` refuses while another host touched the round in the last 30 min, unless `--takeover` (the launch text says the old agent terminated) |
| Two stage processes for one batch | a per-batch flock in `batch.py run`, and `round.py` trusts the batch's own record of a live stage pid on this host |
| Git sync in the shared checkout | fetch + merge, never a stash or rebase: a merge leaves every half-written sibling file alone, and refuses without touching anything when upstream changed a dirty file |
| A subagent writes bad or no output | `round.py` re-issues the task once or twice, then holds those picks (named in the report) |
| A vendor or setup problem | `check` blocks before spend: secrets, Apify concurrency, Exa credits, git push, label |
| Attio 429 | the lock serialises plans; jittered retries honouring Retry-After (built). The batch tools opt into 8 attempts and 150 s per call through `batch.env()`; the Lambdas keep 5 attempts and 30 s |
| Duplicate accounts | impossible within a round: one pick, pushed at once. Across systems: both push the pick at once, and neither picks while the Batches tab shows a round open |
| Secret-scanner blocks | settings aren't secrets (built) |

## Volume and speed (from 10-12 and 10-13 numbers)

| Step | Minutes |
|---|---|
| Launch → check → pick (4 batches) → people search (100 accounts) → bank | 40–50 |
| 4 batches in parallel to review (writing in parallel waves) | 60–80 |
| **Launch → round in review** | **about 1 h 45 – 2 h 10** |
| Approval → dispatched (4 batches one at a time) | 20–30 |

That's about 150 leads per round. Two rounds a day is possible if capacity allows, and a
second round the same day needs Luka's explicit go (the box prompt's rule, on both systems).
Mailbox capacity, minus follow-ups, is the ceiling, not the pipeline: read it in the newest
dispatch report, `report.capacity.daily_send_capacity` (mailboxes on live campaigns; 630 on
2026-10-15).

## What to build (about 4 hours, then one live round)

1. **`round.py`:**
   - `init`, `prepare`, `next`, `status` and `dispatch`
   - it runs `batch.py` per batch as subprocesses (each with its own state pointer) and
     writes and validates the task files
2. **`batch.py`:**
   - honour a round's shared pick, find and bank (skip them, which it mostly does already)
   - take the plan lock when it runs inside a round
   - accept the round cap
3. **`AGENT-round.md`:** the agent's loop, as short as possible.
4. **Grok prompt:** launch, the "continue" rule, approval relay, and the writeback hand-off.
5. **Tests:** a simulated round with 4 fake batches, tasks re-issued on bad output,
   resume after a lost process, lock contention.

## Two systems, side by side (Luka, 2026-10-13: "both systems, not one or the other")

The Claude Code system stays exactly as it is:
- `context/process/box-batch-prompt.md`, `batch-runbook.md`, `workflows/batch/`,
  `batch-to-review-v5.js`
- run on the box by Grok, or on the laptop

v3 is a second front end over the **same tools**. Neither replaces the other.

| | Claude Code system | Cursor system (v3) |
|---|---|---|
| Workflow engine | `batch-to-review-v5.js` (Workflow tool) | `round.py` |
| Workers | Claude subagents (Sonnet/Opus) | Cursor subagents (Grok 4.7) |
| Runs on | Grok's box or the laptop | one Cursor cloud VM |
| Front door | Grok (box prompt) or Luka in Claude Code | Grok (round prompt) |
| Shared, unchanged | `tools/*`, `pick.py`, `find.sh`, `bank.py`, `dispatch.sh`, Attio, Smartlead, the sheet, the review gate | same |

**Coexistence rules** (each one prevents a 10-13 failure):

1. **One round at a time across both systems.** Grok runs a new round only when no round
   from either system is open. The check, the same on both systems, is the planner sheet's
   Batches tab (`batch-runbook.md` "Before the round" step 2, `prompt-for-grok-round.md`
   §1): a running batch means wait, one waiting for Luka's review needs his go. On 10-13,
   parallel picks chose the same accounts four times.
2. **Account lists go to GitHub the moment they're picked**, by either system. Cursor does
   this already (`4b5b2e2`). Since 2026-10-15 `pick.py --apply` itself commits and pushes
   the pick's files (cohorts, finder job list, candidates, pool json, pre-check reports)
   before the people search, on the box and the laptop alike (runbook step 1).
3. **One dispatch at a time across both systems.** Never two dispatches at once: before an
   apply, no batch of the other system may show Sending on the Batches tab.
4. **Shared code serves both.** Every fix to `tools/*` or the round scripts is tested
   against both paths:
   - the Attio dedupe
   - the dispatch pre-check fix
   - the plan lock
5. **Same gates for both:** Luka's approval, the dry-run gate, the quality bars and writeback
   (on the box, or on the Cursor VM through the oauth helper).
6. **The comparison is the point.** Each round's report names its system, so the two can
   be compared on time, manual saves, bars, spend and copy.

## Decisions Luka made

1. **Lookup rounds:** keep 6 + final (not cut to 3 + final).
2. **One approval per round** — not per batch. The approval line names the batches it
   covers (normally all four), so a batch Luka holds is never sent with the others.
3. **Writing model:** Grok 4.7 writes; compared against Claude on the first round.
4. **LinkedIn:** on, in batch 1 only, for the first round.
5. **Sheet access:** the Cursor agent has it — reads and writeback both.
6. **Round triggering:** Luka's and Grok's call, not on a fixed schedule. A second round the
   same day needs Luka's explicit go (coexistence rule 1).
