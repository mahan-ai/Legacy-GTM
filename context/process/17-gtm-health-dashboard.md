# 17 — GTM health dashboard (plan, 2026-10-15)

**Status:**
- Design approved by Luka on 2026-10-15 (card layout, "approved").
- Prospecting is live, built 2026-10-15 by `tools/health/sheet_tabs.py`. It is the planner
  sheet's first tab and replaced its mock. Conversations come from Attio since 2026-10-16.
- Money and Deliverability come after it.

**Approach:** Google Sheets plus a cloud job. There are three dashboards in the planner sheet, in
this order (Luka: "3 tabs, with prospecting being the main tab ... then money then deliverability.
3 separate dashboards"):

1. **Prospecting.** Built only from sheet data, with a date selector and no cloud job of its own
   (Luka: "leverage all the data in our batches sheet ... no direct queries or cloud jobs").
2. **Money.** A daily cloud job reads vendor balances. Accounts come from the Batches tab.
3. **Deliverability.** The same daily cloud job reads Smartlead, InboxKit and DNS.

**How the KPIs were chosen:**
- The first draft had about 25 rows per tab. Luka asked for "less data. most important KPIs and in
  larger boxes", like a revenue card sheet he showed.
- The mock was then simplified ("remove lines like this", "a more sterile palette", "keep charts
  to the right").
- The design mock lives in the planner sheet tabs "Prospecting (mock)", "Money (mock)" and
  "Deliverability (mock)". They are replaced as each live tab ships.
- Every KPI was checked against its real source on 2026-10-15: the live Batches tab, the live reply
  sheet, code, and free vendor GETs (workflow `health-kpi-check`, run wf_8f40428a-2bb).

## The card

Each tab is a 2-wide grid of cards, styled in slate grays with no gridlines. Each card has:

- a 4px status stripe on the left: red, amber, green, or gray when there is no target
- a gray caps label, with a status tag on the right of the same row ("BEHIND PACE", "ACT NOW",
  "ON PACE", "ABOVE TARGET", "OK")
- the big number
- two comparison rows: a label and a value, coloured by good vs bad (not by up vs down)
- a gray chart on the right that runs from the big number down to the comparison rows. Bars start
  at zero, the latest bar is dark and values below zero are red. Lines start at zero.

There are no footnotes and no action lines. Colour only ever means status.

The header has the title, an "As of" time, links to the other two tabs, and a date selector on
Prospecting and Money. The selector offers Last 7 days, Last 14 days, Last 30 days, This month, Last
month, All time, or Custom, which uses From/To date cells.

## Prospecting (6 cards)

| Card | Big number | Comparison rows | Chart | Status |
|---|---|---|---|---|
| Conversations · goal 100 by 31 Dec | In-ICP (or unclassified) people replying with interest since 09-01, from Attio, the north star's definition (9 on 10-16) | vs the pace line today, 100 × days since 10-07 ÷ 85 · conversations in your dates | Cumulative conversations | Red "behind pace" below the line |
| Days of accounts left | Accounts never picked ÷ new accounts used per day (7-day average) | vs 7 days ago · accounts used per day | Accounts never picked | Red under 7 days, amber under 21 |
| People contacted · your dates | Sends across every lane in the range (equals the month-tab E total) | vs the previous period · people contacted per account selected | Sends per day | Amber when down more than 25% |
| Accounts reached · % of In-ICP | Distinct accounts with at least one person contacted ÷ In-ICP accounts | vs 7 days ago · "N of M" | The % over time | — |
| Break-through % · of people found | People contacted ÷ target-role people found, at the accounts we searched | vs 7 days ago · "N of M" | The ratio over time | — |
| Conversations per 100 emails · your dates | Conversations ÷ emails sent × 100 | vs the previous period · target 0.22 | Weekly rate | Green at or above 0.22 |

**Data feeds.** All three are written by batch_log, which already syncs after every batch step on
both batch systems. That keeps the tab live with no job of its own.

| Feed | What it is |
|---|---|
| Batches tab | One row per batch per send day |
| **Daily** tab (new, hidden) | One row per day from 10-01, columns by name: People contacted, Emails sent, Accounts used, Accounts selected, People found, Contacted at searched accounts, Accounts reached to date, In-ICP accounts, Accounts never picked (plus one per size band), New conversations. Also a Synced time |
| **Pool json** (new) | `tools/planner/runs/<date>-<label>-pool.json`, written by the pick step on every pick (and by `pick.py --pool-only`). It holds the uncapped In-ICP count and the never-picked count, using the pick's own definition. round.py commits it with the pick files |
| Conversations | batch_log reads Attio with the north star's own definition (`daily_review.attio_conversations`: in-ICP or unclassified people replying with interest, from 09-01) and writes only daily counts to Daily. Since 2026-10-16; the reply sheet missed pre-10-06 replies and the reply agent overwrites its Type column (e.g. "pointer ask") |

**Why conversations are counted by batch_log, not IMPORTRANGE:**
- **Lead data stays out:** no emails or reply text enter the planner sheet.
- **No sharing change:** the planner sheet's link sharing can stay as it is. With IMPORTRANGE, any
  editor could pull from the reply sheet once access is granted.
- **No grant click and no date-text parsing.**
- **The cost:** conversations refresh with each batch sync rather than live.

The code is `tools/health/sheet_tabs.py`, run as `python3 -m tools.health.sheet_tabs prospecting
--apply`. It builds the tab at index 0, hides Daily, and sets the sheet's time zone to
Europe/London so TODAY() matches the Batches dates.

## Money (4 cards)

| Card | Big number | Comparison rows | Chart |
|---|---|---|---|
| First vendor to run out | Days until the first vendor runs dry | that vendor's balance · its burn per day | That vendor's balance |
| Vendor spend · your dates | Billed vendor spend | vs the previous period · this month | Spend per day |
| Cost per account · your dates | Billed spend ÷ accounts selected | vs the previous period · goal ≤ $0.25 | Cost per account over time |
| Cost per conversation · your dates | Billed spend ÷ conversations | vs the previous period · fixed stack per month | Weekly cost per conversation |

**How the numbers are computed:**
- **Billed spend, not the Batches Spend column.** Batches Spend logs only batch run files. For
  10-08..10-14 it showed $75, while Apify alone billed $139.60.
- **Vendor spend** comes from the cloud job's daily balance history:
  - Apify: the daily change in monthly usage
  - OpenRouter: usage_daily
  - credit vendors: the balance drop × unit cost
- **The reply agent's OpenRouter (Opus) spend** is a separate line, kept out of the per-account
  cost.
- **Days left** = balance ÷ daily burn over 7 days.
  - If the vendor resets or renews first, that vendor isn't flagged.
  - Otherwise it's red at ≤ 3 days and amber at ≤ 7.
  - InboxKit is judged on its wallet against the next renewal.

**Which vendors get which read:**
- **Polled:** Apify, Findymail, Prospeo, Anymailfinder, Enrow, OpenRouter, InboxKit.
- **Icypeas:** polled after one hand-tested call.
- **Exa:** an estimate (last top-up minus logged spend) plus watching for its out-of-credits error.
- **Smartlead, Unipile, Attio:** static price and renewal date.

## Deliverability (4 cards)

| Card | Big number | Comparison rows | Chart |
|---|---|---|---|
| Spare sends per day | Capacity − capacity of at-risk mailboxes − needed sends | capacity (Google mailboxes in active campaigns, 630 today) · needed (7-day new people per lane × steps: Sales 3, others 2) | Spare per day (red below zero) |
| Mailboxes at risk | Red + amber sending mailboxes | of the sending mailboxes · domains with a problem | Count per day |
| Campaign bounce % | Bounced ÷ sent, for send days 2–8 days ago | vs last week · limit 3% | Bounce % per send day |
| Inbox placement · Google | The latest InboxKit seed test | last test · Microsoft | Results over time |

"Mailboxes to order" sits in the spare-sends card's status. When spare goes below zero it reads
"order ceil(gap ÷ 10) Google mailboxes now, ≈25 days to full sending".

## The cloud job (Money and Deliverability only)

**Shape:**
- A new `gtm-health` Lambda, its own function from the shared zip, triggered by EventBridge daily
  at 06:30 UTC.
- It writes the Money, Deliverability and History tabs using the reply agent's REST and
  refresh-token path, acting as crm@.
- It saves the day's raw JSON to S3.
- It posts to Slack #alerts: red items, plus a daily "all green" heartbeat.
- A CloudWatch alarm fires on errors, or if the job hasn't run for 26h.

**Changes deliverability.py needs to run in Lambda:**
- a DNS-over-HTTPS resolver
- `/tmp` as its working directory
- the previous snapshot read from S3, taken from 7 days ago
- blocklists kept on the weekly laptop run, because Spamhaus refuses cloud resolvers

## Fixes shipped with Prospecting

These are bugs found in the Batches data on 2026-10-15.

1. **People found double-counted 188 people.** On 10-09 the finder reports were filed under the
   wrong batch. Reports are now matched by cohort membership.
2. **Not sent ignored sends on "(cont.)" days.**
3. **Spend:**
   - cursor-oct14a was missing $9.59 of finder spend.
   - `c1b` contact files were skipped.
4. **The Bench legend said "later sweeps pick them".** No second pass over used accounts exists yet.

## Open decisions for Luka

Defaults in brackets.

1. **Conversation types:** yes, later, question. Does "referral (generic inbox)" count? [no]
2. **Reply-agent Opus spend:** count it in vendor spend, kept out of the per-account cost. [yes]
3. **Paid placement test:** [none in v1; the card shows "No data yet"]
4. **A second pass over old accounts (the bench).** Not built.

## Facts found along the way (2026-10-15)

- **Apify is close to its cap:**
  - $155.45 of the $199 cap is used and it burns about $20 a day, so the cap is hit around 10-17.
  - The cycle resets 11-05.
- **Google send capacity may already be short (estimate):** at 10-14's pace, steady-state sends come
  to about 670 a day against 630 of Google capacity, while the 80 Microsoft mailboxes are parked.
- **A Cursor preflight check never fires:** it checks Apify's concurrent-runs limit but reads
  `maxConcurrentActorRuns`, while the API field is `maxConcurrentActorJobs`
  (`batch-cursor/batch.py:1226`).
