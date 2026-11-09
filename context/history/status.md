> **2026-11-09 · UAE OpenHour LinkedIn: STOPPED (Luka, kill switch on 10:08 Dubai).**
> New product line OpenHour (nairon.ae) for Dubai brokerages/PMs; Power of Pull is the method.
> 223 of 364 invited from luka-main + mahan-main (11-03 to 11-09), ~19% accepted, 5 real replies.
> Luka wants a completely new target list, not decided yet. Hand-off:
> `context/history/uae-openhour-linkedin-2026-11.md`.

Phase 1 live 2026-10-29: hook x magnet plumbing; rounds held until phase 2 content

# Where we are, verified 2026-10-16

> **HOLD (Luka, 2026-10-25): do not run any batches, on either system (Claude Code or Cursor), until the sales relaunch.**
> Sales email is being redesigned as a hook x lead-magnet system (`context/process/decisions.md`, 2026-10-25). Running a batch now would park sales picks and mark their firms used, so they could never get the new email. Podcast, advice and LinkedIn picks pause too, by Luka's choice. Lift this only when Luka says sales is relaunched.
> Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.

The doc to open after a gap. Sections 1–5 are the state on 2026-10-16. Every claim traces to a
commit, a run report, `decisions.md` or a live read named next to it. The 2026-09-16 snapshot
below them is history: where the two disagree, this one wins.

**One-line answer:**
- Outbound runs as 25-account batches on two systems, Claude Code `loop-*` and Cursor
  `cursor-*`, one round at a time, sending through Smartlead.
- On 10-16 both systems got the batch speed-up (`2175ed94`). Its first live tests are fast and
  clean.
- What blocks more volume is money (Findymail unfunded, Apify near its cap), not code.

Companions:
- `timeline.md`, sections 10-15 and 10-16.
- `../process/18-batch-speedup.md` (the speed-up).
- `../process/batch-runbook.md` (how to run a round).
- `../process/17-gtm-health-dashboard.md` (the dashboards).
- `../process/decisions.md` (Luka's rulings).

---

## 1 · What is live right now

| Thing | State (evidence) |
|---|---|
| Batch systems | Claude Code `loop-*` rounds (`context/process/batch-runbook.md`, `workflows/batch/`) and Cursor `cursor-*` rounds (`workflows/batch-cursor/`, Grok's prompt `prompt-for-grok-round.md`, repo rules in `AGENTS.md`). One round and one dispatch at a time across both, checked on the Batches tab (`a985907e`) |
| Speed-up | On by default in both systems since `2175ed94`. Every change and its off switch: `18-batch-speedup.md` §4 |
| Email waterfall | Findymail → Prospeo → Anymailfinder. Icypeas and Enrow are off (`tools/finder/config.json`, Luka "Okay go" 10-16) |
| Spend guard | `python3 -m tools.finder.spend_guard`, run by `find.sh` and Cursor's `batch.py check`. Apify under $10 left refuses a round |
| Planner sheet | **Prospecting** is the first tab (tab list read 2026-10-16). **Batches** has one row per batch, and every E cell is a SUMIFS over it (live since 10-15). **Daily** is hidden and written by `batch_log.py`. Money and Deliverability are still mock tabs |
| Sending | Smartlead, one dispatch at a time. Google capacity was 630 sends/day on 10-15 (`17-gtm-health-dashboard.md`) |
| LinkedIn | 3 seats (luka-main, mahan-main, filip-main). The 3 Draft engine campaigns were activated 10-15 (decisions.md 2026-10-15) |
| Account pool | 1,682 In-ICP, **379 never picked** (135 at 51–250, 244 at 11–50) after the 10-16 pick (`tools/planner/runs/2026-10-16-loop-oct16-pool.json`) |
| Fast reply | `gtm-ingest` and `gtm-reply-agent` Lambdas (spec `tools/ingest/docs/fast-reply.md`). The morning digest strikes off resolved drafts (`aaa1ecd5`) |

## 2 · What changed on 10-15 and 10-16

- **10-15 Batches tab, stages and Progress** (`d05ecccc`, `efa24c84`): both systems sync the tab
  at every step. A dead batch is retired via `workflows/batch/archived-batches.json`.
- **10-15 Prospecting dashboard** (`2e73cac0`): six cards, built only from sheet data. Since
  10-16 its conversations come from Attio: 9 (`6fa707ac`).
- **10-15 Cursor parity** (`a985907e`, Luka: "make sure the cursor agents can run on par"): copy
  rules have one source in `.claude/skills`, and the Cursor preflight, report and
  rule-breaker rejects match Claude Code. One approval parser.
- **10-15 round cursor-oct15a:** 165 sent in **3h56**. Analysis:
  `context/research/cursor-round-analysis-2026-10-16.md`.
- **10-16 the speed-up** (`2175ed94`, Luka: "Go"; plan
  `context/research/parallelization-plan-2026-10-16.md`):
  - test 1: email lookups 13 s → 1.7 s per person, 0 hidden 429s
  - test 2 (loop-oct16-b32): find 4.6 min for 25 accounts, the bank skipped 207 repeat company
    saves
- **10-16 small items** (`142d8494`, Luka: "fix all small open items"): health joins the
  sensitive-hooks rule, and 3 dead test batches are archived.
- **10-16 finder "label: row arrived twice" fixed** (13 failed reports across 8 accounts since
  10-09): `tools/finder/find.py` `_repair_step` drops the repair pull's people the first pull
  already returned, and flags `linkedin:duplicate_profile`. vastland.com, which failed twice in
  b32, now ends balanced (`tools/finder/runs/2026-10-16-canary-oct16-fix-find-vastland-com.json`;
  `18-batch-speedup.md` §7). A failed account is still retried once under `-r2`.
- **10-16 same-day fixes:** Cursor's `batch.py check` no longer requires `ICYPEAS_API_KEY` or
  `ENROW_API_KEY`; v5's own find step passes `--cap-usd 0.60` like `find.sh`; the sheet's hidden
  helper label reads "conversations known (Attio read)".

## 3 · What is open, and on whom

**Luka (money and goes):**
- **Fund Findymail.** On 10-16 it showed `has_capacity:false` and answered 402 in test 1. Its
  8-at-once lookups are untested live until then.
- **Apify cap.** On 10-16 it had $36.36 left of $199 (plan doc), and the cycle resets 11-05. The
  spend guard refuses a round under $10. The options are to raise the cap or wait.
- **Top up OpenRouter** ($5.39 on 10-16) and cancel the Icypeas and Enrow renewals (plan
  Phase 0).
- **Deploy `tools/ingest/attio.py` to the prod Lambdas.** The new create and Retry-After
  handling is not there yet.
- **Dashboard questions:** the four open decisions in `17-gtm-health-dashboard.md`.
- **Auto-approval** is not a standing rule ("not yet", 10-16). Every round waits for his approval
  line.

**Agents:**
- Done 10-16: loop-oct16-b32 dispatched (26 sent, 0 mismatches); results in `18-batch-speedup.md` §6. Next: test 3, a full 4-batch Cursor round.
- Live test 3: a full 4-batch Cursor round. It passes at ≤ 2h40, against 3h56.
- Money and Deliverability dashboards (`17-gtm-health-dashboard.md`).

## 4 · Resume, in order

1. **Is a round open?** Read the planner sheet's Batches tab, or run
   `python3 context/process/workflows/batch/batch_log.py sync` (no `--apply`, writes nothing).
2. **Daily review:** `python3 -m tools.planner.daily_review` (vendor health, E against Attio).
3. **Money:** `python3 -m tools.finder.spend_guard`. Exit 1 means no round; tell Luka.
4. **Run the round:** Claude Code uses `context/process/batch-runbook.md`; Cursor uses
   `context/process/workflows/batch-cursor/prompt-for-grok-round.md`.
5. **After the round:** read each report's `throttled`, and add the numbers to
   `18-batch-speedup.md` (while tests run) and `outbound-kpis.md`.

## 5 · Proof paths

- Speed-up commit: `2175ed94`. Record: `context/process/18-batch-speedup.md`
- Test 1: `tools/finder/runs/2026-10-16-canary-oct16-b1c1-contact.json`
- Test 2 so far: `tools/finder/runs/2026-10-16-loop-oct16-b32-find-*.json`,
  `tools/ingest/runs/2026-10-16-loop-oct16-bank.json`
- Baseline round: `tools/ingest/runs/2026-10-15-cursor-oct15a-*` and the analysis doc
- Batches tab go-live: decisions.md 2026-10-15 "A Batches tab on the planner sheet"

---

# Snapshot of 2026-09-16 (history; superseded above where they disagree)

The doc to open after a gap. What is live right now, what changed, and what to
do next. Every state claim below traces to `decisions.md`, `loop-ledger.md`,
`10-smartlead-migration.md` section 6, `status-board.md`, the two-day git log,
or a run report under `tools/*/runs/`, not to memory.

**One-line answer: the machine is built and tested on Smartlead. 35 campaigns
are live as drafts with tab ids. Webhook ingress is live via the Vercel proxy.
Cutover code is done. Production start waits on mailboxes from Jay's platform
and Luka's go. A 10-lead pilot is planned at US morning, then the rest.**

Companions: `../process/README.md` (the build design, current vs designed per
node) · `system.md` (how it works) · `timeline.md` (the complete record) ·
`session-log-2026-09.md` (this month in detail) · `build-log.md` (what each
piece cost to learn) · `flowcharts.html` (the diagrams).

---

## 1 · What is live right now

**Smartlead (the sending provider as of `.env`'s `SENDING_PROVIDER=smartlead`)**

| Thing | State |
|---|---|
| Campaigns | 35 adopted and configured, ids in Campaigns tab column K, exactly 35 in the workspace, 0 orphans |
| Copy | Verbatim from the copy review doc, every A/B variant written (`seq_variants` + `MANUAL_EQUAL`), plain text, delays 0/3/8 |
| Schedule | Mon to Fri, 09:00 to 18:00 America/Detroit, written via `days_of_the_week` |
| Senders | 0 mailboxes; every campaign stops `setup:no_active_senders` until Jay's mailboxes land |
| Routing check | `campaign_reconcile --routing-only`: 35 of 35 tab rows correctly named, exit 0 |

**Attio schema**

- `campaign_enrollments` carries `smartlead_campaign_id`, `smartlead_lead_id`,
  `provider` (instantly / smartlead / heyreach), and a new `outcome` option
  `Never sent`. `schema check`: 12/12 attributes, 26/26 options.

**Lambda and Vercel**

- Lambda `gtm-ingest` redeployed with the WP14 route and the Smartlead/Slack
  env, but its Function URL returns 403 `AccessDeniedException` on any
  anonymous call, an account-wide block confirmed by a working SigV4 call.
- Ingress is the Vercel proxy `gtm-ingest.vercel.app/api/webhook?source=smartlead`
  (same raw-bytes hop Instantly and HeyReach already use). Smoke 4/4: valid
  token, dedupe on repeated `X-Request-Id`, wrong token 401, unverifiable
  signature flagged not rejected.
- Smartlead's user-level webhook subscription `855794` is live, repointed to
  the Vercel URL. Auth is token-only until Smartlead documents a signing
  secret; once `SMARTLEAD_WEBHOOK_SECRET` is set, HMAC is enforced and a
  bad or missing signature is refused.

**Operator workflow**

- The operator is a Claude Code session running a Sonnet/Opus swarm through
  `workflows/daily-loop.js`, in batches of 25 accounts until each lane's E
  reaches its P. The pinned 25-account cohort for the live test is
  `tools/planner/runs/2026-09-15-cohort.txt`.
- `python3 -m tools.ingest.cutover` prints the go checklist any day: today
  5 items ok, 3 blocked on Jay (mailboxes, warmup, configured campaigns),
  2 blocked on Luka (`SLACK_WEBHOOK_URL`, the go line itself).

**Instantly**

- Left as the sending provider on 09-15 after its Free Trial lead cap (250
  leads, not the 25,000-lead paid ceiling the guard assumed) refused every
  lead in the cohort's live push. Kept for history only, no further writes of
  any kind (rule 12 in `context/process/README.md`).
- 57 SMTP inboxes still connected; 147 Microsoft 365 inboxes were deleted from
  the tenant on 09-11 (restorable to about 10-11, not pursued for Smartlead).
  15,190 non-PM leads were deleted across 11 campaigns, exported first to
  `context/research/data/instantly-exports/`.

---

## 2 · What changed in the last two days

- **09-15, Instantly hit its ceiling.** The cohort's first live push (94 in
  batch, 81 routed, 55 passed pre-flight) returned 403 "Lead limit reached"
  on every lead: the workspace's outreach plan was a Free Trial with a
  250-lead cap, not a paid plan. Luka decided to leave Instantly for
  Smartlead the same night (research verdict in
  `context/research/outreach-platforms-2026-09-16.md`).
- **The whole Smartlead migration, WP10 to WP15, built in about a day.**
  Provider abstraction (`provider.py`), the Smartlead client
  (`smartlead.py`), the 35 campaigns recreated via an extended
  `campaign_reconcile.py` (A/B variants, schedule days, adopt-by-name repair),
  the mailbox fleet tool (`fleet.py`, waits for mailboxes), the webhook route
  and completion sweep, and the cutover flag plus go checklist. Full detail
  in `10-smartlead-migration.md` section 6 and `build-log.md`.
- **Cohort repair.** The failed 09-15 Instantly push had left 55 enrollments
  stuck and 22 of the cohort's 25 accounts flipped to "In sequence" with no
  email ever sent. `enrollment_repair --apply` closed those 55 as
  `Never sent` and released the accounts; `account_state` and the planner's
  fill logic were both taught to ignore `Never sent` rows. The cohort now
  plans back to the WP8 baseline: 25 accounts, 100 filled, 82 routed.
- **The pilot cap.** Luka's plan for the first live day is a 10-lead pilot,
  not the full batch. `dispatch --max-push 10` and a matching `daily-loop.js`
  argument were added so the first 10 routable leads push and the rest stay
  queued, identity kept, ledger balanced.

---

## 3 · What is blocked, and on whom

**Jay:** mailboxes uploaded into Smartlead (or the credentials CSV per
`jay-mailbox-handoff.md`). Nothing in fleet configure, warmup, BCC, pool, or
staggered starts can run until at least one mailbox exists.

**Luka:**
- The cutover go itself, recorded as a row in `loop-ledger.md`.
- `SLACK_WEBHOOK_URL` in `.env` (the positive-reply Slack DM; the Attio task
  side of that flow already works without it).
- Key rotation: `SMARTLEAD_API_KEY`, `INBOXINSIDERS_API_KEY`, and
  `WEBHOOK_SECRET` (the last was echoed once in an agent terminal, never
  committed).

---

## 4 · Resume, in order

1. **Fleet cycle**, once mailboxes land: `fleet report`, `fleet warm --apply`,
   then `instantly_setup --provider smartlead --apply` (pool, BCC, the 35
   staggered start times), then `campaign_reconcile --provider smartlead`
   verify until `configured: 35 of 35`.
2. **Cutover checklist**: `python3 -m tools.ingest.cutover` must show the
   fleet rows ok before anything pushes.
3. **The go row**: Luka appends one line to `loop-ledger.md`'s log, exact
   format in `decisions.md` 2026-09-16 08:39.
4. **Daily loop with the cap**: `daily-loop.js` on the pinned cohort with
   `apply: true` and `max_push: 10`, at US morning (09:00 America/Detroit =
   17:00 Dubai). If the pilot looks good, the rest of the cohort batch
   follows, then the ordinary daily loop (batches of 25 until E reaches P).
5. **Funnel table and a second go.** The pilot and the follow-up run are two
   separate gos, both recorded in `loop-ledger.md`.

---

## 5 · Proof paths

- Hand-off report: `context/process/loop-ledger.md`, "Hand-off report
  (2026-09-16 03:38 Dubai)" and the log rows after it.
- Cutover checklist: `tools/ingest/runs/2026-09-15-cutover-verify.json`
- Cohort repair: `tools/ingest/runs/2026-09-15-enrollment-repair-cohort-dry-2.json`
- Cohort plan at baseline: `tools/planner/runs/2026-09-15-cohort-after-repair-3.json`
- Campaign adopt/configure: `tools/ingest/runs/2026-09-15-campaign-reconcile-wp12-apply-adopt-apply.json`
- Fleet, waiting on mailboxes: `tools/ingest/runs/2026-09-16-wp13-apply-2-apply.json`
- Webhook proxy smoke: `tools/ingest/runs/2026-09-16-vercel-smartlead-smoke.json`
- Dispatch dry to pre-flight: `tools/ingest/runs/2026-09-15-wp15-dry-cohort-final.json`
- Pilot cap runbook: `context/process/decisions.md` 2026-09-16 08:42, git
  commits `70bceee` (runbook) and `b1dfd4b` (`--max-push`, 5 cap tests)
