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
- **Decision.** `.env` now carries `SENDING_PROVIDER=smartlead` (the only file edit the flip needs — `daily-loop.js` and `09-agent-operator.md` already source `.env` verbatim, per `tools/ingest/CLAUDE.md`'s "THE FLIP" section, so no runbook command needed a separate change). The cutover's status on the board is corrected to reflect the dry run's real numbers rather than "Complete": provider wiring and docs are done, but the whole-loop dry run must be re-run on the pinned cohort and land inside the WP8 baseline range, dispatch included, before the cutover itself is called proven. Until a passing dry run exists, `--apply` on this cohort stays Luka's explicit go, exactly as already recorded (2026-09-15 12:35).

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
