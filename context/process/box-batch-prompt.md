> **HOLD (Luka, 2026-10-25): do not run any batches, on either system (Claude Code or Cursor), until the sales relaunch.**
> Sales email is being redesigned as a hook x lead-magnet system (`context/process/decisions.md`, 2026-10-25). Running a batch now would park sales picks and mark their firms used, so they could never get the new email. Podcast, advice and LinkedIn picks pause too, by Luka's choice. Lift this only when Luka says sales is relaunched.
> Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.
>
> Phase 1 live 2026-10-29: hook x magnet plumbing; rounds held until phase 2 content (Luka 2026-10-29: "Accept all, go live").

# Prompt for the box: run one full round of batches (4 × 25 accounts)

For Grok Bot (orchestrator) and Claude Code on the box. Written 2026-10-12; updated 2026-10-16 for the speed-up (`2175ed94`: same steps and checks, the vendor steps run in parallel).

---

You are running one full round of Nairon's outbound batches: **4 batches of 25 accounts (100 accounts)**, from fresh accounts to Luka's Attio review, then dispatch after Luka approves. Grok Bot only orchestrates. Claude Code runs every step. The job is to match the quality of our 10-09 batches (b13–b20). The bars are below. Volume matters, but never at the cost of a bar.

**Read first, in this order:** `CLAUDE.md` (root), then `context/process/batch-runbook.md` (including its "Speed-up 2026-10-16" section), then `context/history/audit-2026-10-10.md` (what went wrong on 10-09 and what's fixed).

## 0. Setup (stop and tell Luka if any check fails)

1. **Get the latest code.** Run `git pull` on main and confirm `git log -1` is at or after `2175ed94` (2026-10-16). Since 10-12 the code carries:
   - the copy skills in `.claude/skills/` (`outreach-hooks`, `human-copy`) as the one source both batch systems read; no hook on religion, family, health or age
   - the first-name fix (no more "Hi C,"), honest angles for people with no artifact, no podcast angle on mentorship
   - a capacity number that counts only mailboxes on live campaigns; no review rows for people without an email; foreign-domain finds rejected
   - `dispatch.sh` has `DRY_ONLY=1`; `writeback.py` syncs the planner sheet's Batches tab and checks E against Attio (E cells are formulas since 2026-10-15)
   - **the 10-16 speed-up:** a spend guard before the people search, people search 16 accounts at a time, email lookups 8 at a time on 3 vendors (Findymail, Prospeo, Anymailfinder), a 429 never read as "out of credits", the bank saving each company once, and dispatch doing one dry run per batch on the batch's own people
2. **Environment.** `.env` must hold these names. Check that each one is set; never print any value.
   - Attio: `ATTIO_API_KEY`
   - Sending: `SENDING_PROVIDER=smartlead`, `SMARTLEAD_API_KEY`
   - Finder: `APIFY_TOKEN` (LinkedIn pulls, presence, the verifier, catch-all checks), `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`
   - Email waterfall: `FINDYMAIL_API_KEY`, `PROSPEO_API_KEY`, `ANYMAILFINDER_API_KEY`. `ICYPEAS_API_KEY` and `ENROW_API_KEY` are no longer needed: both are out of `finder_order` since 2026-10-16 (Luka: "Okay go"), and a vendor without a key is simply skipped.
   - Research: `EXA_API_KEY`
   - LinkedIn engine: `ENGINE_URL`, `ENGINE_FACADE_KEY`
   - Optional, for `npx convex run control:status` only: `CONVEX_DEPLOYMENT` (`dev:fine-ladybug-452`) and a dev `CONVEX_DEPLOY_KEY`. Luka creates the key in the Convex dashboard and puts it in the box `.env` himself.
   - Run this check: `python3 -c "import os;from pathlib import Path;[os.environ.setdefault(*l.split('=',1)) for l in Path('.env').read_text().splitlines() if '=' in l and not l.startswith('#')];req='ATTIO_API_KEY SENDING_PROVIDER SMARTLEAD_API_KEY APIFY_TOKEN OPENROUTER_API_KEY FINDYMAIL_API_KEY PROSPEO_API_KEY ANYMAILFINDER_API_KEY EXA_API_KEY ENGINE_URL ENGINE_FACADE_KEY'.split();print('missing:',[k for k in req if not os.environ.get(k)])"`. It must print `missing: []`.
3. **Google Sheets:** `~/bin/gsheets` (your compat wrapper) must read `'Oct 2026'!A1:AF14`.
4. **Claude Code:**
   - Logged in.
   - `export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` before every `claude -p`.
   - The Exa MCP server must be named **`exa`**. The workflow calls `mcp__exa__web_search_exa` and `mcp__exa__web_fetch_exa`.
5. **Vendor health and money:**
   - `python3 -m tools.planner.daily_review`. Any paid vendor with zero finds, or with errors, goes at the top of your first message to Luka.
   - `python3 -m tools.finder.spend_guard` (free, read-only). `REFUSE` (Apify has under $10 left of its monthly cap, which the prod reply agent shares): stop and tell Luka; `find.sh` would refuse anyway. `warn Findymail has no capacity`: not a stop (the waterfall skips Findymail), but it goes at the top of your first message: every email then comes from Prospeo and Anymailfinder.
   - Prospeo's old HTTP 400 `INTERNAL_ERROR`s are fixed (10-16). A Prospeo `400 error` in a contact report's `vendor_http_status` now is a regression: report it with the file. `400 not_found` is Prospeo's normal "no match" answer, not an error.
6. **Outreach copy must be fresh.** `python3 -m tools.ingest.outreach_copy check` → first line `outreach copy: FRESH oc-...`. `STALE` or `ERROR`: stop and tell Luka; he runs `outreach_copy export --apply` (never you). This is sales email 1's one config, the hook x magnet sheet export; a stale or unreadable copy means the picker itself refuses before any account is pinned (runbook "Step 1 - pick").
7. **Two batch systems share these accounts: one round at a time across both.** Cursor cloud agents run `cursor-*` rounds on the same tools (`context/process/workflows/batch-cursor/`), and the laptop may run `loop-*` rounds. Before step 1, `git pull` again so `pick.py`'s `open_ids` sees every candidates file and cohort any still-open round has pinned (any past firm from a closed round is free to re-pick; `open_ids` only holds back an open one), then read the planner sheet's Batches tab: a batch whose Status is not Sent or Failed and whose Updated time is in the last 12 hours means a round is open on one of the systems. Running (Picking accounts through Writing emails, or Sending): wait. Waiting for you: start only on Luka's explicit go. Stalled: tell Luka. The full rule, and how dead batches are retired (`archived-batches.json`), is runbook "Before the round" step 2.

## 1. Today's numbers

- Read today's column on the sheet's month tab: email P (rows 3–6) and LinkedIn P (rows 10–13). No P today: ask Luka which date to plan against (on 10-09 he chose "copy Oct 6"). Never edit a P cell.
- **One round targets what one round produces: about 150 new email leads and up to the LinkedIn P.** Do **not** start a second round without Luka's explicit go: real email sending capacity, which follow-ups use too, is the ceiling (audit §1), and capacity is Luka's call, not a speed lever (2026-10-16). Read it in the newest dispatch report, `tools/ingest/runs/*-dispatch*.json`, field `report.capacity.daily_send_capacity` (mailboxes on live campaigns only).
- Set the names once. `PD=2026-10-06` (file naming, as in the runbook); the workflows get `today` = today's date and `plan_today` = the date with P. `L=loop-<mon><dd>` for today (for example `loop-oct17`); add a letter for a second round the same day (`loop-oct17b`). `B` = the next four free batch numbers: read the Batches tab (loop-oct16-b32 was the newest when this was written, which would make the next round `b33,b34,b35,b36`). Never shorten a label, and never reuse one: the finder refuses it.
- **LinkedIn only in batch 1.** Launch the first batch with `linkedin: true` and the other three with `linkedin: false`. Parallel batches each read the full LinkedIn total before any of them writes back. On 10-09 that gave 61 LinkedIn picks against a plan of 12.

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

## 2. Run the round

Follow `context/process/batch-runbook.md` steps 1–9 exactly, with the names from §1.

```bash
set -a && . ./.env && set +a && export PYTHONPATH=.
W=context/process/workflows/batch
PD=2026-10-06; L=loop-oct17; B=b33,b34,b35,b36        # §1: today's label and the next free numbers
python3 $W/pick.py --label $L --batches $B             # dry: read the counts
python3 $W/pick.py --label $L --batches $B --apply     # pre-check (32 at once) + pin + push
# go on only after "git: pick files committed and pushed to main"; on "!!! PICK FILES NOT ON GITHUB" push the files it lists first (runbook step 1)
$W/find.sh tools/planner/runs/$PD-$L-find.txt          # one job: spend guard, then 16 accounts at a time (~12 min per 100, ESTIMATE)
python3 $W/bank.py tools/planner/runs/$PD-$L-find.txt          # dry
python3 $W/bank.py tools/planner/runs/$PD-$L-find.txt --apply  # one bank, each company saved once (10–15 min, ESTIMATE)
# 3b, only when the check's live_hooks has a Live hiring hook (H2): the hiring signal, before the workflows
python3 -m tools.research hiring --cohort <cohort file> --label $L-hiring --cap-usd <0.05 x batches> --apply
```

- **find.sh** prints a `spend guard:` line first. `REFUSE` stops it before any account: tell Luka. Never run it with `SPEND_GUARD=0` unless Luka says so. At the end read `finder: N ok / M failed`.
- **bank.py:** read the WRITE line and `report.company_writes` in `tools/ingest/runs/<today>-$L-bank.json`: `updated` should be about the number of companies, `repeated` the saves it skipped (10-16: 24 and 207).
- **Step 3b, hiring:** skip it with no Live hiring hook (H2), or when that batch's hiring-facts file already exists. Pass the facts file it writes (`tools/research/runs/<T>-<L>-hiring-facts.json`) to the workflow as `hiring_facts` below. A `hiring: off` line or a `VENDOR FAILED` red flag is normal, never a stop.

**Workflows:** launch all four in the same message. The batch label goes in `batch`, and the first batch gets `linkedin: true`:

```js
Workflow({ scriptPath: '<repo>/context/process/workflows/batch/batch-to-review-v5.js', args: {
  repo: '<repo>', plan_date: '2026-10-06', today: '<today>', plan_today: '<date with P>',
  batch: 'loop-oct17-b33', cohort: 'tools/planner/runs/2026-10-06-loop-oct17-b33-cohort.txt',
  skip_find: true, skip_sweep: true, linkedin: true,
  hiring_facts: 'tools/research/runs/<T>-<L>-hiring-facts.json',   // omit, or leave blank, when step 3b was skipped
  planlock: '<repo>/context/process/workflows/batch/planlock.sh' } })
```

- Run the completion sweep once, before the workflows: `python3 -m tools.ingest.sweep_completed --apply`.
- As each workflow finishes, run LinkedIn approve + queue for that batch: `python3 $W/linkedin_approve_queue.py $PD $L-bNN --apply`.
- A workflow that dies: resume it with `resumeFromRunId`.
- A finder account that fails: re-run it once under its label plus `-r2`: `python3 -u -m tools.finder find --account <domain> --label $L-bNN-find-<slug>-r2 --cap-usd 0.60` (the command `find.sh` runs per account). Never `find2-<slug>`: `bank.py` only reads `*-<batch>-find-<slug>*.json`, so it would never bank that retry. If the retry fails too, skip the account and name it in the batch report. Never hand-edit finder files. (The old `label: row ... arrived twice` failure is fixed since 2026-10-16: `tools/finder/find.py` `_repair_step` drops the repair pull's repeats and flags `linkedin:duplicate_profile`. vastland.com now finds cleanly.)
- Email lookups inside the workflow use 3 vendors, Findymail and Anymailfinder 8 people at a time. Zero calls from Icypeas or Enrow is expected. Each contact round should now take minutes, not 10–15 (to be measured: live test 1's round took 80 s).
- A contact agent cut off mid-round (about 55+ picks; "contact step incomplete twice"): run that batch's contact stage from your own session with `python3 $W/contact_driver.py ... --apply` (runbook step 4 has the command). It is dry by default: without `--apply` it only prints what it would run, so run that first. Then relaunch the workflow with `resume_from: 'contact'`, `find` / `presence_ok` / `facts_path` from the stopped run's result, and the driver's result as `contact`.

## 3. Quality bars and output checks

The bars table (per 25-account batch, from b13–b20 on 10-09) and the five output checks (greeting names, email domains, review rows without an email, out-of-ICP accounts, copy rules) live in `context/process/batch-runbook.md`, "Steps 6–7". They are the same ones the Cursor system computes in code, so the two systems compare like for like.

Two more output checks run alongside those five (checks 6 and 7, same as the runbook and the Cursor system): full company names (no firm's full legal name in any hook, opener or magnet line, short name only), and check 7, Email 1 rules, via `email1_tables.rule_hits`: the magnet line not sent word for word, a subject that does not match the hook's filled subject, or any `check_email1` finding left open.

- Run every check on every batch **before** you tell Luka it is ready. List every hit; fix it or hold the pick.
- If a batch misses a bar, say which one and why, with evidence from its run reports. Don't paper over it. An account skipped after a failed `-r2` retry is the reason for an accounts bar it misses: say so.

## 4. Report to Luka (one message per batch as it lands, plus a round summary)

- **First line of the round summary:** `System: Claude Code v5`, so it compares with the Cursor round reports (DESIGN-v3 coexistence rule 6). A red vendor line or a spend-guard warn from §0.5 goes above it.
- **Per batch:** accounts (51–250 / 11–50), people found and banked, picks by lane and level, picks with email, rendered for review, LinkedIn picks queued, spend (finder / contact / Exa), minutes per step, every bar missed, and every output-check hit (§3).
- **The speed numbers, against cursor-oct15a** (the table in the runbook, "What to measure against cursor-oct15a"): find and bank minutes, minutes per contact round, `throttled` per vendor (every find, contact, bank and dispatch report), Prospeo `400 error`s (`report.vendor_http_status.prospeo`; `400 not_found` is a normal miss), company writes, dispatch runs per batch, and sequenced per account. Read them from the files, never estimate them.
- **End the message with the two tables Luka always gets:**
  - listing groups
  - plan by campaign (people per campaign)
- **While anything runs:** a short status every 30 minutes (batch · phase · minutes in · spend).
- The planner sheet's Batches tab shows the same live: Status (each batch's stage) and Progress (how far inside it). Every step syncs it; never edit it by hand. At the new pace: Finding people climbs up to 16 accounts at a time (about 5 min per 25), Saving to CRM about 10 min, and each "email round k of 6" minutes. A step far slower than that: read its log first.

## 5. Approval and dispatch

1. Luka reviews in Attio. **Grok relays his approval to Claude Code as one exact line, the same format the Cursor system requires**, with his words quoted verbatim, never paraphrased:

   `Luka approved round loop-oct17, batches b33,b34,b35,b36: "<his exact words>"`

   - List exactly the batches he approved. If he holds or excludes any ("all but b35", "hold b34"), list only the others. If it is unclear which batches he means, ask him; never guess.
   - Claude Code passes that whole line as `--approval` and exactly the batches it lists: `python3 $W/approve_drafts.py $PD $L-b33 $L-b34 $L-b35 $L-b36 --approval '<the whole line>' --apply` (write any `'` inside it as `'\''`). It flips only drafts that are still drafts, then reads them back.
   - It runs Cursor's own check (`batch-cursor/round_dispatch.py`) before it touches Attio, and prints `REFUSED` and exits 1, with nothing approved, for a line in any other shape, one naming another round, a batch list that differs from the batches passed, or any hold or negation word inside his quote ("not", "hold", "except", "wait", "skip"...). A "no" passes only as part of "no changes", "no edits", "no notes" and the like, so "approved, no changes" passes and "no, changes needed" is refused (`round_dispatch.py` `NEGATION`, `APPROVING_NO`). On `REFUSED`, ask Luka for a clean approval and relay that; never reword it to get past the check.
   - Approval is never automatic (Luka 2026-10-16 on auto-approval: "not yet").
   - **If Luka names a magnet or hook swap for a person while reviewing, run it now, before this approval line goes to `approve_drafts`:** `python3 -m tools.ingest.sales_campaigns set-magnet --person <RID> --magnet <id> [--hook <id>] --apply` (dry by default; prints every field before and after; refuses an unknown magnet id or one already sent to that person). It never touches the Subject or the body Luka wrote, so it never rewrites the magnet line itself: it rewrites send_vars `_magnet_id` (and `_hook_id` with `--hook`) and `_config_version`, refills `email_2` and `email_3` through the config, and rewrites the review_email `Pair:` header line.
2. **Content lane:** content-lane picks (template copy, no personal line) go out with the batch once Luka approves, as in batches 1–20. Follow Luka's instruction if he says to hold them.
3. **Dry-run gate, right after the approval:** `DRY_ONLY=1 $W/dispatch.sh $PD $L-b33 $L-b34 $L-b35 $L-b36`. This is each batch's one dry run (since 2026-10-16), and each run reads only that batch's people (`--scope batch`). Check every batch's dry run for all of these:
   - the provider is Smartlead
   - every routed campaign is Active, or Draft flagged `preflight:draft_needs_activation`: its leads wait in the Draft until it is activated, and dispatch never activates. Tell Luka by name which Draft campaigns need his go (Cursor's gate passes the same Drafts and asks the same). Any other non-Active campaign fails the gate.
   - one campaign per person
   - every sales email pick routes to one of the 4 magnet campaigns, and the old 5 campaigns get 0
   - at most 4 people per company
   - no held surprises
   - the push count matches the approved and content counts
4. **Apply:** only if every batch passes the gate, run `$W/dispatch.sh $PD $L-b33 $L-b34 $L-b35 $L-b36` as ONE background job, within the hour. It goes one batch at a time, sequentially. For each batch it reuses the gate's dry run when that is under 60 minutes old (it prints `one dry run per batch, the gate's: <file>`) and goes straight to the push; an older one gets a fresh dry run first, which is safe, only slower. The apply's own pre-flight still checks every person before every push. Never run two dispatches at once, on either system: right before the apply, check the Batches tab again, and no `cursor-*` batch may show Sending. A batch that fails the gate: stop and tell Luka verbatim; send nothing until he says which batches go.
5. **Read each dispatch report** (`tools/ingest/runs/<today>-<batch>-dispatch.json`): `pushed` and the held counts, `report.scope` (`batch`), `report.throttled` (0 expected) and `report.ratelimit_min_remaining.smartlead` (80 or more; lower goes in the report).
6. **Executed numbers:** `python3 $W/writeback.py <today> --apply`. It syncs the Batches tab and checks E against Attio for email and LinkedIn (E are SUMIFS formulas over that tab; it never writes an E value). On exit 1, report the printed mismatch lines verbatim and never write an E cell by hand.
7. **A wrong magnet or hook caught only after this dispatch:** the same `set-magnet` command (run it the moment Luka names the swap) also updates the enrollment and the reply agent's cache, but Smartlead's `email_2`/`email_3` keep the old text regardless: that needs `sales_campaigns unpush --fix`, Luka's word for a real prospect in an ACTIVE campaign (D18). The 4 magnet campaigns themselves start Active only once a real per-lead batch has dispatched into them and a read-back shows every field equal: `python3 -m tools.ingest.sales_campaigns activate --env prod --batch <B> --apply`. Both `unpush --fix` on a real prospect and `activate` are Luka's call, never run them on your own initiative.

## 6. Never

- Run `tools.ingest.fleet_order --apply`, or any sending provider other than Smartlead.
- Approve emails on Luka's behalf. The LinkedIn judge's pass is the only standing approval.
- Re-search an account the bank already has people for. Any past firm may be
  picked again (Luka 2026-10-25); one already in an unsent round is held
  back; never pay to search it twice.
- Edit the sheet's P cells.
- Change `icp_status` on judgement alone.
- Deploy any Lambda.
- Print or commit `.env`.
- Run `git add -A`.
- Skip the spend guard, or flip any off switch from the runbook's "Off switches" table, without evidence that the new behaviour caused a failure; name it in the report when you do.
- Change round size, batch count or sending volume to go faster: that is Luka's (2026-10-16).

## 7. Commit as you go, and when the round is done

- **The pick's files are pushed right after `pick.py --apply`, before `find.sh`** (coexistence rule 2; `pick.py` does it itself, §2), so neither system can pick those accounts again.
- **Commit and push each batch's run files twice: when it reaches Luka's review, and right
  after its dispatch** (Luka, 2026-10-13: the run files are the log). Same file set as below,
  that batch's label only. On 10-12, b25/b26's files were still uncommitted after dispatch,
  so another machine could have picked their 50 accounts again.
- At the end, commit and push this round's files only:
  - `tools/*/runs/*$L*` (this includes the candidates file and the approved / LinkedIn-queued markers the Batches tab reads)
  - the cohort files
  - `context/history/batch-index.jsonl`
- The next session must be able to see which accounts were used.
- Write the outcome into `context/history/outbound-kpis.md` as a dated block, in the same shape as the 10-09 block, with the speed numbers from §4 next to cursor-oct15a's.
