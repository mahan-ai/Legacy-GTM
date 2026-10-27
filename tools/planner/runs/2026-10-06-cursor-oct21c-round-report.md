# Round cursor-oct21c: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-21, plan today 2026-10-21. Batches: cursor-oct21c-b1, cursor-oct21c-b2, cursor-oct21c-b3, cursor-oct21c-b4. LinkedIn batch: cursor-oct21c-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (3)**
- Findymail: 514 refusals in the last 7d (402 refused ×514)
- Prospeo: 55 calls and 0 finds in the last 24h
- InboxKit: balance 1 credits is under the 429 floor (auto top-up off)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                   109     55      0      0    0.91  |    623     55    514      0    0.91  8,767 credits
Prospeo                      55      0      0      0    0.00  |   1162    241      0      0    4.00  1,681 credits (STARTER)
Anymailfinder                55      8      0      0    0.16  |    967    246      0      0    4.92  19,644 credits
Icypeas                       0      0      0      0    0.00  |    189     18      0      0    0.34  no free balance read wired
Enrow                         0      0      0      0    0.00  |    189     17      0      0    0.29  900 credits
vulnv (Apify verifier)       74     68      0      0    0.80  |    877    796      0      0    9.12  –
Apify (LinkedIn pulls)      131    183      0      0    3.45  |    611   4153      0      0   28.56  $106.84
Exa                          37      –      0      0    1.62  |    463      –      0      0    5.97  no balance API
OpenRouter                    –      –      0      0    0.07  |      –      –      0      0    0.41  $3.74
InboxKit (mailboxes)                                          |                                      1 credits, auto top-up off
```
- Plan day 2026-10-21: Email P 388; LinkedIn P 12.
- LinkedIn engine: 10 of 17 campaigns live, seats sending filip-main, luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct21c-preflight.json` (batch.py check, 2026-10-21T18:56:07Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

None found in the listing facts, the pre-check, the opener holds or the judge holds.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

| Batch | Person | Company | Flag | Notes |
|---|---|---|---|---|
| b1 | Chris Bright | Best Orlando Property Management LLC | Do not treat | Same person, still broker/owner. The about page and LinkedIn both list him current in Orlando. Record title matches. Source city was blank. Orlando matches. The YouTube page did not show an upload date. Upkeep posted the recap on June 17, 2026, so that is the date used. Do not treat the host's nearl |
| b4 | Patrick Juv | Neighborhood Realty & Property Management-NRPM | Do not treat | Same person, still president/broker and owner. Record title matches the team line on the about page. The record spells the surname Juv. The about page spells Juvé. Source city was blank. Austin matches. Do not date the purchase. The about page gives 2004 as the leasing-agent start and does not give  |
| b4 | Kerry Webster-Humphreys | Humphreys Residential Property Management | Do not treat | Same person, still president. Record title matches the team page. The contact page says President/Broker. Source city was blank. San Diego matches. The team page does not say she founded Humphreys Residential or give the year she joined. Do not add that. Do not use the 35 years line. Do not use Nata |

## Headline

40 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 5 met, 20 missed, 3 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 100 |
| People found (finder) | 127 |
| People banked | 124 |
| Picks in the final plans | 59 |
| Email picks with a verified email | 55 |
| Personalised emails rendered for review | 40 |
| LinkedIn picks | 4 |
| Vendor spend | $4.91 (pre-check $0.0000, subagent Exa $0.93 included) |
| Subagent Exa (listing research, identify, opener checks) | $0.93 (168 calls) |
| Round wall clock (prepare start to last batch in review) | 1 h 18 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed · 25 (0 at 51-250, 25 at 11-50) | missed · 25 (0 at 51-250, 25 at 11-50) | missed · 25 (0 at 51-250, 25 at 11-50) | missed · 25 (0 at 51-250, 25 at 11-50) |
| Target-role people banked ≥ 190 | missed · 29 banked of 29 found | missed · 23 banked of 23 found | missed · 40 banked of 43 found | missed · 32 banked of 32 found |
| Picks in the final plan ≥ 48 | missed · 14 | missed · 13 | missed · 19 | missed · 13 |
| Email picks with a verified email ≥ 38 | missed · 10 | missed · 13 | missed · 19 | missed · 13 |
| Personalised emails rendered for review ≥ 20 | missed · 7; 0 stopped review:no_email | missed · 10; 0 stopped review:no_email | missed · 14; 0 stopped review:no_email | missed · 9; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $0.99 (finder $0.50 · lookups $0.33 · presence $0.07 · hooks Exa $0.09) | met · $0.97 (finder $0.51 · lookups $0.40 · presence $0.00 · hooks Exa $0.06) | met · $1.08 (finder $0.52 · lookups $0.46 · presence $0.00 · hooks Exa $0.09) | met · $0.94 (finder $0.64 · lookups $0.24 · presence $0.00 · hooks Exa $0.06) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 4 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.1 |
| sweep | done | 0.7 |
| pick | done | 8.1 |
| find | done | 5.0 |
| bank | done | 11.4 |
| commit | done | 0.0 |

Prepare: done, 26 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 6, 26 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 20 |
| 2 · Listing, no days | 10 |
| 3 · No listing of their own (goes to content) | 14 |
| Not researched | 56 |

### Plan by campaign (round)

**Plan: 59 people across 44 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 19 | 14 | 36% |
| C-suite podcast | 20% | 8 | 8 | 21% |
| C-suite mentorship | 20% | 8 | 8 | 21% |
| C-suite content | 10% | 4 | 9 | 23% |
| L3 sales slow-listing | 90% | 4 | 4 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 sales slow-listing | 70% | 2 | 1 | 50% |
| L2 content | 30% | 0 | 1 | 50% |
| L1 sales intro | 70% | 6 | 5 | 50% |
| L1 content | 30% | 4 | 5 | 50% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 25% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 2 | 2 | 50% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 25% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite sales · with days: 5 of 19 fell back (5 to C-suite content); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 2 fell back (1 to L2 content); the head's share covers its whole chain
- L1 sales intro: 1 of 6 fell back (1 to L1 content); the head's share covers its whole chain
- 21 small-level rounding gaps (each batch below lists its own)

Funnel: 122 people in the bank for these accounts → 0 no_persona → 26 level_taken (benched for later batches) → 0 no_row_fits → 37 other stops → 59 picks → 55 with email.

Lane totals: sales 27, podcast 9, mentorship 8, content 15. Channel: Email 55, LinkedIn 4.

## cursor-oct21c-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct21c-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-21-cursor-oct21c-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 25 (0 at 51-250, 25 at 11-50) |
| Target-role people banked ≥ 190 | missed | 29 banked of 29 found |
| Picks in the final plan ≥ 48 | missed | 14 |
| Email picks with a verified email ≥ 38 | missed | 10 |
| Personalised emails rendered for review ≥ 20 | missed | 7; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $0.99 (finder $0.50 · lookups $0.33 · presence $0.07 · hooks Exa $0.09) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 4 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Tom Stephenson | identify:collision |  |
| Mernaysa Rivera | identify:collision |  |
| Kylie Holubecki | identify:collision |  |
| Stone View on Central | accounts:nobody_found | people_found_at 2026-10-21 |
| Green Oaks Apartments | accounts:nobody_found | people_found_at 2026-10-21 |
| San Riva At The Foothills | accounts:nobody_found | people_found_at 2026-10-21 |
| CDMP Property Management Services | accounts:nobody_found | people_found_at 2026-10-21 |
| KDG Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Real Property Management Signature | accounts:nobody_found | people_found_at 2026-10-21 |
| Rise Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Chicago Central Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Sin City Rentals, LLC | accounts:nobody_found | people_found_at 2026-10-21 |
| Ingram Realty Services | accounts:nobody_found | people_found_at 2026-10-21 |

Not holds: 3 content picks (template copy, go out with the approval), 4 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.3 |
| contact | done | 4.3 |
| contact2 | done | 1.0 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.5 |

Waiting on judgment tasks between stages: prepare → contact 13.3, contact → contact2 12.7, contact2 → hooks-write 6.2, hooks-write → hooks-judge 5.3, hooks-judge → finish 8.6.
Batch wall clock (first stage start to in review): 52 m.
Email lookups: 2 rounds, $0.33, 10 found. Listing research Exa calls from subagents: $0.93 (168 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 7: Bella Real Estate Inc, Best Orlando Property Management LLC, Viza Property Management, Active Renter Property Management, Stephenson Property Group LLC, Yellow Key Property Management, San Diego Property Group |
| 2 · Listing, no days | 1: Marbella Properties |
| 3 · No listing of their own (goes to content) | 2: Green Oak Property Management, Prudent Property Management |
| Not researched | 15: Stone View on Central, Green Oaks Apartments, San Riva At The Foothills, Shearer Realty, Inc, Fridman Properties Family, CDMP Property Management Services, The Vyne On Central, KDG Property Management, Real Property Management Signature, Rise Property Management, Chicago Central Property Management, Sin City Rentals, LLC, All County Expert Property Management, Hawks Property Management, Ingram Realty Services |

### Plan by campaign

**Plan: 14 people across 11 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 3 | 2 | 33% |
| C-suite podcast | 20% | 1 | 1 | 17% |
| C-suite mentorship | 20% | 1 | 1 | 17% |
| C-suite content | 10% | 1 | 2 | 33% |
| L3 sales slow-listing | 90% | 2 | 2 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L1 sales intro | 70% | 1 | 1 | 50% |
| L1 content | 30% | 1 | 1 | 50% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 25% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 2 | 2 | 50% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 25% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite: 6 people, 10% of them is 0.6, rounded to 1 on C-suite content
- C-suite: 3 people, 9% of them is 0.3, rounded to 1 on C-suite li
- C-suite: 3 people, 15% of them is 0.5, rounded to 1 on C-suite li
- C-suite: 3 people, 8% of them is 0.2, rounded to 1 on C-suite li
- C-suite: 3 people, 8% of them is 0.2, rounded to 0 on C-suite li
- Head of leasing: 2 people, 90% of them is 1.8, rounded to 2 on L3 sales slow-listing
- Head of leasing: 2 people, 10% of them is 0.2, rounded to 0 on L3 podcast
- Head of operations: 1 people, 9% of them is 0.1, rounded to 0 on C-suite li
- Head of operations: 1 people, 15% of them is 0.1, rounded to 1 on C-suite li
- Head of operations: 1 people, 8% of them is 0.1, rounded to 0 on C-suite li
- Leasing agent: 2 people, 70% of them is 1.4, rounded to 1 on L1 sales intro
- Leasing agent: 2 people, 30% of them is 0.6, rounded to 1 on L1 content
- C-suite sales · with days: 1 of 3 fell back (1 to C-suite content); the head's share covers its whole chain

Funnel: 29 people in the bank for these accounts → 0 no_persona → 7 level_taken (benched for later batches) → 0 no_row_fits → 8 other stops → 14 picks → 10 with email.

Lane totals: sales 8, podcast 2, mentorship 1, content 3. Channel: Email 10, LinkedIn 4.
Content picks (template copy, go out with the approval): 3; with an email: Jeremy Jurow (Green Oak Property Management), Rachel Cheng (Marbella Properties), Richard Hoey (Active Renter Property Management).

## cursor-oct21c-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct21c-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-21-cursor-oct21c-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 25 (0 at 51-250, 25 at 11-50) |
| Target-role people banked ≥ 190 | missed | 23 banked of 23 found |
| Picks in the final plan ≥ 48 | missed | 13 |
| Email picks with a verified email ≥ 38 | missed | 13 |
| Personalised emails rendered for review ≥ 20 | missed | 10; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $0.97 (finder $0.51 · lookups $0.40 · presence $0.00 · hooks Exa $0.06) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| BRICHAUS MANAGEMENT | accounts:nobody_found | people_found_at 2026-10-21 |
| AMG Realty | accounts:nobody_found | people_found_at 2026-10-21 |
| MyPad Realty | accounts:nobody_found | people_found_at 2026-10-21 |
| Fisher Properties Group | accounts:nobody_found | people_found_at 2026-10-21 |
| ConnectAll Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Attard Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Sulphur Adventures Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Buckingham Property Management, Inc | accounts:nobody_found | people_found_at 2026-10-21 |
| Moore Management Inc | accounts:nobody_found | people_found_at 2026-10-21 |
| PCS Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Stone Rose Residential | accounts:not_available | Exhausted |
| Carolina United Realty | accounts:nobody_found | people_found_at 2026-10-21 |
| Portola West McDowell | accounts:nobody_found | people_found_at 2026-10-21 |

Not holds: 3 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.8 |
| contact | done | 3.7 |
| contact2 | done | 0.5 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.4 |

Waiting on judgment tasks between stages: prepare → contact 12.8, contact → contact2 4.2, contact2 → hooks-write 8.7, hooks-write → hooks-judge 12.5, hooks-judge → finish 8.6.
Batch wall clock (first stage start to in review): 52 m.
Email lookups: 2 rounds, $0.40, 13 found. Listing research Exa calls from subagents: $0.93 (168 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 4: SGI Property Management, FL Rentals dba 8z Rentals - Denver, Sin City Real Estate and Management LLC, Strategic Growth Real Estate |
| 2 · Listing, no days | 2: Foursquare Property Management, Infante Property Management, LLC - Worcester |
| 3 · No listing of their own (goes to content) | 4: McGarr & Associates, Inc, Stone Rose Residential, Oceana Property Management, PMI of Rhode Island - Associations |
| Not researched | 15: BRICHAUS MANAGEMENT, Onyx Property Management, AMG Realty, MyPad Realty, Mission Center Properties, Fisher Properties Group, ConnectAll Property Management, Attard Property Management, Sulphur Adventures Property Management, Buckingham Property Management, Inc, Moore Management Inc, PCS Management, Carolina United Realty, Monte Davis Property Management Service, Portola West McDowell |

### Plan by campaign

**Plan: 13 people across 9 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 4 | 3 | 33% |
| C-suite podcast | 20% | 2 | 2 | 22% |
| C-suite mentorship | 20% | 2 | 2 | 22% |
| C-suite content | 10% | 1 | 2 | 22% |
| L3 sales slow-listing | 90% | 1 | 1 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 sales slow-listing | 70% | 1 | 1 | 100% |
| L2 content | 30% | 0 | 0 | 0% |
| L1 sales intro | 70% | 1 | 1 | 50% |
| L1 content | 30% | 1 | 1 | 50% |

- C-suite: 9 people, 50% of them is 4.5, rounded to 4 on C-suite sales · with days
- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Leasing manager: 1 people, 70% of them is 0.7, rounded to 1 on L2 sales slow-listing
- Leasing manager: 1 people, 30% of them is 0.3, rounded to 0 on L2 content
- Leasing agent: 2 people, 70% of them is 1.4, rounded to 1 on L1 sales intro
- Leasing agent: 2 people, 30% of them is 0.6, rounded to 1 on L1 content
- C-suite sales · with days: 1 of 4 fell back (1 to C-suite content); the head's share covers its whole chain

Funnel: 21 people in the bank for these accounts → 0 no_persona → 2 level_taken (benched for later batches) → 0 no_row_fits → 6 other stops → 13 picks → 13 with email.

Lane totals: sales 6, podcast 2, mentorship 2, content 3. Channel: Email 13, LinkedIn 0.
Content picks (template copy, go out with the approval): 3; with an email: Linda Bohne (Oceana Property Management), Jordan Richmond (SGI Property Management), Robert Shapiro (Onyx Property Management).

## cursor-oct21c-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct21c-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-21-cursor-oct21c-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 25 (0 at 51-250, 25 at 11-50) |
| Target-role people banked ≥ 190 | missed | 40 banked of 43 found |
| Picks in the final plan ≥ 48 | missed | 19 |
| Email picks with a verified email ≥ 38 | missed | 19 |
| Personalised emails rendered for review ≥ 20 | missed | 14; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $1.08 (finder $0.52 · lookups $0.46 · presence $0.00 · hooks Exa $0.09) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Brazos Residential Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Rovira Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Premier Property Management & Realty- Delaware County | accounts:nobody_found | people_found_at 2026-10-21 |
| Community First Property Management - Santa Clara | accounts:nobody_found | people_found_at 2026-10-21 |
| Whitestone Real Estate | accounts:nobody_found | people_found_at 2026-10-21 |
| TGN Los Angeles Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Walnut Street Rentals | accounts:nobody_found | people_found_at 2026-10-21 |
| North and Loyal Realty & Management | accounts:nobody_found | people_found_at 2026-10-21 |
| AIM PROPERTIES | accounts:nobody_found | people_found_at 2026-10-21 |

Not holds: 5 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.6 |
| contact | done | 6.4 |
| contact2 | done | 0.8 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.5 |

Waiting on judgment tasks between stages: prepare → contact 13.0, contact → contact2 10.6, contact2 → hooks-write 6.4, hooks-write → hooks-judge 5.4, hooks-judge → finish 8.5.
Batch wall clock (first stage start to in review): 52 m.
Email lookups: 2 rounds, $0.46, 19 found. Listing research Exa calls from subagents: $0.93 (168 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 6: Heart Property Management - Houston, Great Pumpkin Properties LLC, PMI Willow Glen, Kentuckiana Property Management LLC, Superior Property Management, Zeal Property Management |
| 2 · Listing, no days | 3: Ritz Properties Inc, Fathom Property Management, Dragonfly Property Management |
| 3 · No listing of their own (goes to content) | 4: 4 Winds North - Estate Management, LinebackerProperties, Trident Property Management, Cadisa Inc. Miami Property Management Condo HOA |
| Not researched | 12: Brazos Residential Management, Rovira Property Management, Premier Property Management & Realty- Delaware County, Community First Property Management - Santa Clara, GIM Property Management, Whitestone Real Estate, TGN Los Angeles Property Management, Walnut Street Rentals, North and Loyal Realty & Management, Lakeshore Property Management LLC, LRA Property Management, AIM PROPERTIES |

### Plan by campaign

**Plan: 19 people across 14 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 7 | 6 | 43% |
| C-suite podcast | 20% | 3 | 3 | 21% |
| C-suite mentorship | 20% | 3 | 3 | 21% |
| C-suite content | 10% | 1 | 2 | 14% |
| L2 sales slow-listing | 70% | 1 | 0 | 0% |
| L2 content | 30% | 0 | 1 | 100% |
| L1 sales intro | 70% | 3 | 2 | 50% |
| L1 content | 30% | 1 | 2 | 50% |

- Leasing manager: 1 people, 70% of them is 0.7, rounded to 1 on L2 sales slow-listing
- Leasing manager: 1 people, 30% of them is 0.3, rounded to 0 on L2 content
- Leasing agent: 4 people, 70% of them is 2.8, rounded to 3 on L1 sales intro
- Leasing agent: 4 people, 30% of them is 1.2, rounded to 1 on L1 content
- C-suite sales · with days: 1 of 7 fell back (1 to C-suite content); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 1 fell back (1 to L2 content); the head's share covers its whole chain
- L1 sales intro: 1 of 3 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 40 people in the bank for these accounts → 0 no_persona → 9 level_taken (benched for later batches) → 0 no_row_fits → 12 other stops → 19 picks → 19 with email.

Lane totals: sales 8, podcast 3, mentorship 3, content 5. Channel: Email 19, LinkedIn 0.
Content picks (template copy, go out with the approval): 5; with an email: Petie Maguire (Trident Property Management), Gavin Leach (Zeal Property Management), Jake Greasley (GIM Property Management), Ori Allon (4 Winds North - Estate Management), Ethan Graham (Trident Property Management).

## cursor-oct21c-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct21c-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-21-cursor-oct21c-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 25 (0 at 51-250, 25 at 11-50) |
| Target-role people banked ≥ 190 | missed | 32 banked of 32 found |
| Picks in the final plan ≥ 48 | missed | 13 |
| Email picks with a verified email ≥ 38 | missed | 13 |
| Personalised emails rendered for review ≥ 20 | missed | 9; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $0.94 (finder $0.64 · lookups $0.24 · presence $0.00 · hooks Exa $0.06) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| IPS Management LLC | accounts:nobody_found | people_found_at 2026-10-21 |
| Desert Sand Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Rocky Top Asset Management & Realty | accounts:nobody_found | people_found_at 2026-10-21 |
| Monster Properties | accounts:nobody_found | people_found_at 2026-10-21 |
| Jet City Property Management, Inc | accounts:nobody_found | people_found_at 2026-10-21 |
| Carod Properties | accounts:nobody_found | people_found_at 2026-10-21 |
| American Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Solutions Property Management | accounts:nobody_found | people_found_at 2026-10-21 |
| Real Property Management Raleigh | accounts:nobody_found | people_found_at 2026-10-21 |

Not holds: 4 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.0 |
| contact | done | 5.0 |
| contact2 | done | 0.5 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.4 |

Waiting on judgment tasks between stages: prepare → contact 12.6, contact → contact2 12.0, contact2 → hooks-write 6.7, hooks-write → hooks-judge 5.3, hooks-judge → finish 8.6.
Batch wall clock (first stage start to in review): 52 m.
Email lookups: 3 rounds, $0.24, 13 found. Listing research Exa calls from subagents: $0.93 (168 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 3: Vision Realty & Management, Humphreys Residential Property Management, Neighborhood Realty & Property Management-NRPM |
| 2 · Listing, no days | 4: RealtyWerx Property Management, ONENESS MANAGEMENT, Real Property Management Bay State West, WiseDoor Property Management |
| 3 · No listing of their own (goes to content) | 4: Integrated Properties, Fort Lauderdale Property Management, Fineman Management, PMI Salt Lake |
| Not researched | 14: RECAP PROPERTIES, IPS Management LLC, Desert Sand Property Management, Harland Property Management, Rocky Top Asset Management & Realty, Promise Property Management, Heller Properties, Monster Properties, Jet City Property Management, Inc, Carod Properties, American Property Management, Solutions Property Management, Real Property Management Raleigh, Black & Gold Realty |

### Plan by campaign

**Plan: 13 people across 10 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 5 | 3 | 30% |
| C-suite podcast | 20% | 2 | 2 | 20% |
| C-suite mentorship | 20% | 2 | 2 | 20% |
| C-suite content | 10% | 1 | 3 | 30% |
| L3 sales slow-listing | 90% | 1 | 1 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L1 sales intro | 70% | 1 | 1 | 50% |
| L1 content | 30% | 1 | 1 | 50% |

- Head of operations: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of operations: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Leasing agent: 2 people, 70% of them is 1.4, rounded to 1 on L1 sales intro
- Leasing agent: 2 people, 30% of them is 0.6, rounded to 1 on L1 content
- C-suite sales · with days: 2 of 5 fell back (2 to C-suite content); the head's share covers its whole chain

Funnel: 32 people in the bank for these accounts → 0 no_persona → 8 level_taken (benched for later batches) → 0 no_row_fits → 11 other stops → 13 picks → 13 with email.

Lane totals: sales 5, podcast 2, mentorship 2, content 4. Channel: Email 13, LinkedIn 0.
Content picks (template copy, go out with the approval): 4; with an email: Danny Mc Namara (Fort Lauderdale Property Management), Ryan Bickmore (PMI Salt Lake), David Fineman (Fineman Management), Alfred Castro (WiseDoor Property Management).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct21c-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 7 rendered greetings in `tools/ingest/runs/2026-10-21-cursor-oct21c-b1-review.json` are full first names: Ben Holubecki, Anthony Gioia, Theron Hawkins, Tim Heaps, Jasmine Stark, Tyler Olivieri, Chance Johnson.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Ben Holubecki | yellowkeypropertymanagement.com | yellowkeypm.com | Luka decides |
| Theron Hawkins | hawkspm.com | hawkspropertymanagement.com | Luka decides |
| Jeremy Jurow | greenoakmgmt.com | greenoakpropertymanagement.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Ben Holubecki, ben@yellowkeypropertymanagement.com vs yellowkeypm.com, in `tools/planner/runs/2026-10-06-cursor-oct21c-b1-final-plan.json`
- Theron Hawkins, theron@hawkspm.com vs hawkspropertymanagement.com, in the same plan
- Jeremy Jurow, jj@greenoakmgmt.com vs greenoakpropertymanagement.com, in the same plan

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-21-cursor-oct21c-b1-review.json` has no `review:no_email` stop (the stops are `review:not_email` 4, `review:not_personalized` 3).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Green Oak Property Management | listing category none | no listing of their own | Luka decides |
| Prudent Property Management | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Green Oak Property Management: not a pure out. Category none. On 2026-10-21 the AppFolio feed linked from greenoakpropertymanagement.com said no available properties, in `tools/research/runs/2026-10-21-cursor-oct21c-b1-listings2/responses/listings-01.json`.
- Prudent Property Management: not a pure out. Category none. The Buildium rentals page for the Marin firm (prudentprops.com) said no available rentals, in `tools/research/runs/2026-10-21-cursor-oct21c-b1-listings/responses/listings-01.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 8 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-21-cursor-oct21c-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b1-hooks/state.json`.

Answer: confirmed, no hits. 5 openers are listing lines (Ben Holubecki, Tim Heaps, Jasmine Stark, Tyler Olivieri, Chance Johnson). Jasmine (L1) does not give a day count. 3 hooks are stamped (Anthony Gioia and Theron Hawkins on email; Chris Bright on LinkedIn). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-21-cursor-oct21c-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b1-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct21c-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 10 rendered greetings in `tools/ingest/runs/2026-10-21-cursor-oct21c-b2-review.json` are full first names: Ahmad Zein, Lydia Dale, Tim Melton, Michael Hananel, Magdalena Torres, Alexis Quintanilla, Forrest Noble, Brent McGarr, Joe Tsirlin, Dan Schiappa.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Tim Melton | sgipropertymanagement.com | phoenixpropertymanagement.biz | Luka decides |
| Alexis Quintanilla | sincitypm.com | lasvegas-rentals.com | Luka decides |
| Jordan Richmond | sgipropertymanagement.com | phoenixpropertymanagement.biz | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Tim Melton, tim@sgipropertymanagement.com vs phoenixpropertymanagement.biz, in `tools/planner/runs/2026-10-06-cursor-oct21c-b2-final-plan.json`
- Alexis Quintanilla, alexis@sincitypm.com vs lasvegas-rentals.com, in the same plan
- Jordan Richmond, jordan@sgipropertymanagement.com vs phoenixpropertymanagement.biz, in the same plan

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-21-cursor-oct21c-b2-review.json` has no `review:no_email` stop (the stop is `review:not_personalized` 3).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| McGarr & Associates, Inc | listing category none | no listing of their own | Luka decides |
| Stone Rose Residential | listing category none | no listing of their own | Luka decides |
| Oceana Property Management | listing category none | no listing of their own | Luka decides |
| PMI of Rhode Island - Associations | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- McGarr & Associates, Inc: not a pure out. Category none. mcgarr.appfolio.com said no available properties on 2026-10-21, in `tools/research/runs/2026-10-21-cursor-oct21c-b2-listings/responses/listings-01.json`.
- Stone Rose Residential: not a pure out. Category none. The site describes Oklahoma City multifamily management and has no available-rentals page, in `tools/research/runs/2026-10-21-cursor-oct21c-b2-listings/responses/listings-02.json`.
- Oceana Property Management: not a pure out. Category none. The North Haven site describes association and investor management and has no available-rentals page, in `listings-02.json`.
- PMI of Rhode Island - Associations: not a pure out. Category none. The homes-for-rent page had its Propertyware widget commented out and showed no rental addresses, in `listings-02.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 10 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-21-cursor-oct21c-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b2-hooks/state.json`.

Answer: confirmed, no hits. 6 openers are listing lines (Lydia Dale, Michael Hananel, Magdalena Torres, Alexis Quintanilla, Forrest Noble, Joe Tsirlin). Lydia (L2) and Magdalena (L1) do not give a day count. 4 hooks end on the lane ask (Ahmad Zein, Tim Melton, Brent McGarr, Dan Schiappa). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-21-cursor-oct21c-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b2-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct21c-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 14 rendered greetings in `tools/ingest/runs/2026-10-21-cursor-oct21c-b3-review.json` are full first names: Peggy Walkush, Kyle Launius, Brad Nelson, Nabeel Khashan, Luisa LaMagra, Scott Otis, Lizabeth Nagel, Carlos Diaz-Sampol, Ben Foster, Bruno Zucca, Travis Thomas, Ryan Cassin, Tyler Bjarnson, Joseph Libutti.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Ori Allon | compass.com | fourwindsnorth.com | Luka decides |

Answer: confirmed. Hit, Luka decides (domain not changed):
- Ori Allon, ori@compass.com vs fourwindsnorth.com, in `tools/planner/runs/2026-10-06-cursor-oct21c-b3-final-plan.json`

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-21-cursor-oct21c-b3-review.json` has no `review:no_email` stop (the stop is `review:not_personalized` 5).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| 4 Winds North - Estate Management | listing category none | no listing of their own | Luka decides |
| LinebackerProperties | listing category none | no listing of their own | Luka decides |
| Trident Property Management | listing category none | no listing of their own | Luka decides |
| Cadisa Inc. Miami Property Management Condo HOA | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- 4 Winds North - Estate Management: borderline. Category none. fourwindsnorth.com redirects to a Compass agent page with past sales and no for-rent homes, and the brochure is luxury estate management with no rental inventory, in `tools/research/runs/2026-10-21-cursor-oct21c-b3-listings2/responses/listings-01.json`.
- LinebackerProperties: not a pure out. Category none. Six Houston and Pasadena communities, and every linked ResMan portal showed 0 units on 2026-10-21, in `tools/research/runs/2026-10-21-cursor-oct21c-b3-listings/responses/listings-01.json`.
- Trident Property Management: not a pure out. Category none. tridentmanager.com (St. Petersburg) has services and a rental-analysis page and no vacancies feed, in `listings-01.json`.
- Cadisa Inc. Miami Property Management Condo HOA: Out, HOA-only. The site publishes only condo/HOA service pages and the linked communities are condominium associations, in `tools/research/runs/2026-10-21-cursor-oct21c-b3-listings/responses/listings-03.json`. Person in review: Carlos Diaz-Sampol.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 14 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-21-cursor-oct21c-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b3-hooks/state.json`.

Answer: confirmed, no hits. 8 openers are listing lines (Peggy Walkush, Nabeel Khashan, Luisa LaMagra, Scott Otis, Lizabeth Nagel, Bruno Zucca, Travis Thomas, Tyler Bjarnson). Luisa and Lizabeth (L1) do not give a day count. Tyler states an available date (December 1). 6 hooks end on the lane ask (Kyle Launius, Brad Nelson, Carlos Diaz-Sampol, Ben Foster, Ryan Cassin, Joseph Libutti). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-21-cursor-oct21c-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b3-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct21c-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 9 rendered greetings in `tools/ingest/runs/2026-10-21-cursor-oct21c-b4-review.json` are full first names: Willie Soto, Patrick Juv, Troy Woods, Matt Lacroix, John Hinman, Kerry Webster-Humphreys, Rory Wojcik, Samantha Campis, Kelly Pacheco.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| John Hinman | visionwestgeorgia.com | atlantaproperty.management | Luka decides |
| Rory Wojcik | visionwestgeorgia.com | atlantaproperty.management | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- John Hinman, jhinman@visionwestgeorgia.com vs atlantaproperty.management, in `tools/planner/runs/2026-10-06-cursor-oct21c-b4-final-plan.json`
- Rory Wojcik, rory@visionwestgeorgia.com vs atlantaproperty.management, in the same plan

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-21-cursor-oct21c-b4-review.json` has no `review:no_email` stop (the stop is `review:not_personalized` 4).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Integrated Properties | listing category none | no listing of their own | Luka decides |
| Fort Lauderdale Property Management | listing category none | no listing of their own | Luka decides |
| Fineman Management | listing category none | no listing of their own | Luka decides |
| PMI Salt Lake | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Integrated Properties: not a pure out. Category none. The Buildium feed linked from integratedpropertiesinc.com said no rentals available, in `tools/research/runs/2026-10-21-cursor-oct21c-b4-listings/responses/listings-01.json`.
- Fort Lauderdale Property Management: not a pure out. Category none. The homes-for-rent Rentvine widget said No Listings Found on 2026-10-21, in `listings-01.json`.
- Fineman Management: Out, HOA-only. The site describes condominium association management and has no rental feed, in `listings-01.json`. Person in review: David Fineman.
- PMI Salt Lake: Out, association-only. The site is association management and /salt-lake-homes-for-rent redirects to the homepage, in `tools/research/runs/2026-10-21-cursor-oct21c-b4-listings/responses/listings-02.json`. Person in review: Ryan Bickmore.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 9 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-21-cursor-oct21c-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b4-hooks/state.json`.

Answer: confirmed, no hits. 5 openers are listing lines (Troy Woods, Matt Lacroix, Rory Wojcik, Samantha Campis, Kelly Pacheco). Troy states the rent. Samantha (L1) does not give a day count. Kelly gives a list date (September 27). 4 hooks end on the lane ask (Willie Soto, Patrick Juv, John Hinman, Kerry Webster-Humphreys). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-21-cursor-oct21c-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-21-cursor-oct21c-b4-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
