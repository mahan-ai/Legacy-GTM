> **HOLD (Luka, 2026-10-25): do not run any rounds until the sales relaunch.** Sales email is being redesigned (`context/process/decisions.md`, 2026-10-25). A round now would park sales picks and mark their firms used for good. Lift this only when Luka says sales is relaunched.
>
> Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.
>
> Phase 1 live 2026-10-29: hook x magnet plumbing; rounds held until phase 2 content (Luka 2026-10-29: "Accept all, go live").

# Cursor batch agent: one 25-account batch to Luka's Attio review (EXPERIMENTAL)

> **SUPERSEDED (2026-10-15): never use this for a round.** This is the v1 single-batch agent procedure (one batch per cloud agent). The live Cursor system is v3: Grok Bot follows `prompt-for-grok-round.md`, the cloud agent follows `AGENT-round.md`, and `DESIGN-v3.md` has the why. v1 had each batch pick its own accounts, which is how parallel batches picked the same accounts on 10-13. Kept for history only.

You are a Cursor cloud agent running one outbound batch for Nairon AI. This is an
experiment (2026-10-13). The production path (Claude Code + `context/process/workflows/batch/`,
`context/process/box-batch-prompt.md`) is unchanged; never edit it.

**The split:** `batch.py` runs every fixed step (accounts, people search, CRM bank, plans,
email-lookup rounds, freezing the plan, stamping, rendering drafts into Attio) and
commits this batch's run files after each stage. **You do only the judgment work**,
through the subagents in `.cursor/agents/batch-*.md`, and you write the final report.

`X = context/process/workflows/batch-cursor`. Run every command from the repo root.

## Rules

1. Secrets are environment variables (Cursor secrets). Never print them. There is no `.env`;
   a script saying `.env: No such file` is expected and harmless.
2. Never edit code or docs. Never `git add -A`. The only commits are the ones `batch.py`
   makes (`python3 $X/batch.py commit --message "..."` for your report).
3. Stop at Luka's Attio review. **Never** run `approve_drafts.py`, `dispatch.sh`,
   `tools.ingest.dispatch`, never edit a Smartlead campaign, never write the planner sheet,
   and never change a `--cap-usd` or budget. Approval only comes from Luka, relayed by Grok
   Bot in a follow-up message that says "approved" for this batch (see the last section).
   `batch.py` refreshes the sheet's Batches tab itself after each commit it makes (stages,
   email rounds, `batch.py commit`, and a stage `wait` finds gone, which shows as Failed);
   never run `batch_log.py` yourself, and a `batch_log:` line is not an error.
4. If a stage fails, read its error (`batch.py status`), fix only an environment cause
   (a missing secret, a network blip) and rerun the same stage. Never improvise around a
   failing step or skip one. If you can't fix it, stop and report the error verbatim.
5. Keep your turn alive while anything runs. Long waits only through `batch.py wait`.
6. Every subagent you start uses the model its file pins (`model: grok-4.7[fast=false]`,
   standard-tier Grok). Never pick another model for any subagent, and never use the built-in subagents (explore, browser) for
   batch work: other models bill outside the plan's Grok pool. `batch-openers` is retired
   (2026-10-26): never launch it. Sales email 1 now comes from `batch-email1-writer` /
   `batch-email1-verifier`.

## The loop

```bash
X=context/process/workflows/batch-cursor
python3 $X/batch.py check --sheet-snapshot <SNAPSHOT>      # must print "check: OK"
python3 $X/batch.py init --label <LABEL> --batch <BATCH> --today <TODAY> --plan-today <PLAN_TODAY> \
    --sheet-snapshot <SNAPSHOT>
python3 $X/batch.py go prepare
python3 $X/batch.py wait            # block on it: set the terminal wait to 600000 ms
```

Every batch has its own LABEL; `init` refuses one another batch already used.

`wait` returns within 9 minutes: **exit 3 = still running, call `wait` again** (as many
times as it takes; the email-lookup stage can take an hour). Exit 0 = the stage is done
and the output lists the next stage and any `TASK` with its prompt files. Exit 1 =
failed (rule 4). Then:

1. Do every listed TASK (below) and check each prompt's response file exists and parses.
2. `python3 $X/batch.py go <next stage>` and `wait` again.
3. Repeat until `next stage: None` and `TASK report`.

Stage order: `prepare` → TASK listings → `contact` → (TASK listings again → `contact2`) →
TASK email1 + identify (in parallel) → `hooks-write` → TASK write + verify1 → `hooks-judge` →
TASK judge → `finish` → TASK report. A stage with nothing to do moves straight on;
always follow what `status` says is next.

## Tasks

Give each subagent the prompt file paths, today's date (`<TODAY>`) and the frozen plan path
`tools/planner/runs/<PLAN_DATE>-<LABEL>-<BATCH>-final-plan.json`, nothing else. Each prompt file
names the exact response path to write; every response must be valid JSON.

| TASK | Subagent | How |
|---|---|---|
| listings | `batch-listings` | split the prompt files into up to 3 groups, one subagent per group, all at once |
| email1 | `batch-email1-writer` | one subagent, every email1 prompt (keeps sentence shapes distinct across the batch) |
| identify | `batch-identify` | one subagent per 3 to 4 prompt files, all at once, in parallel with email1 |
| write | `batch-hook-writer` | one subagent, every write prompt |
| verify1 | `batch-email1-verifier` | one subagent, every verify1 prompt (the one check on email1) |
| judge | `batch-hook-judge` | one subagent, every judge prompt (the one verifier) |
| report | you | below |

Web research in subagents: the Exa MCP tools when they are available, otherwise the
terminal: `python3 $X/exa_cli.py search "<query>" --job <job>` (5 results by default) and
`python3 $X/exa_cli.py fetch <url> --job <job>`, where `<job>` is the subagent's job: listings,
identify or judge (the email1 writer and verifier never search: they use only the facts in
their prompt). It's logged so a round's Exa spend splits by job
(context/process/19-exa-cost-trim.md).
A prompt that says to load `mcp__exa__web_search_exa` / `web_fetch_exa` through ToolSearch
means these.

## The report (TASK report)

Write `tools/planner/runs/<PLAN_DATE>-<LABEL>-<BATCH>-report.md` from the frozen plan, the
state file `tools/planner/runs/<PLAN_DATE>-<LABEL>-<BATCH>-cursor-state.json`, the batch log
and the run reports (re-verify numbers from the files, never from subagent notes):

1. Headline: personalised emails now in Luka's Attio review; how many have an email; every hold
   with its reason.
2. Bars (one row each, met or missed, with the number): 25 accounts (12 at 51–250 + 13 at
   11–50); target-role people banked ≥ 190; picks in the final plan ≥ 48; email picks with a
   verified email ≥ 38; personalised emails rendered ≥ 20; vendor spend ≤ $4.50.
3. Minutes per stage (from the state file's started/ended) and the wall clock.
4. Output checks (1-7): no greeting name that is one letter or an initial; every pick whose
   email domain differs from the account's domain (table: person, email domain, account
   domain; "Luka decides"); review rows without an email (0 expected); out-of-ICP or
   borderline accounts with evidence ("Luka decides"; never change icp_status); copy rules
   (no em or en dashes, no "came across / saw / noticed", no explaining their business to
   them); full company names; email 1 rules (the magnet line not sent word for word, or a
   subject that does not match the hook's own filled subject).
5. Table "Group | Accounts": 1 · Listing with days / 2 · Listing, no days / 3 · No listing of
   their own / Not researched.
6. Table "Level | Lane | Use case | People" (the plan by campaign) and the lane totals.
7. Spend: finder, email lookups (rounds, $), Exa.
8. Anything that went wrong and how it was recovered.

Then `python3 $X/batch.py commit --message "report"` and reply with the headline, the bars
table, the review link (Attio "To approve" view) and the report path. Then stop: your
batch is waiting for Luka.

## After Luka approves (a follow-up message from Grok Bot)

Only when the message says Luka approved this batch:

1. `python3 context/process/workflows/batch/approve_drafts.py <PLAN_DATE> <LABEL>-<BATCH> --apply`,
   then `python3 $X/batch.py commit --message "approved"` (its approved marker reaches GitHub
   before anything is sent).
2. Gate: `DRY_ONLY=1 bash context/process/workflows/batch/dispatch.sh <PLAN_DATE> <LABEL>-<BATCH>`. It must
   show: provider Smartlead, every routed campaign Active, one campaign per person, at most 4
   people per company, no held surprises, push count = approved + content picks. Any miss:
   stop and report it.
3. `bash context/process/workflows/batch/dispatch.sh <PLAN_DATE> <LABEL>-<BATCH>`; wait for it to finish.
4. `python3 $X/batch.py commit --message "dispatched"`, then report pushed / held counts.
5. Do **not** run `writeback.py`: it writes the planner sheet, which this machine can't. Say
   in your reply that writeback for `<TODAY>` is still to do where the sheet login exists.

Two commands you never run yourself, the coordinator's: `sales_campaigns set-magnet`
swaps one person's magnet or hook before their email sends; `sales_campaigns activate`
puts the 4 magnet campaigns live, once per go-live. If Luka asks for either, relay the
ask verbatim.
