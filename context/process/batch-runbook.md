# Batch runbook: N batches from fresh accounts to sequenced

> **HOLD (Luka, 2026-10-25): do not run any batches, on either system (Claude Code or Cursor), until the sales relaunch.**
> Sales email is being redesigned as a hook x lead-magnet system (`context/process/decisions.md`, 2026-10-25). Running a batch now would park sales picks and mark their firms used, so they could never get the new email. Podcast, advice and LinkedIn picks pause too, by Luka's choice. Lift this only when Luka says sales is relaunched.
> Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.
>
> Phase 1 live 2026-10-29: hook x magnet plumbing; rounds held until phase 2 content (Luka 2026-10-29: "Accept all, go live").

How to run a round of outbound batches (usually 4 × 25 accounts), the way
loop-oct09 b17–b20 ran on 2026-10-09, from a cold session. Every command is
run from the repo root. Scripts live in `context/process/workflows/batch/`.

**What a round produces (b17–b20, 2026-10-09):** 100 accounts → 1,047 people
found → 213 picks → 155 emails pushed to Smartlead + 33 LinkedIn picks for
the engine, about $14.70 of vendor spend. About 3 h 10 min from "run 4
batches" to dispatched, of which Luka's review is the only human step.

**Since 2026-10-16 the vendor steps run in parallel** (commit `2175ed94`,
Luka: "Go"): people search 16 accounts at a time behind a spend guard, email
lookups 8 people at a time on a 3-vendor waterfall, the bank saves each
company once, and dispatch does one dry run per batch on the batch's own
people. Same steps, same commands, same checks. What changed, every off
switch, and what to measure: "Speed-up 2026-10-16" below.

## The rules (Luka's, all still in force)

- **North star:** 100 conversations by end of 2026 (an in-ICP person replying
  with interest). Optimise leads per account first, then cost per lead
  (vendor spend only, never Claude tokens).
- **Accounts:** niche PM, in size: icp_status In ICP at any vendor size
  below 251-1K (blank or 1-10 count as 11–50), or 11–250 by vendor size when
  unverified (Luka 2026-10-21, Rule 10). Each batch is 12 at 51–250 + 13 at
  11-50; a short 51-250 band fills from 11-50. Any past firm may be picked
  again (Luka 2026-10-25); one already in an unsent round is held back, and
  the bank never pays to search it a second time. The 90-day rule protects
  each person. The pre-check runs before any account is pinned.
- **People:** leasing roles only (C-suite, head of leasing/ops, leasing
  manager, leasing agent). Never property or community managers. Keep going
  after everybody at a firm, even when a colleague said "not interested".
  Out of ICP: verify on the firm's site, then disregard.
- **Channels:** email and LinkedIn in parallel on *different* people.
  LinkedIn takes L4/L3 with 500+ connections or activity in the last 90 days.
- **Approval:** Luka approves every personalised email ("approved" /
  "approved all" means flip every draft to approved). LinkedIn needs no
  separate approval: the judge's pass is the approval (2026-10-09).
  Auto-approving emails is **not** a standing rule (Luka 2026-10-16: "not
  yet"): every email batch still waits for his words. Luka may edit a
  draft before approving; his text goes out exactly as he wrote it, no
  code check runs on his own edit. An approved email never expires, so it
  still dispatches even if the actual push happens days later. Rounds run
  on demand, never on a fixed schedule.
- **Speed work is the agent process only.** Email capacity and the
  prospecting plan are Luka's (2026-10-16). Never change round size, batch
  count or sending volume to make a round faster.
- **Two batch systems, one round at a time.** Cursor cloud agents run the
  same rounds on the same tools (`context/process/workflows/batch-cursor/`,
  labels `cursor-*`; Luka, 2026-10-13: keep both). Never pick while a round
  of either system is open (Before the round, step 2), and never run a
  second round the same day without Luka's explicit go.
- **Dispatch** runs one batch at a time, from the main session, never from a
  workflow agent, and never while the other system is dispatching.
- **Never:** deploy gtm-ingest / gtm-reply-agent (gtm-hub-78 owns deploys);
  print or commit `.env` keys; buy a recurring vendor subscription.
- **Reporting:** every batch report ends with the listing-groups table and
  the plan-by-campaign table. While runs are going, post a status update every
  15 minutes when Luka asks for it.

## Before the round (10 minutes)

0. **Outreach copy must be fresh.** `python3 -m tools.ingest.outreach_copy check`
   prints `outreach copy: FRESH oc-... (exported ...)` on the first line. This
   is sales email 1's one config (the hook x magnet sheet export): the
   picker itself refuses before any account is pinned on `STALE` or `ERROR`.
   Luka runs `outreach_copy export --apply` to fix it; never do it yourself.
1. `git pull` and read `context/history/status.md`.
2. **No round open on either system.** Read the planner sheet's **Batches**
   tab (or run `context/process/workflows/batch/batch_log.py sync` with no
   `--apply`: it prints every row and writes nothing). Both systems sync it
   at every stage, so it is the one view of both. A batch, `loop-*` or
   `cursor-*`, whose Status is not **Sent** or **Failed** and whose Updated
   time is in the last 12 hours means a round is open:
   - Picking accounts, Finding people, Saving to CRM, Finding emails &
     research, Writing emails, Sending: a round is running. Wait.
   - Waiting for you: a round is in Luka's review. Start another only on his
     explicit go (the second-round rule above).
   - Stalled: tell Luka, never pick past it.

   A dead batch that never sent is retired by adding it to
   `context/process/workflows/batch/archived-batches.json` (batch → why) and
   committing: the next sync drops it from the tab, on every machine (deleting
   its files never would; the merge keeps rows a machine doesn't know). A
   Cursor round's own state is
   `tools/planner/runs/<PD>-<label>-round-state.json` on main.
3. **Daily review** — `python3 -m tools.planner.daily_review`. Read vendor health
   first. A paid vendor with zero finds or any errors goes to the top of your
   message to Luka. Then the spend guard, free and read-only:
   `python3 -m tools.finder.spend_guard`. `REFUSE` (Apify under $10 left of
   its monthly cap) means no round: tell Luka, `find.sh` would stop anyway.
   `warn Findymail has no capacity` does not block (the waterfall skips
   Findymail), but it goes at the top of your message too: until Luka funds
   it, every email comes from Prospeo and Anymailfinder.
   Check InboxKit/Smartlead capacity: the newest dispatch
   report (`tools/ingest/runs/*-dispatch*.json`) has
   `report.capacity.daily_send_capacity`, the most the mailboxes on live
   campaigns can send in a day. Follow-ups use it too.
4. **The planner sheet** (Oct 2026 tab): today's column needs a planned (P)
   number for email (rows 3–6) *and* LinkedIn (rows 10–13). If today has none,
   ask Luka. Pass `plan_today` = a date that has P (on 10-09 he chose "copy
   Oct 6").
5. **Completion sweep, once per round** (the workflows skip it):
   `python3 -m tools.ingest.sweep_completed --apply`.
6. **LinkedIn engine:** `cd tools/linkedin && npx convex run control:status '{"now":<ms>}'`.
   Check `dryRun=false`, two seats live, nothing paused.
7. Coordinate: other sessions edit the same repo. Commit only your own files
   and never `git add -A`.

## The round, step by step

Names used below: `PD=2026-10-06` is the plan date. The demand and file
names live on that date, and every batch so far used it. `L=loop-oct10` is the
round label and `B=b21,b22,b23,b24` are the batch names. Never reuse a label:
the finder refuses a reused one.

| # | Step | Command | Time | Parallel? |
|---|---|---|---|---|
| 1 | Pick + pre-check + pin + push | `python3 context/process/workflows/batch/pick.py --label $L --batches $B --apply` | 5 min | one job; the ICP pre-check asks 32 accounts at once |
| 2 | Spend guard, then finder on all accounts | `context/process/workflows/batch/find.sh tools/planner/runs/$PD-$L-find.txt` | ~12 min per 100 accounts (ESTIMATE; 4.6 min for 25 on 10-16, 24.3 min per 100 at 8) | 16 accounts at a time |
| 3 | Bank, all batches at once | `python3 context/process/workflows/batch/bank.py tools/planner/runs/$PD-$L-find.txt --apply` | 10–15 min per 100 (ESTIMATE; 10-16: 10.2 min for 25 accounts, mostly the one CRM load; 15–20 min per 100 before) | one job (one CRM load); each company saved once |
| 3b | Hiring signal, only when H2 (a hiring hook) is Live | `python3 -m tools.research hiring --cohort <cohort file> --label $L-hiring --cap-usd <0.05 x batches> --apply` | a few minutes, off the critical path | one job; skipped when no Live hiring hook, or when the batch's hiring-facts file already exists |
| 4 | Workflows, one per batch | Workflow `batch-to-review-v5.js` (args below) | 50–90 min (10-09; the contact part is faster since 10-16, to be measured) | all batches in parallel; email lookups 8 at a time inside each |
| 5 | LinkedIn approve + queue | `python3 context/process/workflows/batch/linkedin_approve_queue.py $PD $L-b21 --apply` (per batch) | 1 min each | per batch as each finishes |
| 6 | Luka reviews in Attio | — | his time | — |
| 7 | Approve all drafts | `python3 context/process/workflows/batch/approve_drafts.py $PD $L-b21 $L-b22 ... --apply` | 2 min | one job |
| 8 | Dispatch: the gate (one dry run per batch), then the push | `DRY_ONLY=1 context/process/workflows/batch/dispatch.sh $PD $L-b21 $L-b22 ...`, check it, then the same without `DRY_ONLY` (background) | was 5–15 min per batch (mostly the whole-queue read, gone since 10-16); new number in "MEASURED RESULTS" | **sequential only** |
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

**After the Status/Progress change (2026-10-15, once):** every machine pulls
first; then ONE machine runs `batch_log.py setup` (dry), then
`batch_log.py setup --apply`. It rewrites the month tabs' E formulas to find their column by header name (so a
column move can never break E) and hides the `Updated at` column, which syncs
on different machines use to keep the newest row. Then `batch_log.py verify`.

- The planner sheet has a **Batches** tab: one row per batch per day sent,
  oldest first. Status, Progress, accounts, people found, picks, drafts in
  review, sent per lane, spend, and a one-line note (holds, failures).
- **Status is the batch's stage now; Progress is how far it is inside that
  stage** (Luka, 2026-10-15: he watches the sheet during a round). In order:
  Picking accounts → Finding people ("12 of 25 accounts") → Saving to CRM →
  Finding emails & research ("email round 2 of 6") → Writing emails ("18 of
  44 written") → Waiting for you ("44 drafts": in Luka's Attio review) →
  Sending ("20 of 44 sent") → Sent. Stalled = nothing new for 3 hours (never
  while waiting for Luka); Failed = an explicit failure, with the reason.
- Sent numbers come from Attio enrollments, never from dispatch reports
  (10-14 b30 sent with no report). Sends that are not a batch's (referrals,
  chase) land on an "Other (not a batch)" row for that day.
- **It updates itself, at every stage boundary.** Every step runs the same
  line, `context/process/workflows/batch/batch_log.py sync --apply --quiet --min-interval-s 120`:
  - pick.py: when the pick starts and when the cohorts are pinned
  - find.sh: after every account, and at the end
  - bank.py: when the bank starts and when it ends
  - each contact round (start and end) and the frozen final plan: v5's
    contact agent, or contact_driver.py
  - v5: listings done, openers done, hooks written and judged, review render
  - linkedin_approve_queue.py, approve_drafts.py: after their marker
  - dispatch.sh: per batch at the start, after the dry run, after the apply
    (never with `DRY_ONLY=1`)

  A call within 120 s of the last sync is skipped, and leaves one trailing
  sync behind, so the last change always shows. A failed sync prints one
  `batch_log:` line and never fails the step. Dry runs of pick.py, bank.py,
  approve_drafts.py, linkedin_approve_queue.py and contact_driver.py do not
  sync, nor does `DRY_ONLY=1 dispatch.sh`.
- **Markers** (counts, labels and times; never a person's name or email)
  tell the tab what Attio alone can't:
  - `tools/planner/runs/$PD-$L-candidates.json` (pick.py `--apply`) lists the
    round's batches and when the pick started (Picking accounts).
  - `tools/ingest/runs/<today>-<batch>-approved.json` (approve_drafts.py
    `--apply`): approved and rendered counts (Sending). Only a batch with at
    least one approved email gets one.
  - `tools/ingest/runs/<today>-<batch>-linkedin-queued.json`
    (linkedin_approve_queue.py `--apply`): LinkedIn picks queued.

  Commit them with the batch's run files (they match `tools/*/runs/*<label>*`),
  so every machine's sync sees the same stage. A marker that can't be
  written prints one `batch_log:` line and never fails the step.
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
- **The Daily tab** (2026-10-15): the same sync rebuilds it, one row per day
  (contacted, sent, accounts used and left, new conversations). It is the
  Prospecting dashboard's only source; never edit it by hand. Only the
  laptop or the box can create it if it goes missing: the Cursor sheet
  helper can't add a tab.

### Step 1 — pick

- Ranks the whole universe with the planner's own `accounts.pick_accounts`,
  uncapped, before taking candidates (a capped top 400 filled up with used
  accounts, 2026-10-21; fixed).
- Holds back only accounts in a round that is still open (`open_ids`): a
  candidates file started on or after 2026-10-26 whose batch is neither
  archived nor already dispatched. Any past firm from a closed round may be
  picked again; it reuses the bank instead of paying to search it twice.
- Pre-checks about 25% spares. The pre-check costs about $0.0002 per account.
- Drops Out verdicts and unverified names. A short size band fills from the
  other band.
- Writes one cohort file per batch: `tools/planner/runs/$PD-$L-bN-cohort.txt`.
- Writes the finder job list: `$PD-$L-find.txt`.
- Writes the pool counts for the dashboard: `tools/planner/runs/<today>-$L-pool.json`
  (In-ICP and never-picked accounts).
- With `--apply`, the candidates file `$PD-$L-candidates.json` also names the
  round's batches and when the pick started (the Batches tab shows them as
  Picking accounts until their cohorts exist).
- **The pick reaches GitHub before the people search** (coexistence rule 2,
  DESIGN-v3): right after `--apply`, `pick.py` commits and pushes the pick's
  files itself: the cohort files, `$PD-$L-find.txt`, `$PD-$L-candidates.json`,
  the pool json and the pre-check reports (the set Cursor's `round.py`
  pushes). The other system's `pick.py` skips only accounts it can see on
  main. Read its `git:` line before step 2: `git: pick files committed and
  pushed to main` is the go. `!!! PICK FILES NOT ON GITHUB` lists the files:
  commit and push exactly those yourself before `find.sh`, never
  `git add -A`. It commits only from a checkout on `main`.
- A `pick.py --apply` that died before the cohorts were pinned (for example
  the pre-check failed) leaves its batches on Picking accounts, then
  Stalled: re-run it with the same `--label` and `--batches` (it rewrites
  the candidates file). A batch that will never run: remove it from that
  file's `batches` list.
- About 25% of fresh accounts fail the pre-check. The fresh pool is shrinking:
  on 10-10 it held 1,287 accounts, at about 200 used per day.

### Step 2 — find

- One shell job runs the finder for every account of every batch, 16 at a time
  (`FIND_PARALLEL`, default 16). It runs the spend guard first
  (`tools/finder/spend_guard.py`): Apify under $10 left this cycle refuses
  before any account; a Findymail warning only prints.
  The guard reads `.env` the same way each finder worker does;
  `SPEND_GUARD=0` skips it (only on Luka's word). A guard that cannot read a
  balance prints a warn and never blocks.
- Do not let workflow agents run the finder in parallel batches. On 10-09 they
  shared scratch files and searched each other's domains.
- Cap: $0.60 per account (`find.sh`). Full depth is about $0.15–0.20
  (10-16: $1.39 for 25 accounts).
- Read the last line, `finder: N ok / M failed`, and the per-account
  `exit` lines in `tools/planner/runs/$PD-$L-find-find.log`.
- Failed accounts (usually a network drop): re-run each once with the
  command `find.sh` runs per account, under the same label plus `-r2`:
  `python3 -u -m tools.finder find --account <domain> --label
  $L-bN-find-<slug>-r2 --cap-usd 0.60`. `bank.py` takes each account's
  newest `*-<batch>-find-<slug>*.json`, so it picks up `-r2` (Cursor's
  `round.py` names its retries the same way). A `find2-<slug>` label, the
  old advice, does not match that pattern: the bank would never read it.
- **Fixed 2026-10-16: `label: row ... arrived twice`.** It failed an
  account's whole find when the LinkedIn page repair's second people pull
  returned people the first pull had already returned (13 reports, 8
  accounts, 10-09 to 10-16). `tools/finder/find.py` `_repair_step` now
  drops those repeats before the label stage and flags the pull
  `linkedin:duplicate_profile` with the count. vastland.com, which failed
  twice in loop-oct16-b32, now ends balanced with 1 person, $0.008 from a
  cached pull
  (`tools/finder/runs/2026-10-16-canary-oct16-fix-find-vastland-com.json`).
- Any other failure keeps the rule above: retry once under `-r2`. An
  account whose retry fails too has no people CSV, so the bank adds nobody
  from it (it is not in the bank's `missing [...]` line either, since a
  report exists). Name it in the batch report as the reason for any
  accounts bar it misses. Never hand-edit the finder files.

### Step 3 — bank

- Merges every account's people CSV, accounts CSV and team-page emails into
  one file, then runs one `tools.ingest.run run --source finder --apply`.
- Banking per batch would load the whole CRM (~38k people, 8–10 min) four
  times. One combined bank loads it once.
- Read the WRITE line: people created / updated / skipped (review).
- **Each company is saved once per run** (2026-10-16,
  `tools/ingest/write.py` `plan_company_writes`). Many people share one
  company, so the old bank saved the same company once per person:
  cursor-oct15a made 872 company updates for 94 companies. The bank report
  (`tools/ingest/runs/<today>-$L-bank.json`) shows it as
  `report.company_writes`: `updated` should be about the number of
  companies, `repeated` the saves skipped (10-16: 24 updated, 207 repeated).
  `report.throttled.attio` should be 0. `DEDUPE_COMPANY_WRITES=0` restores
  one save per row.
- A record create that gets a server error or no answer is never sent again
  (`tools/ingest/attio.py`, `AttioCreateUnconfirmed`): a re-send could make a
  duplicate. Only a 429 is retried. Re-running the bank is still safe (it is
  idempotent).

### Step 3b - hiring signal (only when H2 is Live)

- Skip this step whenever `outreach_copy check --json <path>`'s `live_hooks`
  (read from `<path>`) has no entry with signal hiring, or when this
  batch's hiring-facts file already exists. A `hiring: off` first line or
  a `VENDOR FAILED` red flag is normal, never a reason to stop the round.
- Window (`posted_within_days`, `title_has`, `title_not`) comes from the
  Live hiring hooks' criteria on the sheet, never a hard-coded number: the
  minimum `posted_within_days`, the union of `title_has`, the intersection
  of `title_not`.
- Pass its output file, `tools/research/runs/<T>-<L>-hiring-facts.json`, to
  step 4's workflow as `hiring_facts`.
- Full contract: `tools/research/docs/hiring.md`.

### Step 4 — workflows (the long part)

Launch one Workflow per batch, all in the same message:

```js
Workflow({ scriptPath: '<repo>/context/process/workflows/batch/batch-to-review-v5.js', args: {
  repo: '<repo>', plan_date: '2026-10-06', today: '<today>', plan_today: '<date with P on the sheet>',
  batch: 'loop-oct10-b21', cohort: 'tools/planner/runs/2026-10-06-loop-oct10-b21-cohort.txt',
  skip_find: true, skip_sweep: true, linkedin: true,
  hiring_facts: 'tools/research/runs/<T>-<L>-hiring-facts.json',   // from step 3b; omit when that step was skipped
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
     one (20–60 min on 10-09; faster since 10-16, to be measured)
  3. openers and hooks written in parallel, then one judge, about 20 min
  4. stamp and render into Attio review, and append the batch-index row
- It stops at Luka's Attio review. It never dispatches.
- **The email waterfall since 2026-10-16** (`tools/finder/config.json`):
  - 3 vendors in this order: Findymail, Prospeo, Anymailfinder. Icypeas and
    Enrow are out (Luka 2026-10-16: "Okay go"; 2 sendable emails in 1,216
    lookups over 4 rounds). Zero calls from them is expected, not an alarm.
  - Findymail and Anymailfinder look up 8 people at a time
    (`max_concurrent`); Prospeo stays a bulk call of up to 50 people, and on
    a 429 it waits once for its minute to reset (up to 60 s). Results are
    handled in the input order.
  - A 429 ("slow down") is never read as "out of credits". It is retried
    with Retry-After and jitter; still throttled = an error, and that person
    moves to the next vendor. Only real refusals count to the 3-refusal stop.
  - Prospeo never gets a numbers-only company LinkedIn id (the cause of its
    HTTP 400 `INTERNAL_ERROR` answers; the plan counted 171): a Prospeo
    `400 error` in `vendor_http_status` now is a regression. `400 not_found`
    is Prospeo's normal "no match" answer (`NO_MATCH`), not an error:
    loop-oct16-b32's late rounds show it.
  - A Findymail with no capacity refuses (HTTP 402), the 3-refusal stop
    turns it off for that round, and the others carry on (live test 1 on
    10-16 ran that way).
  - Every contact report (`tools/finder/runs/*-$L-bN-c<k>-contact.json`)
    has `report.throttled` (the 429s it recovered from, per vendor; absent
    = 0) and `report.vendor_http_status` (per vendor, per status).
- While it runs: post a status table every 15 minutes (batch · phase ·
  minutes in · spend). Read progress with `/workflows`.
- If a workflow dies (network, stalled agent): relaunch with the same
  `scriptPath` + `resumeFromRunId`. Finished agent steps come back from cache.
- **If a batch's contact agent gets cut off** (about 55+ picks: round 1
  outlasts an agent; b27/b28 on 10-14 ended "contact step incomplete
  twice"): run that batch's contact stage from the main session instead, as
  one background job (`caffeinate -i -w <pid>` on the laptop):

  ```bash
  python3 context/process/workflows/batch/contact_driver.py --batch $L-b21 \
      --facts tools/research/runs/<today>-$L-b21-listings-facts.json \
      --plan-today <date with P> --out /tmp/gtm-hub-$L-b21-contact.json --apply
  ```

  - It is dry by default: without `--apply` it only prints what it would
    run (round-1 size, cap, budget left) and exits before any plan, paid
    lookup, file write or sync; run that first.
  - It calls the same `tools.finder contact`, so it gets the same 3-vendor,
    8-at-a-time waterfall.
  - `--plan-today` is required: the same `plan_today` the workflow was given.

  - Add `--facts tools/finder/runs/<today>-$L-b21-presence-presence-facts.json`
    for the LinkedIn batch (presence read).
  - Same steps as v5's contact prompt, same plan lock, same $2.00 budget.
    A round with a report is never re-run; a killed round re-runs under its
    own label and reuses the finds it already paid for.
  - It syncs the Batches tab before and after every round and after the freeze.
  - Then relaunch the workflow with the same args plus `resume_from:
    'contact'`, and `find`, `presence_ok` and `facts_path` taken from the
    stopped run's result (the "contact step incomplete twice" stop returns
    them), and `contact` (the driver's `--out` json). It skips the contact
    agent and goes on from listings2/prep.

### Step 5 — LinkedIn

- Nothing else puts LinkedIn picks on the Campaign queue. Run this script for
  every batch, or the LinkedIn picks are silently never sent.
- Guard (2026-10-19, bug P6): `dispatch.sh` prints `!!! WARNING
  linkedin-not-queued: <batch> has N LinkedIn picks ...` when a batch's
  final plan has LinkedIn picks but no `*-<batch>-linkedin-queued.json`
  marker (`linkedin_guard.py`). Warn only: it never blocks or queues. Put
  the line at the top of the batch report, next to vendor health.
- It approves and queues picks whose hook the run stamped and whose first and
  last names are real. "P David Bramble" would greet "Hi P".
- The engine sends in the recipient's 9–17 local time (seats in Dubai, sends
  on ET), 6 invites per seat per weekday.

### Steps 6–7 — review and approval

**Before you send the report, check every batch against the bars and run
the seven output checks.** These are the same bars and checks the Cursor
system computes in code (`batch-cursor/round_report.py`), so the two
systems' rounds compare like for like.

| Measure (per 25-account batch) | Bar | 10-09 range |
|---|---|---|
| Accounts | 25 = 12 at 51–250 + 13 at 11–50, all pre-checked, none used before | — |
| Target-role people banked | ≥ 190 | 193–250 |
| Picks in the final plan | ≥ 48 | 49–59 |
| Email picks with a verified email | ≥ 38 | 41–44 (b17: 29, Prospeo errors) |
| Personalised emails rendered for review (with an address) | ≥ 20 | 19–31 |
| Vendor spend | ≤ $4.50 | $1.25–5.34 |
| LinkedIn picks (the LinkedIn batch only) | 4–12 | 4–11 |
| After approval: emails pushed | ≥ 35 | 32–47 |

If a batch misses a bar, say which one and why, with evidence from its run
reports. Don't paper over it.

Output checks. List every hit, with the person and the file it is in:

1. **Greeting names.** No greeting name may be one letter or an initial.
   The code greets "C David Barton" as David and holds a person with no
   usable first name as `preflight:no_first_name`; list every such hold.
2. **Email domains.** Every pick whose email domain differs from the
   account's domain, with both domains. Luka decides. (A foreign country
   domain is already rejected.)
3. **No review row without an email address.** The render stops them as
   `review:no_email`; report the count (0 rendered expected).
4. **Out-of-ICP accounts**, with evidence: every account the research or the
   judge held as outside the ICP or commercial only. Mixed commercial and
   residential is **In**. Pure office, retail or industrial, HOA-only,
   short-term rentals, housing authorities, nonprofit housing and senior
   living are **Out**. Never change `icp_status` yourself; Luka decides.
5. **Copy rules.** Every opener and hook follows `.claude/skills/human-copy`
   and `.claude/skills/outreach-hooks`: no em or en dashes, no "I came across
   / saw / noticed", no explaining their business to them, a clear ask where
   the template requires one, and no hook or opener built on religion,
   family, health or age (health added 2026-10-16).
6. **Full company names.** No hook line, opener or magnet line may use a
   firm's full legal name; short name only
   (`reply_text.short_company_name`). List every hit, with the person and
   the full name it used.
7. **Email 1 rules.** Every sales hook line follows `email1_tables.rule_hits`:
   the magnet line sent word for word (never altered or shortened), the
   subject matching the hook's filled subject, and no `check_email1`
   finding or flag left open (em dash, says "ai", an unfilled variable, an
   invented number, a missing signal, a bad join). List every hit.

- Send Luka the batch report:
  - first line: `System: Claude Code v5`, so it compares with the Cursor
    round reports (DESIGN-v3 coexistence rule 6)
  - per-batch numbers: accounts, people found, picks, with email, rendered,
    spend, and every bar missed
  - every output-check hit, and anything held, with the reason
  - the listing-groups table and the plan-by-campaign table
- Before he approves, reject hard rule-breakers: listing gone or not theirs,
  a sales hook line with a listing over the hook's `listing_days` max from
  the sheet (never a fixed day count for the hook line), an opener's
  listing over 70 days (unchanged, F9.6), senior/nonprofit housing, person
  left the firm. Set those to `hook_status=rejected`.
- **If Luka names a magnet or hook swap for a person during review, run it
  now, before `approve_drafts`:**
  `python3 -m tools.ingest.sales_campaigns set-magnet --person <RID> --magnet <id> [--hook <id>] --apply`.
  Dry by default; prints every field before and after; refuses an unknown
  magnet id or one already sent to that person. It never touches the
  Subject or the body Luka wrote, so it never rewrites the magnet line
  itself: it rewrites send_vars `_magnet_id` (and `_hook_id` with
  `--hook`) and `_config_version`, refills `email_2` and `email_3` through
  the config, and rewrites the review_email `Pair:` header line. Caught
  only after dispatch: the same command also updates the enrollment and
  the reply agent's cache, but Smartlead's `email_2`/`email_3` keep the
  old text until `sales_campaigns unpush --fix`, which needs Luka's word
  for a real prospect (D18).
- "Approved" → run `approve_drafts.py`. It flips only drafts that are still
  drafts, then reads them back. When the approval reaches you through
  someone else (Grok on the box), pass Grok's relay line verbatim as
  `--approval '<line>'` (format in the box prompt §5.1, the same line Cursor's
  dispatch requires). It prints `REFUSED` and approves nothing when the line
  holds or negates, names another round, or lists other batches.

### Steps 8–9 — dispatch and record

**One dry run per batch (since 2026-10-16).** Before, each batch had two
dry runs on this path (the gate and `dispatch.sh`'s own) and three on
Cursor's (a preview too), and every run re-read the whole Campaign queue:
cursor-oct15a spent 57 min in dispatch, 16 runs of which 12 were dry, 25 min
of it queue reads. Now:

1. **Approve first** (step 7), then run the gate, so the gate sees the
   approved drafts: `DRY_ONLY=1 dispatch.sh $PD $L-b21 $L-b22 ...`. It
   dry-runs every batch, prints each one's counts, and writes
   `tools/ingest/runs/<today>-<batch>-dispatch-dry-check.json`. It never
   syncs the Batches tab and writes nothing to Attio or Smartlead.
2. **Check every batch's dry run** (the gate):
   - Smartlead is the provider
   - campaigns are Active, or Draft with the pre-flight flag
     `preflight:draft_needs_activation`: the leads wait in the Draft until it
     is activated, and dispatch never activates. Tell Luka by name which Draft
     campaigns need his go (Cursor's dispatch gate passes the same Drafts and
     asks the same, `round_dispatch.py`). Any other non-Active campaign: stop.
   - one campaign per person
   - every sales email pick routes to one of the 4 magnet campaigns, and the
     old 5 legacy sales campaigns get 0
   - the push count is what was approved
   - a batch that fails: stop and tell Luka, verbatim. Send none of the
     batches until he says which go.
3. **One dispatch at a time across both systems:** right before the push,
   check the Batches tab again. No batch of the other system may show
   **Sending**.
4. **Push:** `dispatch.sh $PD $L-b21 $L-b22 ...` as ONE background job from
   the main session. Per batch it takes that batch's gate report as its one
   dry run when the report is under 60 minutes old (it prints `== <batch>:
   one dry run per batch, the gate's: <file>`) and goes straight to the
   `--apply`. An older report (the gate ran over an hour before, or the
   earlier batches took long): it dry-runs that batch again first, which is
   safe, only slower. The apply's own pre-flight checks every person before every push
   either way. It retries the apply once, only if no report was written.
- **Each run reads only the batch's own people** (`--scope batch`, the
  default; the rest of the queue stops `dispatch:not_in_batch`). The report
  says `report.scope: "batch"`.
- The Cursor system runs the same gate per batch, right before that batch's
  push (`round_dispatch.py`): a failing gate there stops that batch and every
  later one, and the earlier ones have already gone. The Claude Code path
  checks every batch's gate before the first push.
- Two parallel dispatches trip Attio's rate limit (429). Agents get cut off
  at the 600 s command limit. So: one job, one batch at a time.
- Read each report (`tools/ingest/runs/<today>-<batch>-dispatch.json`):
  `pushed` and the held counts. Normal values:
  - `picks_not_in_queue`: picks with no email.
  - any `!!! WARNING linkedin-not-queued` line from `dispatch.sh` goes at
    the top of the batch report (step 5's guard).
  - `held_review`: Luka held them.
  - `report.throttled`: the 429s recovered per provider, 0 expected.
  - `report.ratelimit_min_remaining.smartlead`: the lowest Smartlead
    headroom seen (our key allows 200 a minute); under 80 goes in the report.
- Smartlead's daily-cap read is one analytics scan per run; the second scan
  for LinkedIn invitations is skipped for Smartlead
  (`tools/ingest/smartlead.py`, `reports_invitations = False`).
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
- Commit the run artifacts (`tools/*/runs/` files of this round, the
  candidates file and the approved / linkedin-queued markers included) and push.
- **A wrong magnet or hook, named by Luka:** `set-magnet` (Steps 6-7 above)
  runs before `approve_drafts`, so by this point it is already done, not a
  dispatch-time step.
- **The 4 magnet campaigns start Active only on Luka's go**, once a real
  per-lead batch has already dispatched into them and a read-back shows
  every field equal:
  `python3 -m tools.ingest.sales_campaigns activate --env prod --batch <B> [--batch <B2>] --apply`.

## What runs in parallel, and where the time goes

```
 0:00  pick ── guard ── find (16-way) ── bank ─┐
 0:30 (ESTIMATE)                               ├─ b21 workflow ──────┐
                                               ├─ b22 workflow ──────┤  50–90 min (10-09)
                                               ├─ b23 workflow ──────┤
                                               └─ b24 workflow ──────┘
                                                  LinkedIn queue → Luka review → approve
                                                  gate (DRY_ONLY, all batches) → dispatch b21 → b22 → b23 → b24
                                                  E check (writeback.py), commit, push
```

Per batch on 10-09 (minutes): listings 4–93 (median ~52), contact 18–58,
openers 17–24, find 2–15, bank 7–18. Listings and contact are the long poles.
The 10-16 code shortens find, bank, contact and dispatch; listings research
is unchanged. New clock times go in "MEASURED RESULTS" below once measured.

**Speed-ups you can use without asking (orchestration only):**

- **No overlapping rounds** (this was a speed-up until the two systems ran
  side by side). Round N+1 waits until no round is open on either system
  (Before the round, step 2), and a second round the same day needs Luka's
  explicit go. Two rounds planning at once
  each read the same P minus E and overshoot it (61 LinkedIn picks against
  12 on 10-09), and parallel picks chose the same accounts four times on
  10-13.
- **Queue LinkedIn per batch as each workflow finishes.** Don't wait for all four.
- **Ask Luka to approve batch by batch** when he is around. Dispatch can then
  start on the first batch while the others still run.

**Speed-ups that need Luka's go (not approved):**

- Email lookups first, then listings research only for planned accounts
  (his 10-09 idea; cursor-round-analysis "needs your call" #2). 22% of
  researched accounts on cursor-oct15a were never used.
- Prepare round N+1 while round N runs (#4). It breaks the one-round-at-a-time
  rule, so never on your own.
- Auto-approving emails: "not yet" (Luka 2026-10-16).

**Kept on purpose** (`context/research/cursor-round-analysis-2026-10-16.md`
§5): the judge, one batch at a time with a check before every push, the 6
lookup rounds plus the final one (after the 10-16 code each late round is
about a minute), and the model.

## Speed-up 2026-10-16: what changed, off switches, what to measure

**Why:** cursor-oct15a took 3 h 56 min, and about 70% of it was our code
waiting on vendors one call at a time; AI was about 22%
(`context/research/cursor-round-analysis-2026-10-16.md`). Every vendor has
5–30× headroom at the new numbers; Attio and Smartlead get fewer calls, not
more (`context/research/parallelization-plan-2026-10-16.md`). Luka gave the
go on 2026-10-16 ("Go"; Icypeas and Enrow out: "Okay go"). Same output, same
checks: only the waiting changed. The code is shared, so both batch systems
got it.

### What changed

| Step | Before 10-16 | Now | Code |
|---|---|---|---|
| ICP pre-check (pick) | 8 accounts at once | 32 | `tools/finder/config.json` `icp.max_concurrent` |
| Before people search | no check | spend guard: Apify under $10 refuses, Findymail without capacity warns | `tools/finder/spend_guard.py`, run by `find.sh` (Cursor: `batch.py check`) |
| People search | 8 accounts at a time | 16 | `workflows/batch/find.sh` `FIND_PARALLEL` |
| Email lookups | one person per call, 5 vendors | Findymail and Anymailfinder 8 at a time; 3 vendors | `config.json` `finder_order`, `max_concurrent`; `tools/finder/finders.py` |
| A vendor 429 | read as "out of credits" (3 = vendor off for the run) | retried with Retry-After and jitter; never a refusal | `tools/finder/http.py`, `finders.py` |
| Prospeo | a numbers-only LinkedIn id gave HTTP 400 `INTERNAL_ERROR` on the whole 50-person call (171 in the plan's count; oct14a-b4 the worst) | never sent | `finders.py` |
| Bank | one company save per person row (872 for 94 companies) | once per company | `tools/ingest/write.py`, `run.py` |
| Attio client | Retry-After in seconds only; a create re-sent after a 5xx | dates too; a create is never re-sent | `tools/ingest/attio.py` |
| Dispatch | 2 dry runs per batch here, 3 on Cursor, each reading the whole queue (3,498 people) | 1 dry run per batch, the batch's people only | `workflows/batch/dispatch.sh`, `tools/ingest/dispatch.py` |
| Smartlead | 2 analytics scans per run | 1 | `tools/ingest/smartlead.py` |
| Research discover (hooks prepare) | 1 person at a time, Exa 4/s per process | 4 people at a time, Exa 2/s per process (4 batches stay under Exa's 10/s) | `tools/research/discover.py`, `exa.py` |
| Cursor waves | every running stage held a wave 120 s | only stages with jobs, 180 s | `batch-cursor/round.py` (Cursor only) |
| Run reports | 429s invisible | `throttled: {vendor: n}` in find, contact, bank and dispatch reports (absent = 0) | — |

### Off switches (each restores the old behaviour)

Use one only when the new behaviour is the evidenced cause of a failure
(for example a 429 storm in `throttled`), and name it in the batch report.

| Switch | Where | Old behaviour |
|---|---|---|
| `FIND_PARALLEL=8` | env for `find.sh` | 8 accounts at a time |
| `SPEND_GUARD=0` | env for `find.sh` | no guard |
| `"max_concurrent": 1` in the `findymail` / `anymailfinder` blocks | `tools/finder/config.json` | one person per call |
| add `"icypeas", "enrow"` to the end of `finder_order` | `tools/finder/config.json` | 5-vendor waterfall (needs `ICYPEAS_API_KEY`, `ENROW_API_KEY`) |
| `icp.max_concurrent` 8 | `tools/finder/config.json` | 8 pre-checks at once |
| `DEDUPE_COMPANY_WRITES=0` | env for `bank.py` | one company save per row |
| `DISPATCH_ONE_DRY_RUN=0` | env for `dispatch.sh` | a dry run before every apply |
| `DISPATCH_SCOPE=queue` (or `--scope queue`) | env for `dispatch.sh` / `dispatch.py` | whole-queue read |
| `RESEARCH_DISCOVER_THREADS=1` | env for `tools.research` | one person at a time |
| `QPS = 4.0` | `tools/research/exa.py` (code edit) | 4 Exa searches/s per process |
| `reports_invitations = True` | `tools/ingest/smartlead.py` (code edit) | second analytics scan |
| `round.py next --hold-all --settle 120` | Cursor only | every stage holds a wave |

The 429 handling, the Prospeo fix and the Attio create rule are bug fixes
with no switch.

### The Batches tab at the new pace

- **Finding people** "N of 25 accounts": climbs up to 16 at a time; a
  25-account batch took 4.6 min on 10-16.
- **Saving to CRM**: about 10 min (10.2 on 10-16).
- **Finding emails & research** "email round k of 6": each round should take
  minutes, no longer 10–15 (to be measured; live test 1's round took 80 s).
- **Writing emails**, then **Waiting for you**: unchanged.
- **Sending** "x of y sent": one batch at a time; per-batch time to be
  measured.
- **Stalled** is still nothing new for 3 hours. A step now far slower than
  the numbers above: read its log before anything else.

### What to measure against cursor-oct15a

Measure every round of the new code against cursor-oct15a (Cursor, 4 × 25
accounts, 10-15), the baseline the plan was built on. Put the numbers in the
batch report and `context/history/outbound-kpis.md`.

| Measure | cursor-oct15a | Read it from | Bar |
|---|---|---|---|
| Round clock, pick to last dispatch | 3 h 56 min (this path: 3 h 10 on 10-09) | candidates `started` → last dispatch report | Cursor's target 2 h 40 (plan canary 3); this path has no set bar yet: report it next to 3 h 10 |
| Find | 24.3 min (100 accounts, 8 at a time) | find reports' `started` / `ended` | ~12 min per 100 (ESTIMATE) |
| Bank | 26.2 min; 872 company updates | bank report `report.company_writes`, times | `updated` ≈ companies |
| Email lookups | 13 s per person; 682 s per round (b1) | contact reports `timings.by_stage.finders` ÷ people looked up | ≤ 250 s per round (canary 1 bar) |
| 429s | not counted | `report.throttled` (recovered) in every report; a 429 that stayed shows in `vendor_http_status` | none that stayed; report the recovered count |
| Prospeo `400 error` | 0 in cursor-oct15a's contact reports (171 in the plan's count, mostly 10-08 to 10-14) | contact reports `report.vendor_http_status.prospeo["400 error"]` (`400 not_found` is a normal miss) | 0 |
| Dispatch runs | 16 runs (12 dry), 57 min | `tools/ingest/runs/*-<batch>-dispatch*.json` | 2 per batch (gate + apply) |
| Smartlead headroom | not recorded | dispatch `report.ratelimit_min_remaining.smartlead` | ≥ 80 |
| Attio 429s | — | bank `report.throttled.attio` | 0 |
| Sequenced per account | 1.65 (165 sent: 50/37/32/46 over 100 accounts) | Batches tab Sent ÷ accounts | ≥ 1.65 |
| Spend per batch | — | the bars table (Steps 6–7) | ≤ $4.50 |

### Live tests

1. **Contact canary, 10-16** (no `--apply`, so no Attio writes, but the
   lookups were real and paid; on cursor-oct15a-b1's picks: 52 arrived, 22
   reached the paid vendors;
   `tools/finder/runs/2026-10-16-canary-oct16-b1c1-contact.json`):
   lookup stage 38 s for 22 people, 1.7 s per person (was 13 s); `throttled`
   empty; Prospeo all HTTP 200 (0 of the old 400s); $0.23. Findymail
   refused with HTTP 402 (no capacity) and the 3-refusal stop took it out;
   Prospeo and Anymailfinder carried the round.
2. **One Claude Code batch, loop-oct16-b32** (25 accounts, in progress at
   the time of writing):
   - find: 4.6 min (first account 14:28:42Z → last 14:33:19Z), $1.39,
     24 ok / 1 failed (vastland.com: the "row arrived twice" bug, fixed
     later on 10-16, Step 2),
     0 throttled. About 12 min per 100 accounts (ESTIMATE) vs 24.3.
   - bank: 10.2 min (`tools/ingest/runs/2026-10-16-loop-oct16-bank.json`,
     14:35:15Z → 14:45:27Z); company writes 24 updated, 207 repeat saves
     skipped; Attio 0 throttled.

**MEASURED RESULTS (loop-oct16-b32, dispatched 2026-10-16; full table in `context/process/18-batch-speedup.md` §6)**

| Measure | loop-oct16-b32 |
|---|---|
| Contact rounds: count, minutes each, finds per vendor | 8 rounds, 6.7 min in total (2.9, 1.3, then 0.3–0.7 each); Prospeo 10, Anymailfinder 7; Findymail 402 (unfunded) |
| Listings, openers, hooks (minutes) | listings 28, openers 15, hooks 15 (partly in parallel) |
| Gate + dispatch: runs, minutes, `scope` | 1 dry (gate) 1.8 min + 1 apply 2.9 min, `scope: batch` |
| `throttled` per vendor (contact, dispatch) | 0 everywhere (find, bank, contact, dispatch) |
| Smartlead `ratelimit_min_remaining` | 133 of 200 |
| Picks, with email, rendered, pushed | 30 picks, 23 with email, 16 rendered, 26 pushed (20 email + 6 LinkedIn), 1 held |
| Sequenced per account | 1.04 (26 sent / 25 accounts) vs oct15a's 1.65: below the bar on this sample. Cause: these 25 accounts had 6.8 banked target-role people each vs 9.4; every conversion step matched oct15a (picks/banked 17.6% vs 18.2%, benched level_taken 51% vs 52%, lookups failed 20% vs 22.5%), so not the speed-up. Test 3 (100 accounts) is the comparison |
| Spend (finder / contact / Exa) | $1.39 / $0.59 / $0.18 = $2.16 |
| Clock, pick to dispatched | 66.5 min pick → review, then Luka's review, then 4.7 min dispatch; `verify` 0 mismatches |

## Gotchas that cost hours (2026-10-08 to 10-16)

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
- **Prospeo's `400 error`s are fixed** (2026-10-16): they came from
  numbers-only company LinkedIn ids, which are no longer sent. A Prospeo
  `400 error` in a contact report's `vendor_http_status` is now a
  regression: report it with the file. `400 not_found` is Prospeo's
  documented "no match" (`NO_MATCH`), a normal miss: never report it as an
  error.
- **Apify's monthly cap is shared with prod.** Once it is spent, every Apify
  call fails until the cycle resets, the reply agent's included. That is
  why the spend guard refuses a round under $10 left (about $7 a round per
  the plan). Raising the cap is Luka's call.
- **A 429 used to switch a vendor off.** Before 10-16, three 429s in a row
  counted as "out of credits" and the vendor sat out the run. If a vendor
  shows zero finds now, read `throttled` and `vendor_http_status` before
  calling it a vendor failure.
- **Never `open(p, "w").write(open(p).read() + row)`.** It empties the file
  before reading it. It wiped `loop-ledger.md` once.

## Files

| What | Where |
|---|---|
| Scripts for steps 1–9 | `context/process/workflows/batch/` |
| The Cursor system (same tools, `cursor-*` rounds) | `context/process/workflows/batch-cursor/README.md`, `prompt-for-grok-round.md`, `AGENT-round.md` |
| Cohorts, plans, routing (per batch) | `tools/planner/runs/$PD-<batch>-*` |
| Finder reports + combined CSVs | `tools/finder/runs/` |
| Bank, dispatch reports; approved and LinkedIn-queued markers | `tools/ingest/runs/` |
| Contact stage from the main session (fallback, dry by default) | `context/process/workflows/batch/contact_driver.py` |
| Spend guard (Apify cap, Findymail capacity) | `tools/finder/spend_guard.py` (`python3 -m tools.finder.spend_guard`) |
| Why the 10-16 speed-up, and the vendor limits behind it | `context/research/cursor-round-analysis-2026-10-16.md`, `context/research/parallelization-plan-2026-10-16.md` |
| Batches retired from the tab | `context/process/workflows/batch/archived-batches.json` |
| Research state (listings, openers, hooks) | `tools/research/runs/<today>-<batch>-*/` |
| One row per batch (numbers, minutes, spend) | `context/history/batch-index.jsonl` |
| The Batches tab (sync, setup, adjust, verify) | `context/process/workflows/batch/batch_log.py`; last sync `tools/planner/runs/batch-log-last.json` |
| KPI baselines | `context/history/outbound-kpis.md` |
| What changed 10-08/09 | `context/history/changes-2026-10-08-09.md` |
