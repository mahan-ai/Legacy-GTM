# Vendor utilization report: 2026-10-22

**Scope.** This covers only vendors our GTM system calls or depends on (finders, data, sending, LinkedIn, CRM, infra). Higgsfield, Framer, Tella, Twilio, Gojiberry, AmpleLeads, LeadGenJay and Industries Expo are out of scope: none appear in code or process docs.

**Sources.**
- Spend: Luka's QuickBooks export `sales_software_expenses_2026-10-22.csv` (Mercury USD + Wio AED, converted at 3.6725 AED per USD).
- Usage: live vendor APIs read 2026-10-22, `tools/planner/runs/*-daily-review.json` (10-14, 10-15, 10-22) and Smartlead day-wise stats.
- The export lags a few days. It is missing Anymailfinder's second $200 and Findymail's October refill.
- Never charged to these two accounts: Unipile, Exa, OpenRouter, AWS, Better Stack, Vercel, and Apify since April. Those are marked unknown, not zero.

## 1 · The answer in one table

| Vendor | What it does for us | Billing | Paid (in export) | Used | Utilization | Call |
|---|---|---|---|---|---|---|
| **InboxKit** | 143 mailboxes, 29 domains | Recurring (wallet, ~monthly) | $432 Sep · $430 Oct | ~390 sends/weekday, 10-08→10-21 | ~2.7 sends per mailbox per day | Keep. Volume is Luka's call; Microsoft is still ramping |
| **Apify** | LinkedIn people pulls + email verifier | Recurring, usage-based (cap $300/mo) | $39 Apr only; the rest is billed elsewhere | $197.51 this cycle (10-06→); ~$42/week | Fully used, it's real work (3,970 finds/week) | Keep. Biggest variable line |
| **Anymailfinder** | Email finder, rung 3 | **Recurring $200/mo** (09-15, again ~10-20) | $200 (+$200 not yet in export) | ~370 credits lifetime | **~2% lifetime, 4–10% of plan pace** | **Downgrade to $29/mo, don't cancel** (cancel forfeits 19,628 credits) |
| **Attio** | CRM | Recurring (from trial end, 09-08) | $191 Sep | Core system of record | n/a | Keep. No October charge in export, check the plan |
| **Findymail** | Email finder, rung 1 | Recurring ~$100/mo (09-15, refilled ~10-21) | $100 (+Oct not in export) | ~1,320 of 10,000 bought; ~2,350/mo pace | 13% to date, ~47% of plan pace | Keep; credits roll over up to 10,000 (see 2.1) |
| **Smartlead** | Sends all email | Recurring $94/mo | $94 Oct (Sep billed elsewhere) | 59 campaigns, ~8,500 sends/mo | n/a | Keep |
| **Prospeo** | Email finder, rung 2 | Recurring $49/mo, renews 11-08 | $49 Oct | ~255 credits/week; 240 finds/week, the best find rate | Healthy | Keep |
| **Cloudflare** | Outreach domains + DNS | Annual (domain renewals ~09-2027) | $306 Sep · $10 Oct | All 29 domains sending | n/a | Keep |
| **Cal.com** | Booking links | Recurring $16/mo | $16 Oct | Bookings from fast reply | n/a | Keep |
| **Icypeas** | Email finder, **removed 10-16** | One-off pack | $19 Oct | Only bake-off calls since 10-16 | ~0 in production | Don't top up |
| **Enrow** | Email finder, **removed 10-16** | One-off pack | $17 Oct | 900 credits idle | ~0 in production | Don't top up |
| **treg** | Data router (bake-offs) | One-off top-up | $10 Oct | $10.01 left | n/a | Top up only per experiment |
| **Unipile** | LinkedIn engine, 3 seats | Recurring (per seat) | Not in export | 3 seats connected | unknown | Find which card pays |
| **Exa / OpenRouter** | Research / cheap-model calls | One-off prepaid credits | Not in export | Exa $4/week; OpenRouter $9/mo, $3.61 left | Fully used | Keep, top up small |
| **Instantly** | Old sender | Was recurring, **cancelled 09-18** (API returns 402) | **$2,225 Apr–Jul** | — | — | Done |
| **HeyReach / Close** | Old LinkedIn tool / old CRM | Cancelled | $53 Jul / $20 Jul | — | — | Done. Delete the leftover keys |

## 2 · Where the money doesn't make sense

### 2.1 The three email finders: credits, rollover, utilization (checked 2026-10-22)

Live balances come from each vendor's API. The rules are quoted from each vendor's own pricing or help page.

| | Anymailfinder (rung 3) | Findymail (rung 1) | Prospeo (rung 2) |
|---|---|---|---|
| Plan | ~$200/mo, 10,000 credits | $99/mo, 5,000 finder + 5,000 bonus verifier credits | Starter $49/mo, 2,000 credits, renews 11-08 |
| Credits now | **19,628** | **8,683** finder + 10,000 verifier | **1,675** of 2,000 this cycle |
| Roll over? | **Yes, no cap, while subscribed.** Cancel and they all expire at the end of the billing period ([pricing](https://anymailfinder.com/pricing)) | **Yes, capped at 2x the plan** = 10,000 ([pricing FAQ](https://www.findymail.com/pricing)) | **No.** Unused credits reset every cycle ([help](https://help.prospeo.io/en/article/how-prospeo-credits-work-yso5gk/)) |
| Bought to date (our records) | 20,000 ($400) | 10,000 ($198) | 2,000 this cycle ($49); earlier cycles billed elsewhere |
| Used to date | **~370 (1.9%)** | **~1,320 (13%)** | 325 in 14 days (16%) |
| Pace with Findymail working (week to 10-14) | ~96 finds/wk ≈ 415/mo = **4% of plan** | ~544/wk ≈ 2,350/mo = **47% of plan** | ~73/wk ≈ 315/mo = **16% of plan** |
| Pace with Findymail down (week to 10-22) | ~233/wk ≈ 1,000/mo = 10% | 0 (refused every lookup) | ~240/wk ≈ 1,030/mo = 52% |
| What we effectively paid per email so far | **~$1.08** (list price $0.02) | ~$0.15 (but 8,683 banked) | ~$0.15 this cycle |

**Why utilization is low:** this is the waterfall doing its job. Findymail gets every person first and finds about half of the findable emails. Prospeo and Anymailfinder only see what's left over, so they can't use big plans. We bought rung-3 capacity as if it were rung 1.

**Findymail's bad week (10-15 to ~10-21):** its API showed a balance of -8,822 and refused all 502 lookups. Our logs show only ~200 lookups on 10-15, so we didn't burn those credits. It's a billing-side state, most likely a late or failed renewal payment (inferred, not confirmed). Credits were not lost: 3,933 + 5,000 renewal ≈ 8,933, minus a week of use = 8,683.

**What to do (each is a billing-page change for Luka):**
1. **Anymailfinder: downgrade, don't cancel.** Cancelling forfeits 19,628 credits. Switch to the smallest plan (400 credits, $29/mo) at the next renewal. Credits keep rolling, and the bank lasts 2+ years at today's pace. **Saves ~$171/mo.**
2. **Findymail: keep for now, watch the cap.** At ~2,350/mo, the next renewal (~11-15) takes us to ~11,300. Everything over 10,000 is lost (~1,300 credits). A 1,000-credit tier would stop the waste if our account still offers one: their public pricing has moved to new "Individual $99" plans, so check before changing.
3. **Prospeo: the only one that loses credits.** It's already the smallest paid plan, and we'll use ~35% this cycle. Keeping it is Luka's call: it costs $49/mo for ~300–1,000 finds, while 19,628 prepaid Anymailfinder credits sit behind it. Moving Anymailfinder ahead of Prospeo, or dropping Prospeo, is a process change, so Luka decides.

### 2.3 What we spent historically
- Of ~$4,210 in system-relevant spend in the export, **$2,225 (53%) was Instantly**, Apr–Jul. It's cancelled now.
- HeyReach and Close were one month each. Both are cancelled.

### 2.4 Mailboxes vs sends (fact only; capacity is Luka's decision)
- InboxKit at ~$430/mo carries 143 mailboxes. Smartlead sent 0 from 09-22 to 10-07 (warmup). Since 10-08, weekdays have averaged ~390 sends.
- That's ~$0.05 per email sent, ~2.7 sends per mailbox per day. The 80 Microsoft mailboxes are on the 2/day ramp (raises 10-22, 10-25, 10-28), so this rises without new spend.

## 3 · Monthly run-rate today (system vendors, known amounts)

| Recurring | $/mo |
|---|---|
| InboxKit | ~430 |
| Anymailfinder | 200 → **29 if downgraded** |
| Attio | ~191 (confirm) |
| Apify (usage) | ~180–300 |
| Findymail | 99 |
| Smartlead | 94 |
| Prospeo | 49 |
| Cal.com | 16 |
| Cloudflare (annual, spread) | ~26 |
| Unipile | unknown |
| **Total known** | **~$1,290–1,410** |

- Variable vendor cost per sequenced lead is $0.07 (`daily_review`). Lookups are cheap.
- **The overspend comes from subscriptions sized far above our usage, not from per-lookup costs.**
- Downgrading Anymailfinder saves ~$171/mo (~13%). Dropping Prospeo would add $49/mo more (Luka's call).

## 4 · Housekeeping
- Unused keys still in `.env`: `INSTANTLY_API_KEY`, `HUNTER_API_KEY`, `GETPROSPECT_API_KEY`, `CLOSE_API_KEY`. No code reads them.
- Low balances, 10-22: InboxKit wallet 1 credit (auto-top-up off, empty for the second week running), OpenRouter $3.61, treg $10.01.
- Find the card that pays Unipile, Apify, Exa, OpenRouter, AWS and Better Stack, so the next report covers 100% of spend.

## 5 · Exa deep-dive (added 2026-10-23, from Exa's own dashboard)

- **Last 30 days (09-24 → 10-23): $95.39.** Search $64.49 · Exa Agent $21.39 · Contents $9.51.
- **Top-ups:** $50 (09-15), $20 (10-13), $10 (10-18), $10 (10-21), on Visa ···8027. That card isn't in the QuickBooks export. Auto-recharge is **off**. Balance on 10-23: **-$0.01**, so batch research calls fail with 402 until the next top-up.
- **By API key:**

| Key | 30-day spend | What it is |
|---|---|---|
| No key (OAuth / playground) | **$40.96 (43%)** | Claude chat sessions' Exa connector. Includes **15 "Exa Agent" deep-research runs = $21.39 (~$1.43 each)** on non-batch topics (Zoho Books, cash-flow forecasting, Apple-style marketing), plus web searches from chat sessions |
| `pp-search` | $36.20 (38%) | gtm-hub `.env` key: batch hook/listing research, Cursor/Claude subagent searches (`exa_cli.py`), finder identity/team pages, reply agent |
| `default` (created 2026-03-29) | $14.89 (16%) | Not in any gtm-hub file. Hive is the only other project that calls Exa: most likely hive, unconfirmed |
| `Grok` | $3.34 (3%) | Grok Bot box |

- **Unit price:** an auto search with 3 results' text = $0.004 + 3 × $0.001 = **$0.007**.
- Code-side hook research runs ~2.1 searches per person (~$0.015). Agent-driven research (listings, opener checks) writes its own queries and can run 6–8 on one person.
