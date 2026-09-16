# Where we are, verified 2026-09-16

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
