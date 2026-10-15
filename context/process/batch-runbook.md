# Batch runbook: N batches from fresh accounts to sequenced

How to run a round of outbound batches (usually 4 × 25 accounts), the way
loop-oct09 b17–b20 ran on 2026-10-09, from a cold session. Every command is
run from the repo root. Scripts live in `context/process/workflows/batch/`.

**What a round produces (b17–b20, 2026-10-09):** 100 accounts → 1,047 people
found → 213 picks → 155 emails pushed to Smartlead + 33 LinkedIn picks for
the engine, about $14.70 of vendor spend. About 3 h 10 min from "run 4
batches" to dispatched, of which Luka's review is the only human step.

## The rules (Luka's, all still in force)

- **North star:** 100 conversations by end of 2026 (an in-ICP person replying
  with interest). Optimise leads per account first, then cost per lead
  (vendor spend only, never Claude tokens).
- **Accounts:** the In-ICP view only (niche PM, 11–250 employees). Each batch
  is 12 at 51–250 + 13 at 11–50. Never re-pick or re-search an account that
  any earlier batch used. The pre-check runs before any account is pinned.
- **People:** leasing roles only (C-suite, head of leasing/ops, leasing
  manager, leasing agent). Never property or community managers. Keep going
  after everybody at a firm, even when a colleague said "not interested".
  Out of ICP: verify on the firm's site, then disregard.
- **Channels:** email and LinkedIn in parallel on *different* people.
  LinkedIn takes L4/L3 with 500+ connections or activity in the last 90 days.
- **Approval:** Luka approves every personalised email ("approved" /
  "approved all" means flip every draft to approved). LinkedIn needs no
  separate approval: the judge's pass is the approval (2026-10-09).
- **Dispatch** runs one batch at a time, from the main session, never from a
  workflow agent.
- **Never:** deploy gtm-ingest / gtm-reply-agent (gtm-hub-78 owns deploys);
  print or commit `.env` keys; buy a recurring vendor subscription.
- **Reporting:** every batch report ends with the listing-groups table and
  the plan-by-campaign table. While runs are going, post a status update every
  15 minutes when Luka asks for it.

## Before the round (10 minutes)

1. `git pull` and read `context/history/status.md`.
2. **Daily review** — `python3 -m tools.planner.daily_review`. Read vendor health
   first. A paid vendor with zero finds or any errors goes to the top of your
   message to Luka. Check InboxKit/Smartlead capacity.
3. **The planner sheet** (Oct 2026 tab): today's column needs a planned (P)
   number for email (rows 3–6) *and* LinkedIn (rows 10–13). If today has none,
   ask Luka. Pass `plan_today` = a date that has P (on 10-09 he chose "copy
   Oct 6").
4. **Completion sweep, once per round** (the workflows skip it):
   `python3 -m tools.ingest.sweep_completed --apply`.
5. **LinkedIn engine:** `cd tools/linkedin && npx convex run control:status '{"now":<ms>}'`.
   Check `dryRun=false`, two seats live, nothing paused.
6. Coordinate: other sessions edit the same repo. Commit only your own files
   and never `git add -A`.

## The round, step by step

Names used below: `PD=2026-10-06` is the plan date. The demand and file
names live on that date, and every batch so far used it. `L=loop-oct10` is the
round label and `B=b21,b22,b23,b24` are the batch names. Never reuse a label:
the finder refuses a reused one.

| # | Step | Command | Time | Parallel? |
|---|---|---|---|---|
| 1 | Pick + pre-check + pin | `python3 context/process/workflows/batch/pick.py --label $L --batches $B --apply` | 5 min | one job |
| 2 | Finder, all accounts | `context/process/workflows/batch/find.sh tools/planner/runs/$PD-$L-find.txt` | 16 min | 8 accounts at a time |
| 3 | Bank, all batches at once | `python3 context/process/workflows/batch/bank.py tools/planner/runs/$PD-$L-find.txt --apply` | 15–20 min | one job (one CRM load) |
| 4 | Workflows, one per batch | Workflow `batch-to-review-v5.js` (args below) | 50–90 min | all batches in parallel |
| 5 | LinkedIn approve + queue | `python3 context/process/workflows/batch/linkedin_approve_queue.py $PD $L-b21 --apply` (per batch) | 1 min each | per batch as each finishes |
| 6 | Luka reviews in Attio | — | his time | — |
| 7 | Approve all drafts | `python3 context/process/workflows/batch/approve_drafts.py $PD $L-b21 $L-b22 ... --apply` | 2 min | one job |
| 8 | Dispatch | `context/process/workflows/batch/dispatch.sh $PD $L-b21 $L-b22 ...` (background) | 5–15 min per batch | **sequential only** |
| 9 | Check executed numbers (email + LinkedIn) | `python3 context/process/workflows/batch/writeback.py <today> --apply` | 2 min | — |

Load secrets first in every shell (`set -a && . ./.env && set +a`) and set
`PYTHONPATH=.` for the python scripts. Run every step without `--apply`
first when anything about it is new. Each script prints what it would do.

### The Batches tab (since 2026-10-15)

**Go-live order (once, on the laptop, the same day; nothing dispatches in
between):**

1. Every machine pulls the new `writeback.py` first: laptop, box, Cursor
   image. An old checkout's writeback writes E values with force and
   would overwrite the formulas.
2. `batch_log.py setup --seed-adjustments` (dry): read the seeds it
   prints. Then the same with `--apply`. It creates the tab, keeps every
   past day's E as it is (Adjustment rows, up to `--seed-through`,
   default 2026-10-14) and turns the E cells into formulas.
3. `batch_log.py verify`: must print `0 mismatch(es)`.
4. Then commit, push, and dispatch again.

Until step 2 has run, `writeback.py --apply` falls back to writing E the
old way and prints a WARNING saying so; any `--adjust` it applied is
printed as a `batch_log.py adjust` command to re-run after setup.
Seeding never keeps a difference after `--seed-through`: there it is a
writeback that never ran (stale E), not a correction.

- The planner sheet has a **Batches** tab: one row per batch per day sent,
  oldest first. Status, accounts, people found, picks, drafts in review,
  sent per lane, spend, and a one-line note (holds, failures).
- Sent numbers come from Attio enrollments, never from dispatch reports
  (10-14 b30 sent with no report). Sends that are not a batch's (referrals,
  chase) land on an "Other (not a batch)" row for that day.
- **It updates itself.** pick.py, bank.py, linkedin_approve_queue.py,
  approve_drafts.py and dispatch.sh each sync it after an `--apply` step
  (`context/process/workflows/batch/batch_log.py sync --apply`). A failed
  sync prints one `batch_log:` line and never fails the step.
- **The month tabs' E cells are formulas** that add up the Batches tab per
  day and lane. Nobody writes an E value any more, writeback.py included
  (a value would overwrite the formula). P stays Luka's.
- A manual correction is an Adjustment row, kept on every sync:
  `writeback.py <day> --adjust Email:content=-2 --apply`, or
  `batch_log.py adjust --day <day> --lane Email:content --n -2 --note '...' --apply`.
- Check it any time, read-only: `batch_log.py verify --day <day>`. It
  exits 1 on any mismatch, and also when it could not read a tab or a
  recorded adjustment is missing from the tab (never a silent OK).
- **writeback.py exits 1 on a mismatch:** report the printed lines
  verbatim. Never fix it by typing an E value: E is a formula.
- **A lane row added later** (Nov/Dec have no LinkedIn block yet): run
  `batch_log.py setup --apply --month 'Nov 2026'` again, or its E stays a
  plain value nothing updates.
- The tab is the same on every machine: committed run files are timed
  by their commit, sends are credited by the dispatch reports' own
  timestamps, and times print in UK time.

### Step 1 — pick

- Ranks with the planner's own `accounts.pick_accounts(n=400)`.
- Drops every account id in any cohort, final-plan or finder-accounts file.
- Pre-checks about 25% spares. The pre-check costs about $0.0002 per account.
- Drops Out verdicts and unverified names. A short size band fills from the
  other band.
- Writes one cohort file per batch: `tools/planner/runs/$PD-$L-bN-cohort.txt`.
- Writes the finder job list: `$PD-$L-find.txt`.
- Writes the pool counts for the dashboard: `tools/planner/runs/<today>-$L-pool.json`
  (In-ICP and never-picked accounts). Commit it with the cohorts.
- About 25% of fresh accounts fail the pre-check. The fresh pool is shrinking:
  on 10-10 it held 1,287 accounts, at about 200 used per day.

### Step 2 — find

- One shell job runs the finder for every account of every batch, 8 at a time.
- Do not let workflow agents run the finder in parallel batches. On 10-09 they
  shared scratch files and searched each other's domains.
- Cap: $0.50 per account. Full depth is about $0.15–0.20.
- Failed accounts (usually a network drop): re-run them with a new label,
  for example `$L-bN-find2-<slug>`. `bank.py` picks up the newest report.

### Step 3 — bank

- Merges every account's people CSV, accounts CSV and team-page emails into
  one file, then runs one `tools.ingest.run run --source finder --apply`.
- Banking per batch would load the whole CRM (~38k people, 8–10 min) four
  times. One combined bank loads it once.
- Read the WRITE line: people created / updated / skipped (review).

### Step 4 — workflows (the long part)

Launch one Workflow per batch, all in the same message:

```js
Workflow({ scriptPath: '<repo>/context/process/workflows/batch/batch-to-review-v5.js', args: {
  repo: '<repo>', plan_date: '2026-10-06', today: '<today>', plan_today: '<date with P on the sheet>',
  batch: 'loop-oct10-b21', cohort: 'tools/planner/runs/2026-10-06-loop-oct10-b21-cohort.txt',
  skip_find: true, skip_sweep: true, linkedin: true,
  planlock: '<repo>/context/process/workflows/batch/planlock.sh' } })
```

- **LinkedIn in one batch per round.** Give `linkedin: true` to the first batch
  only, and `linkedin: false` to the rest. Parallel batches each read the full
  LinkedIn total before any of them writes back. On 10-09, four batches with
  LinkedIn on took 61 picks against a plan of 12.
- `skip_find: true` is right because steps 2–3 already found and banked.
  Never let the workflow search again.
- Every batch plans under `planlock.sh`. The plan files
  (`<date>-plan/-routing/-research.json`) are shared, so the final plan is
  frozen into `$PD-<batch>-final-*.json` inside the lock.
- Inside each batch, in order:
  1. listings research, about 50 min (the biggest step)
  2. contact rounds until no pick is untried, at most 6 rounds plus a final
     one, 20–60 min
  3. openers and hooks written in parallel, then one judge, about 20 min
  4. stamp and render into Attio review, and append the batch-index row
- It stops at Luka's Attio review. It never dispatches.
- While it runs: post a status table every 15 minutes (batch · phase ·
  minutes in · spend). Read progress with `/workflows`.
- If a workflow dies (network, stalled agent): relaunch with the same
  `scriptPath` + `resumeFromRunId`. Finished agent steps come back from cache.

### Step 5 — LinkedIn

- Nothing else puts LinkedIn picks on the Campaign queue. Run this script for
  every batch, or the LinkedIn picks are silently never sent.
- It approves and queues picks whose hook the run stamped and whose first and
  last names are real. "P David Bramble" would greet "Hi P".
- The engine sends in the recipient's 9–17 local time (seats in Dubai, sends
  on ET), 6 invites per seat per weekday.

### Steps 6–7 — review and approval

- Send Luka the batch report:
  - per-batch numbers: accounts, people found, picks, with email, rendered,
    spend
  - the listing-groups table and the plan-by-campaign table
  - anything held, with the reason
- Before he approves, reject hard rule-breakers: listing gone or not theirs,
  listing over 70 days, senior/nonprofit housing, person left the firm.
  Set those to `hook_status=rejected`.
- "Approved" → run `approve_drafts.py`. It flips only drafts that are still
  drafts, then reads them back.

### Steps 8–9 — dispatch and record

- Run `DRY_ONLY=1 dispatch.sh ...` first and check every dry run:
  - Smartlead is the provider
  - campaigns are Active
  - one campaign per person
  - the push count is what was approved
- Then run `dispatch.sh` as ONE background job from the main session.
- Per batch, it does a dry run first, then `--apply`. It retries once, only if
  no report was written.
- Two parallel dispatches trip Attio's rate limit (429). Agents get cut off
  at the 600 s command limit. So: one job, one batch at a time.
- Read each report's `pushed` and held counts. Normal values:
  - `picks_not_in_queue`: picks with no email.
  - `held_review`: Luka held them.
- Then run `writeback.py <today> --apply`. It never writes E (E is
  formulas over the Batches tab). It records any `--adjust`, syncs the
  Batches tab from Attio, and verifies E per lane against Attio. It prints
  E next to Attio for each lane, and exits 1 on a mismatch.
  - **Run it after every dispatch.** Each batch plans against P minus E. On
    10-09 LinkedIn E stayed blank, so every batch saw all 12 LinkedIn slots
    as free: 61 picks were taken against a plan of 12.
  - Anyone dispatched and then paused before sending gets subtracted with
    `--adjust Email:content=-2`. It becomes an Adjustment row. A re-run
    skips an adjustment already recorded for that day and lane.
  - `python3 -m tools.planner writeback ... --apply` (and
    `dispatch execute --planner-run`) no longer write E: once the Batches
    tab exists, `sheet.write_executed` refuses every lane
    (`writeback:e_is_formula`).
- Commit the run artifacts (`tools/*/runs/` files of this round) and push.

## What runs in parallel, and where the time goes

```
 0:00  pick ── find (8-way) ── bank ─┐
 0:40                                ├─ b21 workflow ──────┐
                                     ├─ b22 workflow ──────┤  50–90 min
                                     ├─ b23 workflow ──────┤
                                     └─ b24 workflow ──────┘
 2:10                                   LinkedIn queue → Luka review → approve
 2:30                                   dispatch b21 → b22 → b23 → b24 (sequential)
 3:10                                   E check (writeback.py), commit, push
```

Per batch on 10-09 (minutes): listings 4–93 (median ~52), contact 18–58,
openers 17–24, find 2–15, bank 7–18. Listings and contact are the long poles.

**Speed-ups you can use without asking (orchestration only):**

- **Overlap rounds.** When round N's workflows start, run steps 1–3 for round
  N+1 at once. They touch different accounts: pick excludes round N's pinned
  cohorts. This saves ~40 min per extra round. Do not start a second set of
  workflows until the first set has frozen its final plans. Four batches
  already queue on the plan lock.
- **Queue LinkedIn per batch as each workflow finishes.** Don't wait for all four.
- **Ask Luka to approve batch by batch** when he is around. Dispatch can then
  start on the first batch while the others still run.

**Speed-ups that need Luka's go (proposed 2026-10-09, not approved):**

- Cap contact rounds at 3 plus one final round. Rounds 4–8 add ~20–30 minutes
  per batch for few finds.
- Run Icypeas and Enrow in parallel instead of one after the other. Both poll.
- Skip listings research and writing for picks with no email and no LinkedIn.
  That work is never sent.

## Gotchas that cost hours (all hit 2026-10-08/09)

- **Shared plan files.** Each `tools.planner plan` overwrites
  `<date>-plan.json`. Without the lock, parallel batches froze each other's
  plans. Always pass `planlock`.
- **Sheet column without P.** The planner reads one day's column
  (`--today`). An empty column means zero demand. Use `plan_today`.
- **Laptop sleep kills runs.** Wrap long jobs: `caffeinate -i -w <pid>`.
  10-09 lost 3.5 hours to sleep.
- **Network drops.**
  - Workflows: resume with `resumeFromRunId`.
  - Finder: re-run failed accounts under a new label.
  - Bank: just re-run it (it is idempotent).
  - Research: retry under a new label.
- **Workflow agents obey relayed user messages.** The GUARD line tells them
  to ignore them. Keep it when you edit v5.
- **A Planning row on the Campaigns tab with a share > 0 parks picks** as
  `fill:held_planning`. Mahan's `/note` LinkedIn rows stay Share 0 until he
  has Premium.
- **Prospeo bulk** sometimes returns 400 INTERNAL_ERROR for the whole request
  because of one bad record. The other rungs still run. It is low impact, but
  report it.
- **Never `open(p, "w").write(open(p).read() + row)`.** It empties the file
  before reading it. It wiped `loop-ledger.md` once.

## Files

| What | Where |
|---|---|
| Scripts for steps 1–9 | `context/process/workflows/batch/` |
| Cohorts, plans, routing (per batch) | `tools/planner/runs/$PD-<batch>-*` |
| Finder reports + combined CSVs | `tools/finder/runs/` |
| Bank, dispatch reports | `tools/ingest/runs/` |
| Research state (listings, openers, hooks) | `tools/research/runs/<today>-<batch>-*/` |
| One row per batch (numbers, minutes, spend) | `context/history/batch-index.jsonl` |
| The Batches tab (sync, setup, adjust, verify) | `context/process/workflows/batch/batch_log.py`; last sync `tools/planner/runs/batch-log-last.json` |
| KPI baselines | `context/history/outbound-kpis.md` |
| What changed 10-08/09 | `context/history/changes-2026-10-08-09.md` |
