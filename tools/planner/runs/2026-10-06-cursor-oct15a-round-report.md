# Round cursor-oct15a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-15, plan today 2026-10-15. Batches: cursor-oct15a-b1, cursor-oct15a-b2, cursor-oct15a-b3, cursor-oct15a-b4. LinkedIn batch: cursor-oct15a-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (4)**
- Prospeo: 71 errors in the last 7d (400 error ×71)
- Icypeas: 1 errors in the last 7d (200 error ×1)
- Findymail: balance -8,822 credits is under the 500 floor
- InboxKit: renewal 2026-10-17 in 2 days (143 mailboxes prepaid to 2026-10-17 17:28Z; 429 credits needed, auto top-up off; Luka funds it on Oct 16)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                     0      0      0      0    0.00  |   1543    526      0      0    7.35  -8,822 credits
Prospeo                       0      0      0      0    0.00  |   1046     54      0     71    0.78  1,920 credits (STARTER)
Anymailfinder                 0      0      0      0    0.00  |   1009     83      0      0    1.56  9,886 credits
Icypeas                       0      0      0      0    0.00  |    959     29      0      1    0.55  no free balance read wired
Enrow                         0      0      0      0    0.00  |    957     49      0      0    0.80  917 credits
vulnv (Apify verifier)        0      0      0      0    0.00  |   1204   1102      0      0   16.75  –
Apify (LinkedIn pulls)        0      0      0      0    0.00  |   4273   7434      0      0  121.74  $43.55
Exa                           0      –      0      0    0.00  |    649      –      0      0    6.72  no balance API
OpenRouter                    –      –      0      0    0.00  |      –      –      0      0    0.68  $5.55
InboxKit (mailboxes)                                          |                                      430 credits, auto top-up off
```
- Plan day 2026-10-15: Email P 450; LinkedIn P 12.
- LinkedIn engine: 8 of 16 campaigns live, seats sending luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct15a-preflight.json` (batch.py check, 2026-10-15T18:37:05Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

None found in the listing facts, the pre-check, the opener holds or the judge holds.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

None.

## Headline

113 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 17 met, 4 missed, 7 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 100 |
| People found (finder) | 891 |
| People banked | n/a (people CSV missing for landlord.net) |
| Picks in the final plans | 172 |
| Email picks with a verified email | 158 |
| Personalised emails rendered for review | 113 |
| LinkedIn picks | 11 |
| Vendor spend | $12.79 (pre-check $0.0208, subagent Exa $1.91 included) |
| Subagent Exa (listing research, identify, opener checks) | $1.91 (355 calls) |
| Round wall clock (prepare start to last batch in review) | 2 h 49 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a · not attributable per batch: people CSV missing for landlord.net; finder found 268 | n/a · not attributable per batch: people CSV missing for landlord.net; finder found 175 | n/a · not attributable per batch: people CSV missing for landlord.net; finder found 252 | n/a · not attributable per batch: people CSV missing for landlord.net; finder found 196 |
| Picks in the final plan ≥ 48 | met · 52 | missed · 38 | missed · 35 | missed · 47 |
| Email picks with a verified email ≥ 38 | met · 41 (40 in the frozen plan + 1 verified by the last lookup round, in Attio) | met · 38 | missed · 33 | met · 46 |
| Personalised emails rendered for review ≥ 20 | met · 28; 0 stopped review:no_email | met · 26; 0 stopped review:no_email | met · 23; 2 stopped review:no_email | met · 36; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $3.10 (finder $1.43 · lookups $1.24 · presence $0.15 · hooks Exa $0.28) | met · $2.16 (finder $1.16 · lookups $0.88 · presence $0.00 · hooks Exa $0.12) | met · $2.85 (finder $1.47 · lookups $1.24 · presence $0.00 · hooks Exa $0.13) | met · $2.75 (finder $1.25 · lookups $1.36 · presence $0.00 · hooks Exa $0.14) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 11 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.1 |
| sweep | done | 0.6 |
| pick | done | 11.6 |
| find | done | 24.3 |
| bank | done | 26.2 |
| commit | done | 0.0 |

Prepare: done, 1 h 03 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 8, 29 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 19 |
| 2 · Listing, no days | 42 |
| 3 · No listing of their own (goes to content) | 24 |
| Not researched | 15 |

### Plan by campaign (round)

**Plan: 172 people across 83 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 35 | 23 | 32% |
| C-suite podcast | 20% | 15 | 15 | 21% |
| C-suite mentorship | 20% | 14 | 14 | 20% |
| C-suite content | 10% | 7 | 19 | 27% |
| L3 sales slow-listing | 90% | 28 | 22 | 73% |
| L3 podcast | 10% | 2 | 8 | 27% |
| L2 sales slow-listing | 70% | 12 | 12 | 67% |
| L2 content | 30% | 6 | 6 | 33% |
| L1 sales intro | 70% | 29 | 25 | 60% |
| L1 content | 30% | 13 | 17 | 40% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 2 | 2 | 18% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 2 | 2 | 18% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 2 | 2 | 18% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite sales · with days: 12 of 35 fell back (12 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 6 of 28 fell back (6 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 4 of 29 fell back (4 to L1 content); the head's share covers its whole chain
- 17 small-level rounding gaps (each batch below lists its own)

Funnel: 943 people in the bank for these accounts → 68 no_persona → 490 level_taken (benched for later batches) → 0 no_row_fits → 213 other stops → 172 picks → 159 with email.

Lane totals: sales 88, podcast 26, mentorship 16, content 42. Channel: Email 161, LinkedIn 11.

## cursor-oct15a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct15a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-15-cursor-oct15a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for landlord.net; finder found 268 |
| Picks in the final plan ≥ 48 | met | 52 |
| Email picks with a verified email ≥ 38 | met | 41 (40 in the frozen plan + 1 verified by the last lookup round, in Attio) |
| Personalised emails rendered for review ≥ 20 | met | 28; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $3.10 (finder $1.43 · lookups $1.24 · presence $0.15 · hooks Exa $0.28) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 11 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Jessica Huang | review:missing_variable | outreach_hook |
| Jessica Huang | identify:collision |  |
| Noel Khalil | judge:hold | deceased. The firm's October 25, 2021 release says founder, chairman, and CEO Noel Khalil died that morning at 70. Do not contact. |

Not holds: 12 content picks (template copy, go out with the approval), 11 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.3 |
| contact | done | 42.3 |
| contact2 | done | 3.7 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.1 |
| finish | done | 1.5 |

Waiting on judgment tasks between stages: prepare → contact 17.1, contact → contact2 9.6, contact2 → hooks-write 12.3, hooks-write → hooks-judge 9.8, hooks-judge → finish 9.6.
Batch wall clock (first stage start to in review): 1 h 46 m.
Email lookups: 8 rounds, $1.24, 41 found. Listing research Exa calls from subagents: $1.91 (355 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 6: Platinum Property Management, Keyrenter Denver, Skyline Property Management, MAR Companies Real Estate Investment and Property Management, Galvan & Gardner, Oak Island Vacation Rentals & Beach Homes |
| 2 · Listing, no days | 12: Hendersen-Webb, Inc, Summit Management Services, Inc, Haley Companies, Dunlap & Magee Property Management Inc, Western Wealth Communities, CAM Properties, AMP Residential, fourstarrealty.com, Pioneer Enterprises, Robert Hancock & Co, Service Star Realty, Evergreen Property Management, Inc |
| 3 · No listing of their own (goes to content) | 6: Columbia Residential, SHP Management Corp, JL Gray Company, LHP Capital, LLC, blueridgerentals.com, Corridor |
| Not researched | 1: mrerent.com |

### Plan by campaign

**Plan: 52 people across 24 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 8 | 5 | 33% |
| C-suite podcast | 20% | 3 | 3 | 20% |
| C-suite mentorship | 20% | 3 | 3 | 20% |
| C-suite content | 10% | 1 | 4 | 27% |
| L3 sales slow-listing | 90% | 6 | 4 | 57% |
| L3 podcast | 10% | 1 | 3 | 43% |
| L2 sales slow-listing | 70% | 4 | 4 | 80% |
| L2 content | 30% | 1 | 1 | 20% |
| L1 sales intro | 70% | 10 | 7 | 50% |
| L1 content | 30% | 4 | 7 | 50% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 2 | 2 | 18% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 2 | 2 | 18% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 2 | 2 | 18% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 1 | 1 | 9% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite: 8 people, 8% of them is 0.6, rounded to 0 on C-suite li
- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 6 people, 90% of them is 5.4, rounded to 5 on L3 sales slow-listing
- Head of operations: 6 people, 10% of them is 0.6, rounded to 1 on L3 podcast
- Head of operations: 3 people, 9% of them is 0.3, rounded to 1 on C-suite li
- Head of operations: 3 people, 8% of them is 0.2, rounded to 0 on C-suite li
- Leasing manager: 5 people, 70% of them is 3.5, rounded to 4 on L2 sales slow-listing
- Leasing manager: 5 people, 30% of them is 1.5, rounded to 1 on L2 content
- C-suite sales · with days: 3 of 8 fell back (3 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 6 fell back (2 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 3 of 10 fell back (3 to L1 content); the head's share covers its whole chain

Funnel: 290 people in the bank for these accounts → 22 no_persona → 160 level_taken (benched for later batches) → 0 no_row_fits → 56 other stops → 52 picks → 42 with email.

Lane totals: sales 26, podcast 9, mentorship 5, content 12. Channel: Email 41, LinkedIn 11.
Content picks (template copy, go out with the approval): 12; with an email: Brad Baar (Corridor), Gauri Bayoumi (Pioneer Enterprises), Angie Roach (Corridor), Ureka Gordon (Hendersen-Webb, Inc), Carlie Hall (Columbia Residential), Gina Hall (Galvan & Gardner), Ryan Lathrobe (Corridor), Melissa Jones (LHP Capital, LLC), Melyssa Nino (Western Wealth Communities), Bridgette Piper (Pioneer Enterprises), Carey Parker (LHP Capital, LLC), Joann Drobonick Hearn (blueridgerentals.com).

## cursor-oct15a-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct15a-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-15-cursor-oct15a-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for landlord.net; finder found 175 |
| Picks in the final plan ≥ 48 | missed | 38 |
| Email picks with a verified email ≥ 38 | met | 38 |
| Personalised emails rendered for review ≥ 20 | met | 26; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.16 (finder $1.16 · lookups $0.88 · presence $0.00 · hooks Exa $0.12) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Shari Goldstein | review:missing_variable | outreach_hook |
| Shari Goldstein | judge:hold | firm outside the ICP: Carolina Mornings is a Western North Carolina vacation rental manager. The anniversary page calls it the leader in vacation rentals, and LinkedIn lists Luxury Vacation Rentals. Short-term rental is out; still founder and CEO, so the stop is the firm |
| weichertspm.com | accounts:unreachable | icp_status Unreachable |

Not holds: 11 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.7 |
| contact | done | 26.2 |
| contact2 | done | 1.6 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.7 |

Waiting on judgment tasks between stages: prepare → contact 16.7, contact → contact2 10.1, contact2 → hooks-write 6.5, hooks-write → hooks-judge 7.4, hooks-judge → finish 8.3.
Batch wall clock (first stage start to in review): 1 h 18 m.
Email lookups: 4 rounds, $0.88, 38 found. Listing research Exa calls from subagents: $1.91 (355 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 5: Swami International Property Management, One Stop Property Management, Nest, Landmark Property Management, Fowler Property Management |
| 2 · Listing, no days | 8: HAYDEN PROPERTIES, Wallace H. Campbell & Co, SteelHead Management, The Finch Group, Westover Companies, Donaldson, Lat Purser & Associates, cspropertymanagement.com |
| 3 · No listing of their own (goes to content) | 6: nicolosifitch.com, Schnitzer West, etkinllc.com, Newby Management, BENJAMIN Apartments + Cityside Homes, Watkins Real Estate Group |
| Not researched | 6: Titan Property Management, weichertspm.com, carolinamornings.com, truhomeproperties.com, C.S.P. Management, WJD Management |

### Plan by campaign

**Plan: 38 people across 20 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 5 | 26% |
| C-suite podcast | 20% | 4 | 4 | 21% |
| C-suite mentorship | 20% | 4 | 4 | 21% |
| C-suite content | 10% | 2 | 6 | 32% |
| L3 sales slow-listing | 90% | 7 | 7 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 sales slow-listing | 70% | 1 | 1 | 50% |
| L2 content | 30% | 1 | 1 | 50% |
| L1 sales intro | 70% | 7 | 6 | 60% |
| L1 content | 30% | 3 | 4 | 40% |

- Head of leasing: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of leasing: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- Head of operations: 4 people, 90% of them is 3.6, rounded to 4 on L3 sales slow-listing
- Head of operations: 4 people, 10% of them is 0.4, rounded to 0 on L3 podcast
- Leasing manager: 2 people, 70% of them is 1.4, rounded to 1 on L2 sales slow-listing
- Leasing manager: 2 people, 30% of them is 0.6, rounded to 1 on L2 content
- C-suite sales · with days: 4 of 9 fell back (4 to C-suite content); the head's share covers its whole chain
- L1 sales intro: 1 of 7 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 188 people in the bank for these accounts → 13 no_persona → 98 level_taken (benched for later batches) → 0 no_row_fits → 39 other stops → 38 picks → 38 with email.

Lane totals: sales 19, podcast 4, mentorship 4, content 11. Channel: Email 38, LinkedIn 0.
Content picks (template copy, go out with the approval): 11; with an email: Tanae Gamble (Nest), Jessica North (SteelHead Management), Jason Marcordes (Landmark Property Management), Martin Newby (Newby Management), Thomas Wilkinson (Lat Purser & Associates), Elisa Muro (Swami International Property Management), Curtis Burstein (etkinllc.com), Pamela Hirsch (Schnitzer West), Ram Mittal (Swami International Property Management), Michael Aide (Watkins Real Estate Group), David Jiang (BENJAMIN Apartments + Cityside Homes).

## cursor-oct15a-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct15a-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-15-cursor-oct15a-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for landlord.net; finder found 252 |
| Picks in the final plan ≥ 48 | missed | 35 |
| Email picks with a verified email ≥ 38 | missed | 33 |
| Personalised emails rendered for review ≥ 20 | met | 23; 2 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.85 (finder $1.47 · lookups $1.24 · presence $0.00 · hooks Exa $0.13) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Priscilla White | review:no_email | 47a1bf1f-ec33-4c7e-a182-e9fe8d7aa98d |
| Reginald Ward | review:no_email | 04dd5094-339d-4cb1-95d9-0e53291b8d38 |
| Bill Brassfield | review:missing_variable | outreach_hook |
| Bill Brassfield | identify:collision |  |
| booerealty.net | accounts:nobody_found | people_found_at 2026-10-15 |

Not holds: 9 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.9 |
| contact | done | 43.3 |
| contact2 | done | 3.2 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.8 |

Waiting on judgment tasks between stages: prepare → contact 16.5, contact → contact2 8.6, contact2 → hooks-write 12.8, hooks-write → hooks-judge 9.8, hooks-judge → finish 9.6.
Batch wall clock (first stage start to in review): 1 h 46 m.
Email lookups: 8 rounds, $1.24, 33 found. Listing research Exa calls from subagents: $1.91 (355 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 5: Sterling Properties Real Estate Services, Fox Property Management, Zenith Properties NW, LLC, Team Sandy Blanton Realty, Inc, Richey Property Management |
| 2 · Listing, no days | 8: Barker Management, Inc, The REMM Group, realtyexpertsfl.com, JVM Realty, mancoabbott.com, Concept Property Management, gocentury.com, Red Tree Real Estate |
| 3 · No listing of their own (goes to content) | 9: highlandapts.com, The Excelsior Group, Dorchester and great Boston real estate, Hawkins Companies, cmamanagement.com, UHM Properties, arrowcos.com, Building Equity Management, Ray Ward Realty & Property Management |
| Not researched | 3: positiveinvestments.com, LandLord, booerealty.net |

### Plan by campaign

**Plan: 35 people across 20 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 5 | 26% |
| C-suite podcast | 20% | 4 | 4 | 21% |
| C-suite mentorship | 20% | 4 | 4 | 21% |
| C-suite content | 10% | 2 | 6 | 32% |
| L3 sales slow-listing | 90% | 8 | 5 | 62% |
| L3 podcast | 10% | 0 | 3 | 38% |
| L2 sales slow-listing | 70% | 1 | 1 | 50% |
| L2 content | 30% | 1 | 1 | 50% |
| L1 sales intro | 70% | 4 | 4 | 67% |
| L1 content | 30% | 2 | 2 | 33% |

- Head of leasing: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of leasing: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- Head of operations: 5 people, 90% of them is 4.5, rounded to 5 on L3 sales slow-listing
- Head of operations: 5 people, 10% of them is 0.5, rounded to 0 on L3 podcast
- Leasing manager: 2 people, 70% of them is 1.4, rounded to 1 on L2 sales slow-listing
- Leasing manager: 2 people, 30% of them is 0.6, rounded to 1 on L2 content
- C-suite sales · with days: 4 of 9 fell back (4 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 3 of 8 fell back (3 to L3 podcast); the head's share covers its whole chain

Funnel: 259 people in the bank for these accounts → 19 no_persona → 138 level_taken (benched for later batches) → 0 no_row_fits → 67 other stops → 35 picks → 33 with email.

Lane totals: sales 15, podcast 7, mentorship 4, content 9. Channel: Email 35, LinkedIn 0.
Content picks (template copy, go out with the approval): 9; with an email: Otis Gates (UHM Properties), John Dorry (Concept Property Management), Leigh Lyman (JVM Realty), Alissa Champion (Fox Property Management), Rob Koop (cmamanagement.com), Lindsay Carroll (Zenith Properties NW, LLC), Chris Brozina (Hawkins Companies), Steve Boyack (JVM Realty), Michael Vinocur (Building Equity Management).

## cursor-oct15a-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct15a-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-15-cursor-oct15a-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for landlord.net; finder found 196 |
| Picks in the final plan ≥ 48 | missed | 47 |
| Email picks with a verified email ≥ 38 | met | 46 |
| Personalised emails rendered for review ≥ 20 | met | 36; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.75 (finder $1.25 · lookups $1.36 · presence $0.00 · hooks Exa $0.14) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Lauren Wallace | review:no_email | 940d5509-3e57-4fff-99bb-7a94ca7364a6 |
| aplacelikehome.com | accounts:nobody_found | people_found_at 2026-10-15 |

Not holds: 10 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.1 |
| contact | done | 31.3 |
| contact2 | done | 2.4 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.1 |
| finish | done | 1.2 |

Waiting on judgment tasks between stages: prepare → contact 16.3, contact → contact2 13.1, contact2 → hooks-write 13.5, hooks-write → hooks-judge 7.6, hooks-judge → finish 9.8.
Batch wall clock (first stage start to in review): 1 h 36 m.
Email lookups: 8 rounds, $1.36, 46 found. Listing research Exa calls from subagents: $1.91 (355 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 3: GC Realty Inc, cheltonbrown.co.uk, Paige & Petrook |
| 2 · Listing, no days | 14: Ray Stone Inc, The Bella Group, vestarealproperty.com, TMG Property Management Services NW, Boyd Wilson, stuttsproperties.com, Indigo Real Estate, Bell Real Estate Inc, Ramshaw Real Estate, Nomadic Real Estate, Ziprent, Silbert Realty, Alliance Property Management, Commercial Northwest Property Management |
| 3 · No listing of their own (goes to content) | 3: JWB Real Estate Capital, Vicinia Property Management, The Momentum Group |
| Not researched | 5: aplacelikehome.com, Lone Star Realty & Property Management Inc, balchenterprises.com, cespremiere.com, redsailpm.com |

### Plan by campaign

**Plan: 47 people across 19 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 8 | 44% |
| C-suite podcast | 20% | 4 | 4 | 22% |
| C-suite mentorship | 20% | 3 | 3 | 17% |
| C-suite content | 10% | 2 | 3 | 17% |
| L3 sales slow-listing | 90% | 7 | 6 | 75% |
| L3 podcast | 10% | 1 | 2 | 25% |
| L2 sales slow-listing | 70% | 6 | 6 | 67% |
| L2 content | 30% | 3 | 3 | 33% |
| L1 sales intro | 70% | 8 | 8 | 67% |
| L1 content | 30% | 4 | 4 | 33% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- C-suite sales · with days: 1 of 9 fell back (1 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 7 fell back (1 to L3 podcast); the head's share covers its whole chain

Funnel: 206 people in the bank for these accounts → 14 no_persona → 94 level_taken (benched for later batches) → 0 no_row_fits → 51 other stops → 47 picks → 46 with email.

Lane totals: sales 28, podcast 6, mentorship 3, content 10. Channel: Email 47, LinkedIn 0.
Content picks (template copy, go out with the approval): 10; with an email: Laura Smith (GC Realty Inc), Zoha Junaid (Ziprent), Megan Meeks (Vicinia Property Management), Chris Renshaw (The Momentum Group), Gregg Cohen (JWB Real Estate Capital), Brandi Risk (Boyd Wilson), Ryley Schubert (JWB Real Estate Capital), Dasheem Smith (JWB Real Estate Capital), Crystal DeHoag (The Bella Group), Yasmin Donneky (cheltonbrown.co.uk).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct15a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 28 rendered greetings in `tools/ingest/runs/2026-10-15-cursor-oct15a-b1-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Deborah Jose | summitmanagementservices.net | smsiliving.com | Luka decides |

Answer: confirmed, 1 hit. Deborah Jose, `djose@summitmanagementservices.net` vs `smsiliving.com`, in `tools/planner/runs/2026-10-06-cursor-oct15a-b1-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. Jessica Huang was not rendered (`review:missing_variable`); she has `jessica@evergreenproperty.net`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| blueridgerentals.com | pre-check unclear | 403 Forbidden | Luka decides |
| Columbia Residential | listing category none | no listing of their own | Luka decides |
| SHP Management Corp | listing category none | no listing of their own | Luka decides |
| JL Gray Company | listing category none | no listing of their own | Luka decides |
| LHP Capital, LLC | listing category none | no listing of their own | Luka decides |
| blueridgerentals.com | listing category none | no listing of their own | Luka decides |
| Corridor | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- blueridgerentals.com: out. Short-term vacation cabins (695+ getaways), in `tools/research/runs/2026-10-15-cursor-oct15a-b1-listings2/responses/listings-01.json`. Pre-check was 403 in `tools/finder/runs/2026-10-15-cursor-oct15a-precheck-identity.csv`.
- Columbia Residential: borderline. Mixed-income and senior directory plus a waitlist, no vacant unit, in `tools/research/runs/2026-10-15-cursor-oct15a-b1-listings/responses/listings-01.json`.
- SHP Management Corp: borderline affordable (~9,200 affordable units, no vacancy feed), in `listings-02.json` in that same run.
- JL Gray Company: borderline subsidized (USDA and HUD, rent based on income), in `listings-02.json`.
- LHP Capital, LLC: borderline subsidized (LIHTC and Section 8 directory), in `listings-03.json`.
- Corridor: borderline. Leasing directory of partner communities, not homes it manages, in `listings-05.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 38 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-15-cursor-oct15a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-15-cursor-oct15a-b1-hooks/state.json`.

Answer: confirmed, no hits. 20 openers are listing lines; 18 stamped hooks end on a podcast invite or the mentorship lead-in. The 28 rendered emails each ask a question in the template body. "How often does the phone ring while you're not available?" is that L1 question, not a lecture.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct15a-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 26 rendered greetings in `tools/ingest/runs/2026-10-15-cursor-oct15a-b2-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Elisa Muro | swamiint.com | swamirentals.com | Luka decides |

Answer: confirmed, 1 hit. Elisa Muro, `emuro@swamiint.com` vs `swamirentals.com`, in `tools/planner/runs/2026-10-06-cursor-oct15a-b2-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. Shari Goldstein was not rendered (`review:missing_variable`); she has `shari@carolinamornings.com`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Newby Management | pre-check unclear | faithfully served the RV and Manufactured Home industries since 1975. | Luka decides |
| carolinamornings.com | pre-check unclear | 403 Forbidden | Luka decides |
| Shari Goldstein | judge:hold | firm outside the ICP: Carolina Mornings is a Western North Carolina vacation rental manager. The anniversary page calls it the leader in vacation rentals, and LinkedIn lists Luxury Vacation Rentals. S | Luka decides |
| nicolosifitch.com | listing category none | no listing of their own | Luka decides |
| Schnitzer West | listing category none | no listing of their own | Luka decides |
| etkinllc.com | listing category none | no listing of their own | Luka decides |
| Newby Management | listing category none | no listing of their own | Luka decides |
| BENJAMIN Apartments + Cityside Homes | listing category none | no listing of their own | Luka decides |
| Watkins Real Estate Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- carolinamornings.com / Shari Goldstein: out. Vacation-rental manager. Judge hold in `tools/research/runs/2026-10-15-cursor-oct15a-b2-hooks/responses/judge-01.json`. Pre-check was 403 in `tools/finder/runs/2026-10-15-cursor-oct15a-precheck-identity.csv`.
- etkinllc.com: out. Office, industrial, retail, and hotel, in `tools/research/runs/2026-10-15-cursor-oct15a-b2-listings/responses/listings-02.json`.
- Newby Management: borderline. RV and manufactured-home manager, no rental feed. Pre-check evidence in the identity CSV; listing in `tools/research/runs/2026-10-15-cursor-oct15a-b2-listings2/responses/listings-01.json`.
- nicolosifitch.com: borderline. RentCafe feed is inactive and branded Bella Management; Sunflower's site names Bella, in `listings-01.json`.
- Schnitzer West: borderline developer. The Avant is leasing, and that site does not name Schnitzer as the manager, in `listings-01.json`.
- BENJAMIN Apartments + Cityside Homes: borderline brokerage. The rental search is other brokers' listings, in `listings-03.json`.
- Watkins Real Estate Group: borderline developer. Creekstone and South and Twenty are managed by Woodward, in `listings-03.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 26 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-15-cursor-oct15a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-15-cursor-oct15a-b2-hooks/state.json`.

Answer: confirmed, no hits. 19 openers are listing lines; 7 stamped hooks end on a podcast invite or the mentorship lead-in. Each of the 26 rendered emails asks a question in the template body.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct15a-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 23 rendered greetings in `tools/ingest/runs/2026-10-15-cursor-oct15a-b3-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. Rechecked `tools/planner/runs/2026-10-06-cursor-oct15a-b3-final-plan.json`: every email domain matches the account domain.

**3. Review rows without an email** (0 expected).

2 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 2 hits, neither rendered. Priscilla White (`47a1bf1f-ec33-4c7e-a182-e9fe8d7aa98d`, athomeboston.com) and Reginald Ward (`04dd5094-339d-4cb1-95d9-0e53291b8d38`, wardrealty.net), stopped `review:no_email` in `tools/ingest/runs/2026-10-15-cursor-oct15a-b3-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| cmamanagement.com | pre-check unclear | AQ | Luka decides |
| Ray Ward Realty & Property Management | pre-check unclear | Ray Ward Realty & Property Management | Luka decides |
| highlandapts.com | listing category none | no listing of their own | Luka decides |
| The Excelsior Group | listing category none | no listing of their own | Luka decides |
| Dorchester and great Boston real estate | listing category none | no listing of their own | Luka decides |
| Hawkins Companies | listing category none | no listing of their own | Luka decides |
| cmamanagement.com | listing category none | no listing of their own | Luka decides |
| UHM Properties | listing category none | no listing of their own | Luka decides |
| arrowcos.com | listing category none | no listing of their own | Luka decides |
| Building Equity Management | listing category none | no listing of their own | Luka decides |
| Ray Ward Realty & Property Management | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- cmamanagement.com: out. CMA HOA Management in Plano, HOA proposals and board services, in `tools/research/runs/2026-10-15-cursor-oct15a-b3-listings/responses/listings-02.json`. Pre-check evidence is only "AQ".
- Hawkins Companies: out. Office and retail, in `listings-01.json`.
- arrowcos.com: out. Commercial lease administration; residential pages are buy and sell, in `listings-03.json`.
- Ray Ward Realty & Property Management: borderline. featured.html is all HAR MLS, not Ward's inventory, in `listings-04.json`. Pre-check evidence is only the company name.
- The Excelsior Group: borderline developer. No unit-level vacancy on excelsiorllc.com, in `listings-01.json`.
- Dorchester and great Boston real estate (athomeboston.com): borderline brokerage. Market-wide IDX, 965 listings, in `listings-01.json`.
- UHM Properties: borderline. Waiting list, no open market-rate unit, in `tools/research/runs/2026-10-15-cursor-oct15a-b3-listings2/responses/listings-01.json`.
- highlandapts.com: not an ICP hit. Apartment manager; the availability widget did not render a unit, in `listings-01.json`.
- Building Equity Management: not an ICP hit. Multifamily manager; vacancies sit in a Propertyware portal, in `listings-03.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 23 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-15-cursor-oct15a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-15-cursor-oct15a-b3-hooks/state.json`.

Answer: confirmed, no hits. 15 openers are listing lines; 8 stamped hooks end on a podcast invite or the mentorship lead-in. Each of the 23 rendered emails asks a question in the template body.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct15a-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 36 rendered greetings in `tools/ingest/runs/2026-10-15-cursor-oct15a-b4-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Destiny Mauldin | bella.llc | bellainvgroup.com | Luka decides |
| Emma Aldridge | bella.llc | bellainvgroup.com | Luka decides |

Answer: confirmed, 2 hits. Destiny Mauldin (`destiny.mauldin@bella.llc`) and Emma Aldridge (`emma.aldridge@bella.llc`) vs `bellainvgroup.com`, in `tools/planner/runs/2026-10-06-cursor-oct15a-b4-final-plan.json`. Luka decides. `bellainvgroup.com` did not load; the firm operates as The Bella Group (`tools/research/runs/2026-10-15-cursor-oct15a-b4-listings/responses/listings-01.json`).

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 1 hit, not rendered. Lauren Wallace (`940d5509-3e57-4fff-99bb-7a94ca7364a6`, vestarealproperty.com), stopped `review:no_email` in `tools/ingest/runs/2026-10-15-cursor-oct15a-b4-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| JWB Real Estate Capital | listing category none | no listing of their own | Luka decides |
| Vicinia Property Management | listing category none | no listing of their own | Luka decides |
| The Momentum Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- The Momentum Group: out. Commercial, retail, office, and facilities management in Liverpool, no residential to-let feed, in `tools/research/runs/2026-10-15-cursor-oct15a-b4-listings/responses/listings-04.json`.
- JWB Real Estate Capital: not an ICP hit. The rental site describes houses and apartments, and no street address was published, in `listings-02.json`.
- Vicinia Property Management: not an ICP hit. Multifamily manager (about 41 properties); no public vacancy, in `listings-03.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 36 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-15-cursor-oct15a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-15-cursor-oct15a-b4-hooks/state.json`.

Answer: confirmed, no hits. 27 openers are listing lines; 9 stamped hooks end on a podcast invite or the mentorship lead-in. Each of the 36 rendered emails asks a question in the template body.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
