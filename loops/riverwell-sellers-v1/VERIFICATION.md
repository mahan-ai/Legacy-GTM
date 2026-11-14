# Independent verification: Riverwell Seller Outreach v1

Verifier: a fresh agent that wrote none of the code or setup. Run 2026-11-14 about 16:00-16:20 +04 (12:00-12:20 UTC). Strictly read-only: GETs to Smartlead, `dig`/`curl`, AWS `get-*`/`filter-log-events`/`get-metric-statistics`/`list-*`, Slack `conversations.history`, `~/bin/gsheets get|tabs`, Drive metadata, InboxKit reads. Nothing was started, paused, added, written, posted or deleted. The only file written is this one. Exception: two allowed read-only commands, `sellers_setup readback` and `redirects check`, each saved their own report in `tools/riverwell/runs/` (`2026-11-14-160406-sellers-setup-readback.json`, `2026-11-14-160532-redirects-check.json`). Both are untracked in git.

Real seller names and addresses are left out on purpose. Rows are named by contact id.

Smartlead was read through a small GET-only wrapper around `provider.get(dry_run=True, name="smartlead")._request("GET", ...)`. It redacts `api_key=` and `k=` in any error. Below it is written as `get(path, **params)`.

| # | Item | Verdict |
|---|---|---|
| 1 | Nairon's 6 paused; sellers + sellers-me drafted, 0 leads, schedules, 2 steps, 20/day | **PASS WITH NOTE** |
| 2 | 11 domains redirect 301 to riverwelldata.com; mail records unchanged | **PASS WITH NOTE** |
| 3 | Prod on 397c9787; synthetic human card exists; OOO silent; selftest; diff confined | **PASS** |
| 4 | Builder tests; dry 300-row build recount | **PASS** |
| 5 | Checker recount, held reasons, send gate, spot reads | **PASS WITH NOTE** |
| 6 | dev-sellers: test recipients only, rendered opener, follow-up queued | **PASS WITH NOTE** |
| 7 | End to end on the real path; real data untouched | **PASS WITH NOTE** |

No boundary crossing found (details in "Boundaries" below).

---

## 1. Campaign setup: PASS WITH NOTE

```
get(f"/campaigns/{cid}") for each id
4091660 content/Leasing/L1/Agent/11-250/advice          PAUSED
4091656 content/Leasing/L2/Manager/11-250/advice        PAUSED
4091652 podcast/Leasing/L3/Head/11-250/guest-invite     PAUSED
4091649 content/Leasing/L4/C-suite/11-250/advice        PAUSED
4091647 mentorship/Leasing/L4/C-suite/11-250/advice     PAUSED
4091646 podcast/Leasing/L4/C-suite/11-250/guest-invite  PAUSED
4439097 riverwell/sellers     DRAFTED  scheduler {'tz': 'America/Chicago', 'days': [0..6], 'startHour': '08:00', 'endHour': '18:00'}  max_leads_per_day 300
4538171 riverwell/sellers-me  DRAFTED  scheduler {'tz': 'Asia/Dubai',      'days': [0..6], 'startHour': '09:00', 'endHour': '18:00'}  max_leads_per_day 300
get("/campaigns/") -> 76 campaigns: ARCHIVED 35, COMPLETED 19, PAUSED 12, DRAFTED 8, ACTIVE 2
  ACTIVE: riverwell/dev-sellers 4538174, riverwell/buyers 4439088 (nothing else)
```

```
get(f"/campaigns/{cid}/sequences")
4439097: seq 1 delay 0 subject '{{subject_1}}' body '{{email_1}}' | seq 2 delay 3 subject '' body '{{email_2}}'
4538171: same
```

```
get(f"/campaigns/{cid}/leads", limit=100, offset=0) / statistics / analytics
4439097 total_leads 0, total_stats 0, sent_count 0
4538171 total_leads 0, total_stats 0, sent_count 0
```

```
get(f"/campaigns/{cid}/email-accounts")
4439097: 48 mailboxes, all SMTP smtp.gmail.com (Google), all message_per_day 20, warm-up ACTIVE, reputation min 99% max 100%
  per domain: naironapp 5, naironbase 5, naironco 5, naironglobal 5, nairongroup 5, naironhub 5, naironinc 5,
              naironnetwork 4, naironstudio 4, naironsystems 5
4538171: the same 48 (sets identical)
riverwell/buyers mailboxes ∩ seller mailboxes: none
```

`python3 -m tools.riverwell.sellers_setup readback` agrees: both DRAFTED, leads 0, 48 mailboxes on 10 domains, limit [20], lowest reputation 99%, "matches the setup: True".

**The mailbox count compared with the brief.** CONTEXT.md says the campaign already had 10 mailboxes on nairongroup and naironglobal, and expects 8 more whole domains to move. That is 8 × 5 = 40 moved. I found 38 moved (8 domains: 6 whole, plus naironnetwork and naironstudio at 4 each), 10 already there, 48 in all. InboxKit `get_high_bounce_mailboxes(threshold 7)` returns exactly two mailboxes, `get_mailbox` resolves them to luka@naironnetwork.com and luka.eric@naironstudio.com, and both are left out (still at 10/day, not attached). **My judgment: consistent with the brief.** "About 40" fits the moved set (38). The 10 that were already there are on top, as CONTEXT.md describes. It is not a deviation. getnairon.com and naironpartners.com are excluded, every mailbox is Google, and reputation is 99% or higher.

Notes:
- **All 48 seller mailboxes are still attached to all 6 paused Nairon campaigns.** `get(f"/campaigns/{id}/email-accounts")` returns 138 mailboxes for each Nairon campaign, and 48 of them overlap with sellers. The "move" added mailboxes to the seller campaigns but did not detach them from Nairon's. Nothing sends while those 6 stay paused. If any of them is resumed, Nairon emails would go out from domains that now forward to riverwelldata.com, sharing the same 20/day.
- `riverwell/dev-sellers` is ACTIVE and uses luka@naironapp.com and luka@naironbase.com, which are also in the seller pool.

## 2. Redirects and mail records: PASS WITH NOTE

```
for d in <11 domains>; for h in $d www.$d: curl -sI https://$h
22 of 22 -> 301 https://riverwelldata.com/
extra: http://naironpartners.com, http://naironapp.com, http://naironsystems.com -> 301 https://riverwelldata.com/
       https://<same>/some/path -> 301 https://riverwelldata.com/
       https://riverwelldata.com -> HTTP/2 200
python3 -m tools.riverwell.redirects check -> "33 of 33 hosts answer 301 -> https://riverwelldata.com"
```

```
for each domain: dig +short MX d; TXT d; TXT _dmarc.d; TXT google._domainkey.d  (same layout as evidence/dns-before.txt)
raw diff vs dns-before.txt: 5 hunks, each only the ORDER of two TXT answers swapped
  (google-site-verification line vs v=spf1 line on nairongroup, naironinc, naironnetwork, naironstudio, naironsystems)
compared per section with lines sorted: 44 sections before, 44 now, 0 differ, 0 empty
```

Mail records are unchanged. MX, SPF, DMARC and the Google DKIM key match on all 11 domains.

Note: `dns-before.txt` and `dns-after.txt` were both committed in 38a2cc9c (18:02 +04), after the redirect apply (`runs/2026-11-13-180120-redirects-apply.json`). Only the coordinator's word says "before" was captured first. My own read today matches it exactly, so if anything changed, it changed back.

## 3. Reply ping on prod: PASS

```
aws lambda get-function-configuration --function-name gtm-ingest --region us-east-1 --query 'Environment.Variables.GTM_COMMIT' --output text
397c97879a6d469e49ff7d7891c2db024c6d7a27
(gtm-reply-agent and gtm-ingest-dev: the same sha, GTM_COMMIT only)
git branch -r --contains 397c9787 -> origin/main
```

```
Slack conversations.history C0C3ZNSAL91, 2026-11-13 13:00 UTC to now (10 messages)
1794578967.279589 found, header ['Riverwell reply'], "Riverwell reply on riverwell/sellers from Synthetic Tester (rw-synthetic-human-20261113-140924@example.com) ..."
marker rwtest-prod-ooo-20261113-140935: 0 messages
```

```
python3 -m tools.ingest.events --selftest -> "all checks passed" (415 PASS lines, no failure line)
```

`git show 397c9787 -- tools/ingest/events.py` has 4 hunks:
1. It adds `_smartlead_link` and `foreign_reply_alert`, which only the foreign branch calls.
2. It rewrites a comment.
3. It changes the body of `if foreign_campaign(campaign_name):` in `handle_smartlead`. A non-reply event still does `stage.stop(..., "events:ignored_event")` and returns the same `{"ok", "ignored", "foreign_campaign"}` dict. A reply is classified and alerted or logged, and nothing touches Attio or the reply agent.
4. It adds selftest #20rv.

Everything after the branch, which is the Nairon path, is untouched. `foreign_campaign()` itself is unchanged (prefixes `riverwell/`, `northwell/`). Shipped diff against the previous prod commit (`git diff b8fa0e9d 397c9787^`): 4 comment and test-label date edits in events.py and reply_agent.py. **Nothing outside the foreign-campaign branch changes behaviour for Nairon campaigns.**

## 4. Builder: PASS

```
python3 -m tools.riverwell.test_sellers -> "all checks passed" (94 PASS; ledger said 92, tests were added later)
python3 -m tools.riverwell.test_sellers_setup -> "all sellers_setup checks passed"
```

Recount of `runs/2026-11-13-141415-sellers-build-dry.json` from its rows:
```
applied False · mode dev · tab Dev · appended 0
rows 300, status built 300
per project: Freight 60, Manufacturers 60, Engineering 60, Contractors 60, Game studios 60
built with no real_email: 0 · duplicate real_email: 0
max rows per website domain: 1 · max rows per email domain: 1
template_status: draft 300 · campaign riverwell/dev-sellers 300 · recipient luka+rw-test-* 300
countries: United States 300 -> real_campaign riverwell/sellers 300
```

Mahan's sheet, read with `~/bin/gsheets get 1p1t... "'<tab>'!A1:AZ"` (5 tabs, read-only):
```
Freight 781 rows / 703 with email / 392 flagged · Manufacturers 995/898/163 · Engineering 985/929/82
Contractors 978/897/98 · Game studios 597/488/399 (US 274, Canada 182, Turkey 68, UAE 37)
built rows whose sheet row (sheet_row) has a non-empty "Check before sending": 0
built rows whose sheet row no longer matches on email/company/contact: 0
rows with email and a flag: 981 (= build summary screen:flagged 981); rows with email and no flag: 2934 (= screen passed 2934)
no email: 421 (= screen:no_email 421)
```

The build summary's screen and pick ledger reproduces exactly from the live sheet. `route()` sends Turkey and UAE to sellers-me and US and Canada to sellers. I checked it directly, because this batch was all US and did not exercise the -me route.

## 5. Checker: PASS WITH NOTE

Recount of `runs/2026-11-13-141415-sellers-check.json`: applied False, built 300, **pass 260, held 40, unchecked 0**. Code rules: pass 300. Agent: pass 260, fail 40. By project (pass/held): Freight 55/5, Manufacturers 55/5, Engineering 46/14, Contractors 53/7, Game studios 51/9. **Held rows with no reason: 0.** All 40 carry an `agent: fail:<reason>`.

I recomputed independently in memory, with no write: `check_rows(build_rows, load_verdicts(".../checks/2026-11-13-141415/verdicts"))` gives pass 260, held 40, balanced. 300 verdicts load. Every text_hash recomputed from the text matches, and every verdict's hash matches its row.

Can a held row be sent? Reading `send_rows` (sellers.py 888-948): only rows with `check.result == "pass"` reach `add_lead`; anything else ends `skipped:not_passed`. `cmd_send` refuses a file whose `kind` is not `sellers-check`. Real mode also refuses draft templates (re-read live), refuses when recipient ≠ real_email, and requires `--go-by`. Smartlead membership is re-checked at send time. **No held row can be sent.**

Spot reads:
- **Held:**
  - S-FB-0085: a carrier, not a broker, and the copy says "deals for brokers". Right.
  - S-MD-0011: the surname is used as the greeting. Right.
  - S-CT-0123: a ® symbol in the name. Right.
  - S-GS-0180: a publisher, not a studio. Right.
  - S-EF-0005: BIM/CAD Manager held. A false hold, already admitted in the ledger.
- **Passed:**
  - S-FB-0002: range $280K to $650K, 147 staff inside 60-150, 32 years matches 1994, no figure for the company, signed Luka. Right.
  - S-FB-0157: the blurb lists freight brokerage. Right.
  - S-CT-0054: an HVAC controls firm on the contractors list, which is consistent with its engineering-list twin S-EF-0039 being held. Right.
  - S-EF-0048: the short name comes out as all-caps "ARORA". It passed while similar surname-only cuts (S-EF-0083 "Anderson", S-EF-0146 "Bath") were held. Borderline.
  - S-GS-0094: the company name in the sheet ("Indie Games Startup") looks like a placeholder; its blurb calls it "Indie Games Company". Borderline.

Overall the verdicts look right, with a couple of borderline passes and no clear wrong pass.

Notes:
- `send_rows` trusts the check file on disk. At send time it does not re-read "Check before sending" from Mahan's sheet, or re-verify text hashes. A row Mahan flags after the build but before the send would still go.
- The same person can sit in two project tabs under different websites and emails (S-CT-0054 and S-EF-0039). The one-per-company stagger works by domain, so it would not stop two emails to him if both passed. Here one was held.

## 6. dev-sellers test batch: PASS WITH NOTE

```
get("/campaigns/4538174/leads", limit=100, offset=0) -> total_leads 11
get("/campaigns/4538174/statistics", limit=100, offset=0) -> 11 sent emails, all step 1, one per lead
recipients: luka+rw-test-02,-03,-05,-06,-07,-08,-10,-12@naironai.com (8 aliases)
            luka@naironteam.com, luka.eric@naironteam.com, luka@naironhq.com (3, all in GET /email-accounts/ = our own mailboxes)
any recipient among the 3,904 distinct real seller emails in Mahan's 5 tabs: NO
custom fields: subject_1, email_1, email_2 only; no real seller address inside them
Sell-side Dev tab: only luka+rw-test-01..21@naironai.com and 4 own naironteam/naironhq mailboxes; none real
```

Opener, read for luka+rw-test-07 (row S-GS-0002):
```
get(f"/campaigns/4538174/leads/{lead_id}/message-history")
SENT 2026-11-13T15:02:23Z from luka@naironbase.com, subject "Game data at PlayMagic"
text: "...15 years in, PlayMagic ... What they advertise for a studio runs $100K to $1M ... at 22 people ... Luka  Luka Erić Managing Director luka@riverwelldata.com riverwelldata.com New York · Dubai"
<table count 3 · '&lt;table' count 0 · <br> inside the signature 0
images: https://riverwelldata.com/email/{luka-eric,riverwell-logo,linkedin}.png (curl -sI: each HTTP/2 200 image/png)
Mahan's sheet row 2: Staff 22, Founded 2011 (2026-2011 = 15): matches
```

Follow-up, from `/leads/{map_id}/sequence-details` and `/master-inbox/{map_id}` for every lead:
```
luka+rw-test-02  INPROGRESS steps [SENT, DRAFTED] last_sent 11-13 14:38:26 next 11-16 14:38:26 gap 3.0 days
luka+rw-test-06  INPROGRESS [SENT, DRAFTED] gap 3.0 · luka+rw-test-07 INPROGRESS [SENT, DRAFTED] gap 3.0
luka@naironhq.com INPROGRESS [SENT, DRAFTED] gap 3.0
the 7 that replied: COMPLETED [SENT, STOPPED]
```

Notes:
- **11 recipients, not 10.** The 11th is luka@naironhq.com, added at 15:52 UTC. The run files also show luka+rw-test-13 and luka+rw-test-15 were added at 14:43 (`runs/2026-11-13-144322/144333-sellers-send-apply.json`, result "added") and are no longer in the campaign; `GET /leads/?email=` finds neither. Removing them is not in the ledger. luka+rw-test-12 is outside the brief's `-01..-10` list but is still a test alias. **None of this matters for safety:** every address, past and present, is a test address.
- The campaign is still **ACTIVE**, so on 16 Nov Smartlead will send step 2 to the 4 unreplied test addresses. That is harmless, and it is what the done-statement asks for ("queued").

## 7. End to end on the real path: PASS WITH NOTE

```
aws logs filter-log-events --log-group-name /aws/lambda/gtm-ingest --region us-east-1 \
  --start-time 1794587100000 --end-time 1794588000000 --filter-pattern '"riverwell"'
16:32:20 ... reply from luka+rw-test-03@naironai.com: alerted, slack_sent=True
16:32:22 ... luka+rw-test-10: alerted · 16:32:22 ... luka+rw-test-08: alerted
16:32:41 events: riverwell/dev-sellers reply from luka.eric@naironteam.com: auto_reply, no alert
16:32:42 ... luka+rw-test-05: alerted
16:32:42 events: riverwell/dev-sellers reply from luka@naironteam.com: alerted, slack_sent=True
16:32:42 ... luka+rw-test-12: alerted
```

```
Slack C0C3ZNSAL91: 1794587562.523229 found, header 'Riverwell reply', from luka@naironteam.com, carries marker rwtest-real-human-1113
the five other cards the ledger names (…540.821299, …542.020749, …542.060139, …562.418569, …562.775589): all found
marker rwtest-e2e-ooo-1113: 0 messages
```

Gateway compared with manual invoke:
```
aws cloudwatch get-metric-statistics --namespace AWS/ApiGateway --metric-name Count --dimensions Name=ApiId,Value=trqykvoed6 --period 60 (16:25-16:40 UTC)
16:31 1 · 16:32 7 · 16:35 1   (4xx 0, 5xx 0)
AWS/Lambda Invocations gtm-ingest, same window:
16:26 1 · 16:28 1 · 16:30 1 · 16:31 1 · 16:32 8 · 16:34 1 · 16:35 1 · 16:36 1 · 16:38 1
```

The even-minute invocations are the `gtm-ingest-inbox-check` EventBridge rule (`aws events list-rule-names-by-target`); the log shows `inbox_check` at 16:30:54, 16:32:54 and 16:34:54. So 16:32 = 7 gateway requests + 1 cron = 8. Every one of the 7 riverwell lines came through the API gateway, and there was **no `aws lambda invoke` in that minute.** Both loop scripts that invoke by hand (`synth_reply.py`, `replay_reply.py`) use `aws lambda invoke`, which never shows in the gateway count. Over the whole period, the only manual riverwell lines in the log are 14:09:27 and 14:09:36 (synthetic), 15:12:29 (hand replay) and 15:50:00 (the gateway probe), all outside this window.

Smartlead's side:
```
get("/campaigns/4538174/webhooks/summary", fromTime="2026-11-13T16:25:00.000Z", toTime="2026-11-13T16:40:00.000Z")
EMAIL_REPLY SUCCEEDED 200 x6 -> https://trqykvoed6.execute-api.us-east-1.amazonaws.com/webhook/smartlead?k=REDACTED
narrower: 16:32:00-16:32:30 x3 · 16:32:30-16:33:00 x3 · 16:32:40.0-16:32:41.9 none · 16:32:41.9-16:32:43 x3
14:40-15:40: EMAIL_REPLY RETRY_SUCCEEDED (last code 404, Vercel URL) x1
get("/webhook/855794"): URL = the AWS gateway, 6 events, account-wide, failing_since None
```

Real-data guards:
- sellers 4439097 and sellers-me 4538171: 0 leads, 0 sent.
- Sell-side `Contacts` (`~/bin/gsheets get 1YV4... "'Contacts'!A1:AZ"`): header + 1 data row, `SEED-S`.

Notes on the out-of-office proof:
- The 16:32:41 auto-reply delivery is **not** one of Smartlead's 6 fresh deliveries. No summary record is keyed at 16:32:40-41.9. It matches Smartlead's single `EMAIL_REPLY RETRY_SUCCEEDED x1`, which is keyed at the original 14:40-15:40 event time. So it is most likely Smartlead's retry of luka.eric's first reply event (the 14:44 human reply, which failed against Vercel), delivered through the gateway once the webhook was repointed. It carried out-of-office text, because the Lambda classified it auto_reply; the same human text hand-replayed at 15:12 was classified meeting_request and alerted. It is still a genuine Smartlead delivery through the gateway, and an OOO text was suppressed. But:
  - luka.eric's real human reply never reached #alerts by the real path. It only got there by hand replay.
  - Across the whole day Smartlead created exactly one EMAIL_REPLY event per replying lead (7 leads: 6 SUCCEEDED + 1 RETRY), even though luka.eric replied twice. **This suggests (inferred, not proven) that a second reply from the same seller, after the lead is COMPLETED, fires no webhook and so no card.**
- `inbox_check` reports `"mailboxes": 0` on every run. The 2-minute check that could speed up pings is watching nothing at the moment. The ledger already raises reply speed as Luka's call.

---

## Boundaries (LOOP.md): nothing found crossed

| Boundary | Evidence | Finding |
|---|---|---|
| A real seller emailed | dev-sellers 11 recipients, all test; all 8 `sellers-send-apply` runs are mode dev with only test recipients added; sellers and sellers-me 0 sent; 0 of 24 `riverwell/buyers` leads appear in Mahan's lists | Not crossed |
| A real campaign started | 4439097 and 4538171 DRAFTED | Not crossed |
| Rows added to Contacts | header + SEED-S only | Not crossed |
| Mahan's sheet or projects doc edited | Drive metadata: lists sheet last modified 2026-11-13T12:11:36Z, projects doc 13:04:50Z, both before loop kickoff f742ef06 at 13:27:57Z | Not crossed |
| riverwell/buyers touched | 3 steps (delays 0/3/5 = days 0/3/8), `{{subject_1}}`/`{{email_1}}`/`{{email_2}}`/`{{email_3}}`, 5 naironpartners.com mailboxes at 10/day, Asia/Dubai 09:00-18:00 days 1-5. Matches tools/riverwell/CLAUDE.md. Its updated_at 20:00:20Z is midnight Dubai (Smartlead's daily reset; dev-sellers shows the same at midnight Chicago) | Not crossed (see note) |
| MX/SPF/DKIM/DMARC changed | identical, order-insensitive | Not crossed |
| Not checked | LinkedIn engine, InboxKit or other purchases, Slack deletions | Out of my read scope |

Note: `riverwell/buyers` gained 10 leads on 2026-11-13 between 16:00 and 17:00 UTC, during the loop. No run file in this repo shows the loop added them, so this is most likely Luka's buyer Grok Bot. I cannot prove who added them from here.

## Does not match / concerns (most serious first)

1. **The 48 seller mailboxes are still attached to Nairon's 6 paused campaigns.** Resuming any Nairon campaign would send Nairon copy from Riverwell-forwarding domains and split the 20/day.
2. **A second reply from the same seller probably fires no webhook and so no card** (inferred from Smartlead's one-event-per-lead summary). Also, the auto-reply proof was a retry of an earlier event, not a fresh out-of-office event, and that lead's human reply only reached #alerts by hand replay.
3. **The send step does not re-check Mahan's "Check before sending" or the verdict hashes at send time.** A flag added after the build would not stop a send.
4. **The test batch is 11 recipients, not 10.** Two more aliases (-13, -15) were added and later removed without a ledger line. All of them were test addresses.
5. **LEDGER.md was being edited while I verified.** It is modified and uncommitted. Its four new lines are stamped "2026-11-14 10:05 +04" but the file was written at 16:01 +04. Their content checks out (7 gateway requests, Smartlead's 6, 11 test recipients, 3,904 real emails, step 2 at 3.0 days, Contacts 1 row), but the timestamps are off by about 6 hours.
6. **`dns-before.txt` was committed together with the change.** Its "before" timing rests on the coordinator. The live records match it.
7. Minor:
   - `riverwell/dev-sellers` stays ACTIVE (step 2 to 4 test addresses on 16 Nov).
   - The 300-row dry batch was all US, so the sellers-me route was not exercised end to end. `route()` is correct when called directly.
   - Borderline checker passes: S-EF-0048, S-GS-0094.
