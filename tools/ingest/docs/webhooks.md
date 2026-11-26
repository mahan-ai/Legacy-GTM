# Webhooks, event ingress and the completion sweep (WP14)

What it covers: the ingress (AWS API Gateway since 2026-11-13), HMAC and auth modes, the Slack notifier, Jev reply triage, who an event is about, the subscription, retries and dedupe, the category map, `sweep_completed.py`, the bounce caveat, review fixes and `enrollment_repair.py`.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

## Webhooks, event ingress and the completion sweep (WP14)

**Ingress is the AWS API Gateway `gtm-webhooks` (Luka, 2026-11-13: "please
make sure to use aws for any running of servers", then "API Gateway, webhooks
only").** Every Smartlead delivery enters through
`POST https://trqykvoed6.execute-api.us-east-1.amazonaws.com/webhook/smartlead?k=<WEBHOOK_SECRET>`.
The API has ONE route, `POST /webhook/{source}`, handed to the `gtm-ingest`
Lambda in payload format 2.0 (the Function URL event shape the handler
already reads), raw body untouched. Nothing else on the Lambda is reachable
through it: a wrong or missing `?k=` is the Lambda's own 401, every other
path or method is API Gateway's 404. Made by `deploy/webhook-gateway.sh`
(dry by default, `--apply`, safe to run twice). The live subscription is
Smartlead `855794`, repointed with `PUT /webhook/update/855794`
(`association_type: "user"`, the same six events).

History: until 2026-11-12 the ingress was a Vercel proxy
(`gtm-ingest.vercel.app/api/webhook`, decision 2026-09-16 00:23). That
deployment stopped existing (`404 DEPLOYMENT_NOT_FOUND`); Smartlead marked the
webhook failing from 2026-11-12 17:39 UTC and every delivery was lost until the
repoint on 2026-11-13 15:50 UTC. The proxy's other routes (`cal-webhook`,
`slack-action`, the uploader's `run`/`dispatch`/`presign`/`status`) are NOT on
the gateway yet. The Lambda's own Function URL is blocked **ACCOUNT-WIDE**:
every anonymous POST to it returns 403 from AWS before the function ever
runs, so it is not a way in either.

**1. The route.** `POST /webhook/smartlead?k=<WEBHOOK_SECRET>`, headers
`X-Smartlead-Signature: sha256=<hex>`, `X-Request-Id`, `X-Webhook-Level`. The
order of operations, and why it is that order: `?k=` first, because it is a
cheap outer gate that keeps scanners out of the crypto path for free; the raw
body bytes second — Lambda Function URLs may set `isBase64Encoded: true`, so
decode to bytes before anything else, and never `json.dumps(json.loads(body))`
first, because re-serialising changes the exact bytes the HMAC was computed
over; HMAC verification third, `hmac.new(SECRET, raw, sha256).hexdigest()`
compared with `hmac.compare_digest` against the hex after `sha256=`; `json.loads`
only after that. A bad signature is a **401**, never a 200 — Smartlead treats
4xx as a permanent failure with no retry, which is the correct outcome for a
bad signer. Any handler exception past this point is still a **200** with the
error in the body: a 500 would make the provider retry forever on a payload we
will never parse.

**2. One hop.** API Gateway invokes the Lambda directly with the request as
it arrived: the body string (base64 when API Gateway says so), the query
string and the headers. `events.raw_body` decodes it to the exact bytes the
HMAC covers. There is no proxy code of ours in between any more.

**3. Env.** `SMARTLEAD_WEBHOOK_SECRET` and `SMARTLEAD_API_KEY` must exist in
the Lambda environment; `SLACK_WEBHOOK_URL` (below) is the third webhook-path
var. **Resolved 2026-09-15 23:51 for these three vars:** `deploy/deploy.sh`'s
`$ENVVARS` now lists all three (`SMARTLEAD_API_KEY`,
`SMARTLEAD_WEBHOOK_SECRET`, `SLACK_WEBHOOK_URL`), so `aws lambda
update-function-configuration --environment`'s whole-environment REPLACE on
every deploy no longer silently wipes a value set by hand — it now carries
forward. `SENDING_PROVIDER`'s equivalent gap (above) is **also now fixed**
(WP15 cutover, see "Things that will bite you again" above) — `$ENVVARS`
lists it too.

**Smartlead webhook auth modes** (decision 2026-09-15 23:51,
`context/process/decisions.md`; research: `context/research/smartlead-webhooks-2026-09-15.md`).
Smartlead's signing-secret source is undocumented, so
`events.verify_webhook_request` runs one of four modes below the `?k=`
URL-token gate (checked first, for every source, by the Lambda itself):

| `SMARTLEAD_WEBHOOK_SECRET` | `X-Smartlead-Signature` | Result | Flag on the delivery |
|---|---|---|---|
| set | present | HMAC-SHA256 verify; mismatch is `False` (401) | none (verified) |
| set | absent | `False` (401) | none |
| unset | absent | `True` — token-only auth | `events:token_only_auth` |
| unset | present | `True` — signature NOT checked (no secret to check it against) | `events:signature_unverified` |

A missing secret is never a 500 any more — that path is gone from
`lambda_handler.py`. Both flags are informational only (never a stop), added
to `reasons.EVENT_FLAGS['events']` so every run report shows which mode a
delivery came in under; `events:signature_unverified` is also printed
(never the signature value itself) — the first sign that Smartlead has
started signing for real, since where the secret would come from is still
undocumented on Smartlead's side.

**Slack notifier.** `SLACK_WEBHOOK_URL` (an incoming-webhook URL, from
api.slack.com/apps → Incoming Webhooks) installs `events.SLACK_NOTIFIER` at
Lambda import time (`lambda_handler.py`'s `_slack_notify`, a plain
`urllib.request` POST of `{"text": ...}`, 5s timeout, never raises, never
logs the URL). Unset — the default until Luka creates one — leaves
`SLACK_NOTIFIER` at its own `None` default, and `events.notify_slack` falls
back to the durable Attio-task follow-up exactly as before this existed.

**Reply triage (Jev, 2026-10-07).** Jev reads every reply; only positive
ones alert Luka (his words: "i dont want any negative alerts. only postive
please, the ones i need to get back to"). `apply_event` classifies each
`reply_received` ONCE through `events.REPLY_CLASSIFIER` (installed by the
Lambda when `TYPESAFE_API_KEY` is set; `deploy.sh` ships the key).
- Alert (task + Slack DM with the reply text, labelled `Jev: interested
  (0.87)`, company frozen at Engaged) = the provider's own positive
  sentiment, or Jev's probability on `interested` + `meeting_request` >= 0.5
  (`POSITIVE_ALERT_PROBABILITY`). Fail open only when Jev gave no answer at
  all (no key, down, no text). Negative, auto, question, referral and other
  replies are recorded and stay quiet. The result carries `reply_class`.
- Status writes: auto-reply (Smartlead Out Of Office / Sender Originated
  Bounce, or Jev `out_of_office` / `left_company` / `bounce_or_block` >= 0.6,
  `JEV_MIN_CONFIDENCE`) → `Contacted - no reply`; Jev positive >= 0.6 →
  `Replied - positive` / `Interested`; negative → `Replied - negative` /
  `Not interested`. Never `do_not_contact`, never over `JEV_KEEPS_STATUS`.
- Wrong person (Luka, 2026-10-12): Jev `wrong_person` >= 0.6 (someone who
  still works there but doesn't own this: "I do not oversee those
  communities") is a human reply, never negative and never an auto-reply
  (`left_company` is the data problem). It writes only the enrollment's
  `interest_status = Wrong person`, when blank; no contact_status, no
  outcome, the account untouched. Before the option existed Jennifer
  Millican's reply read `not_interested` 0.61 and wrote `Replied - negative`.
  Live check before shipping: 44 real replies + 12 test lines, old vs new
  options; only the 2 real wrong-person replies changed (Jennifer
  not_interested 0.59 → wrong_person 1.00, Jaazyel left_company 0.72 →
  wrong_person 0.97); 6/6 test wrong-person lines read it (one at 0.56, under
  the bar); no negative, referral or auto-reply moved.
- Shadow test 2026-10-07: 11/11 correct on the 6 real replies from the
  first live sends plus 5 known cases (confidence 0.80-1.00, 0.5-1.8 s).
  Thresholds are not yet calibrated on a larger set of our replies.

**Who a Smartlead event is about (2026-10-08, audit finding #5).** The live
`EMAIL_REPLY` carries no `lead_email`; `sl_lead_email` is the address the
lead was enrolled under and `to_email` is whoever replied. Reading `to_email`
first dropped every reply sent from another address (Sharee Covington,
Kathleen Tandy: 2 of the first 8 replies, never in Attio, Jev or Slack).
- `smartlead.identity_emails` lists the candidates best first:
  `sl_lead_email`, `leadCorrespondence.targetLeadEmail`, `lead_email`, then
  `to_email` (never `to_email` for `LEAD_UNSUBSCRIBED`). `apply_event` tries
  them in order; a fallback match rides back as `matched_email`.
- A reply that matches nobody stops `events:unmatched_reply`, returns
  `ok: false` and posts "Reply not matched in Attio" to #alerts (addresses
  tried, campaign, the reply's words). No Slack: `events:slack_unreachable`
  plus a `follow_up`; the addresses are printed to the Lambda log either way.
  Replies on `dev-*` campaigns (finding #15) and every non-reply event stay
  a quiet `events:unknown_person`.
- Riverwell campaigns (`riverwell/` or `northwell/`, `events.FOREIGN_CAMPAIGN_PREFIXES`,
  case folded, `riverwell/dev-*` included) are not Nairon's: every event
  stops `events:ignored_event`, never Attio, never the reply agent. Since
  2026-11-13 (riverwell-sellers-v1 item 3) a human reply posts one
  "Riverwell reply" card to #alerts (`foreign_reply_alert`: `to_name`, the
  enrolled email, `company_name` else the email's domain, campaign, the
  reply's words, `ui_master_inbox_link` else `app_url` else the master
  inbox). Human = the same rule as Nairon replies: not empty, not an
  auto-reply (Smartlead category, spam-filter challenge, or Jev
  `AUTO_REPLY_TYPES` >= `JEV_MIN_CONFIDENCE`); no Jev answer fails open to
  human. Auto-replies and empty replies are one log line, no text. No
  Slack: `events:slack_unreachable` + `follow_up`. Result keys:
  `foreign_reply` (`alerted` / `auto_reply` / `empty`), `slack_sent`.
  Selftest #20rv.
- Riverwell's own Slack (Mahan, 2026-11-26): the same card also posts to
  #alerts-sellers or #alerts-buyers in the Riverwell workspace, as the
  Riverwell Alerts Slack app (chat.postMessage; never an incoming-webhook
  URL, Luka 2026-11-26). `.env`, shipped by `deploy.sh`:
  `RIVERWELL_SLACK_BOT_TOKEN` (xoxb-, secret) plus
  `RIVERWELL_SLACK_SELLERS_CHANNEL` / `RIVERWELL_SLACK_BUYERS_CHANNEL`
  (channel ids); the Lambda installs `events.RIVERWELL_NOTIFIERS[side]` for
  each side with a channel, only when the token is an `xoxb-` one. The app's
  bot scopes: `chat:write`, `chat:write.public`, `channels:read`. The side comes from the campaign name like `riverwell_sheet`:
  "buyer" in it = buyers, every other `riverwell/` campaign = sellers, so a
  new campaign needs no change. Seller cards say to answer in Smartlead from
  the mailbox that contacted them; buyer cards say Luka answers. Strictly
  additive: the #alerts card, `slack_sent`, the flag and the `follow_up` are
  unchanged whatever it returns; a failure is one log line and
  `riverwell_slack_sent: false`. Auto-replies and empty replies never post
  there. A side whose URL is unset (dev, or no URL) = off. Not done
  with Smartlead's own Slack webhook: Smartlead keeps one webhook per event at
  account level, so an account-level Slack webhook replaces this ingress for
  `EMAIL_REPLY` (its "Webhook Conflict Detected" dialog, 2026-11-26).
- Enrollment keys (finding #10): `smartlead_lead_id` from `sl_email_lead_id`;
  on sends and replies also `sending_inbox` (`sl_senders_mailbox`, else
  `from_email`) and `step_reached` (`sequence_number` as text, forward
  only). Written only onto the enrollment whose `smartlead_campaign_id` is
  the event's, and only when the value changes.
- An out-of-office (`_is_out_of_office`) leaves the enrollment `Active` and
  writes no `last_replied` / `replied_date`: since 2026-10-08 Smartlead
  resumes the lead (bug sweep 2026-10-09 #9). Any other auto-reply
  (left company, bounce/block) still closes an `Active` enrollment
  `Completed - no reply` + `ended_date`, because Smartlead still stops it.
  No company write; `account_state` derives the cooldown from `ended_date`
  and the last send.
- Fixtures with the live key set: `fixtures/smartlead/event_email_reply_live_enrolled.json`,
  `..._other_address.json`, `..._unmatched.json` (`events --selftest` #20,
  `test_smartlead`).

**4. Subscription level, and why.** Create ONE webhook at
`association_type: 'user'` — every campaign, one subscription — never 35
per-campaign ones. A per-campaign scheme is exactly what left
`campaign_completed` unsubscribed on Instantly for months
(`06-instantly-dispatch.md`) and let 10,118 rows sit at Active. Subscribe
`EMAIL_SENT`, `EMAIL_REPLY`, `EMAIL_BOUNCE`, `LEAD_UNSUBSCRIBED`,
`LEAD_CATEGORY_UPDATED`. Never subscribe `FIRST_EMAIL_SENT` — it and
`EMAIL_SENT` both fire on step 1 and would double-count `emails_sent`; the
refusal is enforced in code twice (`smartlead.SMARTLEAD_IGNORED` and
`events.SMARTLEAD_NEVER`) because a dashboard lets anyone re-add it in two
clicks. This is a one-time UI/API setup step performed by a human, not
automated by any package. Two things about it were **UNRESOLVED** by the
WP11 smoke (`tools/ingest/runs/2026-09-15-smartlead-smoke-9.json`) and are
written here as open, not as settled: the exact route (§7 Q7 — per-campaign
`POST /campaigns/{id}/webhooks` vs the global `POST /webhook/create` with
`association_type` this design assumes exists) and the source of the signing
secret (§7 Q8 — no signing secret was visible on any read-only route this
run).

**5. Retries and dedupe.** Documented two different ways on two different
Smartlead pages — 1/5/30 min × 3 on one, 1/5/15/60/360 min × 5 on another
(§7 Q9, unresolved: no real delivery outage was observed to settle it).

Review fix (2026-09-15, high): the `X-Request-Id` dedupe on the ledger alone
does **not** make a retry a no-op in production — corrected from the earlier
claim on this line. Every webhook invocation builds its own fresh `Ledger`
(`deploy/lambda_handler.py` never passes one), so `Stage.arrive(rid)` has no
prior row to collide with; a real retry (a SEPARATE Lambda invocation
minutes later) was fully re-applied, double-counting `emails_sent`/`replies`.
`handle()` now also takes a `seen_store` — durable, cross-invocation state
(`.seen()`/`.mark()`), checked before the ledger arrives the row at all. The
Lambda passes `S3SeenStore` (`deploy/lambda_handler.py`, one marker object
per delivery id under `webhook-seen/` in the same bucket everything else
already lives in); a store that raises fails open (flagged
`events:seen_store_unreachable`) rather than ever dropping a delivery.
Open issue for Luka: no S3 lifecycle rule prunes `webhook-seen/*` yet
(`deploy.sh`/bucket config is outside this package's file list) — add one
expiring markers after ~30 days so the prefix does not grow forever.
`POST /campaigns/{id}/webhooks/retrigger-failed-events {fromTime, toTime}` is
the recovery tool after a Lambda outage — worth a one-line CLI later, not
built here.

**6. The category map.** How to add a category without a deploy of code: edit
`tools/ingest/smartlead_categories.json`, keep the key equal to the exact
Smartlead UI category name (matching is case-insensitive), set the value to
one of `lead_interested` / `lead_meeting_booked` / `lead_not_interested`
(`provider.SEND_EVENTS`), redeploy the ingest Lambda directory. An unmapped
category is `events:ignored_event` — never a guess. The three shipped entries
(`Interested`, `Meeting Request`, `Not Interested`) are the documented
Smartlead defaults, not Luka's real category names — he has not created his
own categories in the Smartlead UI yet — and are pinned by
`test_smartlead.test_categories_stub`.

**7. The completion sweep.** `python3 -m tools.ingest.sweep_completed` — dry
by default, `--apply` writes. The rule: an enrollment is completed when
`outcome == 'Active'`, it has no reply, `first_sent` is set, and
`first_sent + sum(step.delay_after_days for step in campaign.steps) +
REPLY_WINDOW_DAYS(7)` is in the past. The duration comes from the campaign's
OWN steps, never a hardcoded figure, so a 1-step sales campaign (duration 0)
closes on day 7 and a 3-step podcast campaign (duration 8) closes on day 15.
It reuses `events._campaign_completed` — same outcome
(`'Completed - no reply'`), same `companies.next_sweep` and
`sweep_state = 'Cooling'` write — but review fix (2026-09-15, high): NOT the
same `ended_date` as the webhook path. `_campaign_completed` takes an
optional `ended_date`; the sweep passes its own already-derived completion
date (`judge_enrollment`'s `facts["due"]` — `first_sent + duration +
REPLY_WINDOW_DAYS`), so both `ended_date` and the 14-day cooldown it starts
are anchored on when the sequence actually ended, not on the day the sweep
happened to run. Before this fix, every row the sweep closed got
`ended_date = today` — closing the historical backlog in one run would have
pushed all 10,118 stale rows into a fresh 14-day cooldown dated today,
starving the planner's account pick over accounts that had already been
silent for months. The webhook path (a genuine real-time
`campaign_completed` event) still omits `ended_date` and gets `today`,
correctly — that IS when the sequence ended, for that path. Campaign id
resolution is also per-era now: `sweep_completed._resolve_campaigns` routes
a Smartlead id to `SmartleadProvider` and an Instantly id to
`InstantlyProvider` (`_SLUG_PROVIDER_NAME`), never one shared client for
every column. Only the two email columns have a client; a LinkedIn row
never resolves a campaign (see "LinkedIn: the engine"). Its reason
vocabulary is `sweep:*` / `close:*` in `reasons.py`. It writes a run report at
`tools/ingest/runs/<date>-<label>.json`, ledgered like every other station.
Cron wiring, documented here as reference only, never executed by this
package: run it once a day, ahead of the planner's account pick, either as
an EventBridge daily rule invoking the Lambda or as a line in the operator
session's daily loop. **Preferred: the daily-loop line** — the sweep needs
no new deploy surface, unlike the EventBridge route. The first `--apply` run
of `sweep_completed` is an orchestrator-gated action, run only after a dry
run has been read.

**8. Bounce caveat.** `EMAIL_BOUNCE`'s payload field names are still unknown
(§7 Q11 — no published sample exists and none was observed on the WP11
smoke). Only the event NAME is mapped; `email_verification = 'Invalid'` is
written off that name alone, with no field read out of the bounce payload.
Confirm against a real bounce before anyone adds a field mapping here.

**9. Review fixes, 2026-09-15 (WP14 package).** Five confirmed findings from
a review of this package, and where each one landed:

- **A missing `SMARTLEAD_WEBHOOK_SECRET` no longer 401s — superseded again,
  2026-09-15 23:51.** This bullet originally fixed the 401 by making a
  missing secret return `None` and answering it with a 500 (retried) — a
  config-problem posture, on the assumption the secret would always
  eventually be set. The 23:51 decision (§3's auth-mode table, above)
  replaces that assumption: Smartlead's signing-secret source is
  undocumented, so "no secret" is now a SUPPORTED mode
  (`events:token_only_auth` / `events:signature_unverified`), not a
  misconfiguration. `events.verify_webhook_request` returns a plain `bool`
  again (never `None`), and `lambda_handler.py`'s `if verified is None:
  return 500` branch is gone. `events.selftest`'s `verify_webhook_request`
  fixture (#16) now asserts `True` (not `None`) on a missing secret, split
  across the two secret-unset shapes; a new #16b proves
  `handle(auth_flag=...)` lands the mode on the ledger.
- **`campaign_completed`/positive replies can no longer un-block a
  `Blocked` account.** Both `events._campaign_completed` and
  `events._engage` used to `merge` `sweep_state` onto a company with no
  read of its current value first — exactly the class of bug the
  Engaged-freeze guard already handled, just unguarded for `Blocked`, the
  ONE state a human sets by hand (the DNC/off-limits escape hatch,
  `account_state.py` rule 1, highest precedence). A new
  `EventSink.company_sweep_state` reads the current value fresh right
  before either helper would otherwise overwrite it; a already-Blocked
  company's `sweep_state` write is skipped (the enrollment itself, and for
  `_engage` the task/Slack DM, still fire either way — a human should
  still see the activity). Flags `close:blocked_freeze_kept` on the sweep
  path, mirroring `close:engaged_freeze_kept`. Covered by new fixture rows
  in `events.selftest`.
- **`events:seen_store_unreachable` can now actually fire.**
  `S3SeenStore.seen()`/`.mark()` used to swallow every exception
  themselves (`except Exception: return False` / `except: pass`), so
  `events.handle`'s own try/except around each call — the ONE place that
  turns a store failure into that flag — never saw one to catch; an S3
  outage read as an ordinary cache miss every time, silently reopening
  the exact double-apply risk the flag exists to surface. `seen()` now
  lets any real `ClientError` propagate and only swallows the one case
  that is NOT a failure — `head_object` returning 404, meaning this id
  has genuinely never been marked; `mark()` no longer swallows at all.
- **`webhook.ts`'s empty-body trap.** `export const config = { api: {
  bodyParser: false } }` is a Next.js pages-router knob this Vite +
  `@vercel/node` stack (no `next` dependency, `vercel.json`'s `framework:
  null`) never reads — it was always a no-op, not the safety property the
  file's comment used to claim. `@vercel/node`'s own `addHelpers` drains
  the stream unconditionally before the handler runs and replays it via
  an internal shim (which is what actually makes `readRawBody` work at
  all) — but that replay is undocumented runtime behaviour, not a
  contract this code should lean on blindly. A new `declaredBodyLength`
  reads `Content-Length` straight off the wire, independent of anything
  the runtime did to the stream; a non-zero declared length with zero
  bytes actually read is now caught and answered the same
  `raw_body_unavailable` 400 the null-read case already used, instead of
  silently treated as a legitimate empty body (a smartlead HMAC over
  `b""` that would 401 forever, or a silent `{}` forwarded to
  instantly behind a 200 that hides the loss).
- **A reply with no sentiment no longer sticks an enrollment at Active
  forever.** `sweep_completed.judge_enrollment`'s `sweep:replied` guard
  used to stop EVERY row with a `replied_date`, a `replies` count, or an
  engaged `interest_status` — but sentiment only ever rides on a SEPARATE
  `LEAD_CATEGORY_UPDATED` event Smartlead does not always send (§6; Luka
  has not created his own categories yet, so an un-sentimented reply is
  the COMMON case). A plain reply left the enrollment `Active` (the
  webhook path never sets a terminal outcome without sentiment) with
  nothing left to ever close it — breaking `context/process/e2e-tests.md`
  §7's "every enrollment row leaves Active for a terminal outcome within
  10 days of first send". The guard now checks only `interest_status in
  account_state.ENGAGED_INTEREST` — a genuinely POSITIVE reply
  (decisions.md: "Positive reply freezes the account") — so a neutral or
  negative reply still runs its course and closes on schedule, same as a
  plain no-reply row. **Open issue for Luka:** the terminal outcome for
  such a row still reads `"Completed - no reply"` even though a reply did
  happen — a technically inaccurate label. A distinct outcome value (e.g.
  "Completed - no interest") would need a new Attio select option, which
  is a schema change (`schema.py apply`, create-only) outside a review
  fix's scope — flagged here, not guessed at.

**`enrollment_repair.py` — closing the 2026-09-15 cohort's 55 dead
Instantly enrollments (audit + dry plan only; `--apply` never run).**
`Dispatcher._enroll_and_push` writes the `campaign_enrollments` row BEFORE
`provider.add_lead(...)` — so the 09-15 whole-loop push, which Instantly
403'd on every one of 55 leads (`tools/ingest/runs/2026-09-15-cohort-go.json`,
lead-limit reached), left 55 rows at `outcome=Active` with a real
`instantly_campaign_id` and no send behind them, and 22 of the 25 pinned
cohort accounts (`tools/planner/runs/2026-09-15-cohort.txt`) reading `In
sequence` in the planner as a result.
`python3 -m tools.ingest.enrollment_repair --cohort <path> --failed-run
<dispatch report> --label <x>` (dry by default; `--selftest` for fixtures)
plans closing every one of the 55 to `outcome = "Never sent"` — a real
select option the orchestrator added via `schema.py apply` alongside this
module, not an invented one; never `"Paused"`, which `screen.py` treats the
same as `Active` (still in-campaign) — and releasing the 22 real accounts
(`sweep_state = Available`, `next_sweep` cleared). **Load-bearing caveat,
proven by simulating the exact planned writes against real fetched data,
not asserted:** this write does NOT and cannot flip `tools/planner/
accounts.py`'s live gate before 2026-09-22. `account_state.account_view`
computes `In sequence` from the RECENCY of `enrolled_date`/`first_sent`/
`replied_date`/`last_contacted` — never from `outcome`, and it reads the
company's stored `sweep_state` only to detect `Blocked`. The write is
correct bookkeeping (matches the precedent `events._campaign_completed`/
`_engage` already set) and makes a second run of this tool a true no-op,
but the accounts stay computed `In sequence` until `enrolled_date`
(2026-09-15) ages past the 7-day `REPLY_WINDOW_DAYS` regardless — touching
`enrolled_date` itself would fix the live gate but is a different, riskier
write (the field `01-crm-schema.md` calls "the memory screening trusts")
and is outside this module's authorized write set. Also worth knowing:
6 of the 22 real accounts already carried a STALE `sweep_state=Available`
on the company record (pre-existing, unrelated to this incident) even
though their computed state was `In sequence` — the module's idempotency
check keys off whether an account has a FRESH close this run, never off
the stored field alone, precisely so a stale value never wrongly skips a
real release.

**2026-09-16 update — the caveat above is fixed, not just documented.**
`account_state.account_view` now filters out any enrollment whose
`outcome == 'Never sent'` (`NEVER_SENT_OUTCOME`) before computing
activity/recency, active-person, or interest_status at all — such a row
contributes no In sequence, no Engaged, no Cooling, no last-touch, exactly
as if it did not exist; the account's state falls through to its other
enrollments or reads Available. This is a narrow, deliberate exception to
"outcome never confirms activity" (module docstring): `Never sent` only
ever *discards* a row, it never *keeps one alive* that recency would
otherwise drop, so the `test_account_state_stale_active_is_not_in_sequence`
regression still holds untouched. `tools/planner/accounts.py` calls
`account_state.account_view` directly (no duplicated state logic there),
so `accounts:not_available` picks up the fix for free. Proven live: after
the orchestrator's `enrollment_repair --apply` landed on the pinned cohort
(confirmed by two independent read-only checks —
`tools/ingest/runs/2026-09-15-enrollment-repair-cohort-recheck.json` and
`-dry-2.json`, both finding all 55 enrollments already
`outcome='Never sent'`), a planner dry run on the same cohort
(`tools/planner/runs/2026-09-15-cohort-after-repair.json`, `--label
cohort-after-repair`) read the accounts stage as `arrived 25 / passed 25 /
stopped 0` — the 22 previously-stuck accounts now compute Available/other,
no 2026-09-22 wait needed. Tests: `test_account_state_never_sent_is_ignored`
in `test_account_state.py`.
Separately checked and left alone (out of this fix's allowed files):
`tools/planner/fill.py`'s `tried_use_cases` reads EVERY enrollment
matching a person, `Never sent` included, to decide which use-case tokens
they've "already tried" (consumed by `route.py`'s
`r.use_case not in pick.tried_use_cases` gate) — a person whose only
attempt at a use case closed `Never sent` would still read as having tried
it and never get routed there again, even though nothing was ever sent.
Not fixed here (fill.py is not in this work package's file list); flagged
for whoever owns fill.py next. `screen.py`'s own enrollment index already
excludes it correctly — it queries only `outcome in ("Active", "Paused")`,
so a `Never sent` row is never fetched into that blocking index at all.
