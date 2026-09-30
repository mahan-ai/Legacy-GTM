# 10 · Smartlead migration — the sending layer behind a provider interface

**State: designed. No code written, no Smartlead or Instantly account touched.**

Decision that forced this: `decisions.md`, 04:00 on 2026-09-16 — *"Leave
Instantly. A wrongful $400 charge, no more Instantly. Replacement = Smartlead
(the 1:1 API match from the platform research)."*

Note the reversal this overrides. `context/research/outreach-platforms-2026-09-16.md`
recommended **staying** on Instantly, and its reasoning was about money and
deliverability ramp. Luka's decision is about neither: it is a vendor-trust
decision, and the research's own migration section already named Smartlead as
the only serious target if the day came. So the research is not wrong and is
not being ignored — its cost estimate (4–6 engineering days, ~3 weeks of
mailbox ramp in parallel) is the budget this plan is held to.

## 0 · The shape of the problem, from first principles

The system does exactly **seven things** to a sending platform:

1. know what a campaign is and whether it is fit to receive (status, steps,
   delays, BCC, senders, copy),
2. create and name campaigns so the Campaigns tab and the platform agree,
3. hold one shared pool of mailboxes and attach it to every campaign,
4. push one lead with ~25 facts riding along as template variables,
5. ask "is this person already in any campaign" (the cross-lane exclusion),
6. report counts (fleet capacity, workspace lead cap, per-campaign analytics),
7. hand back events (sent, bounced, replied, unsubscribed, labelled, finished).

Everything else in `tools/ingest` — the ledger, the gate, the enrollment-first
ordering, the account state machine, the routing table, the hook chain — is
**ours** and does not care who sends the mail. So the migration is not a
rewrite. It is: draw the line where those seven things live, put an interface
on it, and write a second implementation behind it.

The one rule that makes this work: **the provider adapts to our vocabulary,
never the other way round.** Every hard-won invariant in `preflight.py` —
`delays_ok`, `has_bcc`, `judge_campaign` — is written in our terms, and each
provider is responsible for presenting itself in those terms. A Smartlead
campaign object is translated into our `Campaign` shape *inside*
`SmartleadProvider`, so `delays_ok` never learns that Smartlead counts delays
the other way round. One translation site, not fourteen.

---

## 1 · Every Instantly touchpoint

**72 touchpoints across 16 code files, plus two data surfaces (the Attio enrollment schema and the Campaigns tab).** Grouped by file, in migration order.
"Smartlead equivalent" cites the endpoint; "difference" is what actually
changes; `UNKNOWN` means the public docs contradict themselves or are silent
and a live smoke test has to settle it (all of them are collected in §7).

Smartlead facts used throughout: base URL `https://server.smartlead.ai/api/v1`,
auth is `?api_key=` **as a query parameter** — there is no Bearer header and no
OAuth for the API itself.

### 1.1 · `tools/ingest/dispatch.py` — `class Instantly` (the client, 10)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 1 | `Instantly._request` | `https://api.instantly.ai/api/v2{path}`, `Authorization: Bearer`, real `User-Agent` (Cloudflare bans `Python-urllib`), raises `RuntimeError` with the status | same urllib shape against `https://server.smartlead.ai/api/v1{path}` | auth moves into the **query string**, so the key lands in their access logs — never log a built URL. Keep the UA header. Rate limits are contradicted by Smartlead's own docs (§7), so add generic exponential backoff on `429` rather than a hard-coded budget |
| 2 | `Instantly.campaign(cid)` | `GET /campaigns/{id}` → the whole campaign incl. `sequences`, `email_list`, `bcc_list`, `status`, `campaign_schedule` | **four reads**: `GET /campaigns/{id}` + `GET /campaigns/{id}/sequences` + `GET /campaigns/{id}/email-accounts` + the assigned accounts' own `bcc` | Smartlead has no single fat campaign object. `SmartleadProvider.campaign()` fans out and assembles one `Campaign` dataclass. That is 4 requests per campaign and dispatch judges up to 35 of them per run — cache per run, one fetch per id |
| 3 | `Instantly.campaigns()` | `GET /campaigns?limit=100`, cursor `next_starting_after`, quoted | `GET /campaigns` (offset/limit paging) | different pagination; no `&`/`@` in the cursor, so the quoting gotcha disappears |
| 4 | `Instantly.accounts()` | `GET /accounts?limit=100`, keyed by lowercased email; carries `status`, `warmup_status`, `setup_pending`, `daily_limit`, `first_name`, `last_name` | `GET /email-accounts/` | field-for-field remap: `daily_limit` → `max_email_per_day`; `first_name`+`last_name` → a single `from_name`; `warmup_status` → `warmup_enabled` plus `GET /email-accounts/{id}/warmup-stats` (`warmup_reputation`, `days_in_warmup`); `setup_pending` has no equivalent. Adds `bcc`, which is where our BCC invariant now lives (#20) |
| 5 | `Instantly.leads_by_email(emails)` | `POST /leads/list` with `{contacts, in_campaign: true}` in chunks of 100 → `{email: {campaign ids}}`. **This is the cross-lane exclusion** | `GET /leads/?email={email}` | one request **per email**, not 100 per request — 100 leads per batch becomes 100 requests. UNKNOWN whether the response lists every campaign membership or one. Fallback if it does not: set `settings.ignore_duplicate_leads_in_other_campaign = false` on the push and let Smartlead refuse the duplicate itself, reported as `already_added_to_campaign` — but that lands *after* the enrollment row is written, which breaks the enrollment-first ordering, so it is a safety net, never the check |
| 6 | `Instantly.add_lead(cid, lead)` | `POST /leads` with `{campaign, email, first_name, last_name, company_name, custom_variables}`, one lead per request | `POST /campaigns/{id}/leads` with `{lead_list: [...], settings: {...}}`, up to 400 leads per request | `custom_variables` → `custom_fields`; `website`, `location`, `linkedin_profile`, `phone_number` become first-class lead fields instead of custom ones. Batching is a large win but changes the enroll-then-push ordering, so **v1 sends one lead per request** and batching is a later package. UNKNOWN: a 20-key cap on `custom_fields` is claimed by one third-party source — we send ~25 |
| 7 | `Instantly.campaign_analytics()` | `GET /campaigns/analytics`, a bare unpaginated list of `{campaign_id, leads_count, contacted_count}` — the workspace lead-cap counter | per-campaign analytics (`sent_count`, `open_count`, `reply_count`, `bounce_count`, `unsubscribed_count`, `campaign_lead_stats {total, completed, inprogress, …}`) | `leads_count` → `campaign_lead_stats.total`; `contacted_count` → `unique_sent_count`. Per-campaign, so the cap count is a loop over campaigns. Exact paths are UNKNOWN (the reference pages render the wrong content) |
| 8 | `Instantly.update_campaign(cid, patch)` | `PATCH /campaigns/{id}`, refuses a `status` key, absorbs pause-on-PATCH | **split across three endpoints**: `POST /campaigns/{id}/settings` (plain text, tracking, stop rules, ESP matching), `POST /campaigns/{id}/schedule` (window, timezone, days, gap), `POST /campaigns/{id}/email-accounts` (the pool) | one method becomes three calls; the provider keeps the single-method signature and routes each field. The never-activate guard stays in the provider, first line |
| 9 | `Instantly.rename_campaign(cid, name)` | `PATCH /campaigns/{id}` with exactly `{"name": …}` — the one sanctioned name write | **UNKNOWN**: no campaign-rename endpoint is documented; `settings` does not list `name` | if rename does not exist, `campaign_reconcile`'s `rename` action is unavailable on Smartlead and the reconciler must fall back to `create` + report the old campaign as an orphan. Settle this first — it changes §3 |
| 10 | `Instantly._patch_and_recover` | reads status, PATCHes, re-activates if Instantly's pause-on-any-PATCH fired; counts `reactivations` | Smartlead **documents** the same constraint: *"Cannot modify sequences while campaign is ACTIVE — pause first."* | the workaround becomes an explicit, documented pause → edit → resume wrapper (`POST /campaigns/{id}/status` with `PAUSED`, then `START`). The `reactivations` counter keeps its meaning and its report line. Note `STOPPED` is permanent — never use it as the pause value |

### 1.2 · `tools/ingest/dispatch.py` — outside the client (9)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 11 | `BUILTIN_VARS`, `resolve_required`, `missing_required` | `{{firstName}}/{{lastName}}/{{companyName}}/{{email}}` map to the payload's `first_name`/`last_name`/`company_name`/`email`; everything else is a custom variable matched on exact spelling | Smartlead renders `{{first_name}}`, `{{last_name}}`, `{{company_name}}`, `{{email}}` and `{{custom_field_key}}` | **the copy's variable names change.** `{{firstName}}` does not exist in Smartlead. Every one of the 35 campaigns' copy has to be rewritten at creation time — mechanically, by a rename map in the sequence writer, never by hand. `BUILTIN_VARS` becomes a per-provider table |
| 12 | `lead_payload(person, company, variables)` | builds the exact push body; judged second so the guard and the push can never disagree | same function, provider-shaped output | `custom_variables` → `custom_fields`; four Attio facts (`primary_location`, `linkedin`, `company_domain`, phone) promote out of custom fields into Smartlead's own lead fields. The build-first-judge-second rule is unchanged and non-negotiable |
| 13 | `use_case_token`, `LEGACY_USE_CASE` | last token of the campaign name = the use case; blocks re-entry | **unchanged** | the tab names are identical on both providers by construction (§3), so this keeps working with no edit at all. This is the single most important continuity fact in the migration |
| 14 | `REQUIRED_BCC = "crm@naironai.com"` | checked on the campaign's `bcc_list` | Smartlead has **no per-campaign BCC**. `bcc` is a field on the **email account** | the invariant survives, the check moves: a campaign "has BCC" iff every assigned sender account carries `crm@naironai.com` in its `bcc`. With one shared pool this is set once per mailbox and true for all 35 campaigns. `judge_campaign` is untouched because the provider fills `Campaign.bcc` from the accounts |
| 15 | `Dispatcher.__init__(attio, instantly)` | constructs `Instantly(dry_run=attio.dry_run)` | `Dispatcher(attio, provider=…)` | the parameter is renamed and defaults to the provider named by `SENDING_PROVIDER` in `.env`. Keep `instantly=` as a deprecated alias for one wave so nothing outside this package breaks |
| 16 | `Dispatcher._history(wanted)` | reads enrollment rows' `instantly_campaign_id` and `campaign_name` → `{tokens, campaign_ids}` | reads the **provider's own id column** | `campaign_name` → `tokens` is provider-independent and does all the re-touch work. `campaign_ids` only powers `push:already_enrolled`, which is empty on Smartlead day one and refills naturally |
| 17 | `Dispatcher.execute` | campaign gate → capacity read → batch allowlist → lead gate → assign → push guard → `needs_activation` from `status == 0` | unchanged except the status test | `status == 0` → `status == "draft"` on the normalised `Campaign`. Draft semantics are **identical**: Smartlead refuses `START` unless the campaign has ≥1 sequence, ≥1 email account and ≥1 lead, so push-then-activate stays the only possible order and `preflight:draft_needs_activation` keeps its meaning |
| 18 | `Dispatcher._enroll_and_push` | writes the enrollment row (incl. `instantly_campaign_id`), pushes, dequeues — in that order | same order | writes `provider` and `smartlead_campaign_id` too (§3). Ordering is load-bearing and does not change |
| 19 | `dispatch.verdict`, `main` | exit codes; prints "N Instantly pushes suppressed" | same | the string becomes the provider's name |

### 1.3 · `tools/ingest/segment.py` (1)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 20 | `flatten`, `_scalar`, `location` | every Attio fact → a flat scalar map; Instantly takes string/number/boolean/null only; `{{location}}` is an alias | unchanged | Smartlead `custom_fields` is also a flat scalar object. The only risk is the claimed 20-key cap (§7); we send ~25. If real, `flatten` needs an allowlist, which would end the "new personalization needs no deploy" property — **verify this before anything else** |

### 1.4 · `tools/ingest/preflight.py` (10)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 21 | `STATUS_NAME`, `SENDABLE_STATUS` | ints: `0 Draft, 1 Active, 2 Paused, 3 Completed, 4 Running Subsequences, -99/-1/-2 error`; sendable = 1 or 2 | strings: `DRAFTED, ACTIVE, PAUSED, STOPPED, ARCHIVED` (`COMPLETED` unverified) | the provider normalises both to our own words — `draft, active, paused, completed, stopped, unhealthy, unknown` — and `SENDABLE_STATUS` becomes `{active, paused}`. The **write** enum is different again: `POST /campaigns/{id}/status` takes `START` (not `ACTIVE`), `PAUSED`, `STOPPED` |
| 22 | `delays_ok(delays)` | a step's `delay` is the days to wait **AFTER** it; `[3, 5, 0]` is right, `[0, 3, 5]` sent two steps twenty minutes apart | Smartlead's `seq_delay_details.delay_in_days` is the wait **BEFORE** this step, measured from the previous one. Day 0/3/8 is `[0, 3, 5]` | **the semantics are exactly inverted, and the wrong literal is the exact bug that burned us twice.** The provider converts on both read and write (`after[i] = before[i+1]`, last `= 0`) so `delays_ok` is never edited. Every generated sequence gets a seed test before a real lead touches it |
| 23 | `steps`, `copy_texts`, `copy_variables`, `copy_required_vars`, `NON_LEAD_COPY_TOKENS` | reads `sequences[0].steps[].variants[]` with `subject`/`body`/`v_disabled`; excludes `{{accountSignature}}` and `{{RANDOM\|…}}` | `GET /campaigns/{id}/sequences` → `[{seq_number, subject, email_body, seq_delay_details, sequence_variants:[{subject, email_body, variant_label}]}]` | `body` → `email_body`; no `v_disabled` (a disabled variant has no representation — UNKNOWN); variants are a flat list per step. `{{accountSignature}}` is Instantly's own token and has **no Smartlead equivalent** — the 37 campaigns using it need a real signature set on each mailbox (`signature` on the email account) and the token dropped from the copy |
| 24 | `judge_campaign` | exists / status / delays / BCC / named senders / copy (empty subject, em dash, `COPY PENDING`) | **unchanged**, because it judges the normalised `Campaign` | only the sender-name sub-check changes: `first_name and last_name` on an Instantly account becomes "`from_name` is set and is not a bare email local-part" |
| 25 | `judge_lead` → `in_instantly` | refuses a lead any campaign already holds | same question via #5 | code renames to `in_campaign`; `reasons.PREFLIGHT_CODE` gains the new spelling and keeps the old one so historical reports still parse |
| 26 | `fetch_campaigns`, `check_campaigns` | one fetch per id; `strict` fails everything when there is no key | same posture | the strict rule stays exactly as it is: writing enrollment rows for a push that cannot be verified is the worse outcome |
| 27 | `fetch_accounts`, `fleet_capacity`, `HEALTHY_ACCOUNT_STATUS` | sums `daily_limit` over accounts with status 1 or 3; **reported, never enforced** | sums `max_email_per_day` over accounts that are not suspended | **a genuinely new operational fact**: Smartlead documents that a mailbox's daily limit is a **shared budget split across every campaign it is attached to**, not a per-campaign allowance. With one pool on 35 campaigns the reported capacity is the fleet total, not 35× it. Still reported, never enforced (decisions.md 09-14) |
| 28 | `fetch_membership`, `check_leads` | one membership fetch for the whole batch | one per email (#5) | ~100 extra requests per batch. At any plausible rate limit that is seconds, but it is the one place the migration gets slower |
| 29 | `fetch_lead_cap`, `WORKSPACE_LEAD_CAP = 25_000` | sums `leads_count` across campaigns against the workspace cap | plan-dependent: Base 2k, Pro 30k, **Unlimited Smart / Prime have no contact cap** | if Luka buys Unlimited Smart the cap disappears, `fetch_lead_cap` returns `None`, and `gate:lead_cap` simply never fires. Keep the code; make the limit a provider property instead of a module constant |
| 30 | `preflight.main` | `python3 -m tools.ingest.preflight CAMPAIGN_ID` | same, `--provider` flag | read-only by construction, unchanged |

### 1.5 · `tools/ingest/instantly_setup.py` (8)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 31 | `pm_campaigns()`, `PM_CAMPAIGNS`, `PM_PREFIXES` | ids from the Campaigns tab, hardcoded dict as the offline fallback | reads the tab's **new** `smartlead_id` column | the hardcoded fallback dict is Instantly-only history and stays frozen; a Smartlead run with no tab simply refuses rather than acting on stale ids |
| 32 | `active_pool`, `pool_stage` | pool eligibility from `status < 0`, `status == 2`, `warmup_status != 1`, `setup_pending`, missing sender name | from `is_suspended`, `warmup_enabled`, `warmup-stats.warmup_reputation`/`days_in_warmup`, empty `from_name` | the five closed reasons survive with new sources; `pool:setup_pending` has no Smartlead source and is retired (kept in the vocabulary so old reports still parse) |
| 33 | `DESIRED_SCALARS` | `text_only: True`, `insert_unsubscribe_header: True`, `link_tracking: False`, `open_tracking: False` | `send_as_plain_text: true`; tracking off = `track_settings: ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"]`; unsubscribe is a campaign toggle plus `unsubscribe_text` | **a real conflict needing Luka.** Smartlead documents that plain text strips **all** HTML *including the unsubscribe link*, and that `send_as_plain_text` can only be changed while the campaign is `DRAFTED`. So plain text and a one-click unsubscribe link are mutually exclusive, and the choice is permanent per campaign. See §6 |
| 34 | `_desired_schedule` | `{schedules:[{timing 09:00–18:00, days all 7, timezone America/Detroit}]}` | `POST /campaigns/{id}/schedule` `{timezone, days_of_the_week, start_hour, end_hour, min_time_btw_emails, max_new_leads_per_day}` | day numbering is **contradicted in Smartlead's own docs** (0=Sun vs 1=Mon, §7). And Smartlead warns that campaigns sharing a mailbox on *identical* schedules cause concurrent-trigger conflicts — double-sends or skipped sends, and a documented cause of account disconnection. **New design requirement: stagger `start_hour` across the 35 campaigns** rather than putting all of them on 09:00 |
| 35 | `build_patch` | the desired-state diff, empty = already conforming | same diff, three endpoints (#8) | unchanged in shape; `changed` entries gain the endpoint each field belongs to |
| 36 | `target_delays(n)`, `_replace_delays` | `[3] + [5]*(n-2) + [0]` in our after-semantics | `[0, 3, 5]` in Smartlead's before-semantics | one conversion in the provider; `target_delays` itself is never edited |
| 37 | `_verify_patch` | re-fetch after every PATCH and verify the whole patch — a 2xx that silently did nothing is a stop | same posture, three re-fetches | keep it. Smartlead documents that settings changes affect only future sends and that in-progress leads keep the old settings, so a read-back is the only proof |
| 38 | `discover`, `configure`, `main` | cross-check tab ids against a prefix rule; the empty-pool hard guard | unchanged | the guard that an empty pool issues **zero** writes rather than blanking `email_list` matters more on Smartlead, where the pool is a separate `DELETE` endpoint |

### 1.6 · `tools/ingest/campaign_reconcile.py` (9)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 39 | `read_tab`, `tab_rows`, `tab_campaign_ids`, `ID_COLUMN = "B"` | column B is the Instantly id; the only column this tool writes; J (`live`) is a human act | a second id column, `M` (§3) | `ID_COLUMN` becomes provider-selected. The single-cell write range is why no write here can flip a row live — keep it |
| 40 | `plan(rows, by_id, by_name)` | resolves each row to unchanged / rename / adopt / create; a declared id always beats a name match | unchanged pure function | it already handles "no id in the column, a campaign with the exact name exists → adopt", which is exactly the shape of the first Smartlead apply: 35 rows with an empty column M |
| 41 | `apply_actions` → rename | `Instantly.rename_campaign` | **UNKNOWN** (#9) | if no rename endpoint exists, `rename` degrades to `create` + orphan report on Smartlead |
| 42 | `apply_actions` → create | `POST /campaigns` with the full body in one call | `POST /campaigns/create` (name only) → `/sequences` → `/settings` → `/schedule` → `/email-accounts` | **one call becomes five.** Partial failure is now possible: a created campaign with no sequence. The apply stage needs a per-step verify and a resumable state, because the existing self-heal (next run adopts the campaign by name) would otherwise adopt a half-built one. Add `check:incomplete_build` to the check vocabulary |
| 43 | `build_create_body`, `CLONED_FIELDS`, `placeholder_sequences` | clones the source's sending config; content campaigns get a `COPY PENDING` literal | the equivalent settings/schedule bodies | `CLONED_FIELDS` remaps field by field; the `COPY PENDING` placeholder and its refusal are unchanged, and the content lane is still unapproved copy |
| 44 | `_verify_created`, `_canonical_sequences`, `_rejected_fields` | verify what was sent against what came back; booleans by truthiness; sequences canonically | same, per endpoint | `_rejected_fields` parses Instantly 400s that quote the offending key — Smartlead's error shape is UNKNOWN, so the retry-without-the-rejected-field path needs re-deriving |
| 45 | `judge_check` | missing id / shared id / name mismatch / `COPY PENDING` / missing vars / not configured (`bcc_list`, `text_only`, `email_list`) | same six | `bcc_list` becomes the account-level check (#14); `text_only` becomes `send_as_plain_text`; `email_list` becomes the assigned-accounts list |
| 46 | `orphans_stage`, `LANE_FIRST_TOKENS` | a campaign whose name looks like a tab row but is not in the tab. Reported, never deleted | unchanged | on a fresh Smartlead workspace this is empty on run one, which is a useful sanity signal |
| 47 | `main` | exit 0 only when the check stage is empty — the command IS the routing e2e test | unchanged | this is the acceptance command for the campaign-creation package |

### 1.7 · `tools/ingest/instantly_leads_cleanup.py` (6)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 48 | `CleanupClient.leads_in_campaign` | pages `POST /leads/list` per campaign | `GET /campaigns/{id}/leads` | paging shape differs |
| 49 | `CleanupClient.delete_lead` | `DELETE /leads/{id}`, **no** Content-Type header or the API rejects the empty body; no bulk route | `DELETE /campaigns/{id}/leads/{lead_id}` (campaign-scoped) | Smartlead's delete is per-campaign, not global; a global remove is `POST /leads/{id}/unsubscribe`, which is **documented as irreversible** — different tool, do not substitute it |
| 50 | `classify`, `run_select`, `DONE_STATUSES` | non-PM campaigns at status 2 or 3 | `PAUSED` / `STOPPED` / `COMPLETED` | trivial remap |
| 51 | `run_export` | writes every target campaign's leads to CSV under `context/research/data/instantly-exports/` | n/a | **this whole tool stays Instantly-only.** Its reason to exist is the 25k workspace cap; on Unlimited Smart there is no cap and nothing to free |
| 52 | `run_delete` | one request per lead, checkpointed | n/a | same |
| 53 | `_pm_campaign_ids` | the keep-list, from the tab | n/a | same |

### 1.8 · `tools/ingest/events.py` (7)

| # | Symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 54 | `INSTANTLY_EVENTS` (8 strings) | `email_sent, email_bounced, reply_received, lead_unsubscribed, lead_interested, lead_not_interested, lead_meeting_booked, campaign_completed` | `EMAIL_SENT, FIRST_EMAIL_SENT, EMAIL_OPEN, EMAIL_LINK_CLICK, EMAIL_REPLY, EMAIL_BOUNCE, LEAD_UNSUBSCRIBED, LEAD_CATEGORY_UPDATED, CAMPAIGN_STATUS_CHANGED, UNTRACKED_REPLIES, MANUAL_STEP_REACHED` | these **become our internal vocabulary**, unchanged, and each provider maps into them. Full map in §2.5. **The one that does not exist on Smartlead is `campaign_completed`** — the event that closes an enrollment row and starts the cooldown. See §2.6 |
| 55 | `handle_instantly` | digs `event_type`/`lead_email`/`campaign_id` out of the payload, then the same eight branches | `handle_smartlead` does the digging and the naming, then calls the **same** branch logic | the branch bodies (person values, enrollment values, engagement, Slack, Attio task) move into a shared `apply_event` and neither provider owns them |
| 56 | `_reply_sentiment`, `REPLY_SENTIMENT` | reads an `interest_status`-ish field off a reply payload | Smartlead carries sentiment in `LEAD_CATEGORY_UPDATED`, with **user-defined category names** | the map becomes configuration (`smartlead_categories.json`), not code: `{"Interested": "Interested", "Meeting Request": "Meeting booked", "Not Interested": "Not interested", …}` — set up once in the Smartlead UI and mirrored in the file |
| 57 | `_INTEREST` | three Instantly label events → `(interest, outcome, contact_status)` | one Smartlead event plus the category map | same three outcomes, one fewer event type |
| 58 | `EventSink.open_enrollment` | matches on `instantly_campaign_id` or `heyreach_campaign_id`, else the most recent open row | matches on the current provider's id column | one more `or` clause; the fallback is unchanged |
| 59 | `handle(source, payload, …)` | `source == "instantly"` / `"heyreach"`; event id from `id`/`event_id`/`uuid`, else timestamp, else a payload hash | `source == "smartlead"` added; event id from the **`X-Request-Id` header** | the header is a real delivery id and is strictly better than hashing the payload. It arrives from the Lambda, so `handle()` grows an optional `event_id=` argument; the existing fallback chain stays for everything else |
| 60 | `_campaign_completed` | closes the enrollment (`outcome = Completed - no reply`, `ended_date`) and starts the account's cooldown | **no equivalent event** | replaced by a deterministic sweep, §2.6 |

### 1.9 · Ingress, screening, vocabulary, planner, schema (12)

| # | File · symbol | Today | Smartlead | Difference / unknown |
|---|---|---|---|---|
| 61 | `deploy/lambda_handler.py` · `http()` `/webhook/{source}` | source from the path, shared secret in `?k=`, always replies 200, no signature check | `/webhook/smartlead` + **HMAC-SHA256 verification** of `X-Smartlead-Signature: sha256=<hex>` over the **raw** body | the raw bytes must be verified *before* `json.loads`, and Lambda Function URLs may deliver `isBase64Encoded: true` — decode first, verify the exact bytes. A bad signature is a `401`, not a 200. Keep `?k=` as a cheap outer gate |
| 62 | `deploy/lambda_handler.py` · `run_dispatch_job` | `Dispatcher(Attio(...), Instantly(dry_run=not apply))` | provider from `SENDING_PROVIDER` | one line; the Lambda env gains `SMARTLEAD_API_KEY` and `SMARTLEAD_WEBHOOK_SECRET` |
| 63 | `tools/web-uploader/api/webhook.ts` | `source !== 'instantly' && source !== 'heyreach'` → 400 | add `'smartlead'` | must forward the signature header through to the Lambda, or verify there |
| 64 | `tools/web-uploader/api/dispatch-execute.ts` | doc comment + the routing error string say "instantly campaign ids" | wording | cosmetic |
| 65 | `tools/ingest/screen.py` · `_blocking_enrollment` | reads `instantly_campaign_id` / `heyreach_campaign_id`; `running_campaign_ids` is the live-campaign feed, else a recency heuristic | reads the provider's id column too | the recency fallback is what actually runs today and is unaffected |
| 66 | `tools/ingest/reasons.py` | `preflight:in_instantly` in the closed `preflight` vocabulary; `PREFLIGHT_CODE` maps bare → full | add `preflight:in_campaign`, keep the old code | a closed vocabulary means the code is added before the station code that emits it |
| 67 | `tools/planner/sheet.py` · `read_campaigns` | `cell(1)` (column B) → `CampaignRow.campaign_id` | provider-selected column | one function, one line, gated on `SENDING_PROVIDER` |
| 68 | `tools/planner/route.py` · `matching_rows`, `routing_table`, `with_people` | routes to `row.campaign_id`; `route:no_campaign_id` when blank | **unchanged** | routing is by tab row, and the tab row is provider-independent. `routing.json` keeps its exact shape |
| 69 | `tools/planner/loop.py` · `_dispatch_counts` | reads `already_in_instantly` off the dispatch report | rename to `already_in_campaign`, read both | one key, two spellings, so old reports still parse |
| 70 | `tools/planner/writeback.py` · `went_ids` | reads `pushed` and the `push` stage's `passed` off the dispatch report | **unchanged** | the report contract is ours, not the provider's — this is the payoff of normalising the report |
| 71 | Attio · `campaign_enrollments` | `campaign_name`, `instantly_campaign_id`, `instantly_lead_id`, `sending_inbox`, `heyreach_campaign_id` | add `smartlead_campaign_id`, `smartlead_lead_id`, `provider` | create-only via `tools.ingest.schema apply --apply`; nothing is renamed, so Instantly history stays exactly where it is and stays readable |
| 72 | Outreach Planner · Campaigns tab | column B holds the Instantly id | add column M `smartlead_id`; rename the B header to `instantly_id` | §3 |

**Not touched:** `tools/finder/` (verified — no Instantly reference of any kind),
`tools/research/` except one docstring mentioning the Instantly template string.

---

## 2 · The target design

### 2.1 · One new module, one Protocol

`tools/ingest/provider.py` — the interface, the normalised dataclasses, and
the factory. Nothing in it talks to a network.

```python
SEND_EVENTS = ("email_sent", "email_bounced", "reply_received",
               "lead_unsubscribed", "lead_interested", "lead_not_interested",
               "lead_meeting_booked", "campaign_completed")

@dataclass(frozen=True)
class Variant:   subject: str; body: str; disabled: bool = False
@dataclass(frozen=True)
class Step:      delay_after_days: int; variants: list[Variant]
@dataclass(frozen=True)
class Account:   email: str; from_name: str | None; healthy: bool
                 daily_limit: int; warmed: bool; bcc: list[str]; raw: dict
@dataclass(frozen=True)
class Campaign:  id: str; name: str
                 status: str            # draft|active|paused|completed|stopped|unhealthy|unknown
                 steps: list[Step]      # delays ALWAYS in our after-semantics
                 senders: list[str]     # lowercased emails
                 bcc: list[str]         # however the provider expresses it
                 text_only: bool; unsubscribe_header: bool
                 link_tracking: bool; open_tracking: bool
                 schedule: Schedule | None; raw: dict
@dataclass(frozen=True)
class Event:     name: str              # one of SEND_EVENTS
                 email: str | None; campaign_id: str | None
                 event_id: str | None; interest: str | None; raw: dict
```

`Campaign` is what `preflight.judge_campaign` judges. That single fact is why
§1 has so many "unchanged" cells: the judges never learn which vendor is
behind them.

```python
class SendingProvider(Protocol):
    name: str                 # "instantly" | "smartlead"
    api_key: str | None
    dry_run: bool
    pushes_skipped: int
    reactivations: int

    # campaigns
    def campaign(self, cid: str) -> Campaign | None: ...
    def campaigns(self) -> list[Campaign]: ...
    def create_campaign(self, name: str, config: CampaignConfig) -> Campaign: ...
    def rename_campaign(self, cid: str, name: str) -> Campaign: ...
    def update_campaign(self, cid: str, patch: dict) -> dict: ...   # never `status`
    def activate(self, cid: str) -> None                            # the ONLY status write

    # sequences
    def set_sequence(self, cid: str, steps: list[Step]) -> None: ...

    # accounts
    def accounts(self) -> dict[str, Account]: ...          # keyed by lowercased email
    def assign_accounts(self, cid: str, emails: list[str]) -> None: ...

    # leads
    def add_lead(self, cid: str, lead: dict) -> bool: ...
    def campaigns_holding(self, emails: list[str]) -> dict[str, set[str]]: ...
    def pause_lead(self, cid: str, email: str) -> bool: ...
    def unsubscribe_lead(self, email: str) -> bool: ...

    # analytics
    def analytics(self) -> list[dict]: ...
    def lead_cap(self, incoming: int) -> dict | None: ...   # None = no cap on this plan

    # webhooks
    def verify_webhook(self, headers: dict, raw_body: bytes) -> bool: ...
    def normalise_event(self, payload: dict, headers: dict) -> Event | None: ...
```

`InstantlyProvider` is today's `class Instantly` renamed, with thin adapters
that build `Campaign`/`Account`/`Event` out of the raw dicts it already
fetches. **Zero behaviour change is the acceptance bar** — it exists so the
Instantly history stays readable (old enrollment ids, old run reports, the
copy-review generator) and so the refactor can be proven before a second
implementation lands. `SmartleadProvider` is the new one.

Selection: `SENDING_PROVIDER=smartlead` in `.env`, read once by a
`provider.get(dry_run=…)` factory. One switch, reversible, and no row-by-row
provider field — a split fleet (some campaigns here, some there) is a state
nobody wants to debug.

### 2.2 · What stays exactly as it is

- `routing.json` — `{segment key: {campaigns, require}}` plus the reserved
  `"people"` allowlist. Values are provider campaign ids as strings (Smartlead
  ids are integers; the provider stringifies them at the boundary).
- The **batch allowlist**, `dispatch:not_in_batch`, `picks_not_in_queue`.
- The **enrollment-first ordering** — row, then push, then dequeue.
- The **ledger law** and every stage vocabulary in `reasons.py`.
- `dispatch.verdict`'s exit-code table.
- The dispatch report's whole shape, which is why `tools/planner/writeback.py`
  and `loop.py` need one renamed key between them and nothing else.
- `use_case_token`, `LEGACY_USE_CASE`, and the enrollment `campaign_name`.

### 2.3 · Pre-flight, check by check

| Check | Instantly source | Smartlead source | Verdict |
|---|---|---|---|
| `exists` | `GET /campaigns/{id}` | the assembled `Campaign` | unchanged |
| `status` | int 1 or 2 | normalised `active`/`paused` | unchanged rule, new words. `draft` is still a **flag** (`preflight:draft_needs_activation`), never a failure, because Smartlead — like Instantly — refuses to activate a campaign with no leads |
| `delays` | `steps[].delay`, wait-after | `seq_delay_details.delay_in_days`, wait-before, inverted in the provider | `delays_ok` is not edited |
| `bcc` | `campaign.bcc_list` | every assigned account's `bcc` field | the invariant moves from the campaign to the pool; `judge_campaign` is not edited |
| `senders` | `email_list` + per-account `first_name`/`last_name` | assigned account ids + `from_name` | one sub-check re-derived |
| `copy` | empty subject, em dash, `COPY PENDING`, `{{var}}` extraction | same over `subject`/`email_body` | unchanged rule; the variable **names** change (#11) |

The hook variable is unchanged: `HOOK_VAR = "outreach_hook"` is a custom
field on both platforms, `uses_hook` is still "does the copy reference it",
and `gate:hook_not_approved` is still ours.

### 2.4 · The dispatch report and `needs_activation`

`needs_activation` is the go step's punch list: every Draft campaign this run
pushed at least one lead into. It survives verbatim; only the test changes
from `status == 0` to `status == "draft"`. Activation stays out of `execute`
— `provider.activate()` is the only status write in the codebase and no
dispatch path calls it.

One addition Smartlead forces: `report["provider"] = provider.name`, so a run
report from either era is self-describing. `report["already_in_instantly"]`
becomes `report["already_in_campaign"]`, written under **both** keys for one
wave so no reader breaks mid-migration.

### 2.5 · Event normalisation

Our eight internal names do not change. Smartlead maps in:

| Smartlead event | Our event | Notes |
|---|---|---|
| `EMAIL_SENT` | `email_sent` | subscribe to this one only |
| `FIRST_EMAIL_SENT` | — ignored | **do not subscribe**; both would fire on step 1 and double-count `emails_sent`. Enforced in code as well as in the subscription, exactly like `HEYREACH_IGNORED` — a dashboard lets anyone re-add it in two clicks |
| `EMAIL_REPLY` (aliases `EMAIL_REPLIED`, `LEAD_REPLIED`) | `reply_received` | `reply_body` → the reply text; sentiment does **not** ride here |
| `EMAIL_BOUNCE` (aliases `EMAIL_BOUNCED`, `LEAD_BOUNCED`) | `email_bounced` | payload fields UNKNOWN — no sample published |
| `LEAD_UNSUBSCRIBED` | `lead_unsubscribed` | identity is `lead_email`, **not** `to_email` |
| `LEAD_CATEGORY_UPDATED` | `lead_interested` / `lead_not_interested` / `lead_meeting_booked` | resolved through `smartlead_categories.json`; an unmapped category is `events:ignored_event`, never a guess |
| `CAMPAIGN_STATUS_CHANGED` | — not a lead event | used to refresh a campaign's cached status; never closes an enrollment |
| `EMAIL_OPEN`, `EMAIL_LINK_CLICK` | — ignored | tracking is off by policy |
| `UNTRACKED_REPLIES`, `MANUAL_STEP_REACHED` | — ignored | |
| *(none)* | `campaign_completed` | **the gap** — §2.6 |

Identity and keys: `to_email` (or `lead_email`) → our `lead_email`;
`campaign_id` (int) → str; `sequence_number` → `step_reached`. The event id
comes from the `X-Request-Id` header, which is a real delivery id and replaces
today's payload-hash fallback for this source.

The three event names Smartlead spells three different ways across its own
docs are all accepted by the normaliser. That costs nothing and removes a
whole class of silent misses.

### 2.6 · The `campaign_completed` gap, and how it is closed

Instantly fires `campaign_completed` when a lead finishes the sequence. That
event does three things: sets `outcome = "Completed - no reply"`, sets
`ended_date`, and starts the account's cooldown. **Smartlead publishes no such
event.** Nothing else in the map covers it.

Three ways to close it; take the third.

1. Poll `campaign_lead_stats.completed` — a count, not ids. Useless for
   closing a specific row.
2. Poll per-lead status through the campaign leads endpoint — plausible, but
   the response shape is UNKNOWN and it is 35 paged reads a day.
3. **Derive it.** We own the sequence: three steps, day 0/3/8. An enrollment
   with `first_sent` set, `outcome = Active`, no reply, and
   `first_sent + 8 + REPLY_WINDOW_DAYS(7)` in the past is completed. That is
   deterministic, needs no endpoint, and is exactly what the event meant.

So: `tools/ingest/sweep_completed.py`, a ledgered daily job that closes those
rows and stamps the company's cooldown, reusing `_campaign_completed`'s body
unchanged. It is provider-agnostic and would have been worth building anyway
— `06-instantly-dispatch.md` already records that `campaign_completed` was
never subscribed for most of the CRM's life and 10,118 rows sat at Active
because of it.

Graceful degradation in the meantime: `account_state.account_view` already
treats an enrollment with no activity inside `REPLY_WINDOW_DAYS` as not
active, so the account state machine keeps working even before the sweep
exists. What is missing without it is the explicit row close, not the gate.

### 2.7 · The Lambda webhook route

```
POST /webhook/smartlead?k=<WEBHOOK_SECRET>
  headers: X-Smartlead-Signature: sha256=<hex>
           X-Request-Id: <delivery id>
           X-Webhook-Level: user|client|campaign
```

Order of operations, and it matters:

1. `?k=` check first — a cheap outer gate that costs nothing and keeps
   scanners out of the crypto path.
2. Take the **raw** body bytes. Function URLs may set `isBase64Encoded: true`;
   decode to bytes before anything else. Never `json.dumps(json.loads(body))`
   — re-serialising changes the bytes and the HMAC fails.
3. `hmac.new(SMARTLEAD_WEBHOOK_SECRET, raw, sha256).hexdigest()` compared with
   `hmac.compare_digest` against the hex after `sha256=`. A mismatch is a
   **401**, not a 200 — we want a bad signer to stop, and Smartlead treats 4xx
   as a permanent failure with no retry, which is correct here.
4. `json.loads`, then `events.handle("smartlead", payload, Attio(dry_run=False),
   event_id=headers["x-request-id"])`.
5. Any handler exception still returns **200** with the error in the body, for
   the reason already written into the Lambda: a 500 makes the provider retry
   forever on a payload we will never parse.

Retries are documented as 1 min / 5 min / 30 min, three attempts (one
Smartlead page says 1/5/15/60/360 with five attempts — §7). Either way the
`X-Request-Id` dedupe on the ledger makes a retry a no-op, which is the
behaviour that already exists for duplicate event ids.

`POST /campaigns/{id}/webhooks/retrigger-failed-events {fromTime, toTime}`
exists and is the recovery tool for a Lambda outage. Nothing like it exists on
Instantly. Worth a one-line CLI.

Subscription level: Smartlead supports `association_type: user` (every
campaign, one webhook) as well as per-campaign. **Use `user`.** One webhook
instead of 35 means a new campaign is never silently unmonitored — the exact
failure mode that left `campaign_completed` unsubscribed for months.

---

## 3 · Data migration

### 3.1 · The Campaigns tab gets a second id column, not a provider column

Header today, verified live 2026-09-15: `A name · B id · C niche · D sub-niche ·
E level · F persona · G size · H use-case · I vars · J live`. (Superseded
2026-09-30: Luka deleted column J `live` and inserted column B `Status`
(Live / Planning / Archived), shifting B–I right by one; see
`status-board.md` and `04-decision-layer.md` for the layout as it stands
today.)

| Change | Why |
|---|---|
| rename the **B** header to `instantly_id` | column B keeps every Instantly id, frozen. History stays readable, the copy-review doc keeps resolving, and a rollback is a one-line env change |
| add **M** `smartlead_id` | the new provider's ids |
| `SENDING_PROVIDER` in `.env` selects which column is authoritative | `campaign_reconcile.ID_COLUMN` and `planner.sheet.read_campaigns` are the only two readers |

**Not a per-row `provider` column.** A row-level choice permits a split fleet
— half the campaigns sending from one vendor, half from the other, with the
cross-lane exclusion silently unable to see across the split. One switch for
the whole system is simpler, and the thing we actually want.

Column **J (`live`)** was never written by any tool; flipping a row live
stayed a human act after `preflight.py` passes. As of 2026-09-30 that boolean
is gone — column B is `Status` (Live / Planning / Archived) and setting a row
to Live is still a human act, still gated on pre-flight passing.

### 3.2 · The 35 campaigns, recreated by an extended `campaign_reconcile`

The reconciler already does exactly this job, and it is already idempotent and
name-keyed. It needs three changes, not a rewrite:

1. **Provider-aware id column** (`ID_COLUMN` from `SENDING_PROVIDER`).
2. **A five-call create** instead of one POST (#42): `POST /campaigns/create`
   → `POST /campaigns/{id}/sequences` → `/settings` → `/schedule` →
   `/email-accounts`. Each step verified by read-back, as `_verify_created`
   already insists. A campaign that exists with no sequence must be a stop
   (`check:incomplete_build`), because the existing self-heal — *next run
   adopts the campaign with the exact name* — would otherwise adopt a
   half-built campaign and call the tab reconciled.
3. **A copy source**, because there is no sibling campaign to clone from on an
   empty workspace. The source is
   `context/strategy/campaign-copy-review-2026-09-15.md`, which is the 35
   campaigns' copy and config rendered verbatim, per campaign, with subject
   and body for every step and variant. A parser reads its `###` sections;
   the campaign name in the heading is the key, so the tab and the doc join
   on the name with nothing to guess.

What the copy doc gives us, and it is enough: 24 sales campaigns (1 step, 2
variants each), 4 podcast and 4 mentorship (3 steps, 3 variants), 3 content
(3 steps, `COPY PENDING` placeholder, still unapproved). Status, senders,
`bcc_list`, `text_only`, `daily_limit`, `email_gap`, delays per step and the
schedule window are all in each section's config table.

Three transformations happen on the way in, and each is mechanical:

| Transform | From | To |
|---|---|---|
| variable names | `{{firstName}}`, `{{lastName}}`, `{{companyName}}` | `{{first_name}}`, `{{last_name}}`, `{{company_name}}` |
| signature token | `{{accountSignature}}` (37 campaigns) | dropped from the body; a real `signature` is set on each mailbox instead |
| delays | our after-semantics `[3, 5, 0]` | Smartlead's before-semantics `[0, 3, 5]` |

`{{personalization}}` stays exactly as it is: three `sales/Leasing/*/owner-report`
campaigns reference it, Attio has no attribute that can fill it, and their
leads are correctly held `push:missing_variable` today. Do not invent a value
for it during the migration — carrying the defect across unchanged is the
honest move, and it is already recorded in `tools/ingest/CLAUDE.md`.

Idempotence is inherited: run it dry, read the `check` stage, run it with
`--apply`, run it dry again and the check stage must be empty. That command
**is** the routing e2e test and it is the acceptance for the campaign package.

### 3.3 · Attio enrollments keep their Instantly history

Three create-only attributes on `campaign_enrollments`, via
`tools.ingest.schema apply --apply`:

| Attribute | Type | Writer |
|---|---|---|
| `smartlead_campaign_id` | text | dispatch |
| `smartlead_lead_id` | text | event ingress |
| `provider` | select (`instantly`, `smartlead`, `heyreach`) | dispatch |

Nothing is renamed and nothing is backfilled. `instantly_campaign_id` keeps
every historical row; new rows carry `provider = smartlead` and the new id.
`EventSink.open_enrollment` gains one `or` clause and matches on whichever id
the event carries.

### 3.4 · Why `use_case_token` and `campaign_name` stay valid

This is the load-bearing continuity argument, and it is worth stating plainly.

- The re-touch rule ("this person has already been through this use case")
  reads `use_case_token(enrollment.campaign_name)` — the **last slash token of
  the campaign name**, never an id.
- `campaign_reconcile` creates every Smartlead campaign with the **exact tab
  name**, the same string Instantly carries today.
- Therefore a person who sat in `podcast/L4/Owner/11-250/podcast` on Instantly
  is still blocked from the identically named Smartlead campaign, with **zero
  code changes and zero backfill**.
- `LEGACY_USE_CASE` still maps the three pre-rename names
  (`podcast-invite` → `podcast`, `advisor-invite` → `mentorship`,
  `dom-owner-report` → `owner-report`) and is untouched.

The only history that does **not** carry over is `push:already_enrolled`,
which compares against the exact campaign **id**. On Smartlead that set is
empty on day one and refills naturally. It is a self-heal for a half-finished
run, not a suppression rule, so an empty set on day one costs nothing.

---

## 4 · Fleet plan

The fleet decisions are Luka's, taken on 2026-09-16 at 04:00 and 04:20:

- **The 57 working Instantly inboxes are written off.** Every one is
  `is_managed_account = true` across 19 `nairon*` domains — Instantly owns the
  mailbox, not us, and there is nothing to export. This is the real cost of
  leaving and it is already accepted.
- **New mailboxes come from Jay as before** — Microsoft 365 or Google,
  connected to Smartlead by OAuth, or by SMTP credentials. Mailbox-infra
  vendor research was stopped as unneeded.
- **Sizing for ~30,000 sends a month: 150–220 mailboxes at 10–15 sends a day
  after warmup.**

### 4.1 · Three sources, three connection paths

| Source | Count | How it connects | Notes |
|---|---|---|---|
| Restored Microsoft 365 mailboxes | up to 147 | `POST /email-accounts/save-oauth` with `type: OUTLOOK` | deleted from the tenant on 09-11; restore window runs to about 10-11. **Restoring them is Luka's, and it is time-boxed** |
| Google inboxes | 15 | `POST /email-accounts/save-oauth` with `type: GMAIL` | `.env` already holds `GMAIL_OAUTH_CLIENT_ID` / `_SECRET` |
| New mailboxes from Jay | the balance to 150–220 | OAuth, or `POST /email-accounts/save` with SMTP/IMAP credentials | new domains need DNS and a full warmup runway |

**OAuth is available through the API** — `save-oauth` takes
`{access_token, refresh_token, expiry_date, scope, token_type}` plus
`use_whitelabel_credentials` (Smartlead's own OAuth app, or ours). We obtain
the tokens through the normal Google/Microsoft consent flow; Smartlead stores
and refreshes them. So mailbox connection is scriptable, not 200 clicks.

### 4.2 · Warmup

`POST /email-accounts/{id}/warmup` takes `warmup_enabled`,
`total_warmup_per_day`, `daily_rampup`, `reply_rate_percentage`;
`GET /email-accounts/{id}/warmup-stats` returns `total_sent`, `total_inbox`,
`total_spam`, `warmup_reputation`, `days_in_warmup`.

Proposed settings, and they are a proposal, not a decision: warmup on from the
moment a mailbox connects, `daily_rampup` on, `total_warmup_per_day` ~20,
`reply_rate_percentage` ~30. A mailbox joins the sending pool only when
`days_in_warmup >= 14` and `warmup_reputation` is good — that rule replaces
Instantly's `warmup_status == 1` in `active_pool` and is the one place fleet
readiness is decided.

**The ~3 week ramp is the real schedule risk**, not the code. It runs in
parallel with every work package below, so it is on the critical path only if
it starts late. Restoring the M365 mailboxes and connecting them is therefore
package 0 in wall-clock terms even though it is not a code package.

### 4.3 · One shared pool, and the thing Smartlead changes about it

`POST /campaigns/{id}/email-accounts {"email_account_ids": [...]}` — the same
pool attached to all 35 campaigns, which is Luka's standing decision
("Mailboxes: one shared pool for everything").

Two Smartlead facts that change how that pool behaves, both documented:

1. **A mailbox's daily limit is a shared budget split across every campaign it
   is attached to**, not a per-campaign allowance. 200 mailboxes × 12/day is
   ~2,400 sends a day across the whole system, however many campaigns share
   them. Our capacity number is already reported-never-enforced, so no gate
   changes — but the number in the report now means something different and
   `fleet_capacity`'s docstring has to say so.
2. **Campaigns sharing a mailbox on identical schedules cause concurrent
   trigger conflicts** — double-sends or skipped sends, and a documented cause
   of account disconnection. Every one of our 35 campaigns is on 09:00–18:00
   America/Detroit today. **Stagger `start_hour` across them** — 09:00, 09:20,
   09:40 by lane, or a deterministic offset from the row number. This is a new
   requirement the migration introduces and it belongs in `_desired_schedule`.

### 4.4 · BCC to `crm@naironai.com`

Set `bcc` on **every mailbox** at connection time, not on campaigns. One shared
pool means one setting per mailbox covers all 35 campaigns, and the pre-flight
check reads it back off the accounts (#14). Every send still lands in the
person's Attio timeline, which is the invariant that matters.

---

## 5 · Work packages, in order

Six packages, **7.5 engineering days**, inside the research's own 4–6 day
estimate plus the completion sweep it did not scope. Calendar is gated by
mailbox warmup (~3 weeks), which runs in parallel and starts at package 0.

Every package obeys the standing rules: dry run is the default, `--apply` is
the only thing that writes, live sends only on Luka's go per batch, one commit
per package on `main`, a run report under `tools/<tool>/runs/`, and a fixture
row for every new stop reason before the station code that emits it.

Acceptance runs against a Smartlead account whose key is `SMARTLEAD_API_KEY`
in `.env`. Fixture tests never call a live vendor.

### Package 0 — Luka, not code (start immediately, wall-clock critical path)

Restore the 147 M365 mailboxes before the ~10-11 window closes; buy the
Smartlead plan; put `SMARTLEAD_API_KEY` in `.env`. Nothing below can be
accepted without the key, and nothing can go live without warmed mailboxes.

### WP10 — `SendingProvider` + `InstantlyProvider` (refactor, zero behaviour change)

- **Files:** `tools/ingest/provider.py` (new), `tools/ingest/instantly.py`
  (new — `class Instantly` moves here, `dispatch.py` re-exports it),
  `dispatch.py`, `preflight.py`, `instantly_setup.py`,
  `campaign_reconcile.py`, `instantly_leads_cleanup.py`,
  `deploy/lambda_handler.py`, `tools/ingest/test_provider.py` (new),
  `tools/ingest/CLAUDE.md`.
- **Acceptance:**
  - `python3 -m tools.ingest.test_ingest` (20 tests, green)
  - `python3 -m tools.ingest.test_preflight`
  - `python3 -m tools.ingest.test_provider`
  - `python3 -m tools.ingest.instantly_setup --selftest`
  - `python3 -m tools.ingest.campaign_reconcile --selftest`
  - `python3 -m tools.ingest.instantly_leads_cleanup --selftest`
  - `set -a && . ./.env && set +a && python3 -m tools.ingest.dispatch execute "$(ls -t tools/planner/runs/*-routing.json | head -1)" --label wp10-parity` — the report must match the last pre-refactor dry run field for field except timestamps and `provider`
- **Estimate:** 1 day.

### WP11 — `SmartleadProvider`

- **Files:** `tools/ingest/smartlead.py` (new),
  `tools/ingest/fixtures/smartlead/*.json` (new, recorded responses),
  `tools/ingest/test_smartlead.py` (new), `reasons.py`, `tools/ingest/CLAUDE.md`.
- **Scope:** the whole `SendingProvider` surface against
  `https://server.smartlead.ai/api/v1`, `?api_key=`, exponential backoff on
  429, the delay inversion on read and write, the assembled `Campaign`, the
  account-level BCC, the campaign-holding lookup, and a `--smoke` CLI that
  creates one throwaway campaign, sets a 3-step sequence, reads it back and
  proves the delay conversion round-trips.
- **Acceptance:**
  - `python3 -m tools.ingest.test_smartlead` (fixtures only, no network)
  - `set -a && . ./.env && set +a && python3 -m tools.ingest.smartlead --smoke`
    — creates `zz-smoke/<date>`, prints the resolved answers to every §7
    question, and deletes nothing
- **Estimate:** 1.5 days.

### WP12 — The 35 campaigns in Smartlead

- **Files:** `tools/ingest/copy_doc.py` (new — parse
  `context/strategy/campaign-copy-review-2026-09-15.md`),
  `campaign_reconcile.py`, `instantly_setup.py`, `tools/ingest/CLAUDE.md`,
  Campaigns tab column M.
- **Scope:** the five-call create, per-step read-back verification,
  `check:incomplete_build`, the three copy transformations (variable names,
  signature token, delay inversion), the `COPY PENDING` placeholder for the
  content lane, and the id write-back into column M.
- **Acceptance:**
  - `python3 -m tools.ingest.campaign_reconcile --selftest`
  - `set -a && . ./.env && set +a && python3 -m tools.ingest.campaign_reconcile --label wp12-dry` — exits non-zero, listing 35 `check:missing_id`
  - `… --apply --label wp12-apply` then `… --label wp12-verify` — the second
    run's `check` stage must be **empty** and exit 0
  - `python3 -m tools.ingest.preflight <every column-M id>` — every campaign
    passes except the three content rows, refused on `COPY PENDING`
- **Estimate:** 1.5 days.

### WP13 — Fleet: connect, warm, pool, BCC, stagger

- **Files:** `tools/ingest/fleet.py` (new — connect/warm/report),
  `instantly_setup.py` (pool + config, provider-aware), `tools/ingest/CLAUDE.md`.
- **Scope:** OAuth connect for M365 and Google from a credentials file, SMTP
  connect for the rest, warmup settings, the `days_in_warmup >= 14` pool rule,
  `bcc = crm@naironai.com` on every mailbox, the shared pool assigned to all 35
  campaigns, and staggered `start_hour` per campaign.
- **Acceptance:**
  - `python3 -m tools.ingest.instantly_setup --selftest`
  - `set -a && . ./.env && set +a && python3 -m tools.ingest.fleet report` —
    prints mailboxes, warmup days, reputation, daily limit, BCC set y/n
  - `… python3 -m tools.ingest.instantly_setup --label wp13-dry` then `--apply`
    — every campaign conforms, `pool` stage balanced, zero campaigns with an
    empty sender list
- **Estimate:** 1 day of code. Ops and the ~3-week ramp run alongside.

### WP14 — Webhooks, event normalisation, completion sweep

- **Files:** `events.py`, `deploy/lambda_handler.py`,
  `tools/web-uploader/api/webhook.ts`, `tools/ingest/sweep_completed.py` (new),
  `tools/ingest/smartlead_categories.json` (new), `reasons.py`,
  `tools/ingest/CLAUDE.md`, `context/process/01-crm-schema.md`.
- **Scope:** the `user`-level webhook subscription, HMAC-SHA256 verification
  over raw bytes (base64-aware), `X-Request-Id` as the ledger row id, the
  event map of §2.5 including the `FIRST_EMAIL_SENT` refusal, the category
  map, and the deterministic completion sweep.
- **Acceptance:**
  - `python3 -m tools.ingest.events --selftest` — one fixture per Smartlead
    event, plus a bad-signature fixture that must 401 and a replayed
    `X-Request-Id` that must be a no-op
  - `python3 -m tools.ingest.sweep_completed --selftest`
  - `set -a && . ./.env && set +a && python3 -m tools.ingest.sweep_completed`
    — dry, balanced, names the rows it would close
  - a live seed send into `zz-smoke/<date>` with a real reply, proving
    sent → replied → Attio, and the crm@ BCC landing in the timeline
- **Estimate:** 1.5 days.

### WP15 — Cutover

- **Files:** `.env` (`SENDING_PROVIDER=smartlead`), `tools/ingest/schema.py`,
  `tools/planner/sheet.py`, `loop.py`, `writeback.py`,
  `context/process/06-instantly-dispatch.md`, `status-board.md`,
  `loop-ledger.md`, `decisions.md`.
- **Scope:** the three Attio attributes, the provider-selected tab column, the
  renamed report key under both spellings, the docs, then the whole loop dry
  on the pinned 25-account cohort.
- **Acceptance:**
  - `python3 -m tools.ingest.schema check` — the three new attributes exist
  - `python3 -m tools.planner.test_planner`, `…test_route_run`,
    `…test_sheet_writeback`, `…test_loop`
  - `set -a && . ./.env && set +a && python3 -m tools.planner plan --accounts 25 --cohort`
    then `python3 -m tools.ingest.dispatch execute routing.json --label wp15-dry`
    — balanced at every stage, zero `route:campaign_failed_preflight`, the
    funnel within the measured range from `08-whole-loop-run.md`
  - **then stop.** The live push is Luka's go, per batch, as always
- **Estimate:** 1 day.

### Later, deliberately not now

Lead push batching (400 per request, ~100× fewer requests) changes the
enroll-then-push ordering and buys nothing at 100 leads a batch. It is a
separate package after the first live batch proves clean.

---

## 6 · Risks, and what needs Luka

### 6.1 · The five real risks

| # | Risk | Why it bites | Mitigation |
|---|---|---|---|
| 1 | **The delay inversion** | the exact class of bug that double-sent both September campaigns, now with the literal reversed. `[3,5,0]` written into Smartlead means day 0/3/8 becomes something else entirely | one conversion site in the provider; a round-trip fixture; and a real seed test on `zz-smoke` before any lead. `decisions.md` retired the seed test as a standing step — **re-instate it for this migration only**, because the semantics changed |
| 2 | **Plain text vs the unsubscribe link** | Smartlead strips all HTML including the unsubscribe link when `send_as_plain_text` is on, and the setting is only changeable while `DRAFTED`. Text-only is our deliverability posture; one-click unsubscribe is Google/Yahoo bulk-sender compliance. They are mutually exclusive and the choice is permanent per campaign | Luka's call, §6.2. Whatever he picks, it is set at create time in WP12 and cannot be changed later without recreating the campaign |
| 3 | **Warmup calendar, not code** | ~3 weeks from a connected mailbox to a sending one. The engineering finishes long before the fleet does | start package 0 now; the M365 restore window closes about 10-11 and cannot be reopened |
| 4 | **Half-built campaigns** | one POST becomes five, so a campaign can exist with no sequence, and the reconciler's self-heal would adopt it as done | `check:incomplete_build` plus per-step read-back, in WP12's acceptance |
| 5 | **Smartlead's docs contradict themselves** in six places (§7) | building on the wrong branch of a contradiction is a silent defect, not an error | WP11's `--smoke` resolves every one of them against the live API before WP12 writes anything real |

### 6.2 · Decisions only Luka can make

1. **Which Smartlead plan.** Pro $94/mo (30,000 contacts, 90,000 sends) or
   Unlimited Smart $174/mo (unlimited contacts, 150,000 sends). Mailboxes are
   unlimited on every tier. At ~15,000 fresh contacts a month, Pro's 30k
   contact ceiling is about two months of runway before the same pruning
   treadmill we just left. Unlimited Smart deletes `fetch_lead_cap`,
   `gate:lead_cap` and the whole cleanup tool from the system's worry list.
   **Recommendation: Unlimited Smart.** Which tier includes API access is
   **not documented** — confirm before paying.
2. **Plain text or the unsubscribe link** (risk 2). Permanent per campaign.
3. **The M365 restore.** 147 mailboxes, window to about 10-11, his tenant.
   This is the single most time-critical item in the plan.
4. **`SMARTLEAD_API_KEY` in `.env`** and `SMARTLEAD_WEBHOOK_SECRET` in the
   Lambda environment. No acceptance command runs without the first.
5. **The $400 Instantly balance** and the Instantly subscription itself are
   his to handle. Nothing in this plan touches the Instantly account, and
   `InstantlyProvider` keeps reading history whether the subscription lives or
   not — but a cancelled workspace loses the API, so **export anything still
   wanted from Instantly before cancelling**. The 14 non-lane campaigns are
   already exported under `context/research/data/instantly-exports/`; the 35
   lane campaigns are captured verbatim in the copy review doc.
6. **Mailbox infrastructure** is already answered (2026-09-16 04:20: from Jay,
   M365/Google, OAuth or SMTP; vendor research stopped). Listed here only so
   the answer is not re-litigated.

---

## 7 · What the docs could not settle — the WP11 smoke list

Smartlead publishes two overlapping doc trees that disagree with each other,
and in several places with themselves. Every item below is a real fork in the
design. `python3 -m tools.ingest.smartlead --smoke` exists to answer all of
them in one run, before WP12 writes anything.

| # | Question | Why it matters |
|---|---|---|
| 1 | Does a campaign **rename** endpoint exist? | `campaign_reconcile`'s `rename` action, and drift repair forever after |
| 2 | Does `GET /leads/?email=` list **every** campaign membership? | the cross-lane exclusion — the whole point of `preflight:in_campaign` |
| 3 | `custom_fields` key cap — 20, or more? | we send ~25. A real cap of 20 ends "a new personalization idea is an Attio write plus a line of copy, never a deploy" |
| 4 | Lead-list max per request — 400 (Smartlead's own spec) or 100 (third-party wrappers)? | only matters for the later batching package, but settle it while the smoke campaign exists |
| 5 | Schedule day numbering — `0 = Sunday` or `1 = Monday`? | both appear on official pages. Wrong means sending on the wrong days |
| 6 | `track_settings` values — `DONT_EMAIL_OPEN` or `DONT_TRACK_EMAIL_OPEN`? | wrong means tracking silently stays on, against policy |
| 7 | Which webhook API is current — per-campaign `POST /campaigns/{id}/webhooks`, or global `POST /webhook/create` with `association_type`? | the `user`-level subscription of §2.7 depends on the second existing |
| 8 | Where does the webhook **signing secret** come from? | nothing works without it |
| 9 | Retry schedule — 1/5/30 min × 3, or 1/5/15/60/360 min × 5? | recovery expectations after a Lambda outage |
| 10 | Real rate limits (the `/guides/rate-limits` table contradicts the FAQ and the helpcenter) | do not hard-code either; implement backoff and measure |
| 11 | Bounce payload field names — no sample is published anywhere | `email_bounced` writes `email_verification = Invalid`. Guessing here corrupts the CRM |
| 12 | Exact analytics endpoint paths and response shape | the lead-cap counter and the per-campaign report line |
| 13 | Can one mailbox be attached to many campaigns? | *(documented yes, with the shared-daily-limit caveat — confirm the caveat's arithmetic on the smoke campaign)* |
| 14 | Is API access gated to a plan tier? | affects which plan Luka buys |

---

## Cross-links

- The decision: `context/process/decisions.md`, 2026-09-16 04:00 and 04:20
- What runs today: `context/process/06-instantly-dispatch.md`
- The platform comparison this reverses, and its migration estimate:
  `context/research/outreach-platforms-2026-09-16.md`
- The 35 campaigns' copy and config, verbatim — the creation source:
  `context/strategy/campaign-copy-review-2026-09-15.md`
- The module map and the gotchas: `tools/ingest/CLAUDE.md`
- The test law every package signs: `context/process/e2e-tests.md`
- Package 1's machine-readable spec: `context/process/wp-specs.json` → `WP10`

## 6 · State of the migration (2026-09-16 00:47 Dubai)

| Package | State | Proof |
|---|---|---|
| WP10 provider layer | done | `tools/ingest/test_provider.py` 57; parity run `2026-09-15-wp10-parity-2.json` |
| WP11 Smartlead provider | done | 38 tests; live smoke `2026-09-15-smartlead-smoke-9.json`; variant probe `2026-09-15-smartlead-variant-probe.json` |
| WP12 35 campaigns | **done** | `2026-09-15-campaign-reconcile-wp12-apply-adopt-apply.json`: 35 adopted, 35 configured, ids in column K; workspace holds exactly 35 |
| WP13 fleet | built, waits for mailboxes | `2026-09-16-wp13-apply-2-apply.json`: configure 35 × `setup:no_active_senders`; `fleet report` 0 of 0 |
| WP14 webhooks | **live** through the Vercel proxy | `2026-09-16-vercel-smartlead-smoke.json` (4/4); subscription 855794 (`-smartlead-webhook-repoint.json`) |
| WP15 cutover | running (`workflows/wave-smartlead-15.js`) | Attio attributes created (`2026-09-15-schema-check-194826.json` 11/11) |

What the live runs changed in the design above:

- **A/B variants are written**, not dropped: `POST /campaigns/{id}/sequences` takes `seq_variants` (labels A, B, C) with `variant_distribution_type: MANUAL_EQUAL` per step; the GET returns `sequence_variants`. §2.1's single-variant assumption is retired; `campaign_reconcile --variant-policy` defaults to `all`.
- **Schedule writes need `days_of_the_week`** (0 = Sunday; we send 1–5) besides the window and timezone; read-back lives under `scheduler_cron_value`.
- **Re-runs adopt by name**: an empty column K plus exactly one same-name campaign is adopted (`match:adopted_by_name`); two same-name campaigns stop the row (`match:ambiguous_name`). This is what made the second apply safe after the first one created 35 campaigns and then failed on the schedule write.
- **Ingress is the Vercel proxy** (`/api/webhook?source=smartlead&k=…`), not the Lambda Function URL: anonymous Function URL calls are refused account-wide before the function runs. §2.7's route is unchanged; only the public hop differs.
- **Signature secret**: Smartlead documents `X-Smartlead-Signature` but not where the secret comes from and the create response carries none. The route runs token-only (`events:token_only_auth`) and flags any signature it cannot verify (`events:signature_unverified`) until a secret exists.
- **Slack**: the positive-reply DM needs `SLACK_WEBHOOK_URL` in the Lambda environment; without it the Attio task and durable follow-up still happen.
- **deploy.sh**: the `Variables={…}` shorthand breaks on values containing `=`; WP15 moves it to `--environment file://`.

Still blocked outside the repo: mailboxes from Jay's platform (fleet configure, staggered starts, warmup), Luka's cutover go per batch, `SLACK_WEBHOOK_URL`, key rotation.

Added after the first cutover pass (2026-09-16, 04:xx Dubai):

- **A failed push rolls back in the same run.** `Dispatcher` closes the enrollment as `Never sent` (new option on `campaign_enrollments.outcome`) and restores the company's prior state unless someone at that company was pushed; `account_state.account_view()` and the planner's `tried_use_cases` ignore `Never sent` rows. `tools/ingest/enrollment_repair.py` cleans up after any older incident (the 09-15 Instantly push left 55 such rows; repaired).
- **The go checklist is a tool.** `python3 -m tools.ingest.cutover` evaluates ten live items with an owner per blocker (Jay, Luka, orchestrator) and persists a ledgered report; `--strict` exits 1 while go is false.
- **Cohort proof after repair.** Planner on the pinned 25: 25 accounts → 100 filled → 82 routed (WP8 baseline), 18 `route:sub_niche_excluded`; dispatch dry run reaches pre-flight on all 35 Smartlead ids and stops only on empty sender lists (`tools/ingest/runs/2026-09-15-wp15-dry-cohort-final.json`).
