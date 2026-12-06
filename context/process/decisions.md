# Decisions — WP0, answered by Luka on 2026-09-14

Every TBD on the status board and every question the plan depended on, with
the answer as given. These override anything older in the process files.

## Lanes and volume

| Question | Decision |
|---|---|
| Partnerships lane | **Dropped for now.** Removed from the planner and the plan until an audience exists |
| Mentorship | **Equal split with podcast.** The L3/L4 pool is split 50/50 between the two lanes; the artifact does not decide the lane |
| Daily volume vs capacity | **Dispatch is independent of capacity.** Instantly schedules and rolls over; overfilling beats underfilling. No capacity refusal in the gate; capacity is reported only |
| Monthly target | **~15,000 fresh contacts a month**, ~30,000 sends. Needs ~37,000 ranked names a month at ~40% resolution |
| Instantly lead cap | **Delete old-niche leads.** Non-PM campaigns marked DONE or Paused, each exported to CSV in the repo first; Attio keeps the history |

## Rules

| Question | Decision |
|---|---|
| Slice | **function × seniority × approach.** Four active per account, each a different slice |
| Same person, second lane | **Allowed after 90 days and a non-reply** |
| Reply window / cooldown | **7-day reply window, 14-day cooldown** after the sequence ends |
| Negative reply | **Marks the person only; the account continues** |
| Positive reply | freezes the account, **Attio task on the person plus a Slack DM** to Luka |
| Catch-all domains (19% of TAM) | **Send, capped at one per account per cycle, tracked as their own state** |
| Bench freshness | **Re-verify any benched email older than 30 days** before dispatch, $0.002 |
| Hook review | **All hooks for the first two live batches, then a random 15 per 100.** A reject sends its angle back through the writer for the batch |
| Seed test | **Not needed.** Removed from the plan |

## Vendors and money

| Question | Decision |
|---|---|
| Findymail | **Business $249, 15,000 finds and 15,000 verifier credits a month**, from day one |
| Anymailfinder | $29 for 400 now; **buy bigger packs when volume needs them**, they are more economical per credit |
| Prospeo | funded to ~Oct 11; Pro $249 for 15,000 at full volume |
| Spend cap | **Roll with it for now.** Report cost per run; a per-run cap of $0.10 per dispatched person as a soft guard; revisit when volume hits 15k. If finders get expensive, look for more economical ones |
| Verifier | **Apify `vulnv/email-validator` only**, $0.002, no new account |

## Authority for the swarm

| Question | Decision |
|---|---|
| Attio schema | **Swarm applies it**: create-only, idempotent script, documented in `01-crm-schema.md` first |
| Git | **Commit per work package on `main`; push at the end of each wave** |
| Live sends | **Dry run only until Luka says "go" per batch** in the thread |
| Instantly | **Configure, create campaigns, and assign mailboxes** |
| Mailboxes | **One shared pool for everything** |
| Content-lane copy | **Written by the swarm with the `human-copy` skill into a campaign doc; Luka approves the doc before the campaign goes live** |
| Run reports | **Committed in the repo under `tools/<tool>/runs/`** |
| Loop host | **This session, self-paced /loop, the main session orchestrating the swarm** |
| Start | **Commit everything now, then Wave 1 immediately** |

## 2026-09-15 additions

- Vendors funded: Exa $50 top-up; Findymail Business 5k credits ($100); Anymailfinder 10k credits ($200). Scale as needed.
- "reactive podcast" (09:05 Dubai) = go to reactivate the podcast campaign.
- Every row of the Campaigns tab is its own Instantly campaign with the exact tab name; existing campaigns are renamed to the tab convention; the routing table vs Instantly reconciliation is an e2e outcome test.
- 09:55: run with the 57 live inboxes; the disconnected 162 come back later and are not a blocker for the e2e system.
- 10:55: full authority to set the tab's live flags; 32 rows TRUE, content rows FALSE until the copy is approved.
- 11:10: all 35 rows live, content included; content copy still pending, so content campaigns are refused by the routing check and by pre-flight until the copy is approved.
- 11:15: the whole-loop e2e runs across all 35 campaigns; production launch of all 35 tonight (2026-09-15) on Luka's go.
- 12:35: **batches of 25 accounts, no more.** The daily driver is the KPI (P per lane in the planner sheet); the loop runs find → ingest → plan → route → dispatch on 25 accounts at a time and repeats batches until E reaches P or Available accounts run out. Enforced in the finder and planner CLIs (--accounts > 25 refused).
- 12:55: the operator of the whole system is a Claude Code session running a swarm of Sonnet/Opus subagents through dynamic workflows; the e2e test must be runnable by that operator end to end (`09-agent-operator.md`, `workflows/daily-loop.js`, `workflows/hook-swarm.js`).
- 16:00: research acceptance is a quality gate (balanced stages, judge pass, distinct openers, no company named), not a reproduction test; artifact and angle overlap with batch 4 are reported only. Luka's sample review (all hooks for the first two live batches, then 15 of 100) stays the human gate.
- 18:55: **outcome target: about 100 contacts per 25-account batch, 4 emailable people per account.** The finder keeps more candidates at rank (the distinct-slice rule is enforced at fill/dispatch, where approach exists) and classifies unknown titles with the model; the loop refills every picked account to 4 before the plan dispatch uses. Measured, not projected, on the same 25 accounts before tonight's go.
- 19:25: **one cohort of 25 accounts for the e2e test, nothing else.** Pinned in tools/planner/runs/2026-09-15-cohort.txt; plan, refill, hooks and dispatch touch only those 25 (`--cohort`). No further experiments outside the cohort until Luka widens it.
- 21:55: hook chain runs to the judge; Luka verifies the hooks personally (first two live batches, all hooks); his OK on the hooks is the go for that batch's push. Campaign copy and Instantly config across the 35 campaigns get their own review session; a copy review document is generated from Instantly for it.
- 23:15: catch-all is decided only by vulnv's garbage-address control (three random locals; accept-all = all accepted). The five cohort 'catch-all' accounts were false positives and are corrected; other companies flagged today are re-probed dry and corrected on Luka's OK.
- 00:55 (09-16): the old catch-all decider had zero true positives in Attio; all 26 flagged companies corrected (5 cohort applied, 21 sweep applying). The 19% catch-all share of the TAM is unmeasured; the BounceBan / double-verification track is parked until a real accept-all domain shows up under the garbage control.
- 02:00 (09-16): Instantly's sending plan is a Free Trial (250 leads) — the push is blocked until an outreach plan (Hypergrowth, 25k active leads) is bought. Hyper Credits are a separate product and stay cancelled.
- 04:00 (09-16): **Leave Instantly.** Luka: a wrongful $400 charge, no more Instantly. Replacement = Smartlead (the 1:1 API match from the platform research). Fleet fact: all 57 working inboxes are Instantly-managed (is_managed_account = true, 19 nairon* domains) and cannot move; the portable fleet is the 147 Microsoft 365 inboxes deleted from the tenant on 09-11 (restore window to ~10-11) plus the 15 Google inboxes, and new own-credential infrastructure for the rest. Build a sending-provider abstraction with a Smartlead client; migrate the 35 campaigns from the tab and the copy review doc; webhooks → events.
- 04:20 (09-16): the 57 Instantly-managed inboxes are written off; new mailboxes come from Jay as before (Microsoft 365 / Google, connected to Smartlead by OAuth, or SMTP credentials). Mailbox-infrastructure vendor research stopped as unneeded. Sizing for ~30k sends a month: 150–220 mailboxes at 10–15 sends a day after warmup.
- 05:15 (09-16): Smartlead Pro at $94/month (30,000 contacts, 90,000 sends) — the lead-cap guard stays, sized to 30,000 active contacts; campaigns are plain text (no HTML unsubscribe link; the copy keeps its reply-to-stop close), locked at creation for all 35.
- 05:30 (09-16): Luka: run all 35 campaigns and every config into Smartlead → WP12 (campaigns from the tab + copy doc) and WP13 (fleet, BCC, warmup, pool, schedules) are approved to write to Smartlead once WP11's smoke test has resolved the API questions; no leads pushed and no campaign activated until the cutover go. Jay's mailboxes: bulk-connected by API from a CSV of SMTP/IMAP credentials where available; OAuth-only mailboxes connected through the browser with Luka logged in.
- 06:00 (09-16): Jay's platform is Inbox Insiders (inboxinsiders.io, Lead Gen Jay); its API key is in .env as INBOXINSIDERS_API_KEY. WP13's fleet connect should pull Jay's mailboxes from that API if it exposes connection details; otherwise the CSV path stands.
- 2026-09-15 21:13: Exa spend rule — lower the per-run sample size whenever cost per person runs high: defaults 3 results per search, 3 searches per person, early stop after two strong hits; a per-run target of $0.20 per person, and the tool drops to 2 results per search for the rest of a run that exceeds it. Every research report states cost per person.

### 2026-09-15 23:40 · Smartlead A/B variants: probe the write shape on a throwaway campaign, keep verbatim copy

- **Finding.** `campaign_reconcile --provider smartlead --apply` (run `2026-09-15-campaign-reconcile-wp12-apply-apply-5`) stopped all 35 rows at `copy:multi_variant_unsupported`; Smartlead holds 0 campaigns. The provider raises on any step with more than one variant because the live probe on 09-15 sent `sequence_variants` (the field name the GET returns) and a bare `variant_label`; both 400. Smartlead's own reference for `POST /campaigns/{id}/sequences` documents A/B variants under **`seq_variants`** (objects with `subject`, `email_body`, `variant_label`) plus `variant_distribution_type` (`MANUAL_EQUAL`) on the step; the help-center and CLI examples spell the array `variants`. The write shape was never tried.
- **Decision (Luka's delegated authority, copy review deferred by him 09-15).** Copy stays verbatim, every variant included; no `--variant-policy first-only`. One live probe is approved: create a throwaway campaign `zz-probe-variants-2026-09-15` in Smartlead, write three plain-text steps carrying 2–3 variants each with `seq_variants` (fallback `variants`), read the sequence back, delete the campaign, persist the report under `tools/ingest/runs/`. No leads, no activation, no other campaign touched. If a shape works, WP12's `_build_sequences_payload` is fixed to emit it and the 35-campaign apply re-runs under the existing WP12 approval.
- **If neither shape works.** Stop and put the choice to Luka (pick one variant per step, or one campaign per variant); do not flip the default.

### 2026-09-15 23:51 · Smartlead webhooks: URL token is the authenticator, HMAC verified when present; Slack ping blocked on a webhook URL

- **Finding** (`context/research/smartlead-webhooks-2026-09-15.md`). Smartlead's docs describe `X-Smartlead-Signature: sha256=<hex>` (HMAC-SHA256 over the raw body) but nowhere say where the secret comes from: the create-webhook body and response carry no secret field. The workspace-wide subscription is `POST /webhook/create` with `association_type: user` (live-confirmed the singular route family). EMAIL_BOUNCE has no published payload. Retry schedules conflict between two official pages; 4xx is never retried, 5xx is.
- **Decision.** The Lambda's existing `?k=<WEBHOOK_SECRET>` URL token stays the first gate for every source. For Smartlead: when a delivery carries `X-Smartlead-Signature`, it must verify against `SMARTLEAD_WEBHOOK_SECRET` or be refused 401; when a delivery carries no signature header, the URL token alone authenticates it (today's WP14 code returns 500 whenever the secret is unset, which would make every unsigned delivery retry forever). `SMARTLEAD_WEBHOOK_SECRET` is set the day Smartlead exposes one; until then the code path is unsigned-plus-token and the run report says so. The subscription is created once, by the orchestrator, after the Lambda carrying the WP14 route is deployed; the create response is persisted under `tools/ingest/runs/` and checked for any secret field.
- **Bounce payload.** Undocumented: the event normaliser keeps its lenient bounce mapping and flags `events:unknown_shape` with the raw payload persisted, so the first real bounce writes the fixture we lack.
- **Slack ping (goal item 3).** `events.SLACK_NOTIFIER` is installed by nothing; the Lambda has no Slack credential. A positive reply today creates the Attio task and records the durable follow-up; the DM needs a Slack incoming-webhook URL in `.env` as `SLACK_WEBHOOK_URL` (Luka creates it at api.slack.com/apps → Incoming Webhooks → the channel or DM he wants). **Blocked on Luka.** The Lambda wiring (post the `slack_dm_text` sentence to that URL) is a WP15 item once the URL exists.

### 2026-09-16 00:23 · Webhook ingress is the Vercel proxy; the Lambda Function URL is blocked account-wide

- **Finding** (`tools/ingest/runs/2026-09-16-lambda-smartlead-smoke.json`). The Lambda deployed at 00:13 with the WP14 route and the Smartlead/Slack env; every anonymous POST to its Function URL (AuthType NONE) returns 403 AccessDeniedException from AWS before the function runs, while a SigV4-signed call reaches it. Resource policy and URL config are correct; the block is account-level (SCP or equivalent). The URL config was recreated during diagnosis, so the Function URL changed; nothing in the repo or in Instantly history depends on the old one (the uploader and the Instantly/HeyReach webhooks go through Vercel, which invokes the function by name).
- **Decision.** Smartlead deliveries enter through the Vercel proxy `POST /api/webhook?source=smartlead&k=<WEBHOOK_SECRET>` (WP14's raw-bytes hop, `tools/web-uploader/api/webhook.ts`), exactly like Instantly and HeyReach do. The web-uploader is deployed to production with that route and the Smartlead subscription `855794` (created 00:2x, `tools/ingest/runs/2026-09-16-smartlead-webhook-subscribe.json`, no secret field in the response) is updated to the Vercel URL. Lifting the account-level block is not pursued; the proxy is the designed path.
- **deploy.sh bug.** `--environment Variables={...}` shorthand breaks on a value containing `=` (the Instantly key ends in base64 padding); the deploy used `--environment file://env.json` by hand. WP15 fixes deploy.sh to the JSON-file form.

### 2026-09-16 · WP15: `.env` actually flipped to Smartlead; the dry-run whole-loop miss is a STOP, not a Complete

- **Finding (review).** `SENDING_PROVIDER=smartlead` was never written to `.env`, so `provider.resolved_name()` and every documented runbook command (`daily-loop.js`'s `env = 'set -a && . ./.env && set +a'`, `09-agent-operator.md`'s table) resolved to `instantly` — a live `--apply` batch would have pushed enrollments and campaign leads into Instantly, breaching rule 12, while `status-board.md` recorded the cutover as Complete. Separately, the WP15 whole-loop dry run on the pinned cohort (`tools/planner/runs/2026-09-15-wp15-dry-2.json`, `tools/ingest/runs/2026-09-15-wp15-dry-3.json`) missed 08-whole-loop-run.md's own pinned WP8 baseline by an order of magnitude (accounts 25→3 passed, fill 38→12, route 12→4, dispatch arrived 0/routed 0/pushed 0) and never exercised the dispatch path at all — a miss the spec calls a STOP, not a pass.
- **Decision.** `.env` now carries `SENDING_PROVIDER=smartlead` (the only file edit the flip needs — `daily-loop.js` and `09-agent-operator.md` already source `.env` verbatim, per `tools/ingest/docs/smartlead.md`'s "THE FLIP" section, so no runbook command needed a separate change). The cutover's status on the board is corrected to reflect the dry run's real numbers rather than "Complete": provider wiring and docs are done, but the whole-loop dry run must be re-run on the pinned cohort and land inside the WP8 baseline range, dispatch included, before the cutover itself is called proven. Until a passing dry run exists, `--apply` on this cohort stays Luka's explicit go, exactly as already recorded (2026-09-15 12:35).

### 2026-09-16 03:13 · Cohort repair: the 55 enrollments from the failed 09-15 Instantly push are closed as Never sent; 22 accounts released

- **Finding** (`tools/ingest/runs/2026-09-15-enrollment-repair-cohort-dry.json`). The 09-15 live push wrote 55 enrollments on 22 of the 25 pinned cohort accounts and Instantly refused every lead; no email was ever sent (no `first_sent` anywhere). The planner reads those accounts as In sequence because `account_state.account_view()` computes state from enrollment recency and never looks at `outcome`.
- **Decision (delegated authority; the cohort is Luka's pinned test set and he wants no other test data in it).** Run `enrollment_repair --apply` once: the 55 enrollments get `outcome = Never sent`, the 22 companies get `sweep_state = Available` with `next_sweep` cleared; the 3 accounts that had no enrollment are untouched. Idempotent; report persisted.
- **Code consequence.** `account_view()` must ignore enrollments whose outcome is `Never sent` when it derives In sequence / Engaged / Cooling; otherwise the repaired accounts stay unavailable until 2026-09-22 by the 7-day window alone. Fixed alongside, with tests, and proven by a planner dry run on the cohort.

### 2026-09-16 08:39 · Outcome (5) first live day: blocked on Luka's go and Jay's mailboxes; the loop stops here

- **Why it cannot run now.** Guardrail 7 of the goal: no lead is pushed and no campaign activated without the go recorded in `loop-ledger.md`, and that go is Luka's. No such line exists. Independently, Smartlead holds 0 mailboxes (checked 2026-09-16 08:39), so every campaign fails pre-flight on an empty sender list and a push would enroll people into campaigns that cannot send.
- **What the go looks like.** Luka appends one row to the ledger log: `| <date> | cutover go recorded | live push approved for the pinned cohort (tools/planner/runs/2026-09-15-cohort.txt), batch of 25, Smartlead | Luka |`. The go checklist (`python3 -m tools.ingest.cutover`) must show the fleet rows ok first.
- **Then.** `daily-loop.js` with `cohort` and `apply: true`: push, activate only the campaigns named in the dispatch report's `needs_activation`, funnel table, E write-back, KPI stop recorded.

### 2026-09-16 08:42 · Pilot plan (Luka): Smartlead setup first, then 10 leads at US morning, then the rest

- **Decision (Luka, 2026-09-16 08:42).** The dry operator run is cancelled. Luka sets up Smartlead himself first (mailboxes in, warmup on). Then, when the US business day opens (09:00 America/Detroit = 17:00 Dubai), a pilot of exactly 10 leads goes out through Smartlead on the pinned cohort; if the pilot looks good, the rest of the cohort batch follows, then the daily loop.
- **What the tools need for the pilot.** A push cap on dispatch (`--max-push 10`: the first 10 routable leads pass the push stage, the rest stop `dispatch:pilot_cap` and stay queued for the next run, identity kept, ledger balanced) and the same cap as a `daily-loop.js` argument. Activation stays limited to the campaigns named in that run's `needs_activation`.
- **The go.** Luka's go for the pilot is recorded in `loop-ledger.md` at pilot time (format in the previous entry); the pilot run and the follow-up run are two separate gos.
- **Before the pilot, the checklist must show:** fleet rows ok (mailboxes pool-ready with BCC), configured campaigns 35/35, webhook 855794 live; `SLACK_WEBHOOK_URL` optional for the pilot.

### 2026-09-16 18:16 · LinkedIn goes live today through HeyReach (Luka's grill answers)

- **Why.** Mailboxes may take two weeks; Luka: "we MUST go live today". Email rows in the Campaigns tab go `live = FALSE` today (routing off), back to TRUE when mailboxes land.
- **Seats.** Luka's LinkedIn (HeyReach id 210622, must be reconnected) and Mahan's, both connected within the hour. **Rate: 40 requests per seat per day from today** (Luka's call; HeyReach's hard cap is 200 per seat per week and its warm recommendation 25 a day; both seats are cold; the risk is recorded and accepted).
- **Grain.** Same Campaigns-tab routing as email (channel column), no per-person approval; the planner limits volume per lane through a **LinkedIn block** in the planner sheet: rows Podcast LinkedIn, Mentorship LinkedIn, Sales LinkedIn, Content LinkedIn with their own P and E per day. Today's P: 20 / 20 / 30 / 10 = 80.
- **Campaigns today.** 4 lanes × 2 variants = 8 HeyReach campaigns, both seats on every campaign: no-note request vs 300-character note request (split test from day one). Sequence: request → message 1 on accept (hook + ask) → message 2 after 3 days → message 3 after 7 days → end. Each campaign has its own copy; Sonnet adapts the email copy, Luka approves all eight in one Google Doc (crm@ helper) plus a chat summary before activation. Each seat signs as itself via a variable.
- **Later, not today.** Sales on LinkedIn splits into separate campaigns per use case with distinct copy, mirroring the tab; Luka: "all 35 campaigns MUST have different copy, we'll work on this slowly later" (applies to the email rows too).
- **Account cap.** 2 people per account per 14 days on LinkedIn; distinct slices; a person is in one channel at a time (14 days).
- **Load and state.** Load exactly the day's quota (push cap = quota); In sequence when HeyReach reports the request sent; `campaign_completed` closes the enrollment and starts the 14-day cooldown; a failed push rolls back as on email.
- **Old data.** Delete the two Solar campaigns and the lead lists in HeyReach (irreversible; Attio keeps the history); pre-flight excludes anyone already in a HeyReach campaign.
- **Replies.** Seat owners reply in HeyReach; positive auto-tag → Attio task + Slack DM (Luka adds `SLACK_WEBHOOK_URL` today); register the two missing auto-tag webhooks; keep `every_message_reply_received` only.
- **Hooks.** Same rule as email: Luka sees the first two batches' hooks, then autonomous.
- **Go.** Two go rows in the ledger: pilot of 10 requests at US morning (17:00 Dubai), then the day's 80. Both seats must show connected first.
- **Amendment (2026-09-16 18:18, Luka).** Today only the podcast, mentorship and content LinkedIn rows are live; the two sales LinkedIn campaigns are created but `live = FALSE`. Today's LinkedIn P: podcast 20, mentorship 20, sales 0, content 40 (the sales slots go to content).
- **HeyReach prep findings (2026-09-16 18:26; `tools/ingest/runs/2026-09-16-heyreach-prep.json`).** (a) HeyReach's public API has no delete for campaigns or lists (confirmed live and by three sources); the two Solar campaigns and the two old lists stay; Luka may delete them in the UI; pre-flight excludes anyone already in a HeyReach campaign, so they cannot cause a double touch. (b) The auto-tag webhook events are named `LEAD_AUTO_TAGGED_INTERESTED` and `LEAD_AUTO_TAGGED_NOT_INTERESTED` (registered, ids 79925 / 79923); the duplicate first-reply webhook was removed; 10 webhooks remain, all on the Vercel proxy. (c) **All 10 webhooks are scoped to the old campaign 502268.** After the 8 LinkedIn campaigns are created, every webhook's campaign scope must be extended to the new ids (or replaced by an all-campaigns scope if the API allows); this is a step of the apply, not optional, or no event reaches Attio. (d) events.py must accept both the payload spellings recorded in August (`lead_auto_tagged_positive/negative`) and these enum names.
- **Webhook scope (2026-09-16 18:29; `tools/ingest/runs/2026-09-16-heyreach-webhook-scope-probe.json`).** `campaignIds: []` is stored but its delivery semantics are unproven; `UpdateWebhook` is a full-object PATCH whose `campaignIds` is a replacement list. Rule for the apply: after the 8 campaigns are created, every one of the 10 webhooks is updated with `campaignIds = [502268] + the 8 new ids`; the reconcile check counts a LinkedIn campaign as configured only when every webhook scope contains its id.
- **Variables on HeyReach (2026-09-16 18:29).** HeyReach renders single-brace variables (`{firstName}`, `{companyName}`, custom `{outreach_hook}`), set per lead through `customUserFields`; leads are added paired with a specific seat (`accountLeadPairs[].linkedInAccountId`), so dispatch alternates leads across the two seats and sets `sender_first_name` per lead from the paired seat's first name. The copy doc keeps the repo's `{{first_name}}` spelling; the provider translates to HeyReach's syntax on write (as Smartlead's VAR_RENAMES does) and the check stage compares after translation.

### 2026-09-17 10:06 · LinkedIn vendor research: stay on HeyReach; two sequence-design corrections

- **Research** (`context/research/linkedin-outreach-alternatives-2026-09-17.md`, 20 vendors). Only HeyReach meets all five hard requirements at once (campaign and sequence from code, leads by profile URL with custom fields, multi-seat rotation, cloud with a dedicated residential IP per seat, reply text in the webhook) with commercial scale. Closest: Aimfox (cheaper, limits API, but no sequence write) and Swarmhit (best API, founded 2026, no track record). The 403 is HeyReach's documented billing gate, not a defect; switching vendors also changes the login IP LinkedIn sees on both seats.
- **Corrections to apply before the first HeyReach run.** (1) HeyReach splits a seat's daily limit across its campaigns proportionally and gives the first-launched campaign priority, recommending at most 2 campaigns per sender: 8 campaigns on 2 seats would starve each other. Decision pending Luka: run the 6 live rows as two per seat (podcast + content on one seat, mentorship + content on the other) or collapse to 3 campaigns today (one per lane, no-note only) and add the note variants when seats grow. (2) The "connection accepted" check delay in the sequence tree must be 7 to 12 days, not 1: late accepters otherwise fall to the failure branch and the campaign ends for them.
- **Refinement (2026-09-17 11:28, Luka).** Seat rotation is not a requirement; campaigns are dedicated to seats. The criteria that matter are API usability inside our system and LinkedIn account safety. Vendor verdict unchanged (HeyReach first on both; Swarmhit stronger API but no track record; Aimfox cannot write sequences from code). Operative layout for today, pending Luka's word: Luka's seat carries `li/podcast/L4/Owner/no-note` and `li/mentorship/L4/Owner/no-note` (20 + 20), Mahan's seat carries `li/content/L2/Manager/no-note` (40); the note variants and the sales pair stay created and not live; each campaign is assigned to exactly one seat (`assign_accounts` per row), which also honours HeyReach's two-campaigns-per-sender guidance.

### 2026-09-17 12:01 · Swarmhit: not for a production seat now; a throwaway-account trial only

- **Research** (`context/research/swarmhit-reliability-2026-09-17.md`): domain registered 2026-05-03 with a one-year registration; the operating entity changed once already (terms of 2026-08-24); four of five staff listed by first name only; zero independent customer evidence or reviews; the "dedicated residential proxy per sender" claim appears only on marketing pages, never in the docs or the 107-operation OpenAPI spec; the connect flow takes the LinkedIn password plus the 2FA seed. Scorecard 15/50 vs HeyReach 36/50, the gap entirely in track record, customers, reviews and support.
- **Decision (recommended to Luka).** HeyReach carries both production seats. Swarmhit gets a $39 seven-day trial on a throwaway LinkedIn account, run to the 14-step plan in the report, decided on one fact: does each sender get a dedicated residential IP and from whom. Re-evaluate in October with the trial evidence.
- **Free win.** Swarmhit's published limits are the best in the category; the HeyReach adapter adopts them as defaults where our copy allows: 8 to 15 minute randomized gaps per sender, at most 20 invites a day per seat until warmed (Luka's 40 stands as the ceiling he accepted; the ramp is his call), about 100 a week, at most 500 pending, auto-withdraw pending requests at 25 days.

### 2026-09-17 12:44 · Aimfox credibility: real company (29/50), not for our two production seats now

- **Research** (`context/research/aimfox-reliability-2026-09-17.md`). Named founders and a parent company trading since 2017, open beta 2023, ~185 reviews across five platforms; the earlier "thin record" note is withdrawn. Sequence gap smaller than recorded: templates are API-writable, so structure is pasted once and copy is scripted. Blockers for us: their docs say a no-note connection request stops the sequence on accept (four of our eight campaigns are no-note); no DPA, no subprocessor list, no security page, privacy policy from 2023 recycled from a sister product; they ask users not to use LinkedIn manually while campaigns run (our seats are daily-driver accounts); three contradictory published versions of the IP story. Refuse their rented "Avatar" identities outright.
- **Decision (recommended).** HeyReach remains the production vendor. Aimfox is the named fallback, ahead of Swarmhit; its 14-day no-card trial (15-step plan in the report; the no-note branch and the IP test are vetoes) can run on a throwaway account when we have a week to spare.

### 2026-09-17 12:52 · Unipile credibility: the most credible vendor (36/50), the wrong layer for us now

- **Research** (`context/research/unipile-reliability-2026-09-17.md`). Six years old, named founders, Bpifrance seed, SOC 2 Type II, French hosting, honest status page, and the only vendor publishing its proxy sub-processors by name (Oxylabs, Decodo, Bright Data, Webshare, Infatica). Gaps: primitives only (no campaigns, sequences, pacing, warm-up or inbox); v2 webhooks ack in 5 s and retry twice; v2 still beta; accept event polled and up to 8 hours late; no warm-up; SDK support silent since 2024.
- **Decision.** Not now: building the sequencer on top costs 15 to 22 engineering days for parity (8 to 11 for an MVP) plus permanent ownership, and pays back only past five seats (€49 flat for ten accounts vs HeyReach's $590). Revisit when seats pass five or when v2 leaves beta.
- **Standing vendor order (2026-09-17):** HeyReach for production today (36/50); Aimfox the named fallback (29/50; manual campaign creation accepted by Luka; two veto tests on a throwaway trial: no-note branch, IP); Unipile the build-your-own path past five seats (36/50); Swarmhit a throwaway trial only (15/50).

### 2026-09-17 13:51 · Prior art on Unipile exists; governor numbers sourced; the 40-a-day rate is flagged

- **Research** (`context/research/unipile-prior-art-2026-09-17.md`). Two MIT repos already implement the pacer and the sequence state machine we would need (openclaw-unipile: quotas, working hours, writes-only mutex, 5x cost on 429/500; YALC: sequence state machine, token bucket, accept detection by polling relations, not the webhook) and a Go budget module counts human-sent invites against the seat's rolling budget. A first-party-confirmed product (Ampliflow, $19 a month) already sells a sequencer on Unipile: building is about control, not cost.
- **Governor table** (source-weighted): invites 15 a day, 80 a week rolling per seat (hard 20 / 100); messages 40 a day, at most one follow-up two days apart; profile views 50; total actions 150 a day; pending invites alarm 400, stop 500; withdraw at 21 days, 10 to 20 per session; accept rate target 30 percent, hold at 25, stop at 20; writes only 09:00 to 18:00 seat-local Monday to Friday; 90 s floor, 4 to 12 minute drawn gaps, jitter, never a constant; daily quota randomised 80 to 100 percent; relations polling at most every 4 hours with a random offset (Unipile warns fixed-hour polling can disconnect a seat); reactivated-seat ramp over 4 weeks; any checkpoint halts the lane and pages a human, no auto-retry.
- **Flag for the HeyReach config, regardless of vendor.** Luka's 40 invites per seat per day equals 200 a week, HeyReach's absolute ceiling and twice what HeyReach itself freezes at; every practitioner number found sits at or under 20 a day. Recommendation: 15 a day, 80 a week per seat, ramping from 5 to 8 on a cold seat. Luka decides.

### 2026-09-17 13:58 · Build our own LinkedIn engine on Unipile (Luka)

- **Scope.** Internal use only, for Luka's network building; nothing from this repo is commercialised. First seat: Mahan's throwaway account (so a canary exists after all). 80 invites per seat per week accepted; the planner adapts (15 a day per seat: podcast 8, mentorship 7, content 15 on two seats).
- **Method.** Every component is researched independently before design (nothing believed blindly), borrowing from the prior art where its licence allows (openclaw-unipile MIT, YALC MIT, printing-press budget module Apache 2.0). PRD at `context/process/12-linkedin-engine-prd.md` once the component notes under `context/research/linkedin-engine/` exist. Governor first, poll over webhook, dry run default, canary before any daily-driver seat.

### 2026-09-17 15:43 · LinkedIn engine grill, batches 1 and 2 (Luka)

- **D1** All three seats (Luka, Mahan, Mahan's throwaway) are on paid LinkedIn: note campaigns may run on any seat; the canary tests both variants.
- **D2** Unipile API v2 (signed webhooks, scoped keys, retry-after); polling stays the source of truth.
- **D3** Daily-driver seats connect by the cookie method with the proxy pinned to the human's country; one LinkedIn-visible session.
- **D4** Password plus 2FA secret ("infinite login") may be stored for the throwaway seat only; never for a daily-driver seat.
- **D5** A reply stops the sequence, pings Slack, and a human answers in LinkedIn; the engine never classifies sentiment; interest status is set by hand in Attio (which creates the task).
- **D6/D7** No new Attio outcome (withdrawn rides in `step_reached`); add `provider_event_id` (text, create-only) on `linkedin_activities` for exact event dedupe.
- **D8** The invitation note's hook is optional per campaign: the sequence definition carries `note_requires_hook` (true → a person without an approved hook is held before the request; false → fixed note text, hook only in message 1).
- **D9/D10** Luka reviews note plus message 1 as one block for the note campaigns (re-cut so message 1 continues the note); two pre-approved variants per slot on sales and content.
- **Batch 3 (2026-09-17 15:46).** Unipile: Luka creates the workspace today on the €49 plan (up to 10 accounts) and puts the API key in `.env` (never in chat). Canary: 5 invites a day in week 1 on Mahan's throwaway, Mahan owns the seat (checkpoints, reconnects), Luka gets the Slack ping and decides halts; ramp to 10 to 15 a day in weeks 2 and 3 only if the accept rate holds above 25 percent. Timing: recipient-local 09:00 to 17:00 weekdays, message 1 after a 10 to 90 minute randomised delay, overlap with the human's own app use instrumented on the canary and decided at the week-6 gate. Alerts: a dedicated Slack channel via `SLACK_WEBHOOK_URL`; the daily roll-up committed under `tools/linkedin/runs` and summarised in the ledger.

### 2026-09-17 18:35 · LinkedIn engine runs on Convex (Luka, after the grill's batch 4)

- **Runtime.** Convex, not Lambda plus DynamoDB (this supersedes research note 04's recommendation; the reasons are transactional serializability for the governor's reserve-send-record path and the one-writer-per-seat rule, native per-slot scheduling, native HTTP endpoints for Unipile webhooks, environment variables that deploys cannot wipe, a dashboard that serves as the operator view, and the team's experience plus the repo standard).
- **Boundary.** Python keeps planner, routing, hooks, copy parsing, rendering with the no-brace gate, the ledger and vocabularies, and the `UnipileProvider` facade, which hands Convex fully rendered enrollment orders over HTTP and reads status back. Convex owns the governor, seat lifecycle, sequence state, slot scheduling, Unipile calls, webhook ingress, polling, message storage and a small Attio mirror. Attio stays the system of record for people, companies, enrollments and activities.
- **Batch 4 answers.** Message storage: full threads in the engine store with a 12-month TTL; the actions spine is kept forever. Human reserve: 8 of 80 weekly invites on daily-driver seats, none on the throwaway. Proxy egress: UAE for every seat (both humans are in the UAE).
- **Next.** Convex platform facts researched independently (note 08), PRD §3 and §10 rewritten for Convex, WPU specs and wave scripts regenerated, then wave 1. Luka creates the Convex deployment (his team account) and the Unipile workspace; keys go to `.env`.

### 2026-09-17 18:36 · Replace Inbox Insiders as the mailbox vendor; research under way

- **Why (Luka).** "Too many issues": support unanswered for 16 hours while outreach was blocked; the Smartlead integration never delivered a mailbox. Price must stay under market like the incumbent, reliability matters more.
- **Criteria** (seven, evidence over claims): deliverability substrate and tenant sourcing; provisioning speed and automation (API or CSV, Smartlead connect, DNS done); ownership and exit (domain transfer, credential export); all-in price at 160 and 220 mailboxes; reliability and support with a status page and incident history; vendor credibility on the ten-row scorecard; fit with our fleet tool (SMTP/IMAP or OAuth, limits, BCC, warm-up ownership).
- **Deliverables.** `context/research/email-infrastructure-vendors-2026-09-17.md` (landscape, scorecard, recommendation, 72-hour trial plan) and `context/research/inboxinsiders-baseline-2026-09-17.md` (the incumbent on the same rows).
- **Steer (2026-09-17 18:43, Luka).** Google Workspace and Microsoft 365 mailboxes only, from a managed provider like Inbox Insiders but better (provisioning speed, support, credential export, domain ownership, Smartlead connect). Private SMTP infrastructure is out of scope except as a comparison row. A Workspace and 365 split is acceptable if the evidence supports it.

### 2026-09-17 19:01 · Mailbox vendor verdict: InboxKit pilot first, Zapmail and Premium Inboxes as fallbacks; keep Inbox Insiders alive until the new fleet is warm

- **Research** (`context/research/email-infrastructure-vendors-2026-09-17.md`, seven vendors on seven criteria; `email-infrastructure-build-vs-buy-2026-09-17.md`; `smartlead-mailbox-connect-2026-09-17.md`; `inboxinsiders-baseline-2026-09-17.md`). Two facts shape everything: Smartlead cannot bulk-connect Outlook (OAuth per account), so Microsoft 365 mailboxes connect only by SMTP/IMAP app password; and Microsoft disables Basic Authentication for SMTP AUTH by default at the end of December 2026, re-enableable only by an admin on tenants that already exist. So every Microsoft tenant must exist, with our admin access, before then.
- **Recommendation (pending Luka's go).** InboxKit direct: official Google Cloud partner, one isolated tenant per domain, app passwords plus admin console plus Smartlead-format CSV and API on both substrates, 24/7 support with a sub-4-hour priority claim, about $576 a month at 220 mailboxes ($2.62 each) against the incumbent's $770. Split about 60 percent Workspace, 40 percent Microsoft 365. Domains registered at our own registrar and brought in. Weakness: no third-party reviews; the pilot's first gate is a support-response test.
- **Fallbacks.** Zapmail for Google only (fast, well attested, no Microsoft credentials); Premium Inboxes for outright domain ownership (slower, they log into Smartlead for you).
- **Pilot.** 13 mailboxes on 3 own domains (5 Workspace, 5 Microsoft, 8 on one domain to test density), seven gates over 72 hours: support response in writing, provisioning under 2 hours, density, credential export for both substrates, admin console access and the Microsoft SMTP AUTH setting, `fleet connect` through our CSV, placement seed test, warm-up curve. Decision at hour 72; then two waves a week apart, Microsoft first.
- **Do not cancel Inbox Insiders** until the new fleet is live and warm: their terms delete mailboxes on cancellation and start a 30-day clock on domains they own. Ask in writing for the list of managed domains and registration dates first.
- **Density.** Every source found puts the safe ceiling at 2 to 4 mailboxes per domain; the pilot's domain C tests 8. If it caps at 5, the plan is 44 domains, about $12 a month more.
- **Go (2026-09-17 19:07, Luka).** InboxKit is the mailbox vendor. Target: 1,000 sends a day, 30,000 a month, from zero today. Ramp plan in the reply of the same stamp and in `context/process/13-email-capacity-ramp.md` once written.
- **Brand domain finding (2026-09-17 19:14).** naironai.com publishes no SPF record (no TXT at the apex), no DKIM at the common selectors, and DMARC `p=none` without a reporting address; MX is Google Workspace. Every message sent from a naironai.com mailbox today fails authentication alignment, and the domain is the redirect target for all sending domains. Fix (Luka, Google Admin console): SPF `v=spf1 include:_spf.google.com ~all`, enable DKIM in Workspace and publish the selector, DMARC `v=DMARC1; p=none; rua=mailto:dmarc@naironai.com` moving to quarantine after two clean weeks. No sending domain goes live before this is done.
- **Done (2026-09-17 19:24).** naironai.com DNS on Vercel: SPF `v=spf1 include:_spf.google.com ~all` added at the apex (rec_61b10ed3e7744e96bcc5fdfc); DMARC replaced with `v=DMARC1; p=none; rua=mailto:crm@naironai.com; fo=1` (rec_ab09c890187609b22e318398; old p=none-only record removed). Reports go to the crm@ mailbox until a DMARC analyzer is chosen. DKIM still needs the key generated in the Google Workspace admin console (Luka); the TXT is published on Vercel the moment the value exists.

### 2026-09-17 19:38 · Architect review of the engine plan: 15 findings accepted; wave 1 paused for the contract changes

- **Source.** `context/process/review/linkedin-engine-review-findings-2026-09-17.json` (F1–F15; blockers F1, F2, F3, F5). Reviewer's call: keep Convex, Python, the headless workflow and one deployment; strengthen execution semantics; pause the wave-1 governor and schema contracts until the decisions below are written; transport scaffolding may continue.
- **Resolutions (all accepted as proposed unless noted).** F1 one `activeAttemptId` per seat, set atomically with the outbox claim, cleared only when the attempt resolves; an uncertain attempt blocks writes until reconciled. F2 a conditional `beginSend` mutation after jitter re-checks attempt ownership, pause and dry-run, seat health, suppression and both time windows; result recording and reconciliation always allowed while paused. F3 no automatic retry of an ambiguous send: charged, moved to `needs_human`; retry only on positively classified non-delivery; late delivery evidence accepted without restarting a cancelled sequence. F4 unmatched outbound messages stay unresolved while a send attempt is pending or indeterminate; human takeover classified only after reconciliation. **F5 (decision, Luka to confirm):** recipient-local 09:00 to 17:00 weekdays stays the send window; the seat-local bound becomes a sanity range 07:00 to 23:00 Dubai (no night sends from a UAE account), so Eastern and Central cohorts fit and Mountain and Pacific cohorts get a narrowed window or a visible hold; recipient timezone stored on the enrollment order from the account's state; an unsendable row never blocks other eligible rows; a feasibility check over the actual target states runs before the governor is finalised. F6 explicit freshness requirements per observation; refresh the conversation before a follow-up and hold on failure; cursors advance only after durable processing; incomplete invitation snapshots are unknown, not disappearance. F7 the enforceable invariant is "refuse a machine reservation when known consumption plus its cost exceeds the allowance"; unseen human use is residual risk; rolling windows only, no midnight wording. F8 orders distinguish definite rejection from unknown outcome; uncertain submissions are held under the same deterministic orderKey until confirmed. F9 a written method-to-endpoint contract before WPU9 covering campaign reads, activation, orders, cancellation and suppression freshness; a minimal campaign table; the facade credential cannot release control or deploy. F10 full backups stored outside git with bounded retention; restore procedure with sending disabled and reconciliation; rehearsed once on an isolated deployment. F11 mirror completion tracked per event id and retried in the sweep; `provider_event_id` for dedupe; one external missing-heartbeat check on the daily report. F12 detection-lag measured with controlled recipients and logged acceptance times, reported separately from invite-to-accept time; sample gates replaced by observed counts. F13 controlled protocol experiments separated from the clean canary period, every call budgeted; one authoritative rollout table; sequential provider handoff for real seats with HeyReach kept for rollback. F14 cross-seat slot de-collision removed for launch. F15 the 21.5 days stay an engineering budget; a small, scoped contract-validation exercise on the throwaway seat (reads plus a minimal set of writes, sanitised responses pinned as fixtures) runs before the dependent packages; re-estimate after the send-state and facade contracts are fixed.
- **F5 settled (2026-09-17 19:40, Luka):** the send window is per-campaign configuration, adjustable in the Campaigns tab (defaults when blank: recipient-local 09:00 to 17:00 weekdays; seat-local sanity bound 07:00 to 23:00); the governor intersects both per enrollment and holds an empty intersection with a visible reason.
- **Pilot domains (2026-09-17 19:49).** Available by RDAP: getnairon.com, naironhq.com, naironteam.com (pilot), plus usenairon.com, nairon-mail.com, hellonairon.com, naironoutreach.com for later waves; trynairon.com is taken. Cloudflare Registrar has no purchase API: Luka buys in the dashboard; everything after purchase (DNS, redirects, DMARC management, the InboxKit token) runs through the Cloudflare API with a token in `.env` as `CLOUDFLARE_API_TOKEN` scoped to Zone DNS Edit, Zone Settings Edit and Account Rulesets (bulk redirects) on the sending zones only. Jay-held domains: request the managed-domain list with registration dates and transfer to a Dynadot account, then onward to Cloudflare; useful for their age in wave 2, never on the pilot path.
- **InboxKit account (2026-09-17 19:53).** Luka created the workspace; the API key is in `.env` as `INBOXKIT_API_KEY` and the InboxKit MCP server is registered for this Claude Code install. The key was pasted in chat once: rotate it in the InboxKit dashboard after the pilot and update `.env` and the MCP registration.
- **Cloudflare credentials (2026-09-17 19:56).** Account id, an API token and R2 S3 keys are in `.env` (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_S3_ENDPOINT`). They were pasted in chat: rotate the API token and the R2 key after the pilot. R2 is not used by the email plan; kept for later.
- **InboxKit live facts (2026-09-17 19:58).** Wallet pay-as-you-go at 3 credits per mailbox or the Professional plan (\$372 a year, 10 Google slots, add-ons \$3.10 Google / \$5 Microsoft). Pilot needs 39 credits (13 mailboxes) or the plan plus 3 add-ons. Domains: Cloudflare purchase kept for ownership; InboxKit registration at \$12.50 is the fallback if Cloudflare blocks. Smartlead stays connected through our fleet tool (InboxKit's sequencer link wants the Smartlead login).
- **Cloudflare Registrar API (2026-09-17 20:58).** Programmatic registration exists (beta, 2026-09): `POST /accounts/{id}/registrar/domain-check` (up to 20 per call, authoritative price) then `POST /registrar/registrations` per domain (billable, non-refundable, 500 domains per account). Prerequisites Luka sets once: the token gets the Account → Registrar permission (Edit), a default registrant contact and the registration agreement accepted at dash.cloudflare.com/{account}/domains/registrations, and a default payment method. Rule: the orchestrator checks and quotes the list, Luka says go, then the batch registers; never a purchase without that go. Today the token answers "Authentication error" on every Registrar endpoint (scope missing). Luka: Dynadot transfer of the Jay domains submitted; 39 InboxKit credits bought.

### 2026-09-17 21:22 · InboxKit pilot: domains connected; purchase blocked on the slot model; per-domain cap is 5

- **Done.** Pilot domains registered on Cloudflare and redirected to naironai.com; a token scoped to DNS edit on the three zones minted and stored as `CLOUDFLARE_INBOXKIT_TOKEN`; the three zones connected to InboxKit in user-Cloudflare mode (no nameserver change), credentials valid. Report `tools/ingest/runs/2026-09-17-inboxkit-pilot-order.json`.
- **Finding 1: mailboxes are bought with subscription slots, not wallet credits.** `buy_mailboxes` → 400 "Not enough mailbox slots available" with 39 credits and no plan. Google slots come with a plan (Professional 10 at $39 a month, Agency 30 at $99, Enterprise 100 at $299 with full API, webhooks and dedicated support); Microsoft is always a $5 a month add-on; Google add-ons $2.99 to $3.50 by plan. The 39 credits stay usable for domains, warm-up and placement tests.
- **Finding 2: InboxKit allows 5 mailboxes per domain** (`available_mailboxes: 5` on every connected zone). The density question is settled at 5; the fleet plan is 4 per domain by our own rule, 33 domains for 130.
- **Pilot composition becomes 5 / 5 / 5** (getnairon Google, naironhq Microsoft, naironteam Google): Professional monthly $39 (10 Google slots) plus 5 Microsoft add-ons ($25) = $64 a month. Production at 130 mailboxes: Enterprise monthly $299 (100 Google slots, API, dedicated support) plus 30 to 50 Microsoft add-ons = $449 to $549 a month, $3.45 to $4.22 a mailbox blended, above the $2.62 Google-only estimate but still under the incumbent's $770 and with the support tier we lacked. Plan activation charges Luka's card: his go, with the price, before `change_subscription`.

### 2026-09-17 21:24 · Second pass applied (PRD v1.2); three decisions open for Luka

- **Applied** (`review/linkedin-engine-second-pass-2026-09-17.md`, PRD §13): 24 consistency fixes (one accept-rate rule: freeze and halve below 20 percent; no midnight rollover anywhere; window intersection in the due-step code; 250 pending alarm; decision citations corrected), 6 simplifications (no `GET /status`, no Slack repair sweep, restore rehearsal moved to WPU13 gated on stage 3, withdrawal as an ordinary due step, one action per tick, two seat states folded), 15 gaps closed (state-to-IANA table as a Python source with a TypeScript mirror, westernmost zone for split states, Pacific default flagged for a missing state; `control:resolveAttempt` and `control:resolveEnrollment` with a seven-step runbook for `needs_human`; suppression pushed into Convex instead of fetched from a mutation; reconciler schedule and mirror-repair owner; human withdrawals in the accept-rate denominator; hosted-auth reconnect paging; Attio limits; `note_requires_hook` in the format and the order; order-time dedupe index; frozen copy at order time; retention rules for every table; ledger law for a continuous system; prod deploy key out of the swarm's `.env`; WPU3b under the governor). 14 WPU specs, 23.0 engineering days.
- **Open for Luka.** D13 content lane and the two-variant machinery on the canary from stage 1 (recommended yes). D14 keep full message threads for 12 months, or shorten (nothing reads old bodies; retention is the liability). D15 stage 1 through the planner or a hand-picked first cohort (recommended the planner).
- **2026-09-17 21:25 (Luka):** wave 1 waits for the second external review pass on bundle v2. D14: full message threads kept 12 months, as decided. D15: stage 1 of the canary picks real prospects through the planner. D13 pending (question restated in plain terms).
- **Correction and purchase (2026-09-17 21:29).** Mailboxes can be bought from the wallet without a plan (`use_wallet_balance: true`; help centre: "you can also buy 100% of your mailboxes using credits only"; pricing page now says one price per mailbox from the wallet, no plans). The plan-slot path was the API default, not a requirement. Pilot ordered from the 39 credits: 5 Google on getnairon.com, 5 Microsoft on naironhq.com, 3 Google on naironteam.com (13 × 3 credits), all "scheduled", prepaid to 2026-10-17. Report `tools/ingest/runs/2026-09-17-inboxkit-pilot-order-2.json`. Wallet is now 0: enable auto top-up before the first renewal.
- **Credentials path (2026-09-17 21:31).** InboxKit REST `GET /v1/api/mailboxes/show-credentials?uid=` (header X-Workspace-Id) returns password, secret and app_password in plaintext; hosts are the standard Google and Microsoft SMTP/IMAP endpoints. A ledgered exporter (`tools/ingest/inboxkit_export.py`) builds the gitignored `fleet_credentials.csv` for `fleet connect`. InboxKit webhooks carry decrypted credentials in the payload: we do not configure a mailbox webhook until a secrets-grade endpoint exists; polling is enough at our scale. Wallet is 0 after the pilot: auto top-up (standing card charge) is Luka's call before the 2026-10-17 renewal.

### 2026-09-17 21:36 · Second external review (round 2): 10 findings accepted; wave 1 starts selectively

- **Source.** `review/linkedin-engine-review-round-2-findings-2026-09-17.json`. Reviewer: v2 substantially better; keep the architecture; the remaining problems are contract and recovery gaps. Biggest three: suppression freshness refreshed inside the send action before `beginSend`; withdrawn invitations stay in the acceptance-rate denominator; recovery quarantines potentially delivered steps whose records disappeared.
- **Decision.** All ten applied as proposed into PRD v1.3 (§14) and the specs. Wave 1 starts selectively as the reviewer allows: WPU3 (transport, fake, fixtures) now; WPU2 after the missing schema fields are written; WPU1 after the acceptance-rate and delayed-send accounting rules are settled in v1.3.

### 2026-09-18 00:15 · Overnight build go; email stays off; D13 yes

- **Email.** Eight mailboxes landed in Smartlead at 00:13; the fleet cycle configures them (approved WP13 apply). Luka: keep email off for now; the 35 email rows stay live FALSE; no email pilot.
- **Overnight.** Goal prompt `goal-prompt-linkedin-engine-2026-09-18.md`: wave 1, then WPU6 and WPU7, park at WPU3b until Mahan connects the throwaway; dev deployment only; no LinkedIn actions.
- **D13.** The content lane with two alternating copy versions runs on the throwaway canary from day one.

### 2026-09-18 00:38 · Pilot facts and the Microsoft connect decision (open for Luka)

- **Facts.** Smartlead account updates use `POST /email-accounts/{id}`, never `/save` (create-only). Smartlead's warm-up endpoint floors `daily_rampup` at 5; `fleet_config.json` now says 5. Google pilot mailboxes: 8 of 8 connected, BCC crm@naironai.com, warm-up ACTIVE 15–20 a day. Pool assignment waits for the 14-day rule (dry run: 35 × `setup:no_active_senders`).
- **Placement probe.** Google→Google inside the fleet lands in the inbox with all three checks passing. Microsoft→Google lands in **spam with SPF, DKIM and DMARC passing**: reputation only (new domain, no history, InboxKit's South-India Azure tenant). No campaign send before two clean warm-up weeks; the Microsoft share of the wave (52 of 130) is reconsidered after the pilot's warm-up numbers, and InboxKit is asked whether US-region tenants exist.
- **Microsoft mailboxes cannot reach Smartlead over IMAP.** Exchange Online retired IMAP basic auth for every tenant in 2023; only SMTP AUTH still takes a password. Smartlead's only Outlook door is per-mailbox OAuth in its web app; there is no API or bulk path. Three ways, Luka's choice:
  1. **Luka connects the 5 in Smartlead** (Email Accounts → Connect Mailbox → Smartlead's Infrastructure → Outlook; sign in with each mailbox's password from the InboxKit dashboard; accept). About 2 minutes each, 10 minutes total. Does not scale to 52.
  2. **InboxKit completes Smartlead's OAuth for us** (`consent-request/initiate`): Luka opens Connect Mailbox → Outlook once, copies the Microsoft sign-in URL from the popup and pastes it in chat; I file one consent request per mailbox and InboxKit's worker signs in and accepts. If the URL is reusable this is the wave path (52 mailboxes, no clicking). Unproven until tried; nothing is charged.
  3. **InboxKit's sequencer export** (they hold a Smartlead login and push mailboxes). Conflicts with "never hand a vendor the Smartlead login" unless a dedicated Smartlead team-member login is created for them.
  Recommendation: try 2 now (it costs one copied URL and doubles as the wave test); fall back to 1 for the pilot.
- **Unresolved.** Sends from getnairon.com to luka@naironai.com and luka@rhetoraai.com do not appear in the naironai Gmail connector although Google accepted them and Google→Google inside the fleet works. Luka: Workspace Admin console → Reporting → Email log search for "pilot delivery check" (quarantine or a routing rule would show there).


### 2026-09-18 05:56 · Wave 1b accepted with three flagged deviations (Luka to confirm)

- WPU6 webhook ingress and WPU7 seat lifecycle are green and committed. Three WPU7 deviations from the PRD's literal text are accepted provisionally and need Luka's sign-off: (1) four extra govern transitions so a halted or engine-paused seat can be reconnected through `beginConnect` and rolled back (`provisioning→halted`, `ramping/active/paused→provisioning`, `halted→provisioning`); (2) an eleventh connect refusal `seat:not_provisioning` so completing a connect never silently lifts a halt; (3) Unipile status `paused` (lapsed subscription) treated as non-halting per the round-two error taxonomy, against §4.3's literal wording. Recommendation: accept all three; they are safety-conservative.

### 2026-09-18 05:57 · Engine build loop parked: every remaining package is blocked on WPU3b, which is blocked on Mahan

- **Fact.** Unipile holds 0 connected accounts; WPU3b (contract validation) needs Mahan's throwaway seat. By the dependency order the two review rounds fixed (F15, PRD §10.1) and the goal's own ordering rule, WPU4, WPU5, WPU8, WPU9, WPU10, WPU11, WPU10b and WPU13 may not start before WPU3b; WPU6 and WPU7 were the only packages allowed ahead of it and are done.
- **Decision.** The loop stops here with the hand-off in the ledger; it resumes the moment the seat exists (`wave-linkedin-engine-2.js`). No package is built against unvalidated provider contracts to fill the wait.

### 2026-09-18 01:30 · Provider-specific fleet rules (from the research note)

- **Source.** `context/research/provider-fleet-design-2026-09-18.md` + `context/research/prospect-esp-mix-2026-09-18.md` (our leads: 42% Microsoft-hosted, 35% Google, 12% gateway-filtered).
- **Adopted rules.** 5 mailboxes/domain both platforms (InboxKit's cap; single-platform domains are the vendor's rule, not ours). Campaign sends: Google 10/mailbox/day, Microsoft 5. Warm-up before pool admission: Google 14 days, Microsoft 21. Entry ramp: Google 5/day +2 every 3 days to 10; Microsoft 2/day +1 every 3 days to 5. The 2,000/day Microsoft external-recipient limit is removed — Microsoft cancelled it 2026-01-06, it was never live.
- **Batch 1 (proposed 2026-09-18, nothing bought until Luka's go):** 6 Google domains + 3 Microsoft domains = 45 mailboxes, ~$229.
- **Batch 2 gate (~2026-10-03, ~$250):** held until the 2×2 sender-platform × recipient-platform placement test reports (research note §6.4). Grow Microsoft (5→4 domains, rate 5→7) if M→M365 is within 10 points of G→M365 and M→Gmail recovers; hold at 3 Microsoft domains if M→M365 is fine but M→Gmail stays spam; drop Microsoft to 0 new domains if M→M365 is also weak and the region can't be fixed.
- **ESP-matching stance.** Smartlead's ESP matching is a preference, not a rule — surplus mailboxes get used on mismatched leads once the matched queue runs dry. The hard "Microsoft only writes to Microsoft-hosted recipients" rule is ours to enforce: capacity sizing plus a weekly per-account stats check, not a Smartlead setting.
- **Open vendor questions.** Is our Microsoft tenant region movable off South India to a US region (InboxKit markets US infrastructure and publishes a 12-18% penalty for Asian IPs)? Is each domain its own isolated tenant? Are these paid, non-trial tenants?
- **Luka to confirm:** batch-1 go, wallet top-up $135, the 15 Microsoft OAuth logins (or the InboxKit consent-URL route).

### 2026-09-18 09:49 · The throwaway seat is pinned by profile identifier

- **Fact (Luka).** The connected Unipile account named "Mahan Javaheri" with public identifier `mahan-javaheri-b70430173` (member id `ACoAACktGYQBv2UDdpsD4LlQpcBat1A9joeG9MY`, organisation "Corazon Media House", a test organisation that is not real) is the throwaway. Mahan's real profile shows him as Nairon's CMO and is off limits during the dev period.
- **Rule.** Every engine seat record carries the LinkedIn public identifier; WPU3b, the canary and every later stage refuse any account whose identifier differs from the pinned one until Luka records a new seat in this log. Volume this week stays under 50 invitations in total.

### 2026-09-18 10:20 · The 8 Inbox Insiders domains: 3 reusable after a test, 5 blocklisted

- **Names** (from the Instantly fleet record): thenaironai.com, naironaihub.com, joinnaironai.com (the 49-mailbox-per-domain Microsoft trio), mynaironai.com, gonaironai.com, trynaironai.com, naironaiapp.com, naironaihq.com (the Google five, dead since July). All at Dynadot, registered 2026-07-13 / 07-21, expire July 2027, RDAP status `active` (no transfer lock shown), Cloudflare shows no transfer-in yet.
- **Reputation (2026-09-18, DNS blocklists with control queries validated):** Spamhaus DBL clean on all 8. **SURBL ABUSE lists 5 of 8:** mynaironai, gonaironai, trynaironai, naironaiapp, naironaihq. The Microsoft trio is clean on both. URIBL answers 127.0.0.1 to every query (public-resolver refusal), ignored.
- **Decision.** The 5 SURBL-listed domains do not send: request SURBL delisting (free form), keep them as redirects, re-check in 30 days. The clean trio is worth $0 to bring over and gets a 5-mailbox Google test slice in batch 2 only after a placement probe from one mailbox; a 49-mailbox history is not an asset.
- **Transfer is not needed.** InboxKit only needs the zone on Cloudflare, so the fast path is: Jay pushes the domains to Luka's Dynadot account → add the zones to Cloudflare → change nameservers at Dynadot (active within hours). A registrar transfer to Cloudflare can follow later (one-year renewal at cost, 5–7 days, blocked for 60 days after any registrant change). Waiting on Luka: which Dynadot account holds them now.
- **Effect on the 1,000/day plan:** at most 3 domains fewer to buy (~$31); mailbox cost unchanged.

### 2026-09-18 11:15 · Microsoft mailboxes connect through InboxKit's consent worker

- **Fact.** Smartlead's Outlook OAuth URL (client 5913b6f2-…, redirect server.smartlead.ai/api/email-account/microsoft/callback, scopes Mail.ReadWrite Mail.Send User.Read offline_access) carries `state={"user_id":651020,"redirect_origin":"https://app.smartlead.ai"}` and no nonce, so one copied URL serves every mailbox. InboxKit `POST /v1/api/mailboxes/consent-request/initiate` (username+domain+consent_url) completes the Microsoft sign-in and consent as the mailbox; 5 of 5 completed in ≤4 minutes.
- **Decision.** This is the standard Microsoft connect path (no per-mailbox clicking, no vendor access to Smartlead). The URL is stored in `.env` as `SMARTLEAD_OUTLOOK_OAUTH_URL` (it is user-scoped, not a secret, but lives with the other Smartlead config). Re-copy it if Smartlead rotates its client id.
- **Google stays on app passwords** via `fleet connect` (proven twice).

### 2026-09-18 13:15 · WPU3b controlled recipients named (Luka)

- **Accept cohort (two, one first accept each):** `linkedin.com/in/iyadbugaighis` (Iyad, named by Luka) and `linkedin.com/in/lukaeric` (Luka). These are the only accounts the probe may invite or message; `provider_id` is resolved by a profile fetch at run time, never typed by hand.
- **Withdraw-only target: none.** Luka: "i dont have one for not accepting, use anyone's." Not done: the probe writes only to accounts we own (PRD §10.2 WPU3b, round-two F10), and a fake-org throwaway inviting a stranger is exactly the behaviour the allow-list exists to prevent. The withdrawal probe stays `probe:not_allowlisted` until a colleague's account is named; its response shape is validated in stage 0 (WPU12) at the latest. Nothing on the critical path waits on it.
- **Sequencing:** run 1 = budgeted reads + the two invitations; Luka and Iyad accept; run 2 = the accept join on the relations read + the two messages (start-chat, then send in the existing thread).

### 2026-09-18 13:43 · Wire contract is Unipile v1; D2's v2 is not reachable with our key

- **Fact (live, WPU3b run 23 + two manual org-level checks).** `GET https://api.unipile.com/v2/accounts` with our key → `401 api/invalid_credentials`. The same key on our DSN: `GET /api/v1/users/invite/sent?account_id=<throwaway>` → `200 {object: "InvitationList", items: [{object: "InvitationSent", id, date, parsed_datetime, invitation_text, invited_user, invited_user_id, invited_user_public_id, …}]}` (v1 flat shape). Every account-scoped route the probe and `convex/unipile.ts` currently build (`/api/v1/{account_id}/users/me/relation-requests`, `/…/users/{id}`, `/…/users/me/relations`, `/…/chats`) → 404 "Cannot GET": those are v2 paths (base `https://api.unipile.com/v2`, account in the path, beta, separate organisation and key) glued onto the v1 prefix. Part A's conclusion that "v2 is a label for object shapes, not a URL" was wrong; only the org-level routes (`/accounts`, `/webhooks`, `/chats`) happened to exist in both.
- **Decision (operator, under the goal loop; Luka may override).** Build on **v1**: it is production with a written no-deprecation commitment, it is what our tenant serves, and moving to v2 needs a v2 organisation, a new key and another hosted-auth round with Mahan on a beta that has slipped its own ship date. What v1 lacks and how the design already covers it: no `x-ratelimit-*`/`retry-after` (the governor is the rate limiter of record); no HMAC webhook signature (webhooks are an accelerator only, polling is the source of truth; v1 webhooks carry a custom header we set, so ingress verifies a per-endpoint shared secret instead of HMAC); no scoped keys (one v1 key, internal use, rotation list).
- **Consequences.** (1) The WPU3b probe moves to v1 routes and shapes, then pins real fixtures. (2) The transport (`convex/unipile.ts`, fake, fixtures, tests) is re-cut to v1 on those fixtures as a dedicated package **WPU3c** before WPU4/WPU5 build on it. (3) WPU6 ingress verifies the shared-secret header on v1 deliveries (small amendment, in WPU3c's scope). (4) Note 05's route table gets a v1 column; the PRD's route references follow. Revisit v2 when it leaves beta.
- **Budget rule added.** Probe rows that stopped `probe:route_not_found` (a Nest "Cannot GET" at Unipile's router, never forwarded to LinkedIn) do not count against the LinkedIn-facing caps when the seed reads prior reports; `accounts_list` and `account_get` (Unipile-only seat checks) are per-run caps.

### 2026-09-18 14:23 · WPU3c design questions, answered (operator, under the goal loop)

- **Ledger for WPU3c.** No run-report writer and no new files: WPU3c is offline, so its ledger is the orchestrator's commit record plus the acceptance output (vitest counts, tsc). The closed `wpu3c:` stop/flag vocabulary lives as exported consts in `convex/fakeUnipile.ts` (test-only, never deployed). The allowed list is not widened.
- **Seat lock on v1.** `GET /accounts/{id}` has no `is_locked` or top-level `status`; the health signal is `sources[].status` (OK / STOPPED / ERROR / CREDENTIALS / PERMISSIONS / CONNECTING). The governor's `govern:seat_locked` gate is NOT retired. `seats.isLocked` is set by three writers, none of them the transport: (a) a human through the control verbs (WPU7), (b) the seat health poll mapping any `sources[].status` other than OK to the seat's health state (CREDENTIALS and PERMISSIONS → disconnected/needs_human; ERROR and STOPPED → errored; CONNECTING → degraded, no sends), (c) the error taxonomy's `halt_seat` dispositions (checkpoint, account_restricted, repeated 429). The transport exposes `seatPresenceOf()` and the raw `sources` array; WPU7's poll does the mapping in a follow-up amendment when WPU9 wires it.
- **429 on v1.** Accepted as designed: one `errors/too_many_requests` type, mapped to the provider family (halt_seat at the second occurrence inside the window). A spurious halt costs a canary day; the other reading risks a restriction. Revisit with stage 1 data.
- **Webhook delivery envelope.** Stays inferred in WPU3c (no webhook is registered; nothing is deployed to receive one). WPU11 registers one v1 webhook against the dev deployment's ingress URL for the throwaway seat, the next real event pins the envelope into `fixtures/unipile/real/`, and WPU10 leans on webhooks only after that. Polling stays the source of truth throughout.
- **PRD and note 05 v1 pass.** Orchestrator task after the WPU3c gate: a doc agent rewrites the route and field references in PRD §3/§5/§10 and note 05 to v1 against `unipile.ts`'s renamed-field header, before WPU4/WPU5 designs read them.
- **Multipart encoding of `attendees_ids`.** Repeated parts, as run 30/32 proved live (201 `ChatStarted`); the bracketed spelling is the named fallback only.

### 2026-09-18 18:07 · WPU4 send path: three safety gaps are gate conditions (Luka's review of snapshot 667fd9d)

Luka reproduced three gaps offline against `tools/linkedin/convex/send.ts` (around `beginSend`, line ~333, and `record`). The architecture stays. **WPU4 is not green until each has a regression test that fails on the current code and passes on the fix:**

1. **Stale reply evidence.** `beginSend` authorised a follow-up on an hour-old reply observation. The freshness helper (`refreshSuppressionIfStale`, called from the action before `beginSend`) exists, but the mutation itself does not enforce freshness. Fix: `beginSend` refuses (`send:begin_refused`, detail `suppression_stale`) when the person's reply/suppression evidence is older than the freshness window (PRD §5, round-two F1: suppression is refreshed inside the send action and re-checked in `beginSend`). Test: an enrollment whose last reply observation is 60 minutes old must be refused; 5 minutes old, allowed.
2. **Campaign halt not applied.** Recording a `halt_campaign` error left the campaign live, so other leads meet the same failure. Fix: `record` with disposition `halt_campaign` pauses the campaign (control/state write) in the same mutation, and later `beginSend` calls for that campaign refuse on the paused state. Test: after one `halt_campaign` record, a second enrollment in the same campaign is refused at `beginSend`; a different campaign is unaffected.
3. **Unknown delivery cleared the lane.** Passing the outer exception handler's `delivered: "unknown"` into `record` cleared the seat's `activeAttemptId` although delivery is unresolved. Fix: an unknown delivery never clears the lane; it moves the enrollment/outbox to `needs_human` and leaves `activeAttemptId` set until reconcile (WPU5) resolves it or a human clears it (PRD F3: no automatic retry of an ambiguous send). Test: `record({delivered: "unknown"})` leaves `seat.activeAttemptId` unchanged and a following `beginSend` on the same seat refuses `outbox:seat_attempt_in_flight`.

**Integration owner.** Component suites passing overstates how the pieces work together. A separate package **WPU4i** (one owner, one file: `convex/sendpath.test.ts`) drives the complete path on convex-test with the FakeUnipile: reserve → jitter → `beginSend` → the one fetch → `record` → WPU5 `reconcilePass`, for the happy path, the three cases above, the fence-mismatch case and the maybe-sent case. It runs in wave 4a next to WPU8 and is a gate for WPU9 (the facade wires this path).

**Stage 0 stays conditional** on WPU4's regression tests, WPU4i and WPU11's smoke and race probes. The 09:00 ETA is not a reason to waive any of them.

### 2026-09-18 19:53 · Wave 4a design questions, answered (operator, under the goal loop)

**WPU4i (send-path integration, one owner)**
- **Ledger.** WPU3c precedent: an offline package's ledger is its acceptance output plus the orchestrator's commit record. No run-report file, no second path.
- **Gate rule.** WPU4i exists to find defects in the modules under test. Its gate is green when every scenario either passes or fails on a filed finding that names the module, the function and the failing assertion. Never weaken an assertion to pass. The two expected reds are accepted as findings: (d)/(f) fail because `reconcile.selectAttempts` selects only outbox `sending` rows and `reserved` action events, so an ambiguous send that `send.record` already moved to `needs_human`/`indeterminate` is never reconciled (contradicts PRD §5.5 late evidence and gate condition 3's resolution path).
- **Under-report confirmed.** `send.record` writes no `runs` row (`writeSendRun` runs only from `beginSend`), so post-fetch stops appear as passed in the in-DB ledger. A balanced row there is not proof the ledger is complete.
- **Follow-up package WPU4f** (runs right after wave 4a, before WPU9, which now depends on it): (1) `send.record` writes its own balanced `runs` row with the closed `send:*`/`record:*` reasons; (2) `reconcile.selectAttempts` also selects `needs_human`/indeterminate rows with an unresolved attempt, and `reconcilePass` resolves them from the sent-invitations page, clearing the lane only on evidence; (3) `detect.ts` schedules `attio:mirrorEvent` on Accepted, Replied and Withdrawn transitions with WPU8's declared signature; (4) WPU4i scenarios (d) and (f) flip green without edits to their assertions. Files: send.ts, send.test.ts, reconcile.ts, reconcile.test.ts, detect.ts, detect.test.ts, sendpath.test.ts.

**WPU8 (rendering + Attio mirror)**
- **No `mirroredAt` field now.** The Attio `linkedin_activities` row keyed on `provider_event_id` is the durable receipt; it satisfies F11's behaviours (idempotent re-run, one row per event, failed mirror retried by the sweep). A literal field means owning schema.ts and reconcile's window select; deferred, not needed for stage 0/1.
- **Failure alerting.** Under the built sweep a row is attempted at most twice, so "alert on every failure, at most two Slack lines per event" is accepted for the MVP. A per-row counter is deferred with the schema change above.
- **Preflight reason codes.** The five new codes ship declared in render_linkedin.py; WPU9 folds them into `tools/ingest/reasons.py` (`REASONS['preflight']`, `FLAGS['preflight']`) before any caller builds a Stage from them. Added to WPU9's constraints.
- **Attio attribute `provider_event_id`.** Decided D6/D7, not yet created. Orchestrator task after wave 4a (a network write to the CRM schema, create-only, text): run it through tools/ingest/schema.py, verify, ledger line. Until then the mirror's receipt check falls back to the content key, as the code already does.
- **Copy variants.** Luka approves two variants per LinkedIn message slot for the four campaigns in the Google Doc before stage 1. Until then the sales and content lanes send the single approved body; stage 0 is unaffected.

### 2026-09-19 04:22 · WPU10 design questions, answered (operator, under the goal loop)

- **`alertedAt`.** Ratified: an alert's outcome is recorded as an alert-kind `runs` document (one per alert attempt, balanced, named in the next daily report). The literal field on the raising row waits for the schema follow-up package below. The property second-pass S31 asks for (an undelivered alert is visible the next day) holds either way.
- **Standing-alert sweep has no caller.** WPU11 wires it: `crons.ts` joins WPU11's allowed files and gains a fifth cron, every 10 minutes, calling `alerts.sweepStandingAlerts` inside the 8-job concurrency budget; the day-cap, stuck-in-sending, needs_human and uncertain-attempt conditions then surface in minutes, not once a day. The PRD's cron count follows in the same package.
- **Controlled detection lag.** Stage 0's controlled acceptance times live in a committed JSON, `tools/linkedin/runs/<date>-controlled-accepts.json` (recipient label, invitation sent at, accepted at as logged by the recipient, detected at), written by the operator at stage 0; the daily report reads it when present and prints n=0 honestly when absent. A schema table comes with the follow-up package. Today's two accepts (Luka, Iyad, run 32) are the first two rows once their acceptance times are confirmed by them.
- **Suppression-refresh counters.** Accepted as designed: the one computable number (rows held `sequence:suppression_stale`) is reported, the other four print `unavailable:no_time_index`, never a fabricated zero. The counter the refresh path writes comes with the follow-up package.
- **Schema follow-up package WPU14** (backlog, after WPU13, before stage 1 graduates to stage 2): `alertedAt`, `mirroredAt`, a per-row mirror failure counter, a time index or counter for suppression refreshes, and a controlled-accepts table. Outside this goal loop's scope; listed in the hand-off.

### 2026-09-19 07:40 · WPU11 unblocked: two secrets minted, Slack placeholder for dev, four crons stand

- **Missing variables.** `convex.config.ts` declares six non-optional variables; three were absent from `.env`. `UNIPILE_WEBHOOK_SECRET` and `ENGINE_FACADE_KEY` are secrets we mint ourselves (32 random bytes each, `openssl rand -hex 32`); minted at 07:40 into `.env`, never printed, on the rotation list with the rest. Luka: the facade key is what the Python provider sends as `x-engine-key`; rotate both when the engine goes to a real seat.
- **`SLACK_WEBHOOK_URL`** is Luka's to provide. For the dev deployment it is set to a placeholder Slack hook path that returns 404, so every alert is recorded as an undelivered alert document (`applied: false`) and named in the next daily report, exactly the designed degrade path. Swap in the real URL with `deploy.sh --env` when Luka has it; no redeploy needed. Stage 1 does not start on a placeholder.
- **Four crons, not five.** The 04:22 decision's premise ("nothing schedules the standing-alert sweep") was wrong: WPU10 wired `runStandingAlertsSweep` inline into the 30-minute poll pass. WPU11 added a fifth cron, found the double-fire, and reverted it with the evidence in `crons.ts`. Ratified: four crons; the standing conditions surface within 30 minutes; the PRD stays at four (the `runs/2026-09-19-wpu11-prd-11.2-patch.md` note is corrected by the execution pass).
- **`ops.test.ts`** is the test partner of the allowed `ops.ts`; accepted into WPU11's file list for the record.
- **Execution.** WPU11's tooling and tests are green (deploy 19, smoke 19, ops+crons 23, daily 10). What remains is execution against the dev deployment: deploy with env, smoke, the two probes, one webhook registered and its first delivery pinned, the backup exclusion proof on a populated table, the env-removal proof. Run by one Opus agent on the committed tooling; verified and committed by the orchestrator.

### 2026-09-19 09:04 · Usage budget at 4%: WPU10b runs as one agent on the deterministic driver, WPU13 parked

- **Fact (Luka, 07:45).** 4% of the weekly usage budget remains. The five-stage pipelines cost 10–19M subagent tokens per wave; daily-loop.js's hook step spawns one subagent per person.
- **WPU10b.** Runs today as ONE Sonnet agent through the in-process deterministic driver (`tools.planner loop`: plan → refill dry → dispatch dry → KPI) on the pinned cohort with provider unipile, instead of the daily-loop.js Workflow the spec names. Hook-lane leads stay held `gate:hook_not_approved`, which is the expected dry-day outcome. If `test_dry_day` needs an artefact only the hooks step writes, that is recorded as a deviation, not a failure of the loop. The full daily-loop.js run is repeated when the budget resets, before stage 1's first real batch.
- **WPU13 (restore rehearsal on an isolated preview)** is parked with this line until the weekly budget resets. It is not on the path to stage 0 or stage 1; the backup mechanism itself is proven (WPU11 backup-live report). Resume: `wave-linkedin-engine-6.js` or a single-agent execution of the WPU13 runbook.
- **Orchestrator cadence.** No idle check-ins; act only on completion notifications; hand-off written after WPU10b.

### 2026-09-19 09:17 · WPU10b parked after one deterministic dry batch; hand-off

- **What ran (one Sonnet agent, no subagents, no --apply):** `tools.planner loop --date 2026-09-19 --cohort tools/planner/runs/2026-09-15-cohort.txt --label linkedin-dry-day --max-batches 1` → `stop_cause: no_demand` (the planner sheet's Sep 19 column carries zero P in every lane; the numbers the spec assumes, Podcast 8 / Mentorship 7 / Sales 0 / Content 15, sit in the Sep 17 column). A diagnostic re-run against Sep 17 picked 25 accounts, filled 30, routed 0: the three live LinkedIn rows in the Campaigns tab have no engine campaign id in column L (`route:no_campaign_id` ×27, `route:no_live_row` ×3) and all 35 email rows are live FALSE as ordered. `daily --dry-run` needed `ENGINE_URL` (now in .env: the deployment's `.convex.site` origin). `tools/linkedin/test_dry_day.py` is a WPU10b deliverable and was not built (no code edits under the budget).
- **Verdict.** The loop's mechanics work end to end in dry mode; the funnel is red on setup, not on engine code. WPU10b is **parked**, not green.
- **Resume, in order (about an hour of agent time once the budget resets):** (1) register the four LinkedIn campaigns on the dev deployment through the facade (`PUT /campaigns/{id}` via `tools.linkedin.engine_client`) and write their ids into Campaigns-tab column L; (2) put today's P into the planner sheet's current-date LinkedIn block; (3) build `tools/linkedin/test_dry_day.py` (the band checks and the ledger check WPU10b's acceptance names) and, if the day run needs it, the `control:setDryRun` + fake-transport switch on the deployment; (4) run daily-loop.js as the spec says, apply false, max_batches 1; (5) post the funnel table in the ledger.
- **WPU13** stays parked (decision 09:04 earlier today).

### 2026-09-24 15:27 · Resume after the pause (Luka)

- **Environment.** The engine stays on the dev deployment fine-ladybug-452 (Luka: "leave in dev"). No production Convex deployment until stage 3.
- **Budget.** Luka's weekly usage has reset; WPU10b and WPU13 resume.
- **Slack.** No standalone webhook URL: Nairon will create one Slack app for all automations. The engine needs nothing new in code if that app has **Incoming Webhooks** enabled: its per-channel webhook URL goes into `SLACK_WEBHOOK_URL` on the deployment (`deploy.sh --env`). If the app is bot-token only, `alerts.ts` moves to `chat.postMessage` with the bot token (small change). Until then dev keeps the placeholder and alerts are recorded, not delivered.
- **Planner.** Luka sets today's LinkedIn targets in the planner sheet; WPU10b's run waits for his word that they are in.
- **Correction to the 09-19 hand-off.** "The governor lets read polls past a global pause" is not a defect: reads under a pause are by design (PRD §2.4, invariant I10) so reconciliation can resolve in-flight sends, and `governor.ts` halts every read for a seat in `provisioning` or `retired` before that branch (`govern:seat_not_live`). WPU11's stray reads came from its synthetic seat being seeded live; seeding it `provisioning` stopped them. Dropped from the fix list.
- **Webhook envelope (real defect).** Ingress answers 400 to the v1 delivery shape. Fixed now as **WPU15** (below), before stage 0.
- **Withdrawal probe.** Pending Luka's answer on an owned account (see ledger); recommendation: validate withdrawal on the first real 21-day withdrawal in stage 1 instead.

### 2026-09-24 15:36 · Filip is the withdraw-only account; Slack goes through a Nairon Slack app (Luka)

- **Withdrawal probe target.** `linkedin.com/in/filip-kocanovic` (Filip, owned by Nairon), role `withdraw_only` in `tools/linkedin/probe/allowlist.py`. Used in stage 0: the throwaway invites him, the engine withdraws it, the sent list is read before and after. He ignores the invitation; re-inviting him is blocked about three weeks after. One extra invitation beyond WPU3b's two, inside stage 0's own budget. Supersedes the "skip it" recommendation.
- **Slack.** Luka: no incoming webhooks; one **Nairon Slack app** (bot token) for every Slack automation. The engine moves from `SLACK_WEBHOOK_URL` to `SLACK_BOT_TOKEN` + `SLACK_ALERTS_CHANNEL` and posts through `chat.postMessage` (Slack answers 200 with `ok:false` on errors, so delivery is read from the body). Package **WPU16**, after WPU13 (both touch `tools/linkedin/deploy/`). Luka creates the app from the manifest in the ledger and hands over the bot token and channel. The ingest Lambda's Slack ping (email side) moves to the same app later; that is the email session's tool.

### 2026-09-24 17:14 · WPU13 restore rehearsal: open issues answered (operator, under the goal loop)

- **OI-1, "which account sends the gap messages": none.** The rehearsal makes NO LinkedIn action. The "gap" (writes that happened after the snapshot, which restore step 4 must reconcile and quarantine) is simulated: seed synthetic outbox/actionEvents rows on the target after the import, and have the target's transport return the matching sent invitations and messages from fixtures (FakeUnipile / `fixtures/unipile/fake/`). Luka's question about an "owned account" was about stage 0's withdrawal probe (answered: Filip), not about this package.
- **OI-2, pausing the live dev deployment: not done.** The rehearsal restores into an isolated target; fine-ladybug-452 keeps running untouched. The target is born paused: global pause and dryRun are set on it before any cron or scheduled function can act (PRD §3.7 "restore with sending disabled").
- **OI-3, the Unipile key on the isolated target: no.** The target never holds the real Unipile key, Attio key, Slack token or facade key; it gets placeholder values (the six declared variables must exist) and the fake transport.
- **The isolated target.** Preferred: a local Convex backend (`npx convex dev --local` style, no deploy key, no cost, no network). Fall back to a Convex preview deployment only if a local import cannot run the six steps; a preview deploy key would then be Luka's to create (Convex dashboard), and the package parks with that ledger line. The acceptance command names the target explicitly.
- **Snapshots.** The two dev snapshots written by `--apply` (12:13Z build, gate re-run) are the intended backup step; they live outside git under `~/backups/linkedin-engine/`. Accepted.

### 2026-09-24 17:26 · HeyReach is retired (Luka)

- **Fact (Luka, 2026-09-24):** "we dont use heyreach anymore! we built out our own linkedin dm infra." The Unipile engine on Convex is Nairon's only LinkedIn sending path.
- **Consequences.** HeyReach campaign ids in the Campaigns tab are overwritten by engine campaign ids (the old values recorded in the WPU10b report); the LinkedIn provider is unipile everywhere the router reads it; the rollout's "HeyReach kept for rollback" (PRD §9.5 stages 3–5, decisions 2026-09-17 F13) no longer applies: rollback is the engine's own kill switch and seat pause. The PRD and 09-agent-operator.md lines that name HeyReach are corrected in the next doc pass; `tools/ingest`'s HeyReach provider code stays in the repo, unused, until the email session removes it.

### 2026-09-24 17:53 · Dev pause lifted with dry-run on; real reads of the throwaway allowed (Luka)

- **Go (Luka, 17:53):** lift the global pause on the dev deployment, dryRun stays ON (the engine can plan and accept orders; beginSend refuses every write). Executed by the orchestrator after the next deploy and after the throwaway seat exists on dev, so the paused state never meets a half-registered seat.
- **Go (Luka, 17:53):** once the throwaway is registered on dev, the engine's scheduled polls read it through Unipile (relations, sent invitations, chats; read-only). No fake-transport switch is built for the dry day.
- **WPU17 seat onboarding** (new, the orchestrator's): the engine has no path to register an existing, already-connected Unipile account as a seat. Build a named-operator control verb that registers the throwaway (Unipile account `k199MovC…`, public identifier `mahan-javaheri-b70430173`, pinned 2026-09-18) after verifying it live via `GET /accounts/{id}`, retires and removes the synthetic `wpu11-probe-seat` (27 noise alerts today), and re-binds the four draft LinkedIn campaigns to the throwaway. Runs after the HeyReach removal (both touch seats/control tests).
- **Order for tonight:** HeyReach removal → WPU13 → WPU16 → WPU17 → one deploy to dev (WPU15–15d, 16, 17) → seat registered, probe seat removed, campaigns re-bound → pause lifted (dryRun on) → WPU10b dry day.

### 2026-09-24 19:08 · Throwaway proxy moved AE → FR by Unipile; reconnect on UAE (Luka)

- **Fact.** `GET /accounts/k199MovC…` now returns `connection_params.im.proxy.country: FR`; both WPU3b fixtures from 2026-09-18 show `AE`. No reconnect was requested by us. The engine's seat verb refused to connect the seat (`seat:proxy_country_mismatch`), which is the intended guard.
- **Decision (Luka).** Reconnect the throwaway through hosted auth with `type: reconnect` and `auto_proxy_config.country: ae` (Mahan logs in once), then re-run `control:registerSeat` (idempotent). Ask Unipile support why the country changed and whether it can happen on real seats; the answer decides whether stage 3 needs a daily proxy-country check (the seat health poll can read it every pass).

### 2026-09-30 · Email pilot inputs (Luka)

- **Smartlead plan is paid** (Luka, 2026-09-30). The trial end on 09-29 is no longer a risk.
- **naironai.com DKIM is not a sending gate.** Luka: no campaign mail goes out from the main domain. DKIM only vouches for mail whose From address is naironai.com. Campaign mail comes from the 29 sending domains, which each carry their own DKIM (29/29 pass, `deliverability-audit-2026-09-28.md`). naironai.com appears only as the BCC address (crm@) and as the web redirect target, and DKIM checks neither. This supersedes "No sending domain goes live before this is done" (2026-09-17 19:14). It stays a hygiene item for everyday mail from luka@naironai.com, for example when a hot reply is taken over from the main address.
- **New email campaigns are built together with Luka, starting now.** The 35 existing Smartlead campaigns stay DRAFTED and live FALSE until he decides whether to replace, rewrite or delete them. The email pilot waits for the new campaigns.
- **Planner, Oct 2026 tab.** Email: Oct 1 Podcast 10, Sales 30; Oct 2 Podcast 60, Sales 250. LinkedIn: Oct 1 Podcast 10, Sales 10; Oct 2 Podcast 10, Sales 20. The loop reads these correctly (`sheet.read_demand`, 2026-09-30). The row "Total all Platforms" stops `demand:unknown_lane` (harmless; it is not ignored yet).
- **Audience is leasing + C-suite only (Luka, 2026-09-30).** "No operations, no PMs, just leasing (that includes COOs), C-suite." L4 = every C-suite title (Owner, CEO, COO, CFO, President) whatever the function; L3 to L1 = the leasing function only. Operations, property managers and maintenance get no campaign. The 16-campaign plan from Luka's 30 Sept doc entry stands (L4: sales 50 / mentorship 20 / podcast 20 / content 10; L3 leasing: three data-driven sales emails 90 / podcast 10; L2 leasing: three data-driven sales emails + intro to head of leasing 70 / content 30; L1 leasing: follow-up pain + intro to head of leasing 70 / content 30). Test-account supply under this rule (finder cohort CSV, 2026-09-15): C-suite 38 at 21 accounts, leasing L3 11, L2 5, L1 5; upper bound for Oct 1 with data-free campaigns only: 29 sales, 20 podcast.
- **L1 follow-up pain and L1 intro to head of leasing are one campaign (Luka, 2026-09-30):** the email names the follow-up pain, then asks for an intro to whoever runs leasing. 15 campaigns in total.
- **Go-live bar (Luka, 2026-09-30): at least one variant per type per persona.** Essentials, numbered as in the final 15-campaign list: 1 C-suite sales, 2 C-suite mentorship, 3 C-suite podcast, 4 C-suite content, 5 L3 leasing sales (names a slow listing), 8 L3 podcast, 9 L2 leasing sales (names a slow listing), 13 L2 content, 14 L1 follow-up pain + intro to whoever runs leasing, 15 L1 content. Later variants: 6, 7, 10, 11 (audit, hiring), 12 (L2 intro). #5 and #9 need a per-firm listing source that does not exist yet; it is the critical path.
- **The 35 old Smartlead campaigns are archived (Luka, 2026-09-30 20:59).** All 35 (ids 3964367–3964415, 0 leads each) moved DRAFTED → ARCHIVED via `POST /campaigns/{id}/status {"status":"ARCHIVED"}`; read back 35/35 ARCHIVED. Archive keeps the data and is reversible. This settles "replace, rewrite or delete" above: they are replaced by the new 15-campaign set. Their 35 email rows are still on the Campaigns tab with ids in column K; clear them when the new rows go in, or `campaign_reconcile` keeps syncing copy onto archived campaigns.

### 2026-09-30 · Campaigns tab: `live` TRUE/FALSE replaced by Status (Luka)

- **Change (Luka).** Column J `live` deleted; new column B `Status` with Live, Planning, Archived; columns B–I shifted right by one (Instantly id now C, required vars J; Smartlead id K, channel L, LinkedIn id M unchanged). Every existing row archived (37 email, 8 LinkedIn; typed "Archieved"). The 10 go-live campaigns added as rows 48–57 with Status Planning (orchestrator, same day).
- **Semantics (operator).** Only Live rows route leads. Live and Planning rows are reconciled into Smartlead (created, configured, checked as drafts), so flipping a row to Live needs no further setup. Archived rows are never written to, never routed and never counted as orphans. Blank or unknown status reads as Planning and is flagged. Every tab reader resolves columns by header text, not position, so a future column move cannot silently break routing; the Instantly-id write-back letter (hard-coded B, now Status) is derived from the header.
- **New row names** (the use-case token is the last segment and must not repeat an archived name, or reconcile would adopt the old Smartlead campaign by name): sales/L4/C-suite/11-250/leasing-service, mentorship/L4/C-suite/11-250/advice, podcast/L4/C-suite/11-250/guest-invite, content/L4/C-suite/11-250/leasing-time, sales/Leasing/L3/Head/11-250/slow-listing, podcast/Leasing/L3/Head/11-250/guest-invite, sales/Leasing/L2/Manager/11-250/slow-listing, content/Leasing/L2/Manager/11-250/leasing-time, sales/Leasing/L1/Agent/11-250/follow-up-intro, content/Leasing/L1/Agent/11-250/leasing-time. Sub-niche: Third-party PM, Owner-operator, Multifamily, Single Family. L4 rows carry persona Owner (the system's L4 token) and no function segment, so they match C-suite on every team.

### 2026-10-05 · Allocation per persona lives on the Campaigns tab (Luka)

- **Column `Share %`** (after `persona`): each campaign row's share of its level's people. Set from Luka's 30 Sept plan: L4 sales 50, mentorship 20, podcast 20, content 10; L3 slow-listing 90, podcast 10; L2 slow-listing 70, content 30; L1 follow-up-intro 70, content 30. When a level gains variants (audit, hiring, intro), the level's sales share is divided across those rows.
- **Not yet read by any tool.** The planner still picks lanes in a fixed order and keeps earlier lane tags (why the 10-02 what-if came out podcast 18 / mentorship 9 / sales 5 at L4). Building the allocation into the planner, and what the planner sheet's per-lane numbers mean once it exists (proposed: the sheet gives the daily total per channel, the shares split it), wait for Luka's word.

### 2026-10-05 · Contact data only for people going live (Luka)

- **Rule.** Finding people and finding their contact data are separate steps with separate costs. Everyone found is written to Attio without an email lookup; emails are found and verified only for the people the planner picks to go live in a batch.
- **Why.** Contact data is the per-person cost that scales with everyone found; most people found are never sequenced in a given cycle.
- **Consequence for the build (not started).** Today the finder looks up emails for every kept candidate before planning, and the planner refuses picks without a verified email (`fill:no_email`, `fill:not_verified`). The reorder is: find people → Attio (no email) → plan picks → email lookup + verify for picks only → a pick whose lookup fails is replaced from the same account and level.

### 2026-10-05 · Operations heads join the head-of-department persona (Luka)

- **COO is C-suite** (already so). **VP / SVP / Director / Head of Operations and their variants are the head-of-department persona (L3)**, alongside the head of leasing, because operations at these firms covers property management, field operations and leasing. Read as: VP, Director or Head of Operations (general operations titles only, regional variants included), plus heads of leasing. Heads of property management are NOT included (Luka, same day). Not included: heads of other departments (finance, accounting, development, acquisitions, construction, HR, legal, marketing, technology), L2 operations or property managers, maintenance.
- **Consequence not yet applied:** the two L3 campaign rows (slow-listing sales, podcast) carry Department "Leasing", so the planner routes only leasing heads to them; operations heads need those rows to accept Operations too (tab value and planner support for more than one department per row).

### 2026-10-05 · Process upgrade build: Luka's answers (go)

- **One person per level per account per cycle.** When the account can be swept again (7-day reply window + 14-day cooldown), the next-best not-yet-contacted person at each level is sequenced. People are found once per account and banked in Attio; a later cycle only pays for the picked people's contact data.
- **Daily total per channel** is the month tab's `Total` (email) and `LinkedIn total` rows; the Share % column splits it by persona.
- **Approved:** create-only Attio fields for the build (person `persona`, person `found_via`, company `people_found_at`), a proof run on a fresh 25 accounts (people written to Attio without emails, emails only for picks, dispatch dry), about $7 of vendor spend.
- **Deferred:** public-records sources (BBB, state licenses).
- **Build:** dynamic workflows, Opus 5.5 for every agent in the swarm.

### 2026-10-05 · Best-first order confirmed (Luka)

- **C-suite:** owners, founders, CEO and president first, then COO, then managing partners, principals and designated brokers, then CFO, then every other chief (`tools/finder/personas.json`).
- **One L3 slot per account:** the head of leasing goes before the head of operations.

### 2026-10-05 · Accounts with nobody found are marked in Attio (Luka)

- **Ask:** "i want it marked on attio so that next time it doesn't waste time going over these again."
- **Mark:** company field `people_found` (number), written by the ingest stamp from the finder's count. 0 = nobody found; the planner stops the account `accounts:nobody_found` before anything else. Clear `people_found` and `people_found_at` to search it again.
- **Proof run:** 6 of 50 came back empty. 3 were bad account data, fixed and re-searched ($0.17 + ~$0.06): Artisan Properties had another firm's LinkedIn page (now `artisan-properties`), Archway Communities was named "Mosaic Campus Apartments" in Attio, CCL Management had CCI Management's (Maryland) LinkedIn page (cleared; its staff are on `/contact-us/`). 8 people banked. 3 are genuinely empty and marked 0: Excel Residential, Alliance Management, Bokari.
- **Team-page paths:** `/meet-our-team`, `/meet-the-team`, `/staff`, `/our-staff`, `/contact-us`, `/contact` added (free fetches).

### 2026-10-05 · Accounts whose identity can't be confirmed are binned (Luka)

- **Rule:** "if couldn't be confirmed automatically just bin them. mark them as uncontactable so we dont run the account again."
- **Mark:** `companies.icp_status = Unreachable` (an existing option). The finder stops such an account before any paid search; the bank writes the mark; the planner never picks it.
- **Cost of the rule on the 50 proof accounts:** 5 binned (10%), including robbinspropertyllc.com (31 people found; its site blocks our fetcher) and aglivingapts.com (name right, but the automatic check can't confirm a 2-letter brand). Picks fall from 96 to 88. Reversible by setting `icp_status` back to In ICP.

### 2026-10-05 · Three listing categories decide the sales email (Luka, via gtm-hub-5d)

- **Rule (Luka's words, relayed by the copy session gtm-hub-5d):** "then we have 3 categories, listing with days, listing no days, and no listing (that can be other campaigns with no perosnalization like content for example etc."
- **Category 1, listing with days:** slow-listing copy ("<listing> has been on the market <days> days"). Needs `listing_name` + `listing_days`.
- **Category 2, listing without days** (apartment communities; per-address firms where no source gives days): the same campaign idea, naming a listing without the days. Needs `listing_name` only.
- **Category 3, no public listing:** no slow-listing email; the account's people go to campaigns with no personalization (content, for example).
- **Who does the research:** "claude does all the research throughout the entire process. not me, not a VA. i just approve the personalization and copy for each personalized email." The listing step is a Claude research agent; Luka approves each personalized email (the approval step is not designed yet).
- **50 proof accounts (gtm-hub-5d's run, `context/research/listing-dom-test-2026-10-05.md`):** category 1 = 15 (up to 6 more pending an alternative-source test), category 2 = 22, category 3 = 6. Method: the Rentwell audit's (firm's own listing feed, then the address on Zillow, days from the latest "Listed for rent" row, not the days-on-Zillow counter).
- **Consequence for the build (not started):** a lead missing a required variable is held, never sent with a blank, so categories 1 and 2 need separate campaign rows (one requiring `listing_name, listing_days`, one requiring `listing_name`), and the planner must route by the category the listing agent writes per pick. Variables travel per pick straight to Smartlead (proposed, awaiting Luka's "go, no Attio").

### 2026-10-05 · Allocation and dispatch depend on per-account research (Luka, via gtm-hub-5d)

- **Luka:** "i dont care about the flowchart. i just want you to keep in mind the entire process. cause this does seem like new added requirements of campaign allocation / dispatch based on research data. and its variable right"
- **New requirement:** which campaign a person goes to, and what their email says, now depends on research done per account (listing category, listing name, days on market, the account's L3 first name). Those results vary by account and over time: an account's category can change between cycles, and listing facts go stale within about 48 hours.
- **Consequences for the build (not started; contract from gtm-hub-5d after Luka answers whether Share % applies across a whole fallback chain):**
  - Research runs per account per cycle, after people are found and before allocation, and is never reused across cycles.
  - Results travel per batch (a facts file), not as Attio fields; per-pick variables reach Smartlead as custom variables at push.
  - Campaign rows declare the facts they need and a fallback row; allocation routes each person by their account's facts.
  - Dispatch re-checks freshness: listing facts older than ~48 hours at push are re-researched or the pick falls back, never sent stale.
- **Design owner:** the 6-stage model proposed by gtm-hub-5d (one design for both sessions); this session builds the planner / allocation / dispatch side from its contract.

### 2026-10-05 · Personalized emails are approved in an Attio view (Luka, via gtm-hub-5d)

- **Decision (Luka, asked by gtm-hub-5d):** each personalized pick is rendered (subject + step-1 body with its variables filled) and written to review-only person fields, `review_email` (text) and `review_status` (draft / approved / rejected), shown in a "To approve" Attio view. Dispatch pushes a personalized pick only when it is approved; a rejected one is held and its account re-researched next run.
- **The send never uses the review text.** Smartlead gets the batch variables (R4); the review fields are for Luka's eyes only. A wrong listing fact is a reject.
- **Hooks keep today's flow** (inline edit + approval on the person).
- **Spec:** R7 in `context/process/16-research-driven-allocation.md`; built by the loop session (gtm-hub-b3) with R2–R4.

### 2026-10-05 · Send-time variables live on the person as one `send_vars` field (Luka, via gtm-hub-5d)

- **Luka:** "i believe the writing agent should send the variables to attio and the dispatch just dispatches all together... i dont want additional fields in attio for every variable we use in smartlead." Then, on the design below: "Yes, build it".
- **Design:** exactly two new people fields, ever. `send_vars` (text): a JSON object of every Smartlead variable for the person's next email, plus `_found_at` (earliest research `found_at`, for the 48 h expiry) and `_campaign` (the campaign row it was written for). `review_email` (text): the rendered subject + step-1 body, for Luka to read. A new variable needs no new field.
- **Writer:** the render step (`tools.ingest.review render`) writes `send_vars`, `review_email`, and `hook_status = draft` whenever the rendered text differs from the stored `review_email`.
- **Approval:** `hook_status` stays the one switch; approved means approved for this exact text.
- **Dispatch:** expands `send_vars` into Smartlead `custom_variables` (they win over `flatten()`; `_` keys never sent); `required_for` counts its keys; holds `push:fact_expired` when now >= `_found_at` + 48 h; ignores `send_vars` whose `_campaign` is not the person's routed campaign (held `push:review_pending`); pushes a personalized pick only when `hook_status` is approved AND its own render equals `review_email`.
- **Supersedes** routing.json `person_vars` / `person_vars_expire` (R4) and the separate `review_status` field (R7 draft). The planner still reads the facts file for the chain walk and carries `vars` on each pick, which the render step writes into `send_vars`.

### 2026-10-05 · Only sales campaigns have 3 emails (Luka, via the copy session)

- **Luka:** "reduce all campaings that are not sales, to only 2 emails. only sales emails have 3."
- **Sequences:** podcast, mentorship and content = 2 steps (day 0, day 3; delays after-semantics `[3, 0]`). Sales = 3 steps (day 0, 3, 8; `[3, 5, 0]`). Step 3 is removed from the non-sales campaigns in the outline doc.
- **Code:** nothing assumes 3. `copy_doc.py` takes each campaign's steps and its "delays per step" row from the copy itself and refuses a mismatch, and `preflight.delays_ok` only requires the last delay to be 0.
- **Open:** the new campaigns' copy lives in the Google outline doc (`1cQst9w0NA9_nZivfpUB8DO2o8rkjA6Wu88NOu8zivzE`), while `campaign_reconcile` builds Smartlead sequences from the markdown copy doc that `copy_doc.py` parses. The new copy has to reach that format (with a "delays per step" row per campaign) before reconcile can create the 11 campaigns.
- **As built (2026-10-05, workflow `wf_ff340898-466`):** `send_vars` carries `_expires_at` (the earliest research `expires_at`, i.e. `found_at` + 2 days at 00:00 UTC) instead of `_found_at` + 48 h; dispatch holds `push:fact_expired` at now >= `_expires_at`. An approval stands until `send_vars` expire as long as dispatch would still send exactly the approved text (re-research of a listing that only ages its days count does not reset an unexpired approval). An account with no unexpired `listing_category` (never researched, research failed, facts expired) keeps its pick on the chain head, flagged `fill:facts_pending`, and dispatch holds it for the missing variables; only a researched `none` falls back to content. The L3 name never names a head marked do-not-contact or whose email came back Invalid.

### 2026-10-05 · The L3 name fallback is "whoever runs leasing" (Luka, via gtm-hub-5d)

- **Luka:** "whoever runs leasing" replaces "someone on your team". Step 3 of C-suite sales reads "Would you loop in whoever runs leasing, or is this one for you?" when the account has no named head of leasing or operations (15 of 19 C-suite sales picks in the 50-account preview).
- **Code:** `tools/planner/models.py` `L3_FALLBACK_NAME`.

### 2026-10-06 · Every batch report ends with two tables (Luka, via gtm-hub-5d)

- **Luka:** "whenever we run the batches i want an update in tables like this at the end."
- **Table 1, Group | Accounts:** 1 · Listing with days / 2 · Listing, no days / 3 · No listing of their own (goes to content), plus "Not researched" when a plan needed listing facts that no research answered.
- **Table 2:** a bold line "Plan: N people across M accounts", then Campaign | People for every Live and Planning row in Campaigns-tab order (C-suite sales split with days / no days, then podcast, mentorship, content, L3, L2, L1), zero rows included.
- **Where:** the daily Slack summary (`tools/planner/summary.py`, `listing_groups` / `plan_table`) and every batch report written in chat.
- **Share check (Luka, 2026-10-06: "please tell me for the people if that fits the share per campaign"):** the campaign table carries Target share | Allotted (the allocator's quota) | Final (where the fallback walk landed people) | Final % of level, grouped by level, then one line per gap: rounding of a small level (a row 5+ points off its share), a chain fallback (the head's share covers its whole chain), or people no row fit (`fill:no_row_fits`). `tools/planner/summary.py` `share_check`, from each batch's final plan's `report.allocation`.

### 2026-10-06 · Mailbox signature required only when the copy uses one (Luka-delegated, via gtm-hub-5d and the copy session)

- **Under Luka's e2e go** ("anything you need to do on attio/smartlead"), agreed by gtm-hub-5d and the copy session; reversible by Luka.
- **Rule:** the pool's `pool:no_signature` check applies only when a Live or Planning row's copy carried a signature token (`copy_doc.CampaignSpec.signature_stripped`). None of the 11 October campaigns do: every body ends "Best,\nLuka" and all 143 mailboxes send as "Luka Eric", so a mailbox signature would print the sign-off twice. A row whose copy section is missing or unreadable keeps the rule on.
- **Code:** `fleet.smartlead_pool(require_signature=)`, `instantly_setup.copy_needs_signature`, `instantly_setup --copy-doc PATH` (default `copy_doc.COPY_DOC`).
- **Effect:** the 63 Google mailboxes past warm-up can join the pool; the 80 Microsoft mailboxes stay out until their warm-up completes (~2026-10-09).

### 2026-10-06 · Out-of-ICP accounts are never picked (under Luka's e2e go; reversible)

- **Rule:** the planner stops any account whose `companies.icp_status` starts with "Out" (Out - Commercial, Out - HOA, Out - Not PM, Out - STR, Out - Size) as `accounts:out_of_icp`, the same way it stops Unreachable ones.
- **Marked today from listing research** (batch 1, the 09-15 cohort): York Properties and DLC Management → Out - Commercial; Newport Pacific (mobile-home parks) and Carrfour Supportive Housing (subsidized waitlist) → Out - Not PM; The Building Group (HOA manager) → Out - HOA. Agreed with gtm-hub-5d so their C-suite never get the content email, which skips the Attio review. Reverse by setting `icp_status` back.

### 2026-10-06 · Batches are In ICP only, 25 qualified accounts each (Luka, via gtm-hub-5d)

- **Luka:** "when doing the batches it must be in-icp only. so the premise should start with 25 qualified accounts per batch." And: "icp also means not long term rental."
- **Rule:** the planner selects only accounts whose `companies.icp_status` is exactly "In ICP". Blank, Unclassified, Borderline, Unreachable and every "Out - ..." are never selected (`accounts:not_in_icp` / `accounts:out_of_icp` / `accounts:unreachable`, before the ranking).
- **Scope (Luka chose "next batch onward"):** the three e2e batches are not topped up; batch 4 onward starts from 25 In ICP accounts. gtm-hub-5d is classifying batch 1's blank-status accounts with picks and will name any picks to pull before dispatch.

### 2026-10-08 · Fast reply: one Slack thread per lead, answer within 5 minutes (Luka)

- **Why:** the first 8 replies (10-06/07) all landed 01:30–03:00 Dubai, because batches pushed ~17:30 ET. The Slack alert fires ~45 s after a reply; the gap is that only Luka answers. Clint Thomas (mentorship, "try back next week") waited 19 h; Greg Paielli (podcast, "Sure, sounds interesting.") was unanswered at 10-08 morning.
- **Luka:** "i want all lead communication to be followed inside the slack thread. so if they respond, we get an alert. then within 5 minutes they get a reply from us (it shows as a reply to that original messgae in slack) with its contents."
- **Hybrid (Luka chose):** a clear yes gets the lane's fixed next step auto-sent; questions, objections and anything off-script are drafted into the thread for a one-tap Send.
- **Send timing stays as is** (Luka chose "keep current timing" over moving sends to US morning).
- **The responder is a separate process, not Claude Code (Luka):** Opus 5.5 called via API, OpenRouter acceptable ("easier to swap the models later. but via api is mandatory") → `anthropic/claude-opus-5.5`, $4/$20 per MTok, ~$0.22 a reply. It reads a context pack every call: Nairon + offer, Luka, GTM strategy, the lead's Attio record, every email in the thread so far, and the lane's playbook.
- **Design:** `context/flowcharts.html` tab 11.
- **Status (2026-10-08):** built and on dev (`tools/ingest/reply_agent.py`, `gtm-reply-agent-dev`; `tools/ingest/docs/fast-reply.md` "Fast reply (2026-10-08)"). Prod rollout prepared in `deploy/deploy.sh`, not run, waiting on Luka's go (`tools/ingest/docs/fast-reply.md` "Fast reply — prod rollout").
- **Questions open a thread, draft only (Luka, 2026-10-08):** a reply Jev reads as a question (E2E: "What does it cost after the 30 days, and does it plug into AppFolio?") opens the Slack thread, titled "Question from a lead", with an Opus draft and a Send button, never an auto-send. Luka: "keep as draft and after many positive replies we'll retrain the system on how to answer questions/objections etc." Drafts are kept in S3 (`reply-drafts/`) and the final sent text stays in Smartlead's message history, which is the retraining set.
- **Minimum 3 minutes before an auto-reply goes out (Luka, 2026-10-08):** after the dev E2E showed a 34-second reply, Luka: "lets not do 34 seconds. we need to wait minimum 3 mins." Auto-sends are scheduled at their reply time + 180 s, never sooner than 30 s from now, and posted in the thread as "Scheduled" (Smartlead's queue adds ~0–90 s), so they land 3–4.5 min after the lead's reply.
- **Offer 2–3 real calendar slots (Luka, 2026-10-08):** "are you able to systematically get 2-3 slots from my calendar? here is my actual calendar: https://cal.com/team/nairon-ai/nairon-demo-call". Cal.com's public v2 slots API (no key) feeds up to 3 open times on different days into the prompt (nothing sooner than 20 h out, one per day, 10am ET or later preferred); the model must offer exactly those plus the link, and any other clock time forces a draft. A lead accepting a specific time drafts for Luka to book; automatic booking needs a Cal.com API key and is not built.

### 2026-10-08 · Referral follow-up: separate referral campaigns, AI rewrite of the original email (Luka)

- **Why:** 4 of the first 8 real replies were auto-replies naming who replaced the contact (e.g. PMC's leasing contact Alexandra Haughey), and nobody followed them up.
- **Luka:** "i dont want refarral openner to skew the numbers for campaigns. so i would have 4 referral campaigns (split by level) and then all angles/approaches together with an ai that rewrites the email that went out to x but now with a referral going to y."
- **Shape:** 4 Smartlead campaigns `referral/Leasing/L1…L4`, with every lane mixed in. Each email is Opus 5.5 rewriting the exact email X got, for Y, naming X once. Body and subject travel as per-lead custom fields. Y's level comes from their real title.
- **Approval (Luka chose):** a Slack card per referral with [Approve & queue]. No referral email goes out unapproved.
- **Sequence (Luka chose):** 1 rewritten email + 1 short AI bump ~4 days later, both approved together on the card.
- **Acts only on** a named person at the same company. Skips generic inboxes and out-of-office stand-ins whose person is coming back.

### 2026-10-08 · Availability block format + booking via Cal.com (Luka)

- **Format (Luka):** "line breaks makes it easier to read. also give a range of slots that are similar to the cal.com availability. and then be more hospitable at the end". Code renders the block, never the model. It opens "Would any of these times work for you?", lists 2–3 days of merged Cal.com ranges one per line ("Mon Oct 12, 8:30-10am or 11:30am-3pm ET"), then "If not, grab any time here: <link>", then "Or if you'd rather send me your calendar link, I'm happy to book whenever works best for you."
- **Booking (Luka):** "if a lead suggests a time ... you can literally book the meeting via cal.com via api". Also: "its not ambigouis if we suggested thursday 2pm ET earlier and they said yes". The Cal.com v2 booking endpoint is public.
  - **Auto-books:** a time inside an offered range, or a new time stated with a time zone, provided it's still free.
  - **Asks for the time:** they pick an offered day but give no time.
  - **Draft with [Book it]:** a new time with no time zone.
  - **Draft for Luka:** they send their own calendar link.
  - **Status:** built behind `REPLY_AUTOBOOK` (off) until one live test booking on Luka's calendar passes, which needs his OK.
- **One calendar per lane (Luka, 2026-10-08):** podcast → https://cal.com/luka-eric-vuqogn/podcast-guest-call (20 min) · mentorship → https://cal.com/luka-eric-vuqogn/mentor-call (30 min) · content → https://cal.com/luka-eric-vuqogn/content-advice-call (20 min) · sales → https://cal.com/team/nairon-ai/nairon-demo-call (30 min). All four return live slots from the public v2 `/slots` API. The content lane now has a fixed next step (the content-advice call).
- **Live booking test passed (2026-10-08, with Luka's OK):** a public POST /v2/bookings with no key booked podcast-guest-call Wed Oct 14 9:00–9:20 ET (201, status accepted, Cal Video link). The attendee received Cal's confirmation with an .ics file. The slot dropped out of /v2/slots after about a minute of cache lag. The booking was cancelled through the public POST /v2/bookings/{uid}/cancel (200, cancelled). Booking code must re-fetch slots right before booking, and treat anything except "accepted" as "slot taken".
- **Referrals only from sales campaigns (Luka, 2026-10-08):** "it doesnt make sense to use referral for podcast and mentorship campaigns. cause they are personal". A replacement named in a podcast or mentorship auto-reply is only noted in the sheet; no card and no email. Allowed lanes live in config (`REFERRAL_LANES`, default `sales`). Content lane: pending Luka.
- **Content lane excluded from referrals too (Luka, 2026-10-08):** "yes exclude please". Referrals are sales-only.
- **Write reply categories back to Smartlead (2026-10-08):** Luka wants unique positive replies, not raw replies ("doesnt really make sense to have moved jobs auto reply count as reply in smartlead"). Smartlead's raw reply_count can't be changed, but its positive stats come from lead categories that nobody set (the podcast L4 campaign showed interested 0 although Greg said yes). The agent writes the category for every reply: yes/later → Interested · time/booking → Meeting Request · question → Information Request · OOO → Out Of Office · left/wrong person → Wrong Person · no → Not Interested. Never Do Not Contact automatically. The LEAD_CATEGORY_UPDATED echo must not re-alert. A backfill of the 8 existing replies' categories is prepared for the final push.
- **Referral opener copy (Luka, 2026-10-08):** "dont mention auto-reply. it should be Jordan, Dana last name suggested i reach out to you...". Rewrites open "<Y>, <X full name> suggested I reach out to you", and never mention the auto-reply, out of office, or X leaving. A text guard enforces it. A dev test confirmed the referral email renders cleanly in the inbox.
- **Prod go-live (Luka "push", 2026-10-08 ~13:53 UTC):**
  - **Live in prod:** fast reply, auto-booking on, categories on, referrals for sales only.
  - **Also done:** prod campaigns `referral/Leasing/L1–L4` created (4104577/4104579/4104580/4104581); the Slack Interactivity URL moved to prod; `fleet_credentials.csv` and `runs/` dropped from the prod zip; categories backfilled on the 8 Oct 6–7 replies.
  - **Tour video URL:** not yet given, so sales video requests stay drafts.
  - **Empty replies** (Naresha Wallace: blank Outlook body 7 s after our send) are now treated as auto-replies, with no alert.
  - **PMC referral card (fixed 14:02 UTC):** it first failed with Slack `invalid_blocks`; the four level buttons shared one action_id. Fixed, every block is now validated, and a plain-card fallback exists. The two cards (Alexandra Haughey for leasing, Shareve Davis for everything else) are posted in #alerts.
  - **Greg Paielli:** a draft-only replay posted his podcast reply in #alerts for Luka's Send (`reply_agent replay --draft-only`).
- **Referred people get real research and an Attio record (Luka "go ahead", 2026-10-08):** the PMC cards showed "title unknown" because a referral got a single Exa search, and referred people weren't saved in Attio, so their replies would have been dropped as unknown_person.
  - **Lookup:** the people-finder's LinkedIn lookup for that one named person (fallback: Exa, then level buttons).
  - **On Approve:** Y is saved in Attio through the batch save code, linked to X's company with a "referred by" note, plus a campaign enrollment. REFERRAL_ATTIO_WRITES is on in prod.
  - **Safety net:** a reply in a referral campaign from an unknown person still goes to the reply agent.
  - **Hold:** Luka holds Approve on Alexandra Haughey until this ships.
- **Podcast: intro call first, never "no prep" (Luka, 2026-10-08):** "we dont want to schedule the podcast booking straight we want to scheudle a call to get to know each other and if it clicks then we schedule a podcast call seperately. can also be a quick phone call if they prefer ... i dont want to say no prep. we do want to prep ... give them an off ramp ... needs to be a mutual fit." The reply-agent playbook, Luka's bio, the voice example and the strategy table were updated, and `text_guards` blocks "no prep". Greg Paielli's draft was regenerated under the new rule; the old draft was deleted. Open: the live podcast campaign copy itself still says "25 minutes on zoom, no prep" (copy session's file).
- **Objection handling, follow-up dates, Microsoft reply check (Luka, 2026-10-08):** Luka: "where are we with neutral/light objections/not interested handling? i think we can turn those into conversations. at least 25% of the time?" Chosen builds:
  - **Objections:** a hard no (remove me, stop, hostile) stays quiet. A soft no or an objection with a reason gets one curious, off-ramped reply, drafted only, in a compact 🟡 thread. The sheet tracks the re-engagement rate toward the 25% goal.
  - **Follow-up dates:** a promised "I'll reach back out on <date>" gets a drafted follow-up in the lead's thread on that date.
  - **Microsoft reply check:** our own 2-minute check on the Microsoft sender inboxes, because Smartlead polls them only every 30–60 min. Research first.
  - **Not chosen this round:** the landing-page facts update and the crash alarm.
  - **Also:** the agent stops writing the Smartlead Out Of Office category so it can't clash with the auto-reactivation turned on in 60d6cf9.
- **CC on every reply (Luka, 2026-10-08):** "be sure that EACH reply CCs my main email luka@naironai.com i need this in my main inbox. ALL replies!" Every reply-email-thread call carries `cc` = REPLY_CC (prod luka@naironai.com). A hand test confirmed the CC is delivered. Live in prod.
- **Objections and follow-ups live in prod (2026-10-08 ~15:46 UTC):** John (HiFi PM) got a soft-no draft through the objection replay. Clint Thomas has a follow-up registered for 2026-10-13. The daily follow-up rule runs weekdays at 13:00 UTC.
- **Microsoft early-reply check, option (b) chosen by Luka:** hand test passed. With only `email_stats_id` + `email_body` (no reply ids), Smartlead's reply-email-thread accepted a reply before Smartlead had detected the lead's reply, and delivered it in the same Gmail thread with the CC. Being built.
- **Website "voice demo call" 11:18 ET was internal (2026-10-08):** a scripted VSL recording harness (website-v2 `video/vsl-voice-agent`) whose fake visitor was "Jordan Reyes / jordan@example.com". There is no lead to follow up.

### 2026-10-08 · LinkedIn copy approved; the note test is two campaigns per lane and seat (Luka)

- **Copy (Luka, 2026-10-08):** "other than that its live". All 12 sections of `context/strategy/linkedin-copy-2026-10.md` are approved; it is now `copy_doc.LINKEDIN_COPY_DOC`. `linkedin-sequences-2026-09-16.md` is history. Sales joined the hook lanes (`render_linkedin.HOOK_LANES`), because its message 1 opens with the hook too.
- **Note test (Luka):** a 50/50 test of connection requests with a note vs without.
  - **Built as:** two Campaigns-tab rows and two engine campaigns per lane per seat. That makes 12 rows, Status Planning, with equal Share % inside each note / no-note pair.
  - **Not a request variant:** `copy_doc` refuses a variant on a blank request.
  - **One person, one request:** each pick gets one row, the engine refuses a second order for the same person, and both variants count as one use case per lane.
  - **Where:** `tools/planner/docs/channel-split.md`, "The 50/50 note test" (moved out of `tools/planner/CLAUDE.md` 2026-10-10).
- **Open for Luka:**
  - The lane weights. Proposed: sales 9, podcast 8, mentorship 8 per row.
  - Below 12 people of one persona a day, rows fill in tab order (sales first).
  - Both seats must be on a paid LinkedIn plan before the `/note` rows go Live (PRD D1). A free account sends about 5 notes a month.

### 2026-10-08 · The two LinkedIn seats: per-seat proxy country, Mahan's main is the old throwaway account (Luka)

- **luka-main** = Unipile `yq3k0xr5T3a58bCuEX6T1Q` (lukaeric, Premium). Its proxy is **GB** because Luka is in the UK for now; GB is correct.
- **mahan-main** = Unipile `k199MovCTDSyNl5P-wajbQ` (mahan-javaheri-b70430173). The engine had it as `mahan-throwaway`, but it is Mahan's MAIN account. **Keep its France proxy.** Free LinkedIn for now; Mahan gets Premium later, and his `/note` rows must not run until then.
- **Do not connect a new Mahan account.** The new link must not be used.
- **Built (tools/linkedin, 2026-10-08):**
  - The proxy country is a per-seat setting (`expectedProxyCountry`), set at registration and changed with `control:setSeatProxyCountry`. The hourly check pauses a seat and pages its owner when the proxy leaves that seat's own country, and resumes it when it is back.
  - `mahan-main` took over the `mahan-throwaway` record in place (one seat record per Unipile account).
  - A `note` campaign's order on a seat without Premium is refused `sequence:note_needs_premium`.
  - Both seats registered with 0 invites a day; the planner's `LinkedIn total` stays 0 until Luka sets it. The 12 engine campaigns exist as drafts; every tab row stays Planning. dryRun stays on.
## 2026-10-08 — Soft no replies: one small ask, not "talk then" (Luka: "this is too passive. we only get one shot")
- Research: `context/research/reports/Soft objection reply playbook.md` (Exa; Braun, 30MPC, Bay, Allred, Berman, Voss, Gong).
- Sales objection drafts now: thanks, ONE small ask (menu question / nights-and-weekends-only test drive / offer the video / timing check), an easy out, at most 60 words. Never a meeting ask, never the first email's hook or proof again.
- `context/reply-agent/playbooks/sales.md` Objections section rewritten; `luka.md` "a not now gets talk then" replaced; `OBJECTION_INSTRUCTIONS` and the off-ramp guard updated.
- Still draft-only (Luka sends). Not built, his call: 2-4 h hold on soft-no replies, firm-wide removal across lanes on a hard no, rotating replies to measure which books.
- 2026-10-09 amendment (Luka, on John's draft: "i dont like that answer... he isnt interested right now, so its a wrong time"): a timing no is taken at its word. No smaller trial, no offer. Frank and direct ("I'd be a lousy salesman if I didn't ask though"), ask what the next six months look like / is Q1 better, and whether they're happy with how many inquiries turn into booked tours; "No worries either way." John redrafted (draft 8811ac4c). Every soft-no reply ends "Either way, I'll stop emailing." so it reads as the last email (Luka 10-09); John redrafted again (6a09aee6).

## 2026-10-09 — Chase system for replied leads (Luka)
- Attio lists Luka created: `replied_leads` (aa60b0e1…) = every human reply; `interested_leads` (52472da9…) = positive (yes / later / question).
- Tracked per lead: last message from them (date + preview, their words only), their intent, lane/campaign, touch (0 = just replied, 1-4 = our unanswered follow-ups), next step + due date, chase status, Slack thread.
- Cadence: we answer, then up to 4 follow-ups if they go quiet, 2 / 5 / 10 / 20 days after our last email. Any reply from them resets to touch 0. "Contact me later": touch 1 on their date, then the cadence. Booked (Cal.com) stops the chase. Soft no: our one reply is the last email, no chase. Hard no: stopped.
- Every touch is a DRAFT for Luka's Send (🟠 in Slack); each touch brings a new asset; touch 4 ends "Either way, I'll stop emailing."
- Offer facts (Luka): live 48 hours after yes, about an hour of their time; day 31 it switches off on its own and only continues if they agree.
- 2026-10-09 (Luka): replies may state the price: free 30 days, switches off on day 31, continues only if they agree, then $2.99 per lead. No website correction (the site's "under an hour" stays). Pending drafts: a morning digest of every waiting draft, drafts stay in their threads. Alison Sowers ("Stop", Keener Management) unsubscribed in Smartlead (all campaigns) and do_not_contact in Attio, by hand at Luka's go; DNC stays manual.
- 2026-10-09 (Luka: "the stop/unsubscribe to be systematic"): supersedes "never automate DNC" for explicit opt-outs only. When a reply asks us to stop (stop / unsubscribe / remove me / don't email / take me off), and BOTH the model (opt_out) and a keyword check agree: Smartlead global unsubscribe (irreversible), Attio do_not_contact = true, out of the Campaign queue and every chase, the sheet row says so. Only one of the two agrees: a hard no (below). A plain "not interested" is a hard no (closed, never chased), not an unsubscribe.
- 2026-10-09 (Luka: "i dont want unsubscribe alerts in slack"): no Slack post or reaction for any opt-out (the ⚪ "Unsubscribed" note is gone). Only one of the two agrees: no card, a hard no instead (quiet, never answered or chased, category 3, NOT unsubscribed; sheet Type "hard no", Notes "possible opt-out (<which check>), not unsubscribed"; Attio list Closed - said no). The Unsubscribe? card is never posted; its buttons still work on an old one. A stop request written by someone other than the lead (a colleague, a cc) is the same quiet hard no: the lead is NOT unsubscribed; Notes "possible opt-out (written by <address>, not the lead), not unsubscribed".
- 2026-10-10 (Luka: "turn it on", deliverability 2026-10-09 decision 6): Smartlead's AI categorises out-of-office replies on the 15 production campaigns and every new one (`ai_categorisation_options` = [Out Of Office], set 2026-10-10, read back, statuses unchanged: 12 ACTIVE, 3 DRAFTED). The OOO keys stay `ignoreOOOasReply=false, autoCategorizeOOO=false, autoReactivateOOO=true`: Smartlead refuses autoCategorizeOOO and autoReactivateOOO together (400 "mutually exclusive"), and autoReactivateOOO only restarts a lead whose reply is categorised Out Of Office (17 OOO replies on 10-08/09 ended COMPLETED, uncategorised; on dev 4103565 an OOO reply read category 6 and the lead stayed INPROGRESS). Our category writes never overwrite Smartlead's Out Of Office; its LEAD_CATEGORY_UPDATED echo is ignored.
- 2026-10-10 (Luka): all HOA leads cancelled. LinkedIn: Comsource (Gianmarco) order cancelled. Email: 5 HOA-led leads paused in Smartlead (Gary Simon/Comsource, Marek Kovac/TPW, Rodney Scott/Scott Mgmt, Lawrence Wodarski/Incline PM, Thomas Wilkerson/Circle Point) and their companies set icp_status "Out - HOA". Jeanne Stosser and Jeremy (KC) LinkedIn openers redone on business-only sources, approved by Luka, re-ordered (old orders cancelled). Same message 2 to colleagues, recipient timezones, business-day delays: fine as is. Research write-back fix (listing research writes Out types to Attio): not decided.
- 2026-10-12 (Luka: "update the followups to be for other days please, prioritize new leads"): new leads go before due follow-ups. Smartlead's "Prioritise sending pattern" (`follow_up_percentage`, the share of a day's sends given to follow-ups; 100 = Smartlead's default, every due follow-up first) set 100 → 30 on the 15 production campaigns (12 ACTIVE, 3 DRAFTED), each read back: statuses and every other field unchanged; dev-* left at 100. 30 is the common 70/30 practitioner split; follow-ups that don't fit roll to later days. Code default `smartlead.FOLLOW_UP_PERCENTAGE` (campaign_reconcile and referral configs), reconcile dry run 11/11 unchanged. Why now: 601 step-2 follow-ups were due against 630 sends/day (deliverability 2026-10-12, finding 5.1). Not proven yet: whether Smartlead hands unused new-lead room back to follow-ups on days with few new leads; read the next weekly report's step-2 counts.
- 2026-10-12 (Luka: "we can move all dns management over to cloudflare", "preferably via cli"): naironai.com DNS is on Cloudflare (zone `c20a7716c181321f2c3da02931802050`, nameservers carlane/langston.ns.cloudflare.com), replacing Vercel DNS (supersedes the 2026-09-17 "naironai.com DNS on Vercel" note). Every record DNS-only (grey cloud), never proxied, so Vercel keeps issuing its certificates; a new Vercel subdomain needs its record added in Cloudflare by hand. Registrar move GoDaddy → Cloudflare is pending (see loop-ledger 2026-10-12 13:35).
- 2026-10-12 (Luka: "we also need this to be classified as wrong person (but not data problem) just like company structure wrong person. should not be marked by jev as a not interested"): Jev's reply options gain `wrong_person` (still works there, not theirs to handle: another property, region or department, or "you have me confused"), separate from `left_company` (the data problem: the contact is out of date). A wrong person is a human reply, never a no and never an auto-reply: the reply agent drafts the "who handles it" ask, Smartlead category 7, Attio enrollment `interest_status = Wrong person` only (no contact_status, no outcome, account untouched). Why: Jennifer Millican's "I do not oversee those communities..." read `not_interested` 0.61 and wrote `Replied - negative` / `Not interested`. Checked live before shipping: 44 real replies, only the 2 real wrong-person ones changed. Specs: `tools/ingest/docs/webhooks.md` (Reply triage), `tools/ingest/docs/fast-reply.md` (wrong-person replies).
- 2026-10-12 (Luka: "this type of 'Hey does John run leasing? intro?' approach i want for most responses like this from l3s and l4s. it requires research and then to look very genuine"; "first looks up attio, but if not a best fit, then we move to people finder/exa research"; "needs to be llm-led, not claude code. but orchestrated through opus 5.5 agent"): the named pointer ask. A sales-lane reply from the wrong person, or from an L1/L2 (Brittany, a Leasing Specialist who read our email as a renter inquiry), gets a draft naming the L3/L4 who runs leasing there ("Does Anne Ficeli run leasing at Pure? If so, would you mind introducing us?"). The reply agent (Opus 5.5) picks from Attio's L3/L4 people at the company (never a property or community manager), else reads one Exa search; code checks a web name is written in its source. Always a draft for Luka, never auto-sent; `REPLY_POINTER=off` disables. Spec: `tools/ingest/docs/fast-reply.md` (Named pointer ask), `tools/ingest/pointer.py`.
- 2026-10-12 (Luka: "PLEASE NEVER USE THE ENTIRE COMPANIES NAME!!! THIS SHOULD BE just 'leasing at Atrium'", on the pointer draft "Would Adam Wonus be the one who runs leasing at Atrium Management Company?"): every email says the name people say ("Atrium", "Pure", "Burton Carol"), never the full company name. Enforced in code in fast reply (`reply_text.fix_company_names` on every model-written reply, objection, chase touch and referral rewrite; a full name left is a draft), and in the prompts, voice.md, the opener prompt, outreach-copy-principles.md and the human-copy / outreach-hooks skills. Same day: never comment on how fast or slow a lead replied (a dev draft thanked a lead who apologised for a late reply "for getting back to me so fast"). Spec: `tools/ingest/docs/fast-reply.md` (Short company names).
- 2026-10-12 (Luka: "i wouldn't go soo high to csuite. i'd ask an into to the head of leasing or head of operations for example. but still the copy should be 'leasing at Pure' and 'who runs leasing at Atrium'. never use full name of the company ACROSS ANY email"): the named pointer ask only ever names a head of leasing or head of operations (L3; a head of leasing first), never C-suite, an owner, partner or principal, in Attio candidates and in the web answer's code guard. Nobody qualifies: no pointer, the generic ask with the short name ("who runs leasing at Atrium?"). On the dev personas: Burton Carol offers Marcia Hayward / Joseph Kincaid (never the COO or CEO); Pure (a President and Principal Partners on file) and Atrium (a Leasing Manager on file) go to one web search, and Atrium's Partner Adam Wonus is refused. Spec: `tools/ingest/docs/fast-reply.md` (Named pointer ask).
- 2026-10-12 (Luka, on the dev Brittany draft that pitched the tour video when no head was found: "we dont want to send videos to agents l4s. we want to ask for intros to their managers etc."; read as leasing agents, L1/L2): an L1/L2 sales reply never gets the tour video (replies, soft no's, chase touches: the video is removed from the prompt) and always gets the intro ask: the head of leasing/operations by name when research finds one, else "who runs leasing at Pure? would you mind pointing me to them?". Always a draft. Spec: `tools/ingest/docs/fast-reply.md` (Named pointer ask).
- 2026-10-12 (Luka: "i would share a little bit more about us. I typically like to do that in a 5 step hamburger. intro like 3 bulletin points short. and action oriented final CTA asking them for the intro question. remember needs to be personalized to their role/level"): every fast-reply intro ask (named head, unnamed "who runs leasing at Pure?", a sales wrong person) is one intro line, three short verb-first bullets from the offer pack aimed at the sender's role and level, and the intro question last. Spec: `tools/ingest/docs/fast-reply.md` (Named pointer ask).
- 2026-10-12 (Luka, on the first 5-part drafts: "this is really bad. 2-3 lines is acceptable before. you need to lead up to it. Say something like I was emailing earlier because ... so i thought.. then the 3 lines ... a line before that as a first part of the componet sentence like At Nairon we typically help leasing teams by: - - -", then "and not to over use this in every case"): the intro is 2-3 lines that lead up to the list (thanks; why we emailed, so I thought ...), then a colon lead-in the bullets finish (-ing verbs), then the ask. His phrases are examples, never a template: `pointer.LEAD_UPS` / `LEAD_INS` give one example per lead (hash of the address) and the model rewords it.
- 2026-10-12 (Luka, on Angela Johnson's referral card: "here we need to lead with the problem. then offer our solution. just telling them a solution isnt good enough. this should be the case across the board, not only referral replies. make the copy skill file changes then change it for this lead so i can approve. also the problem should be perosna specific, not generic"): every email that offers what we do runs problem (persona-specific: L1 agent, L2 leasing manager, L3 head of leasing/ops, L4 owner/C-suite) -> solution -> ask. In human-copy rule 13, outreach-hooks, outreach-copy-principles.md rule 9, the reply agent's voice.md and sales playbook, the referral rewrite and the intro ask. New `referrals rewrite-card` rewrites a pending card in place. Live Smartlead campaign copy is unchanged until Luka approves a copy pass.
- 2026-10-12 (Luka: "kill jaazy. brittany no"): Jaazy Benzant (Dwell, "you have me confused") thread killed: the pending draft greyed in Slack with its Send removed (a later click is a no-op), chase Stopped, Attio replied_leads Closed - said no with no next step, parent ⚪ (`status_reaction` honours `killed` like `ignored` until they write again). A Jev-positive reply (Brittany) is NOT added to interested_leads: that list stays intent yes / later / question from our own read. Same day, "Last email from us" on both lists reads Smartlead's own SENT history (a hand-sent answer or the cold email counts), and a generic-inbox referral we ignore (Daisey) gets no list entry and no chase.
- 2026-10-12 (Luka: "on the followup emails lets not add the 'not a fit? ...'"): referral bumps never carry the opt-out line (code, and Angela Johnson's already-queued `ref_bump` patched in Smartlead); the first email keeps it. The live campaign copy doc still has it on 16 follow-up steps across 11 campaigns, pending Luka's go for a live copy edit.
- 2026-10-21 (Luka: "lets remove the if its not a fit line in our emails, its giving it away"): the opt-out line is off every email. Copy doc stripped (36 emails), pushed to the 11 live campaigns by `resequence` (read-back: 0 live emails carry it); referral first emails strip it in code (`referrals.without_opt_out`). The reply agent still recognises it when old emails are quoted back. Overrides 2026-10-09 "add opt out line".
- 2026-10-13 (Luka, on Clint's touch 1 and Greg's touch 2: "make sure that I put in a couple of times to book a call ... propose three days with a couple of slots, my Cal.com, and then ask them alternatively for theirs ... in these follow-ups, make sure that I drive to book a conversation"): every chase touch before the last ends on the ask for a call, then the same block a reply offers (3 days, up to 2 windows each from the lane's Cal.com calendar, the booking link, "Or if you'd rather send me your calendar link..."); Send refreshes stale times. Touch 4 stays the goodbye with no times. The academy goes in his words, by code, AFTER the times block (his follow-up the same day: "the focus ... should be the calendar pieces"): "In the meantime, just wanted to add that I make free AI content for property managers. If you find it useful, do let me know." + the link. Mentorship follow-ups ask openly (pick their brain on AI and where the industry is going, leaning on the earlier thread), not the narrow "where should a renter always get a person". A date-promised touch opens with his line "<first name>, you said to try back this week, so here I am." Clint's and Greg's pending drafts redrafted the same day. Same day: the other agents' treg bake-off is disregarded here (deploys build from a clean HEAD worktree so its uncommitted finder edits never ship).
- 2026-10-13 (Luka: "is there a way that i can edit in there? rather than have to come to you each time?" then "go, but i then want you to save these changes so we can get a feel for how i like to change content ... i need you to do the same each time i make edits (or in bulk later)"): every Slack draft carries an Edit button (modal; Vercel opens it with SLACK_BOT_TOKEN, the agent fills and saves it; Send sends the edited text). Every saved edit is kept at `prod/reply-edits/<date>/<draft>-<n>.json` (before, after, removed/added lines, lead, lane, intent); `python3 -m tools.ingest.reply_agent edits --env prod` reads them in bulk. Edits Luka asks for in chat are recorded the same way (Clint's first). Repeated edits become rules in `context/reply-agent/` only with Luka, each logged here. Same day (Luka: "is there a way we can get my headshot on all emails?"): the 63 Google sending mailboxes get his naironai.com/about headshot as their profile photo via InboxKit (square crop at gtm-ingest.vercel.app/luka-headshot.jpg); Microsoft mailboxes stay out.

## 2026-10-13 — Third LinkedIn seat: Filip (Luka)
- Luka: "we'll add Filip, our sales consultant, on for linkedin outreach too. so we'll have 3 accounts for now"; "Filip is based out of serbia".
- Seat `filip-main` (owner `filip`) joins the daily-driver roster (`seats.ts` DAILY_DRIVER_SEATS).
- Unipile account connected 2026-10-13 by hosted auth. Source OK, identifier `filip-kocanovic`.
- **Proxy:** FR, Unipile's pick at connect. Kept, because switching country right after his first engine login is the riskier move; luka-main already runs a GB proxy while Luka is in Dubai.
- **Free account (no Premium):** his `/note` campaigns are refused until a read shows Premium (same as mahan-main).
- **Timezone:** Europe/Belgrade. Sends stay inside the recipient's 9-17 and the seat's 07-23.
- **Registered at 0 invites/day.** Pending Luka: his lanes, his copy voice, and his daily number.
- Alerts name him as "Filip" (`alerts.ownerDisplay`); before this they would have read as Luka.

## 2026-10-14 — People search: one merged title search per company (Luka)
- Luka: "very well. this is approved then for future batches. i'm expecting 50% cost savings then."
- **What changes:** the finder's 5 LinkedIn searches per company (E, L, A, O, X) become ONE
  search per company, `M`. It carries 48 job titles: today's L, A and X titles, plus
  "Operations" and "Leasing", plus 8 executive spellings. It has no seniority filter and no
  exclusions, uses one company per run, and caps at 200.
- **No E backstop.** It recovered nobody in the live test.
- **Agents are no longer capped at 5 per firm at search level.** They're all banked ("bank
  everyone found"). This replaces the letter of the 10-12 L/A split: agents can't crowd out a
  leasing manager, because a single search returns everyone up to 200, and the most observed
  is 83. Luka chose the 50% version over keeping a separate agent search, which saves about 42%.
- **Not batched across companies.** Batching failed its 10-14 test (85% recall). The merged
  search with 10 companies per run had a silent drop between result pages, which a skeptic
  confirmed.
- **Evidence:** `context/research/people-search-v2-2026-10-14.md`. Live test on 20 accounts:
  L3/L4 90/90, 98% of the people at each firm, 0 new wrong attributions. Projected cost about
  $6.20 per 100 accounts, against $12.38 measured on cursor-oct14a.
- **Rollback is one line:** `persona_pulls.active` in `tools/finder/config.json`.
- **Open for Luka:** the Apify account's monthly usage limit is $199, and $144.45 was used by
  10-14 (cycle 10-06..11-05). Also, whether to stay on the Scale plan ($199/month of prepaid
  usage that lapses) or move to Starter, which depends on monthly search volume.

## 2026-10-15 — A Batches tab on the planner sheet; E rolls up from it (Luka)
- Luka: "add a tab for batches ... keep tab of everything ... the numbers in there roll up
  into the executed columns ... this is getting unmanageable ... updates on status ... dont
  overly complicate it. its just to keep a log of everything happening."
- **The tab:** "Batches", one row per batch per day sent, oldest first. Columns: date sent,
  batch, system (Claude Code / Cursor), status (Picked, Searching, Researching, In review,
  Sent, Stopped), updated, accounts, people found, picks, with email, in review, sent, the 8
  lanes (email and LinkedIn), spend, and a one-line note (holds, failures).
- **Roll-up:** every E cell of the month tabs is a SUMIFS formula over the tab, per day and
  lane. P stays Luka's and is never touched, and neither are the total rows. Nobody writes an
  E value again; `writeback.py` now only syncs and verifies.
- **Truth is Attio enrollments,** counted the same way as before. A batch's sends are the
  enrollments of the people on its frozen routing allowlist. Every day gets an "Other (not a
  batch)" row for the remainder (referrals, chase), and manual corrections are kept as
  Adjustment rows. At setup, past days get seeded Adjustment rows, so the switch to formulas
  changes no number.
- **It updates itself:** pick, bank, LinkedIn queue, approve, dispatch, and the Cursor round
  each sync it after their step (`context/process/workflows/batch/batch_log.py`). A failed
  sync never fails the step, and `daily_review` raises a red flag when E and Attio disagree.
- **Went live 2026-10-15 ~11:50** (`batch_log.py setup --seed-adjustments --apply`): 50 rows (45
  batches, 2 Other, 1 Adjustment: 10-09 Email:content -2 kept), 492 E cells across Oct/Nov/Dec
  switched to SUMIFS; `verify` 0 mismatches against Attio for 10-01..10-15. The only value that
  changed was 10-13 (E never written, blank) which now shows Attio's 159. Backup of the month
  tabs before the switch: `/private/tmp/claude-501/people-search-v2/month-tabs-backup-2026-10-15.json`
  (session-local).

## 2026-10-15 — LinkedIn Draft campaigns activated (Luka)
- Luka: "activate the linkedin campaigns".
- `li-mentorship-l4-luka-no-note`, `li-mentorship-l4-luka-note` (luka-main) and
  `li-podcast-l4-mahan-no-note` (mahan-main) went draft -> active (`engine_client.activate_campaign`,
  live=True, by luka; read back active/live). They had held the cursor-oct14a b1 LinkedIn leads
  (and older pushes into the two Drafts since 10-09). Dispatch still never activates; a new Draft
  campaign needs the same go.

## 2026-10-15 — Business-only hooks, in both batch systems (Luka, 2026-10-10)
- Luka, 2026-10-10, on the LinkedIn queue: sensitive openers (religious, family, age) get redone,
  not used. Jeanne Stosser's and Jeremy's (KC) were redone on business-only sources (entry of
  2026-10-10 above). The rule lived only in Claude memory.
- Rule: never build a hook or opener on religion, family, health or age (health added 2026-10-16, Luka: "fix all small open items"); business-only sources. The
  judge gives such a hook the verdict "rewrite" (a business source or the no-artifact form).
- Written into `.claude/skills/outreach-hooks/SKILL.md` (the one copy both systems read, now that
  the research prompts point at the repo skills, not `~/.claude/skills`), v5's `HOOK_RULES`, and
  `.cursor/agents/batch-hook-writer.md` / `batch-hook-judge.md`.

## 2026-10-15 — Cursor rounds on par with Claude Code batches; batch stages in the Batches tab (Luka)
- Luka: "make sure the cursor agents can run on par". Built in `a985907e`:
  - **Coexistence:** one round at a time across both systems, checked on the Batches tab.
    `pick.py` pushes its picks to main right away, as `round.py` does. One dispatch at a time.
  - **One source for copy rules:** the repo's `.claude/skills`, read by every prompt (never
    `~/.claude`).
  - **Cursor preflight, report and approval:**
    - The preflight reads Apify's `maxConcurrentActorJobs` and checks P before any spend.
    - The 4 hard rule-breakers are rejected in code, like the Claude side.
    - One approval parser serves both systems.
  - **Repo rules for Cursor:** `AGENTS.md`.
  - **Retiring a dead batch:** list it in `context/process/workflows/batch/archived-batches.json`
    (batch → why) and commit. The next sync drops it on every machine.
- Batch stages (`efa24c84`, Luka 2026-10-15):
  - Status reads Picking accounts / Finding people / Saving to CRM / Finding emails & research /
    Writing emails / Waiting for you / Sending / Sent.
  - Stalled means no new evidence for 3 h, and never applies while a batch waits on Luka.
    Failed is the other end state.
  - A new Progress column shows where the batch is, e.g. "12 of 25 accounts".
  - Every step on both systems syncs the tab (`batch_log.py`).

## 2026-10-15 — Prospecting dashboard live (Luka)
- Luka: "3 tabs, with prospecting being the main tab ... then money then deliverability. 3
  separate dashboards"; "leverage all the data in our batches sheet ... no direct queries or
  cloud jobs".
- Live as the first tab of the planner sheet (`tools/health/sheet_tabs.py prospecting --apply`).
  It has six cards over the hidden Daily tab, which `batch_log.py` writes.
- Since 2026-10-16 (`6fa707ac`), conversations come from Attio with the north star's own
  definition: 9, where the reply sheet gave 7.
- Money and Deliverability are not built. Plan and open questions:
  `context/process/17-gtm-health-dashboard.md`.

## 2026-10-16 — Small open items (Luka: "fix all small open items")
- Health joins the sensitive-hooks rule. Never build a hook or opener on religion, family,
  health or age (entry of 2026-10-15 above).
- 3 dead test batches archived off the Batches tab: `loop-oct10t-b1`, `cursor-oct13r-b1`,
  `cursor-oct13r3-b3` (`archived-batches.json`, `142d8494`).

## 2026-10-16 — Process optimisation means the agent process (Luka)
- Scope, as recorded in `context/research/cursor-round-analysis-2026-10-16.md`: optimisation
  covers the agent process only.
- Email capacity and the prospecting plan are Luka's. Agents don't change them under "speed up
  the batches".

## 2026-10-16 — Batch speed-up, both systems (Luka: "Go")
- Built in `2175ed94` from `context/research/parallelization-plan-2026-10-16.md`. The full record
  is `context/process/18-batch-speedup.md`: every change, its off switch and old value, and the
  live tests.
- **The rule:** run in parallel only where the vendor's documented limit leaves room. Attio and
  Smartlead get fewer calls, never more.
- **Spend guard** (`tools/finder/spend_guard.py`):
  - Apify under $10 left this cycle refuses a round.
  - Findymail without capacity only warns (Luka 2026-10-16: "as long as it works").

## 2026-10-16 — Icypeas and Enrow out of the email waterfall (Luka: "Okay go")
- `finder_order` is now Findymail, Prospeo, Anymailfinder (`tools/finder/config.json`,
  `config.py`).
- Why: 1,216 lookups over 4 rounds found 2 sendable emails, and they were the slowest rungs.
- Restore: add `"icypeas", "enrow"` back at the end of `finder_order`. Their config blocks stay.
- Cancelling their renewals is Luka's (plan Phase 0).

## 2026-10-16 — Auto-approval is not a standing rule (Luka: "not yet")
- Every round still needs Luka's approval line before dispatch, in both systems
  (`approve_drafts.py` / `round.py dispatch --approval`).
- Agents don't approve a round on his behalf.
- 2026-10-19 (Luka: "i'd expect the cal.com event booked to have logged ... very dangerous to send follow ups when meetings are booked ... i also need a list in attio similar to interested leads with conversations booked" / "leads can have multiple meetings ... attio has meetings object we can use?"): bookings are logged live from a Cal.com webhook (matched by address, link or full name), the chase stops on any booking, and Attio holds them two ways: each call is Attio's own Meeting (calendar sync), linked by us to the person and company; the person's latest booking is a row on the new Booked conversations list. Joel Worcester (booked under another address) fixed by hand the same day. Sales demo is a team event: its webhook must be added by hand in Cal.com.

## 2026-10-19 — Microsoft mailboxes join the campaigns; getnairon.com out (Luka: "i believe we now have our microsoft emails warmed up. please do everything that needs to get done to improve deliverability and assign these email addresses to smartlead")
- **Evidence first.** Free seed test 11:23 UTC: one mailbox per Microsoft domain (16) plus 4 Google controls and getnairon, each to a Google seed (lukaeric@naironteam / lukaeric@naironapp) and a Microsoft seed (luka@naironworks). 32 of 32 Microsoft first touches in Inbox (10-09: 4 of 5 in spam). Warm-up: Microsoft reputation 98-100, spam saves 0.45 % (run `tools/ingest/runs/2026-10-19-deliverability.json`).
- **Microsoft in:** `pool.platforms_allowed` = google + microsoft. Entry ramp from today: `platforms.microsoft.min_days_in_warmup` 31 (= today's warm-up day), so 2/day now, 3 from 10-22, 4 from 10-25, 5 from 10-28; each step is a `python3 -m tools.ingest.fleet limits --apply` run that day. ESP matching stays on (a preference); the hard "Microsoft only to Microsoft-hosted" rule is dropped because Microsoft now lands in Gmail inboxes too.
- **getnairon.com out of every campaign** (its 5 mailboxes at 15-20 % warm-up spam saves since 10-15, reputation 79-85, below the pool's existing 90 % gate). Warm-up stays on so it can recover; it rejoins when reputation is back above 90. Side effect: leads first written from getnairon get their follow-ups from another mailbox.
- **All 15 campaigns now hold the same 138 senders** (58 Google + 80 Microsoft); removal via `DELETE /campaigns/{id}/email-accounts` with `email_account_ids`, read back per campaign.
- **Per-mailbox gap 12 min on all 143** (10-12 decision 3): `POST /email-accounts/{id}` `time_to_wait_in_mins`; the single-account GET does not return it, the list read (`minTimeToWaitInMins`) does.

## 2026-10-19 — Filip sales lane live on LinkedIn (Luka: "Sales lane, 6/day", then on the copy: "Approve, go live")
- **Campaign:** `li/sales/L4/filip/no-note` (engine `li-sales-l4-filip-no-note`, seat filip-main, free LinkedIn so no note). Steps invite 0 / m1 3 / m2 0, default send window, same as Mahan's no-note. Created by `PUT /campaigns/{id}` and activated by luka (read back active/live).
- **Copy:** in `context/strategy/linkedin-copy-2026-10.md`. m1 is the approved sales m1 plus one persona problem line before the Carroll proof (problem first). m2 is the five-step hamburger with offer-pack facts only, no opt-out line.
- **Voice:** "we" is Nairon, which Filip works with. The `-filip-` clause in `SALES_RULES` (write.py), v5 `HOOK_RULES` and the Cursor hook writer/judge: speaks as Filip, never "my podcast", never "my cofounder", never Luka's or Mahan's story, provenance always online (googling, linkedin, an article), never local ("driving through").
- **Capacity:** filip-main 6 invites/day (from 0; applies from the next seat day). Campaigns-tab row Live, Share % 15; Luka's and Mahan's LinkedIn rows stay at 25 each (luka 10/day, mahan 10/day).

## 2026-10-19 — LinkedIn calls after the bug hunt (Luka)

Context: `context/research/linkedin-bug-hunt-2026-10-19.md`. Asked with the question tool.

**Seat routing: equal per sender.**
- Luka chose "Equal per sender".
- Applied to Campaigns rows 13/14 (4.5 each) and 17/18/21/22 (4 each), so luka and mahan each total 25.
- mahan's mentorship engine campaign is still Draft. Its leads wait until Luka activates it.

**Accept-rate brake: off.**
- Luka: "no need for now. need to let 300 requests since then".
- The halt stays off (`ACCEPT_RATE_ENFORCED=false`). The low-rate Slack flag is also quiet until a seat has sent 300 engine invites counted from 2026-10-19.

**Send window: stay on Dubai time, open later.**
- Luka: "keep dubai but expand the window, later in dubai time", then "Until 02:00 Dubai".
- Seats stay Asia/Dubai. Their allowed hours now run to 02:00 Dubai (22:00 UTC).

**Caps: 10/day per seat.**
- Luka chose "Raise to 10/day".
- luka-main and mahan-main moved 6 → 10 (control:setSeatDailyInvites, by luka). A change made after the window opens only applies from the next day.

**Filip: sales lane.**
- Luka chose "Sales lane, 6/day".
- His no-note sales copy goes to Luka for approval first. The seat goes 0 → 6 only after his campaign exists.

**Schottenstein: Out.**
- Luka chose "Out".
- Kyle Kraner's order is cancelled, and the company is set to Out - Commercial in Attio.

**Go on the small items.**
- Luka: "Fix Stephanie's message, Write 7 new openers, Dispatch guard".
- Stephanie: "on the podcast my cofounder Luka hosts" becomes "on our podcast".
- The 7 replacement hooks go to Luka for approval before they are queued.
- The dispatch guard warns when a batch's LinkedIn leads were never queued. It never blocks.

## 2026-10-25 · Sales email on hold for a redesign

- Luka, on 20 random real sales email 1s: "this is absolutely garbage"; "we need to go to the drawing board for sales". The listing-fact openers ("Ashford Court Apartments in Houston is ask for price.") read as listing alerts. 2,509 sales emails to 1,184 people since 10-06 got 1 interested.
- Hold: the 5 email sales rows on the planner Campaigns tab (L4 slow-listing, L4 listing-named, L3, L2, L1) went Live -> Planning, so new sales picks stay in the bank (`fill:held_planning`). People already in sequences finish. LinkedIn sales rows are unchanged.
- Redesign scope (Luka): the whole sales sequence at once, all 4 levels with one email each. Email 1's job is any human reply; test a direct yes-to-magnet ask against other forms.
- Design (Luka, grill 2026-10-25), the dynamic sales system:
  - The "Lead magnets to test" sheet (1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8) drives it. Each batch, the prospecting agent reads which hooks and magnets are Live.
  - Hooks become a library there too: slow listing, hiring leasing agents, direct "this is a cold email, I'll be direct", more to come. A hook x magnet matrix tab that Luka fills says which pairs make sense.
  - Per person: split evenly across the Live hooks that fit (the signal exists), then evenly across that hook's ticked Live magnets. Levels and other criteria (listing age, who a hook suits) live as sheet columns, not code.
  - The agent writes email 1 whole (hook + magnet line) and passes it to Smartlead as a variable. No more fixed body plus hook A/B. Emails 2-3 are pre-written per magnet in the sheet, informational nudges, filled by code (no model, no verifier).
  - A verifier agent reads every finished email 1 as the recipient, then Luka approves every email in an Attio view. Different hook/magnet per colleague only when easy. No auto-scoring; reports on request.
  - Calls and magnet work happen only after a yes. Hiring data: PAYG only, price shown before any spend. Opt-out line and postal address: leave as is (Luka).
  - Which 3 magnets go Live: decided after more brainstorming.
- More (Luka, 2026-10-25): judge a new email 1 by engaged replies only (yes, question, later, referral) per person sent. The subject line comes from the hook (a Subject column on the Hooks tab). Email 1 never says "ai". On colleagues mid-sequence after a firm reply: Luka asked for best-practice research first ("i think it hamstrings us"); no rule set yet.
- Firm-level reply rule (Luka, 2026-10-25): researched, then deferred ("we'll build this later... write up a comprehensive document"). The design is `context/process/19-firm-reply-rule.md` (options A/B/C; A recommended; not chosen). Today's 11 people mid-sequence at firms where a colleague replied are left running ("for now have it run as it is").
- Config format (Luka, 2026-10-25): the Outreach Copy sheet is edited 2-3 times a month, when no prospecting agents are running, so live-sheet risk is not a concern. He is happy to add a format-conversion step if a file serves agents better. Plan: an export command converts the sheet into one committed YAML file (validated, with long copy as block text); agents read only that file plus a contract doc, never the sheet. Each email records hook_id, magnet_id and the config version. A/B results come from our own analysis, reported qualitatively, not from Smartlead analytics. Fixed-text magnets are allowed, but the hook must join the magnet grammatically and in voice: the hook writer sees the whole email around a {{hook}} slot, and the verifier checks the join.
- Content lane (Luka, 2026-10-25): it stays a template with no per-person approval under the new system. No hook, filled by code, no verifier.
- Definitions (Luka, 2026-10-25), from the prospect's view: hook = "why are you writing this email to me?"; lead magnet = "why would I reply to this email?". Researched hooks (person first, company second) stay with podcast and advice; they are not used for sales. The research shortlist's sales variants (talk, news quote, post, award and so on) are rejected as forced. Luka prefers the provenance style ("I was googling...", "chatgpt...").
- Magnet 24 (Luka, 2026-10-25): a Tim-style yes, "Would you be interested in getting your listings leased quicker?", to test with the slow-listing hook H1. Example: "Your listing on 234 Happy Day Rd has been on the market for 36 days. Would you be interested in getting your listings leased quicker?" In the sheet as Idea, L4/L3, ticked with H1 only.
- Grill round on gaps (Luka, 2026-10-25):
  - A firm with no listing can stay in the sales lane on hooks that need no listing (H3/H4). How many go to each lane is still set by the planner's daily allocation (Share %), not by the hooks.
  - The magnet line is sent word for word from the sheet; the model writes only the hook so it joins it.
  - When the verifier fails an email 1, the verifier fixes it itself (like the hook judge) and code re-checks it; Luka still approves every email.
  - Sales only for now: podcast, advice and content keep today's live copy (Luka, earlier 10-25).
- Batches stop until the sales relaunch (Luka, 2026-10-25), on both systems. A HOLD banner sits at the top of batch-runbook.md and status.md. Reason: a batch now would park sales picks and mark their firms used for good.
- After a magnet yes (Luka, 2026-10-25): an "on it" reply auto-sends and offers a call to review. Each magnet carries its own reply context, and that context dictates how the reply agent answers, so the reply agent changes a lot. Next steps per magnet per persona (L1/L2 included) are set per magnet later. The old tour video in replies gets handled inside this reply redesign, not as a separate change.
- Reply context (Luka, 2026-10-25): each lead magnet has ONE column holding all its reply context (how we deliver, what, who, by when, answers to likely questions, next steps per persona). Each hook has a "Reply notes" column for replies that react to the hook. The reply agent reads both. A worked example is not wanted yet.
- Build and rollout (Luka, 2026-10-25):
  - Timeline: everything built and tested end to end within 24 hours.
  - About 6 hook x magnet pairs; Luka judges which work.
  - Old sales recipients (the 1,184): stop all sales outreach to them now, with no more follow-ups to the dead first email. 719 leads still in sequence were paused in Smartlead (pause, not unsubscribe; report tools/ingest/runs/2026-10-25-pause-old-sales.json). The people rest 90 days (the existing re-contact rule); their firms count as fresh automatically (needs a pick.py change, since today it never re-picks a used account).
  - Go-live gate: everything production ready and tested end to end, quality much better than now, and every Live pair run through successfully. Luka wants the grill to stay technical and product-requirement oriented.
- No API models (Luka, 2026-10-25): the writer and the verifier run only as subscription agents inside the two batch systems (Claude Code subagents, Cursor/Grok agents), never as API model calls. Jev, TypeSafe's reply classifier, is the one exception. The sheet-to-YAML export is run by Luka after each edit, and each batch refuses to start if the sheet changed since the last export. New sales Smartlead campaigns: one per level, with all 3 emails as per-lead variables ({{subject_1}}, {{email_1}}, {{email_2}}, {{email_3}}), never edited when copy changes. All 721 old sales leads are paused (0 left in sequence).
- (Luka, 2026-10-25) The reply agent keeps API model access (the exception). Everything in prospecting runs on subscription agents. Every past firm becomes re-pickable (the picker's never-re-pick rule goes); the existing 90-day rule still protects each person. H2 hiring data: first research where property managers actually post leasing jobs, specialized boards included; if LinkedIn has the highest coverage, go ahead with it (treg, $0.0005 a call).
- (Luka, 2026-10-25)
  - Every magnet yes gets the 3-minute auto reply ("on it" or similar), including magnets that promise work (a custom demo, a 7-day market study). Luka, or later-configured coding agents, produces the magnet and sends it in a later email.
  - Every persona must always have a fitting Live hook x magnet pair (a preflight check). Only if there is truly none does the person take the existing Fallback chain.
  - Emails are written and dispatched the same day, so the 48h listing-fact expiry never bites (Luka approves same day).
  - The sheet export also uploads the YAML to S3; the reply-agent Lambda reads the latest copy, with no redeploy after sheet edits.
- (Luka, 2026-10-25)
  - Test protocol before final approval: in dev, end-to-end on Claude Code; then end-to-end in prod on Claude Code; then end-to-end in prod with Grok Bot (Cursor agents). Grok runs most prod rounds. Final approval comes only after all three.
  - No code checks on Luka's own Attio edits; his approved text goes out as written.
  - The Carroll line in the reply agent's facts stays as is.
  - Copy cells (subjects, magnet lines, emails 2-3, Reply context, Reply notes): Claude drafts them once the plumbing is settled; then the hooks and magnets get defined in the sheet.
- (Luka, 2026-10-25)
  - H2 source: Indeed + LinkedIn via treg, pay-as-you-go, under $0.05 per batch. Indeed covers 83% of hiring firms, LinkedIn 59%, both together 98%; research in context/research/pm-job-sources-2026-10-25/.
  - A magnet is delivered within 5 days at most. The chase gets a magnet track: on day 3 it drafts the delivery email in the lead's Slack thread; Luka edits in the link or attachment and sends by day 5; normal nudges then follow from the delivery.
  - Every magnet yes goes on a "Magnet needed" status list in Attio and comes off when the magnet is delivered.
- (Luka, 2026-10-25) Rounds run on demand, started when Luka is ready to approve. Unapproved emails: nothing changes and nothing expires. Approved emails dispatch as they are even if a week late ("dont overcomplicate... its my fault if i slack"). This means the 48h listing-fact expiry must not hold an email Luka has approved (a small dispatch change). Never send the same magnet to a person twice: re-touch memory keys on magnet id, not the campaign name's last token.
- Two phases (Luka, 2026-10-25):
  - Phase 1 = the plumbing, end to end: hooks working with magnets, the matrix, follow-up assets, the reply agent, everything into and out of Slack, built, tested and in production, proven with test hooks and magnets.
  - Phase 2 (after Luka is happy with the system in production) = the dynamic content: finalize which hooks and magnets exist and the matrix that covers every persona.
  - The build loop's done-statements are phase 1 only.
- Phase 1 plumbing (Luka, 2026-10-25):
  - The phase-1 prod test runs prospecting on real prospects (research, write, verify, approval view). Luka dispatches only if he likes the outcomes and may scrap the round. A scrapped round needs no cleanup: people who were never sent stay pickable.
  - Dispatch trigger stays as today: Luka tells the round's agent to dispatch.
  - No new Slack messages; the existing lead reply threads with Send/Edit are enough.
  - Follow-up assets come from the sheet's Follow-up assets tab, exported with the rest. Each magnet's Reply context names the asset ids to use. assets.json keeps only the calendars.
- (Luka, 2026-10-25) A delivered magnet is a link (Google Doc, Drive, Loom), not a file attachment. The day-3 delivery draft carries a placeholder (e.g. [ADD LINK]); the Slack Send button refuses while a placeholder is left (a check on this draft type only).
- (Luka, 2026-10-25) The phase-1 prod test round is a full round of about 10 accounts. Podcast, advice, content and LinkedIn picks dispatch normally; only the new sales emails wait for Luka's verdict. This means lifting the batch HOLD for that one round.
- Build-loop leash (Luka, 2026-10-25):
  - The loop may on its own: deploy to dev; create Smartlead DRAFT campaigns; add new Attio fields and lists in prod (add-only); deploy the prod reply Lambda from a clean worktree after dev e2e passes; merge to main and push after each verified item.
  - Always waits for Luka: activating the new Smartlead campaigns, lifting the batch HOLD, any dispatch to real prospects, anything that unsubscribes or edits a live campaign.
  - Up to 6 parallel workers, each in its own worktree. /goal budget: 80 turns.
- Build-loop truth (Luka, 2026-10-25): a box flips only on test suites passing (pytest per tool, exit 0 shown), a fresh verifier agent re-running the check, and end-to-end evidence from real systems (Smartlead message history, the Attio record, the Slack thread, the S3 object). Copy quality of the rendered emails is parked as needs-eyes (Luka judges). A BLOCKED report contains what was tried and why each failed, the best theory, and the one thing needed; no Slack ping.
- (Luka, 2026-10-26)
  - Round cursor-oct23a (123 drafts waiting since 10-24, with old listing-fact sales drafts) is retired whole. Nothing from it sends, and its firms become re-pickable.
  - The prod code that runs but is in no commit (10-24 call-prep, phone-find and related edits) gets committed as-is, as its own commit, before the loop deploys anything, so it keeps running.
  - Luka adds TREG_TOKEN and TREG_ORG to the Cursor agent's Secrets for the H2 check in Grok rounds.
  - The e2e tests may create permanent test people in prod Attio under the company "Nairon E2E Canary", using our own inboxes, and remove them from lists after each test.
- (Luka, 2026-10-26) Test runs: dev with 1 batch (nothing sent), then prod on Claude Code with about 10 accounts, then prod on Grok with about 10 accounts. Full lanes each time; the sales emails wait for Luka's verdict. The loop may set a small day total (P) on the planner sheet just for the test days, and Luka sets the real totals for go-live. Inbox placement uses the free seed check only.
- (Luka, 2026-10-26) The call offer after a magnet yes uses times on or after the magnet's delivery date. That timing rule, like all magnet reply behaviour, lives in the sheet (each magnet's Reply context) and is never hard-coded. Dispatch: "all dispatch is done by approving. same as it is now". A round dispatches all its lanes together after Luka approves; there is no separate later pass for sales.
- (Luka, 2026-10-26) The loop may deploy both Lambdas (gtm-ingest and gtm-reply-agent ship from one zip) from a clean main commit after dev passes, with rollback zips saved first. Email 1 frame: "Hi {{first_name}}," / hook line + magnet line in one paragraph / "Best," / "Luka", with no opt-out line.
- (Luka, 2026-10-26)
  - The 4 old sales campaigns (4086413, 4091651, 4091654, 4091659) are PAUSED, verified (report tools/ingest/runs/2026-10-26-pause-old-sales-campaigns.json). Smartlead docs do not say whether replies to a paused campaign still fire the reply webhook. The loop must test this in dev early; if replies are lost, resume those campaigns (their leads stay paused) and fence pushes in code instead.
  - Dev testing of sales uses NEW dev campaigns. The new prod campaigns are activated for real users.
  - Claude creates the test rows in the sheet, flips them Live and runs the export during the build, without stopping for Luka.
  - Test content: 2 hooks and 2 magnets.
- (Luka, 2026-10-26)
  - The loop may activate the 4 new prod sales campaigns itself; they stay empty until Luka approves a round's dispatch.
  - The HOLD stays a banner only, not enforced in code.
  - The uncommitted 10-23 LinkedIn engine fixes (Convex alerts/control/errors/send and tests, known-fixes.md) get committed as-is, in their own commit, with no Convex deploy.
  - No extra Slack lines, not even in-thread: magnet dates ride inside existing messages (the scheduled-send notice and the day-3 draft card).
  - Scrapping a round: Luka says "scrap round <L>"; the agent archives its batches and rejects its drafts in the same turn (PRD default Q1); nothing else.
  - assets.json stays as is for the other lanes; magnet-lane replies take links from the sheet's Follow-up assets (PRD default Q9).
- Slack alerts (Luka, 2026-10-26): the reply alert (the lead thread's parent card, tools/ingest/reply_agent.py parent_blocks :963 via events.slack_alert_blocks) gets a "Hook" section and a "Magnet" section naming the hook and magnet the lead got, using the sheet names (e.g. "Hook: H1 · Slow listing", "Magnet: 24 · Get your listings leased quicker"), resolved from the lead's stored hook_id/magnet_id and the exported config, so it is visible at a glance what is working. This is a change to an existing message, not a new one. Leads without a hook_id/magnet_id (old sales, podcast, advice, content) show the card as today.
- (Luka, 2026-10-26)
  - After phase 1 goes live, the HOLD stays until phase 2 content is final. Only the roughly 10-account test rounds run on test content.
  - If Luka changes a magnet line in an Attio draft, he tells Claude, and the agent updates that lead's stored snapshot (magnet_id and related send_vars) so the reply agent uses the right Reply context. No automatic detection. A simple command must exist for this update.
  - The finder's existing OpenRouter calls (persona, ICP, rank) stay as they are. No new API usage anywhere without Luka's approval.
  - Read-back runs right after each push, comparing Smartlead to the approved Attio text. A mismatch pauses that lead before its send; the small send window is accepted.
- (Luka, 2026-10-26)
  - Test combinations: "test some other, more compatible combinations". Read as: across the stages the loop rotates several different TEST hook x magnet combinations, each chosen so the hook and magnet naturally fit, with all 4 levels covered. Together they exercise the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook, plus a no-work magnet and a work-promising magnet. No more than 2 test hooks and 2 test magnets are Live at any one time. They are dedicated TEST rows (H90+, 90+); Luka's rows are never edited.
  - The dev test batch is 10 accounts, plus the pair exerciser so every Live pair runs at least once.
  - Subject lines never use the listing name (rule 11).

- (Luka, 2026-10-27) Paused old-sales leads (PROBE-0 / F14.8): replies from paused leads on Google mailboxes reach the reply webhook about 1 hour late (Microsoft: ~20 s); none are lost. Ruling: "Accept the 1-hour delay on paused Google leads; change nothing." The 4 legacy campaigns and their 721 paused leads stay as they are.
- (Luka, 2026-10-28, stage-1 quality read of the hook x magnet test)
  - "I don't want it to change much about the example unless there is a grammatical or logical reason to change it." Email 1 is near-verbatim: the hook's Example and the magnet's Copy as written; the writer changes words only for the facts the hook names (listing, firm short name, role), grammar/typos, or logic between hook and magnet (e.g. "That's why…" after a hook that gives no reason; "property managers" -> "leasing agents" after a hiring hook). Every change is listed with its reason; the verifier rejects any other. Paragraph breaks as typed in the sheet.
  - Keep "Hi {{first_name}}," and "Best, Luka" around it.
  - TEST set (phase 1): H90 Direct (L4, L3 only), H91 Slow listing (L4-L2), H92 Direct hiring (stage 3), magnet M92 Direct pitch + video ("If we don't make you money, we don't get paid."). Pairs H90xM92, H91xM92, later H92xM92. Production gets more hooks/magnets later.
  - M92: on a yes they get a link, which Luka puts in M92's Reply context.
  - "moving forward maximum of 10 drafts. no need for more" — at most 10 drafts per round (test rounds pick 4 accounts; review render hard-caps at 10).
  - (Luka, 2026-10-28, AskUserQuestion) Test levels: "L4 + L3 only" (L2/L1 magnet campaign rows back to Planning for the test). M92 link: "Auto-reply sends the link" (only the URL(s) in M92's Reply context; everything else blocked; the magnet counts as delivered). M92 follow-ups: "i'll do follow ups later but focus on the plumbing for now please". H92 x M92: "Stage 3".
  - (Luka, 2026-10-28 ~15:30Z) Stage 2a answers: "1. yes 2. yes sure 3. you, placeholder vid". (1) M92's copy may say "AI": the sheet's own words win; the export's oc:says_ai becomes a warning, and the email 1 writer still never adds "ai" itself. (2) M93 "TEST · Direct Question + Video" is in the test with M92. (3) Claude writes M92 and M93's Email 2, Email 3 and Reply context; the video link is a placeholder for now (https://naironai.com/voice-agent#video, the sales tour video already in use) until Luka swaps in the real one.
  - (Luka, 2026-10-28 ~16:10Z) "anything sent to real prospects i need to review in that frontend that we used to review emails" (the Magnet Email Desk page, not Attio/Slack). AskUserQuestion: other lanes in round sm-s2: "if it sllows then then sales only i dont mind" (sales only when the other lanes would slow the round); M92/M93 yes replies: "Draft in Slack, I send (Recommended)" (no autosend on a magnet yes); desk view: "Full sequence (Recommended)" (email 1, 2 and 3 per lead, filled in, with subject and campaign, exactly as Smartlead will hold them).
  - (Luka, 2026-10-29, AskUserQuestion, DS9 stage 3) Hooks: "H92 + H90 (Recommended)" (H92 hiring for firms hiring a leasing agent, H90 Direct for everyone else; H91 back to Idea; H93 stays Dropped). Round size: "8 accounts, cap 10 drafts (Recommended)". Lanes: "Sales only (Recommended)" (other lanes' Campaigns rows to Planning for the round, as in sm-s2). Magnets stay M92 + M93.
- (Luka, 2026-10-29T16:45Z, AskUserQuestion, sales-hook-magnet DS10 go-live) "Accept all, go live (Recommended)". Phase 1 (hook x magnet plumbing) is live and recorded; the HOLD banners stay until phase 2 content. Accepted as not proven in prod: H91 x M92/M93 (no listing signal), H92 x M93 (unticked), Luka's own email-1 edit reaching Smartlead (both rounds approved unedited), L2/L1 coverage and campaigns (L4 + L3 ruling), the custom-magnet delivery path and a Microsoft seed. Next (Luka, same day): "decide on the actual hooks and magnets and go live. including writing the copy and reviewing all the copies before they go live".
- (Luka, 2026-10-30) Sales L2/L1 magnet campaigns (4253755 L2 Manager, 4253758 L1 Agent: DRAFTED, 0 leads, never dispatched) stay off: "okay lets keep it that way". Planner Campaigns rows 71/72 stay Planning. This narrows the 10-29 phase-2 note 'All four levels' to L4 + L3 for sales until Luka says otherwise.
- (Luka, 2026-10-30, phase-2 sales launch set, from his diagram + answers) Personas L4 and L3 only. Hooks: H90 Direct (fallback: no usable personalization, no podcast/advice story, no hiring or slow-listing signal), H92 Hiring leasing agents (hiring signal), H1 Slow listing (listing signal). Magnets: M92 Direct pitch + video, M93 Direct question + video (his box label 'M92 Direct question' = M93: "1. yes"), magnet 10 'Their listing, live demo' ("i'll create it and provide it via link on reply. i produce asap"), M11 Mystery-shop their leasing team, M19 You vs 20 nearby competitors ("2. yes": 20, not 3). Pairs: H90 x {M92, M93, 10 live demo}; H92 x {M92, M93}; H1 x {M92, M93, 10, M11, M19}. Both signals at one firm: "split between hooks then, we ahve this setup already. decide jimmy gets h92 and john h1" (colleague variety). Planner lane split: "the split on planner is a guide, if data shows otherwise, then we can configure as to what makes most sence". Before go-live: "i need to see copy of all. i want that superset sheet that shows all the emails. i want to see all the prompt that is coming from the sheet for each hook and each magnet. i want to see exactly what the agent is getting for context for each of these hooks and magnets".

## 2026-10-30 · Email 1 is written per hook × magnet pair (Luka)

- **Ruling:** "One email per pair" and "I draft, you edit" (AskUserQuestion, 2026-10-30).
- **Why:** Luka: "i feel uncomfortable letting ai figure out how to match these and adjust them as is". Gluing the hook Example to the magnet Copy broke on about 4 of the 10 launch pairs:
  - M92 opens "That's why…", which needs a problem stated before it.
  - M93 says "this property", which needs a property named.
  - M10 and M19 need `{{listing_name}}`.
- **How:**
  - A new Outreach Copy tab, "Email 1 by pair" (Hook | Magnet | Subject | Email 1 | Notes), with one row per ticked pair.
  - Code fills only the slots `{{first_name}}`, `{{company}}`, `{{listing_name}}`, `{{listing_age}}` and `{{hiring_role}}`.
  - A missing slot value holds the person.
  - The writer agent can only say ok or hold. Any other change to the text is refused.
  - Hook and magnet rows still drive targeting, emails 2–3 and the reply agent.
- **State:** Claude wrote the 10 first drafts from Luka's 10-30 blocks (`loops/sales-hook-magnet/tools/pair_emails_draft.py`). Luka edits them in the sheet. The code is wave W7a. The sales HOLD stays on.

## 2026-11-02/03 · UAE OpenHour launch on LinkedIn (Luka)

- **Ruling:** new product line OpenHour (https://nairon.ae) for Dubai brokerages and property managers. The whole GTM method is Rob Snyder's *The Power of Pull*; playbook, call script and scorecard in `context/strategy/power-of-pull.md`.
- **Grill answers (2026-11-02):** goal is conversations booked, bar 8 by 2026-11-16. Dubai first, firms with 10+ staff, all segments, minus the giant developers. C-suite, directors, heads of leasing. Messages never mention the product ("i'm a founder, my profile carries me"). Coffee or call, their pick, 30 min. Calls run Snyder's way. No auto replies. Email joins the week of 2026-11-09. US LinkedIn campaigns on luka-main and mahan-main paused.
- **Copy (Luka's words):** note "Hi {first_name}, I just moved to Dubai from Miami (Mahan: Toronto), open to a coffee?"; m1 coffee-or-call ask (the no-note arm carries the move line); m2 "last touch from me ... Looking to network." `tools/linkedin/uae_network_copy.json`.
- **A/B:** note vs no-note inside each seat (hash of the Attio record id). Mahan bought Premium 2026-11-02; reconnected through a hosted-auth link.
- **List:** 364 people at 218 Dubai firms (Property Finder 10+ agents, treg HarvestAPI current-company search, every profile re-checked; $5.25). Attio list "UAE network review"; Luka: "all approved go" (2026-11-03). Sender: `python3 -m tools.linkedin.uae_network campaigns|review|orders`.
- **Volume:** "make sure that 30 contacts PER person go out today", "do it safely though", then "30 per day per account not 16. everytday moving forward". Engine ceiling 16 -> 30, seat draw floor 100%, weekMax 158 (150 a weekday week + the 8 human reserve). Deployed 2026-11-03, backup snap-1e9088648596. First invites 09:51 / 09:53 Dubai.
- **Open risk:** luka-main had 266 pending invites; the engine stops at 350 pending (PENDING_STOP), about 3 days at 30/day unless old invites are withdrawn. Withdrawing them is Luka's call.
- (Luka, 2026-11-03) "withdraw old please", then "we dont need to withdraw all 212 today. we can do 50 per day for the next 4 days or so": luka-main's hand-sent pending invites older than 60 days come off 50 a day after the send window (`tools/linkedin/withdraw_old_invites.py`). 105 done by 11-06.
- (Luka, 2026-11-09 10:08 Dubai) "stop all linkedin outreach": global kill switch (`control:pause`, by luka), 59 open slots cancelled, all three seats. Then: "i want to completely change the list. i want to target some other people." The new targets are not decided. Hand-off: `context/history/uae-openhour-linkedin-2026-11.md`.

## 2026-11-13 · Webhook ingress moves from Vercel to AWS

- **Ruling:** servers run on AWS. Luka: "please make sure to use aws for any running of servers etc. we have a lot of credit there", then, asked how to put the webhook front door on AWS, chose "API Gateway, webhooks only". This replaces the 2026-09-16 decision that Smartlead deliveries enter through the Vercel proxy.
- Why now: `gtm-ingest.vercel.app` answered `404 DEPLOYMENT_NOT_FOUND` (the `nairon-ai` Vercel team is not visible to this machine's login). Smartlead's webhook 855794 was failing from 2026-11-12 17:39 UTC; every Smartlead event, Nairon's and Riverwell's, was lost until the repoint.
- Built: API Gateway HTTP API `gtm-webhooks`, one route `POST /webhook/{source}` into the `gtm-ingest` Lambda (`tools/ingest/deploy/webhook-gateway.sh`). Smartlead webhook 855794 repointed 2026-11-13 15:50 UTC; deliveries read 200 since, the failed ones were retried.
- **Not moved, still down:** the proxy's other routes: Cal.com's booking webhook, the Slack Send/Edit buttons and the lead-CSV uploader. Moving them is Luka's next call.

## 2026-11-13 · Riverwell seller outreach at volume (Luka's grill)

- **Ruling:** Riverwell emails 300 new sellers a day from Mahan's lists (4,336 sellers, 5 projects), rising to 800. Code builds each batch and fills Mahan's template, checker agents pass every email, Mahan reads a 10-email sample and says go, Smartlead sends, a human reply pings #alerts. PRD and proof: `loops/riverwell-sellers-v1/`. Spec: `tools/riverwell/docs/sellers.md`.
- Luka's answers, as given in the grill: "Nairon's 6 campaigns paused"; "~40 warmed Nairon mailboxes at 20/day"; "emails leave tonight, recipient hours every day"; sender Luka with the Riverwell signature; email only; no opt-out line; California included; "300 new/day until Luka changes it"; 2 emails, follow-up day 3; stagger, next executive a week later; "code fills Mahan's template, agents check"; sample in the Grok chat; Sell-side Contacts is the working sheet; human-reply pings only; "all sending domains redirect to riverwelldata.com". Copy is Mahan's: "mahan will decide on copy... employee size, years in business, calculation of value of data". Testing: "test users through dev campaigns only, no real data contaminated".
- **Never a figure for their company** (Mahan's rule): the email quotes the project's range for companies like theirs. Ranges and the build rules live in `tools/riverwell/sellers.py`.
- Done 2026-11-13: Nairon's six active campaigns paused (content L1/L2/L4, podcast L3/L4, mentorship L4); 38 Google mailboxes on 8 whole domains moved onto `riverwell/sellers` next to its 10 (48 at 20 a day; 2 left out for InboxKit bounce over 7%); `riverwell/sellers-me` 4538171 (Dubai hours) and `riverwell/dev-sellers` 4538174 created; the 11 sending domains forward to riverwelldata.com with mail records untouched; a human reply on a `riverwell/` campaign posts a "Riverwell reply" card to #alerts (prod 397c97879a6d469e49ff7d7891c2db024c6d7a27), an out-of-office does not.
- Not done, on purpose: no real seller was emailed and neither seller campaign was started. The first real batch waits for Mahan's templates (the five in the `Templates` tab are fallback drafts) and Mahan's go on the sample.
- Proven end to end on test recipients 2026-11-13: a test recipient's human reply reached #alerts through Smartlead's own webhook (card ts 1794587562.523229), an out-of-office from the same batch did not. Replies arrived 3 to 41 minutes late on 2026-11-13 while the webhook was failing or freshly repointed; on 2026-11-14, with it healthy, an out-of-office from a test lead was handled 55 seconds after it was sent (logged, no card).
- (Luka, 2026-11-14, on the loop's result) the seller pool stays at 48 mailboxes: "Keep 48" (the 10 it had plus 38 moved from Nairon; the brief's "about 40" was the moved ones). The test follow-up "queued is enough"; it is read back when it sends on 16 Nov. The dev test batch of 11 test recipients is accepted. Asked whether the goal's wording or the setup should change, Luka chose "Change the wording": `loops/riverwell-sellers-v1/LOOP.md` items 1 and 6 are amended to 48 mailboxes and an 11-recipient test batch.
- Open for Luka: 800 a day needs more mailboxes (the 48 do 960 sends a day; 800 openers plus 800 follow-ups is 1,600); the moved mailboxes are still attached to Nairon's paused campaigns; every mailbox still BCCs crm@naironai.com.

## 2026-11-16 · 95 mailboxes cancelled after the deliverability report; new ones US-region only

- **Ruling:** Luka: "we need to make sure we deactive the bad ones... i dont want to pay for the bad ones", "i am fine with having a max capacity of 1400", "dont make any purchases without my permission. you can cancel as needed", "make sure they are deliverability optimized. no india data centers". New domains: Riverwell-branded (his pick over neutral names, knowing a listing could touch riverwelldata.com).
- Cancelled at InboxKit (scheduled; deleted at each mailbox's renewal, 17 and 18 Nov): 95 of 143. The 8 Spamhaus-listed Google domains whole (40), 7 Microsoft domains whole whose remaining mailboxes were all weak (35), and 20 single Microsoft mailboxes with spam saves over 4% or reputation under 93%. All 99 (95 plus 4 admins) came off every Riverwell campaign first.
- Gotcha that shaped the list: cancelling a domain's admin mailbox deletes the whole domain. On 4 Microsoft domains (naironhq, naironpath, naironbridge, nairondesk) the admin `luka@` was weak but its siblings healthy: the admin is kept, renews, and never sends (`sellers_setup.NOT_SENDING`).
- Kept 48: 44 send about 630 a day (18 healthy Google at 25, 10 Microsoft at 10, 16 tier 3 at 5 including all 5 naironpartners mailboxes, `LIGHT_VOLUME`), plus the 4 quiet admins. InboxKit wallet had 1 credit with auto top-up off; renewing the 48 needs 144 credits ($144), Luka tops up.
- Every remaining Microsoft tenant is Asia-region: Microsoft's public `login.microsoftonline.com/<domain>/v2.0/.well-known/openid-configuration` returns `tenant_region_scope: AS` for all 10 kept domains. That check is how any new Microsoft tenant is verified (must read `NA`) before it is warmed or paid at scale.
- Research behind the mix: no independent evidence that Microsoft-to-Microsoft lands better (vendor claims only; one study found new Microsoft 365 domains among the weakest senders to Microsoft recipients); our own PM data (2,231 leads) cannot tell either (63 Microsoft-to-Microsoft leads, 1 human reply). Microsoft-hosted prospects reply less to Google senders (2.5% vs 5.9%, p=0.002), cause unknown. Seller lists are 50-65% Microsoft-hosted, buyers 69% Google.

## 2026-11-16 · Every mailbox sends for Riverwell

- **Ruling:** Luka: "ALL emails will be used for riverwell. no more nairon pm outreach", "100% capacity for riverwell", "all mailboxes can be for sellers and buyers. doesnt have to differentiate". Limits "MS 15, Google 25" (Microsoft stepped: 10 now, 15 after three clean days); getnairon.com left out.
- Done: one pool of 134 mailboxes on `riverwell/buyers`, `riverwell/sellers`, `riverwell/sellers-me` (2,180 a day); all 28 mailbox domains redirect to riverwelldata.com; Google mailboxes forward replies to luka@riverwelldata.com. Microsoft mailboxes cannot forward through InboxKit (Google only); Luka chose "Slack + Smartlead only" for their replies: #alerts card, answer in Smartlead.

## 2026-11-16 · PM outreach stopped: reply agent drafts cleared, chase off

- **Ruling:** Luka: "can you please clear these drafts and morning follow ups. we stopped PM outreach only focusing on riverwell right now".
- Done: the 10 threads with a waiting draft were killed (`reply_agent kill --env prod --lead ... --apply`: drafts greyed with buttons off, nothing sent or deleted, chase Stopped, Attio lists follow): Ficeli, Abramson, Robertson, Cisneros, Olivieri, Thomas, Paielli, Ensbury, Sisson, Salwasser. EventBridge rule `gtm-reply-agent-followups` (the weekday chase) DISABLED. The morning digest stays on and posts nothing while nothing waits. All Nairon Smartlead campaigns were already paused.
- To resume PM: `aws events enable-rule --name gtm-reply-agent-followups`. A killed thread reopens when that lead writes again.
- `deploy.sh` used to force that rule ENABLED on every prod deploy (it did on 219ded67); since 2026-11-16 it keeps the rule's current state.
- Slack cards post with no link or media previews (ingest notifier + LinkedIn engine; prod 219ded67), Luka: "is there anyway that we can avoid these previews completely?"

## 2026-12-02 · CRM BCC moves to luka+crm@riverwelldata.com; Attio syncs the Riverwell mailbox

- **Ruling:** Luka: "i think we should change the emails to luka@riverwelldata.com and crm@riverwelldata.com (getting rid of crm@naironai.com and moving to riverwelldata", then "please forget about luka@naironai.com", "no more old crm@naironai.com please", and for this repo "go ahead repo. push to main".
- Done: all 143 Smartlead mailboxes BCC `luka+crm@riverwelldata.com` (143 of 143 read back). Attio syncs luka@riverwelldata.com only; luka@naironai.com and crm@naironai.com were removed there, so the copies that came in through crm@ before this date are no longer in Attio (still in that Gmail and in Smartlead). `REQUIRED_BCC` (`dispatch.py`, `fleet.py`), `fleet_config.json`, the fixtures and the two campaign copy docs carry the new address.
- Why a plus-address and not crm@riverwelldata.com: that address exists as an alias of luka@, but Gmail treats an alias as the account (`deliveredto:` the alias matched every message in a test), so no filter can keep the copies out of the inbox. `deliveredto:luka+crm@riverwelldata.com` matched exactly the one BCC test; the filter on it skips the inbox and labels "Attio copies".
- Attio's forwarding address cannot replace a synced mailbox: it only takes mail sent from the member's login address.
- Riverwell's CRM is Attio since 2026-11-24 (Luka: "what i know for sure is that i want to run the entire process over attio CRM"); `tools/riverwell` still writes nothing there.
- Open: a real campaign send through the new BCC had not been seen when this was written. crm@naironai.com stays as the Google login for `~/bin/gsheets` and the reply Lambda.

## 2026-12-06 · Riverwell's files live in one Google shared drive

- **Ruling:** Luka, on where to store agreements, templates and everything else ("some buyers/sellers might ahve agreements of their own"): Google Drive is the one home. "i dont want anything in here that isnt nicely organized", "company needs to be 1", then "wrap this in a Shard Riverwell Drive that i can share with everyone" and "make sure that this drive is known to the repo moving forward".
- Done: shared drive "Riverwell" with seven numbered folders (Company, Sellers, Buyers, Templates, Brand, Research, Archive); 217 files moved in and checked one by one. Attio and Notion link to files there and hold no copies. Layout and rules: `tools/riverwell/docs/company-drive.md`.
- Access from Claude Code: MCP `drive-luka-riverwell` (reads, creates, moves, renames; its sharing tools are switched off). Adding members to the drive is Luka's step.
- Open: Attio's seller records still point at local folders, not at the Drive. The Grok bots have no Drive sign-in.

## 2026-11-12 · Grok's warm-path lookup through the LinkedIn engine

- **Ruling:** Grok may look up warm paths through the engine, never Unipile directly (Luka: "can you see how we can allow grokbot to use our linkedin engine safely to find warm connections"); cap "30 per seat" a day.
- Built: `convex/network.ts` + facade `POST /network/lookup` (person: degree and the seat's mutual connections; company: the seat's connections there), `tools/riverwell/outreach.py network`. Own budget, separate from the invite path's profile reads; 60 s apart; seat-local 08:00-21:00; stops on pause, halt, dry run, 429 or checkpoint; 7-day cache. Proven live on luka-main (Ishwinder Bawa: 2nd degree, one mutual, Saeed Amidi).
- The saved connection list from the first sketch was dropped: the target lookup answers "am I connected to X" and the company search answers "who in my network is at Y", with fewer LinkedIn reads and no change to the accept poll.

## 2026-11-12 · Northwell is now Riverwell

- **Ruling:** the brand is Riverwell (riverwelldata.com; renamed 11 Nov 2026). Luka: "rename all and make sure all are push with all the latest info". The 2026-11-10 entry below keeps the Northwell names it was written with.
- Renamed: Smartlead `northwell/buyers` and `northwell/sellers` -> `riverwell/buyers` and `riverwell/sellers` (same ids 4439088, 4439097); engine `li-northwell-luka`/`-mahan` -> `li-riverwell-luka`/`-mahan` (the old ones set not live, never had an order); `tools/northwell` -> `tools/riverwell`; repos `northwell-website` -> `riverwell-website`, `northwell-validation` -> `riverwell-validation`.
- Nairon's guards match both names: `events.FOREIGN_CAMPAIGN_PREFIXES` (`riverwell/`, `northwell/`) and `reply_agent.FOREIGN_BOOKING_EVENTS` (`riverwell*`, `northwell*`, `data-strategy-session`), prod b8fa0e9d.
- Booking link: https://cal.com/riverwell/data-strategy-session, the same event riverwelldata.com uses ("Website's Riverwell link").
- The plan, both Grok prompts, the seed list, the shadiness review and Luka's Riverwell docs (strategy, sales, policies, trust, proposal, drafts) live in riverwell-validation; nairon-validation's `9-validation/` points there.

## 2026-11-10 · Northwell Data Partners outreach (Luka's grill)

- **Ruling:** Northwell, Luka and Mahan's AI-data brokerage brand, runs a 2-week validation whose only jobs are booking conversations and preparing for them (no scorecards). Plan and Grok prompt: nairon-validation `docs/ai-data-brokering/9-validation/`.
- **No Attio** ("no attio for this work please. we just use google sheet"): two Google Sheets (Buy-side / Sell-side validation), Grok Bot operates, Luka manages copy per persona with Grok.
- **Email only from Luka** on Nairon's Smartlead account ("same smartlead account, dont move accounts just assign specific domains to specific campaigns"): `northwell/buyers` (naironpartners.com) and `northwell/sellers` (nairongroup.com + naironglobal.com), "3 domains across 2 campaigns 100% custom. even follow ups". Start now; redirect the 3 domains to northwelldata.com once the site is live.
- **LinkedIn from both seats** through the engine, Grok runs `tools/northwell` (`send` + `stop`); a reply on one channel stops the other. Anyone in Nairon PM or OpenHour outreach is skipped.
- Nairon's reply agent skips `northwell/` campaigns (`events.foreign_campaign`, prod 18169eb9). The engine skips its Attio mirror for orders with no Attio record (e65e61d0).
- "Cancel all of it" (OpenHour leftovers): the 4 `li-uae-network-*` campaigns paused. "Pause Filip's, then resume": Filip's campaign paused, kill switch lifted 2026-11-10.
- Calls: Luka and Mahan together via the Nairon AI team event `northwell-intro`.

