# Cursor round v3: a dynamic workflow inside ONE cloud agent (design, 2026-10-13)

Supersedes DESIGN-v2. Constraints from Luka (2026-10-13):
- Cursor runs **only through the subscription**: no Cursor API or SDK.
- **Grok Bot is the front door.**
- Output, volume and speed as good as Claude Code.

Status:
- Built 2026-10-13.
- First live round: cursor-oct15a on 10-15. It took 236 min from launch to dispatched
  (2 h 58 to Luka's approval) and sent 165 people (50/37/32/46).
- Sped up 2026-10-16 (v3.1, last section). The code is shared with the Claude Code side.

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
    P[round.py prepare: check + spend guard, sweep, pick 4 batches in one ranking, find 100 accounts 16-way, bank once]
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
  F --> D[round.py dispatch: the named batches one at a time; each: approve, gate on its one dry run, push, commit]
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
     pinned to `model: grok-4.7[fast=false]`: standard-tier Grok in the Grok pool, half
     the Fast rate that `inherit` billed; 2026-10-24 cost research)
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
| A vendor or setup problem | `check` blocks before spend: secrets, Apify concurrency, Exa credits, the spend guard (Apify under $10 left, since 2026-10-16), git push, label |
| Attio 429 | the lock serialises plans; jittered retries honouring Retry-After, as seconds or as a date (2026-10-16). The batch tools opt into 8 attempts and 150 s per call through `batch.env()`; the Lambdas keep 5 attempts and 30 s. A record create is never re-sent after a 5xx or no answer (`AttioCreateUnconfirmed`): a second POST could enroll someone twice |
| Email-finder 429 | retried with jitter and Retry-After (`tools/finder/http.py`); one that stays throttled moves the person to the next vendor and never counts as "out of credits" (2026-10-16). Every run report counts recovered 429s as `throttled` |
| Duplicate accounts | impossible within a round: one pick, pushed at once. Across systems: both push the pick at once, and neither picks while the Batches tab shows a round open |
| Secret-scanner blocks | settings aren't secrets (built) |

## Volume and speed (the 10-13 estimate)

This was the estimate before the first live round. cursor-oct15a measured 236 min, and the
v3.1 section has what was changed and measured since.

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
7. **What "process optimisation" covers (2026-10-16):** the agent process only. Email
   capacity and the prospecting plan are his, and are left out of any speed-up.
8. **The speed-up (2026-10-16):** "Go" (commit `2175ed94`).
9. **Icypeas and Enrow are out of the email waterfall (2026-10-16):** "Okay go".
10. **Small open items (2026-10-16):** "fix all small open items". Health was added to the
    sensitive-hooks rule, and 3 dead test batches were archived off the Batches tab
    (`142d8494`, `context/process/workflows/batch/archived-batches.json`).
11. **Auto-approval is not a standing rule (2026-10-16):** "not yet". Every round waits for
    his own words, relayed verbatim.

## v3.1 speed-up (2026-10-16)

**Why.** cursor-oct15a took 3 h 56. About 70% of that was our code waiting on vendors,
one call at a time. AI took about 22%. The sending itself took 4.7 min.
- Where the time and tokens went: `context/research/cursor-round-analysis-2026-10-16.md`.
- Each vendor's limits, and the plan: `context/research/parallelization-plan-2026-10-16.md`.
- The finding behind every change: every vendor run in parallel has 5-30x headroom at
  these numbers. Attio and Smartlead get fewer calls, not more parallel ones.

**What changed** (commit `2175ed94`). The shared tools changed, so both batch systems get
every change. Each change has an off switch that restores the old behaviour:

| Change | Where | Off switch (old value) |
|---|---|---|
| Email lookups 8 at a time for Findymail and Anymailfinder. Answers are handled in input order. Prospeo already sends 50 per call | `tools/finder/config.json` `max_concurrent: 8`, `tools/finder/finders.py` | `max_concurrent: 1` (one at a time) |
| A 429 is never "out of credits" (three in a row used to switch a vendor off for the run). Retries at 0.5/1/2/4 s plus jitter; a Retry-After up to 30 s is honoured | `tools/finder/finders.py`, `tools/finder/http.py` | none: a bug fix (revert the commit) |
| Three-vendor waterfall: Findymail, Prospeo, Anymailfinder. Icypeas and Enrow are out: 2 sendable emails in 1,216 lookups, and they were the slowest rungs | `tools/finder/config.json` `finder_order` | add `"icypeas", "enrow"` back at the end |
| Prospeo is never sent a company LinkedIn URL with a numbers-only id (the 171 HTTP 400s) | `tools/finder/finders.py` | none: a bug fix |
| ICP pre-check 32 model calls at once | `tools/finder/config.json` `icp.max_concurrent` | `8` |
| People search 16 accounts at a time | `context/process/workflows/batch/find.sh` | `FIND_PARALLEL=8` |
| Spend guard: Apify under $10 left of its monthly cap refuses the round; Findymail with no capacity only warns (Luka 2026-10-16: "as long as it works"). A balance read that fails is a warning, never a refusal | `tools/finder/spend_guard.py`, run by `find.sh` and by `batch.py check` (round prepare step 1) | `SPEND_GUARD=0` skips `find.sh`'s copy only. `batch.py check` has no switch |
| The bank saves each company once per run (cursor-oct15a: 872 company updates for 94 companies) | `tools/ingest/write.py`, `tools/ingest/run.py` | `DEDUPE_COMPANY_WRITES=0` |
| `attio.py` reads Retry-After as seconds or a date, and never re-sends a record create after a 5xx or no answer | `tools/ingest/attio.py` | none: a bug fix. The prod Lambdas get it only on their own deploy |
| Dispatch loads only the batch's own people, not the whole 3,498-person queue | `tools/ingest/dispatch.py` `--scope batch` | `DISPATCH_SCOPE=queue` |
| One dispatch dry run per batch: the gate's, right before that batch's push. cursor-oct15a ran three per batch: the preview, the gate and `dispatch.sh`'s own | `round_dispatch.py`, `context/process/workflows/batch/dispatch.sh` | `DISPATCH_ONE_DRY_RUN=0` |
| Smartlead: the lead cap is the one analytics read per run (no second scan for LinkedIn invitations) | `tools/ingest/smartlead.py` | `reports_invitations = True` (code) |
| Cursor waves: a wave with jobs waits up to 180 s, and only for a running `prepare`, `contact2`, `hooks-write` or `hooks-judge`. On 10-15 the email lookups and `finish` held 4 of 8 waves 50-120 s for no jobs | `round.py` `SETTLE_S`, `WAVE_HOLD_STAGES` | `round.py next --hold-all --settle 120` |
| Research discover searches 4 people at a time. Exa is held to 2 searches/s per process: 4 batches stay at 8/s, under Exa's 10/s | `tools/research/discover.py`, `tools/research/exa.py` `QPS` | `RESEARCH_DISCOVER_THREADS=1`. `QPS` was 4.0 (code) |
| Every run report counts recovered 429s per vendor (`throttled: {vendor: n}`, absent = 0); dispatch also logs Smartlead's lowest `ratelimit_min_remaining` | `tools/finder/http.py`, `tools/ingest/run.py`, `tools/ingest/dispatch.py` | none: a report field |

How the switches reach the code:
- The upper-case ones are environment variables. On a Cursor VM, `batch.env()` hands the
  process environment (Cursor Secrets) to every stage and to dispatch. On the box or the
  laptop, `.env` does the same.
- The `config.json` ones are one-line edits.
- `--hold-all` and `--settle` are `round.py next` flags.
- Only Luka throws a switch (`AGENT-round.md` rule 4).

**The gate moved, in the Cursor dispatch.**
- `round.py dispatch` without `--apply` now checks the approval line and runs
  `approve_drafts` only. It prints `gate: not previewed`.
- `--apply` runs, per batch: approve, then the gate on a `DRY_ONLY=1` dry run, then
  `dispatch.sh`. `dispatch.sh` takes that dry-run report (under 60 min old) as the batch's
  one dry run.
- A failed gate stops that batch and every later one. The earlier batches have already
  gone out.
- `dispatch.py`'s pre-flight still checks everyone before every push.

**Measured effect**
- **Live test 1 (10-16, one contact run on cursor-oct15a-b1's picks, no writes):**
  - Email lookups took 1.7 s per person, against 13 s on oct15a.
  - 0 hidden 429s (`throttled: {}`) and 0 Prospeo 400s.
  - Cost $0.23.
  - Source: `tools/finder/runs/2026-10-16-canary-oct16-b1c1-contact.json`.
  - Caveat: Findymail answered 402 to all 10 calls it got (it was unfunded then), and the
    refusal stop held back 12 more. So the 1.7 s was measured with Findymail refusing:
    its 8-at-a-time path with real lookups is not yet measured live.
- **Live test 2 (10-16, in progress, Claude Code batch `loop-oct16-b32`):**
  - Find: 4.6 min for 25 accounts, about 12 min per 100 accounts, against 24.3 on oct15a.
  - Bank: about 10.2 min, with 24 company updates and 207 repeat saves skipped
    (`company_writes` in `tools/ingest/runs/2026-10-16-loop-oct16-bank.json`).
  - One account, vastland.com, failed on an existing, rare finder bug, "label: row arrived
    twice". It was seen 11 times before 10-16, and the speed-up did not cause it. Fixed the
    same day in `tools/finder/find.py` `_repair_step` (the repair pull's repeats are dropped
    and flagged `linkedin:duplicate_profile`); vastland.com now finds cleanly. A failed
    account is still retried once under `-r2`.

> **MEASURED RESULTS (loop-oct16-b32, Claude Code path, dispatched 2026-10-16)**
> - email lookup stage: 8 rounds, 6.7 min in total (lookup step 15–55 s per round, vs 682 s for one oct15a round), 0 throttled
> - dispatch: 1 dry run (gate, 1.8 min) + 1 apply (2.9 min), `scope: batch`, 0 throttled, Smartlead `ratelimit_min_remaining` 133 of 200
> - Attio 429s across the batch: 0
> - sequenced per account: 1.04 (26 sent / 25 accounts) vs oct15a's 1.65: below the bar on this sample. Cause: these 25 accounts had 6.8 banked target-role people each vs 9.4; every conversion step matched oct15a (picks/banked 17.6% vs 18.2%, benched level_taken 51% vs 52%, lookups failed 20% vs 22.5%), so not the speed-up. Test 3 (100 accounts) is the comparison
> - verdict: every speed and safety mark of canary 2 passed. Test 3, a full 4-batch Cursor round, is next (pass: 2h40 or less vs 3h56)

**Still to measure:** a full 4-batch Cursor round (the plan's canary 3). Its pass mark is
2 h 40 or less (target about 2 h 15, against 3 h 56), with the same yields per account and
no credit alarms.

**Kept on purpose** (the analysis's "don't change these"):
- the judge
- one batch at a time, with a check before every push
- Luka's 6 lookup rounds + final
- the model
- the per-person research steps

## v3.2 cost cut (2026-10-24)

**Why.** A full round cost about $80 of Cursor usage ($0.81 per person sent), and the
weekly pool ran out. Evidence: `context/research/cursor-cost-research-2026-10-24.md`;
plan: `context/research/cursor-cost-plan-2026-10-24.md`. Each change is its own commit:

| Change | Where | Off switch (old value) |
|---|---|---|
| F1: the 5 batch subagents pinned to standard-tier Grok 4.7 (`inherit` ran them on Fast, 2x). Speed risk: standard is slower than Fast | `.cursor/agents/batch-*.md` `model: grok-4.7[fast=false]` | `sed -i '' 's/^model: grok-4.7\[fast=false\]$/model: inherit/' .cursor/agents/batch-*.md` (or `git revert` the F1 commit) |
| F2: listings page text cut, not calls: search highlights first, fetch only feed + listing pages, at most 6,000 characters per URL, never the same URL twice; call allowance 12 per firm (above the measured 1.8-8.7) | `tools/research/listings.py` `EXA_BUDGET`, `PAGE_CHARS`, `LEAN`; `.cursor/agents/batch-listings.md` | `LISTINGS_LEAN=0` (and `LISTINGS_EXA_BUDGET=6`, the 10-23 prompt) |
| F2: at most 5 firms (one prompt) per listings subagent; a listings wave may run up to 12 subagents so a 4-batch round stays at 1-2 listings waves | `round.py` `LISTINGS_FIRMS_PER_JOB`, `LISTINGS_MAX_JOBS` | `LISTINGS_FIRMS_PER_JOB=0` (one job per batch at `--max-jobs`) |
| F3: the first listings task also covers every account on the p2 contact list, so the straggler second listings wave (1-4 firms per batch, every round 10-14..10-22) goes; the final coverage check and `listings2` stay as the safety net | `batch.py` `first_listings_accounts`, `LISTINGS_COVER_CONTACT` | `LISTINGS_COVER_CONTACT=0` |
| F4: Grok's round status routine stops at `WAITING FOR APPROVAL` / `DISPATCHED` / `STOPPED` and never posts "nothing changed"; Luka's message rules (decision or finished/failed step only, one plain sentence + recommended answer, 3-line finished round, approval package in full) | `prompt-for-grok-round.md` §0, §3, §6, §7 | `git revert` the F4 commit |
| F5: `cursor_cost.py`: the round scorecard (cost per phase and per person sent, speed, output) and `--baseline` with Luka's bar | `cursor_cost.py`, `test_cursor_cost.py`, README "Measuring a round's Cursor cost" | read-only; nothing to switch |
