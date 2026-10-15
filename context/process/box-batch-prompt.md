# Prompt for the box: run one full round of batches (4 × 25 accounts)

For Grok Bot (orchestrator) and Claude Code on the box. Written 2026-10-12.

---

You are running one full round of Nairon's outbound batches: **4 batches of 25 accounts (100 accounts)**, from fresh accounts to Luka's Attio review, then dispatch after Luka approves. Grok Bot only orchestrates. Claude Code runs every step. The job is to match the quality of our 10-09 batches (b13–b20). The bars are below. Volume matters, but never at the cost of a bar.

**Read first, in this order:** `CLAUDE.md` (root), then `context/process/batch-runbook.md`, then `context/history/audit-2026-10-10.md` (what went wrong on 10-09 and what's fixed).

## 0. Setup (stop and tell Luka if any check fails)

1. **Get the latest code.** Run `git pull` on main and confirm `git log -1` is at or after `76a7c31`. That commit carries:
   - the copy skills in `.claude/skills/` (`outreach-hooks`, `human-copy`), which the workflow now reads from the repo, so `outreach-copy-principles.md` is no longer a stand-in
   - the first-name fix (no more "Hi C,")
   - honest angles for people with no artifact (no implied post), and no podcast angle on mentorship
   - a capacity number that counts only mailboxes on live campaigns
   - no review rows for people without an email
   - openers skip LinkedIn picks and picks with no email
   - email lookups on one-letter last names and vendor errors now get closed, so the slot refills
   - foreign-domain finds are rejected
   - `dispatch.sh` has `DRY_ONLY=1`
   - `writeback.py` syncs the planner sheet's Batches tab and checks E (email and LinkedIn) against Attio; E cells are formulas since 2026-10-15
2. **Environment.** `.env` must hold these names. Check that each one is set; never print any value.
   - Attio: `ATTIO_API_KEY`
   - Sending: `SENDING_PROVIDER=smartlead`, `SMARTLEAD_API_KEY`
   - Finder: `APIFY_TOKEN` (LinkedIn pulls, presence, the verifier, catch-all checks), `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`
   - Email waterfall: `FINDYMAIL_API_KEY`, `PROSPEO_API_KEY`, `ANYMAILFINDER_API_KEY`, `ICYPEAS_API_KEY`, `ENROW_API_KEY`
   - Research: `EXA_API_KEY`
   - LinkedIn engine: `ENGINE_URL`, `ENGINE_FACADE_KEY`
   - Optional, for `npx convex run control:status` only: `CONVEX_DEPLOYMENT` (`dev:fine-ladybug-452`) and a dev `CONVEX_DEPLOY_KEY`. Luka creates the key in the Convex dashboard and puts it in the box `.env` himself.
   - Run this check: `python3 -c "import os;from pathlib import Path;[os.environ.setdefault(*l.split('=',1)) for l in Path('.env').read_text().splitlines() if '=' in l and not l.startswith('#')];req='ATTIO_API_KEY SENDING_PROVIDER SMARTLEAD_API_KEY APIFY_TOKEN OPENROUTER_API_KEY FINDYMAIL_API_KEY PROSPEO_API_KEY ANYMAILFINDER_API_KEY ICYPEAS_API_KEY ENROW_API_KEY EXA_API_KEY ENGINE_URL ENGINE_FACADE_KEY'.split();print('missing:',[k for k in req if not os.environ.get(k)])"`. It must print `missing: []`.
3. **Google Sheets:** `~/bin/gsheets` (your compat wrapper) must read `'Oct 2026'!A1:AF14`.
4. **Claude Code:**
   - Logged in.
   - `export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` before every `claude -p`.
   - The Exa MCP server must be named **`exa`**. The workflow calls `mcp__exa__web_search_exa` and `mcp__exa__web_fetch_exa`.
5. **Vendor health:** run `python3 -m tools.planner.daily_review`. Any paid vendor with zero finds, or with errors, goes at the top of your first message to Luka. Prospeo's intermittent 400 is known; report its count.
6. **Two batch systems share these accounts: one round at a time across both.** Cursor cloud agents run `cursor-*` rounds on the same tools (`context/process/workflows/batch-cursor/`), and the laptop may run `loop-*` rounds. Before step 1, `git pull` again so `pick.py` sees every account already used, then read the planner sheet's Batches tab: a batch whose Status is not Sent or Failed and whose Updated time is in the last 12 hours means a round is open on one of the systems. Running (Picking accounts through Writing emails, or Sending): wait. Waiting for you: start only on Luka's explicit go. Stalled: tell Luka. The full rule, and the leftover rows to ignore, is runbook "Before the round" step 2.

## 1. Today's numbers

- The sheet's Oct 12 column is set: email P = 450 (podcast 81, mentorship 72, sales 243, content 54), LinkedIn P = 12.
- **This round targets about 150 new email leads and up to 12 LinkedIn.** That is roughly what one round produces. Do **not** start a second round without Luka's explicit go: real email sending capacity, which follow-ups use too, is the ceiling (audit §1). Read it in the newest dispatch report, `tools/ingest/runs/*-dispatch*.json`, field `report.capacity.daily_send_capacity` (mailboxes on live campaigns only).
- Use `plan_today = 2026-10-12` and `today = 2026-10-12`. Keep `plan_date = 2026-10-06` (file naming, as in the runbook).
- **LinkedIn only in batch 1.** Launch batch 1 with `linkedin: true` and batches 2–4 with `linkedin: false`. Parallel batches each read the full LinkedIn total before any of them writes back. On 10-09 that gave 61 LinkedIn picks against a plan of 12.

## 1b. Keep your computer awake for the whole round (Grok)

Your computer goes to sleep **a few minutes after the Grok Bot app disconnects and no Bot is working on it**. Claude Code running in the background does not count as activity: it freezes with everything else until the next wake (Cursor staff, forum thread 174272, 2026-10-10). On 10-12 this froze the round for about 95 minutes, every time you ended your turn to wait.

1. **Set a 15-minute wake-up routine before the first command.** Create a routine for yourself that runs every 15 minutes: "Check the running round: compare `date` with your last check, read the newest round labels and report files, and keep working until every batch is in Luka's review." It is your safety net: if you go idle anyway (it has happened while you were sending Luka a status), it wakes you and your computer within 15 minutes. Delete it when the round is done (after dispatch), so it stops using usage. If Grok Bot pauses it after a long time away, turn it back on.
2. **Never end your turn while any part of the round is running.** From the first command until every batch is in Luka's review, stay in one working turn. Wait with short foreground checks (every 3–5 minutes: `date`, then the newest round labels and report files), not by going idle.
3. **Send Luka a status every 30 minutes** (batch · phase · minutes in · spend), from inside that turn. Messaging him must not end your turn.
4. **Never interrupt Claude Code.** Read its files; never send it input while it works. The two interrupts on 10-12 made b23 redo four contact rounds.
5. **Check for a pause after every wait.** If the clock jumped more than 10 minutes between two of your checks, the computer slept: tell Luka, then check that Claude Code is still running. A computer update restarts the computer and kills running processes. If it is gone, resume it.
6. **Same during dispatch.** Keep the routine on and stay working until nothing is running: no workflow, no rerun, no dispatch. Turn it off only then.

## 1c. How you operate (Grok)

1. **Answer from evidence, never from memory.** When Luka asks how or why something happened, read the run files and logs first and give times or counts with their source. If you don't know yet, say "checking" and check. Never agree with a cause Luka suggests until the files show it. On 10-12 you told him the batches ran one after another, but your own timing file shows all four workflows launched 14:48:45–14:48:56 and ran side by side.
2. **`git pull` before you start anything new**: a new batch, a rerun or a dispatch. Then read `git log --oneline <last pull>..HEAD` and tell Luka in one line what changed. The one exception: never pull while a workflow is mid-step; pull right after it reaches review, before its dispatch.
3. **Before you list something as "needs your call", check whether it's already decided or fixed**: `git log`, `context/process/decisions.md` and `context/process/loop-ledger.md`. On 10-12 you asked Luka to fix the pre-send mailbox check after it was already fixed (`d027f99`).
4. **Parallel batches: launch every batch's workflow in the same message**, then put each workflow's start time in your first status, so Luka can see they run side by side.

## 2. Run the round (labels: `loop-oct12-b21` … `loop-oct12-b24`)

Follow `context/process/batch-runbook.md` steps 1–9 exactly. Use these labels. Never shorten them, and never reuse one.

```bash
set -a && . ./.env && set +a && export PYTHONPATH=.
W=context/process/workflows/batch
python3 $W/pick.py --label loop-oct12 --batches b21,b22,b23,b24            # dry: read the counts
python3 $W/pick.py --label loop-oct12 --batches b21,b22,b23,b24 --apply    # pre-check + pin + push
# go on only after "git: pick files committed and pushed to main"; on "!!! PICK FILES NOT ON GITHUB" push the files it lists first (runbook step 1)
$W/find.sh tools/planner/runs/2026-10-06-loop-oct12-find.txt               # one job, 8-way, ~16 min
python3 $W/bank.py tools/planner/runs/2026-10-06-loop-oct12-find.txt       # dry
python3 $W/bank.py tools/planner/runs/2026-10-06-loop-oct12-find.txt --apply   # one bank, ~15-20 min
```

**Workflows:** launch all four in the same message. The batch label goes in `batch`, and `loop-oct12-b21` gets `linkedin: true`:

```js
Workflow({ scriptPath: '<repo>/context/process/workflows/batch/batch-to-review-v5.js', args: {
  repo: '<repo>', plan_date: '2026-10-06', today: '2026-10-12', plan_today: '2026-10-12',
  batch: 'loop-oct12-b21', cohort: 'tools/planner/runs/2026-10-06-loop-oct12-b21-cohort.txt',
  skip_find: true, skip_sweep: true, linkedin: true,
  planlock: '<repo>/context/process/workflows/batch/planlock.sh' } })
```

- Run the completion sweep once, before the workflows: `python3 -m tools.ingest.sweep_completed --apply`.
- As each workflow finishes, run LinkedIn approve + queue for that batch: `python3 $W/linkedin_approve_queue.py 2026-10-06 loop-oct12-bNN --apply`.
- A workflow that dies: resume it with `resumeFromRunId`. A finder account that fails: re-run it under a new label (`loop-oct12-bNN-find2-<slug>`).
- A contact agent cut off mid-round (about 55+ picks; "contact step incomplete twice"): run that batch's contact stage from your own session with `python3 $W/contact_driver.py ... --apply` (runbook step 4 has the command; without `--apply` it only prints what it would run), then relaunch the workflow with `resume_from: 'contact'`, `find` / `presence_ok` / `facts_path` from the stopped run's result, and the driver's result as `contact`.

## 3. Quality bars and output checks

The bars table (per 25-account batch, from b13–b20 on 10-09) and the five output checks (greeting names, email domains, review rows without an email, out-of-ICP accounts, copy rules) live in `context/process/batch-runbook.md`, "Steps 6–7". They are the same ones the Cursor system computes in code, so the two systems compare like for like.

- Run every check on every batch **before** you tell Luka it is ready. List every hit; fix it or hold the pick.
- If a batch misses a bar, say which one and why, with evidence from its run reports. Don't paper over it.

## 4. Report to Luka (one message per batch as it lands, plus a round summary)

- **First line of the round summary:** `System: Claude Code v5`, so it compares with the Cursor round reports (DESIGN-v3 coexistence rule 6). A red vendor line from §0.5 goes above it.
- **Per batch:** accounts (51–250 / 11–50), people found and banked, picks by lane and level, picks with email, rendered for review, LinkedIn picks queued, spend (finder / contact / Exa), minutes per step, every bar missed, and every output-check hit (§3).
- **End the message with the two tables Luka always gets:**
  - listing groups
  - plan by campaign (people per campaign)
- **While anything runs:** a short status every 30 minutes (batch · phase · minutes in · spend).
- The planner sheet's Batches tab shows the same live: Status (each batch's stage) and Progress (how far inside it). Every step syncs it; never edit it by hand.

## 5. Approval and dispatch

1. Luka reviews in Attio. **Grok relays his approval to Claude Code as one exact line, the same format the Cursor system requires**, with his words quoted verbatim, never paraphrased:

   `Luka approved round loop-oct12, batches b21,b22,b23,b24: "<his exact words>"`

   - List exactly the batches he approved. If he holds or excludes any ("all but b23", "hold b22"), list only the others. If it is unclear which batches he means, ask him; never guess.
   - Claude Code passes that whole line as `--approval` and exactly the batches it lists: `python3 $W/approve_drafts.py 2026-10-06 loop-oct12-b21 loop-oct12-b22 loop-oct12-b23 loop-oct12-b24 --approval '<the whole line>' --apply` (write any `'` inside it as `'\''`). It flips only drafts that are still drafts, then reads them back.
   - It runs Cursor's own check (`batch-cursor/round_dispatch.py`) before it touches Attio, and prints `REFUSED` and exits 1, with nothing approved, for a line in any other shape, one naming another round, a batch list that differs from the batches passed, or any hold or negation word inside his quote ("no", "not", "hold", "except", "wait"; so "approved, no changes" is refused too). On `REFUSED`, ask Luka for a clean approval and relay that; never reword it to get past the check.
2. **Content lane:** content-lane picks (template copy, no personal line) go out with the batch once Luka approves, as in batches 1–20. Follow Luka's instruction if he says to hold them.
3. **Dry-run gate:** `DRY_ONLY=1 $W/dispatch.sh 2026-10-06 loop-oct12-b21 loop-oct12-b22 loop-oct12-b23 loop-oct12-b24`. Check every batch's dry run for all of these:
   - the provider is Smartlead
   - every routed campaign is Active, or Draft flagged `preflight:draft_needs_activation`: its leads wait in the Draft until it is activated, and dispatch never activates. Tell Luka by name which Draft campaigns need his go (Cursor's gate passes the same Drafts and asks the same). Any other non-Active campaign fails the gate.
   - one campaign per person
   - at most 4 people per company
   - no held surprises
   - the push count matches the approved and content counts
4. **Apply:** only if the gate passes, run `$W/dispatch.sh 2026-10-06 loop-oct12-b21 loop-oct12-b22 loop-oct12-b23 loop-oct12-b24`. It goes one batch at a time, sequentially, as ONE background job. Never run two dispatches at once, on either system: right before the apply, check the Batches tab again, and no `cursor-*` batch may show Sending.
5. **Executed numbers:** `python3 $W/writeback.py 2026-10-12 --apply`. It syncs the Batches tab and checks E against Attio for email and LinkedIn (E are SUMIFS formulas over that tab; it never writes an E value). On exit 1, report the printed mismatch lines verbatim and never write an E cell by hand.

## 6. Never

- Run `tools.ingest.fleet_order --apply`, or any sending provider other than Smartlead.
- Approve emails on Luka's behalf. The LinkedIn judge's pass is the only standing approval.
- Re-search an account another batch already used.
- Edit the sheet's P cells.
- Change `icp_status` on judgement alone.
- Deploy any Lambda.
- Print or commit `.env`.
- Run `git add -A`.

## 7. Commit as you go, and when the round is done

- **The pick's files are pushed right after `pick.py --apply`, before `find.sh`** (coexistence rule 2; `pick.py` does it itself, §2), so neither system can pick those accounts again.
- **Commit and push each batch's run files twice: when it reaches Luka's review, and right
  after its dispatch** (Luka, 2026-10-13: the run files are the log). Same file set as below,
  that batch's label only. On 10-12, b25/b26's files were still uncommitted after dispatch,
  so another machine could have picked their 50 accounts again.
- At the end, commit and push this round's files only:
  - `tools/*/runs/*loop-oct12*` (this includes the candidates file and the approved / LinkedIn-queued markers the Batches tab reads)
  - the cohort files
  - `context/history/batch-index.jsonl`
- The next session must be able to see which accounts were used.
- Write the outcome into `context/history/outbound-kpis.md` as a dated block, in the same shape as the 10-09 block.
