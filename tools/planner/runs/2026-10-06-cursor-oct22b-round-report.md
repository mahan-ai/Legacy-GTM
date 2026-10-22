# Round cursor-oct22b: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-22, plan today 2026-10-22. Batches: cursor-oct22b-b1, cursor-oct22b-b2, cursor-oct22b-b3, cursor-oct22b-b4. LinkedIn batch: cursor-oct22b-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (2)**
- Findymail: 514 refusals in the last 7d (402 refused ×514)
- InboxKit: balance 1 credits is under the 429 floor (auto top-up off)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                   212    114      0      0    1.89  |    784    140    514      0    2.32  8,683 credits
Prospeo                     104      6      0      0    0.10  |   1244    247      0      0    4.10  1,675 credits (STARTER)
Anymailfinder               101     20      0      0    0.40  |   1046    262      0      0    5.24  19,628 credits
Icypeas                       0      0      0      0    0.00  |    189     18      0      0    0.34  no free balance read wired
Enrow                         0      0      0      0    0.00  |    189     17      0      0    0.29  900 credits
vulnv (Apify verifier)      147    137      0      0    1.48  |    985    897      0      0   10.22  –
Apify (LinkedIn pulls)      202    337      0      0    5.07  |    751   4400      0      0   31.82  $102.48
Exa                         129      –      0      0    2.93  |    555      –      0      0    7.94  no balance API
OpenRouter                    –      –      0      0    0.12  |      –      –      0      0    0.49  $3.48
InboxKit (mailboxes)                                          |                                      1 credits, auto top-up off
```
- Plan day 2026-10-22: Email P 388; LinkedIn P 12.
- LinkedIn engine: 10 of 17 campaigns live, seats sending filip-main, luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct22b-preflight.json` (batch.py check, 2026-10-22T12:15:18Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

| Batch | Person | Company | Rule | Evidence | Status |
|---|---|---|---|---|---|
| b2 | Richard Bray | IDM Companies | listing gone or not theirs | opener writer hold: listing is not his book: he is Commercial Acquisitions & Leasing Manager, industrial acquisitions and commercial leasing, and the Cambridge 1-bed at Acero at Algodon Center is a residential apartment, so the listing in the subject line is not his | held already: no email draft |

Rejection log: `tools/ingest/runs/2026-10-22-cursor-oct22b-rule-rejects.json`.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

| Batch | Person | Company | Flag | Notes |
|---|---|---|---|---|
| b1 | Lindsey Klug | PK Companies | Do not treat | Same person, still there. The live team page lists Lindsey Klug, President of Management, at 1784 Hamilton Rd, Okemos, MI. LinkedIn /in/lindsey-klug-39595872, indexed September 8, 2026, says President at PK Housing & Management, Okemos, President since January 2022, at the firm since May 2008. Recor |
| b2 | Gil Horwitz | Sage Ventures | Do not treat | Same person, still CEO. LinkedIn /in/gil-horwitz-55525518, indexed October 14, 2026, says CEO at Sage Ventures, current, Pikesville, Maryland, and President of Sage Homes since January 2004. The CEO line on that profile starts May 2023. His site gilhorwitz.com and the company about page treat him as |
| b2 | Brandy Herschbach | Complete Property Management | Do not treat | Same person, still named at the firm. The about page title Owner and CEO matches the record. LinkedIn /in/brandy-herschbach-3692a77, indexed October 15, 2026, lists Chief Operating Office at Complete Property Management, current, April 2024 to present, Birmingham, and also Realtor at RealtySouth, cu |
| b3 | Nicholas Karris | Water Tower Realty Management | Do not treat | Same person. LinkedIn /in/nicholas-karris-sr-98ba5139 lists Nicholas Karris Sr., Owner, Water Tower Realty Management Company, Greater Chicago Area. LoopNet lists Nick Karris, Owner, Water Tower Realty Management Company, Chicago, IL 60654. Title matches Owner. Source city was blank. Chicago matches |
| b4 | Kevin Crawford | PMI Beverly Hills | Do not treat | Same person, still Owner and Broker on the PMI Beverly Hills about page. That page lists Kevin K Crawford, Owner and Broker, personal DRE 01992087, Kevin.Crawford@PMI-CV.com, (424) 478-9757 x201. The company license on that page is CA DRE 01992806, the same number on the PMI Coachella Valley site. T |
| b4 | Dobbs Ackermann | Ackermann Group | Do not treat | Same person, still CEO. The company about page, updated February 12, 2026, lists Dobbs Ackermann as Chief Executive Officer. Record title matches that line. The January 24, 2024 Real Estate Investing Club episode 434 calls him President and CEO. Those show notes say more than $1B in assets built and |

## Headline

104 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 13 met, 12 missed, 3 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 100 |
| People found (finder) | 808 |
| People banked | 797 |
| Picks in the final plans | 142 |
| Email picks with a verified email | 137 |
| Personalised emails rendered for review | 104 |
| LinkedIn picks | 3 |
| Vendor spend | $10.19 (pre-check $0.0000, subagent Exa $1.52 included) |
| Subagent Exa (listing research, identify, opener checks) | $1.52 (279 calls) |
| Round wall clock (prepare start to last batch in review) | 1 h 51 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed · 160 banked of 164 found | met · 299 banked of 300 found | missed · 153 banked of 156 found | missed · 185 banked of 188 found |
| Picks in the final plan ≥ 48 | missed · 33 | missed · 35 | missed · 37 | missed · 37 |
| Email picks with a verified email ≥ 38 | missed · 30 | missed · 34 | missed · 37 | missed · 36 |
| Personalised emails rendered for review ≥ 20 | met · 21; 0 stopped review:no_email | met · 24; 1 stopped review:no_email | met · 30; 0 stopped review:no_email | met · 29; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $2.02 (finder $1.27 · lookups $0.54 · presence $0.07 · hooks Exa $0.15) | met · $2.42 (finder $1.56 · lookups $0.77 · presence $0.00 · hooks Exa $0.09) | met · $2.13 (finder $1.31 · lookups $0.65 · presence $0.00 · hooks Exa $0.17) | met · $2.09 (finder $1.36 · lookups $0.63 · presence $0.00 · hooks Exa $0.10) |
| LinkedIn picks 4-12 (LinkedIn batch only) | missed · 3 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.1 |
| sweep | done | 1.3 |
| pick | done | 9.6 |
| find | done | 9.4 |
| bank | done | 19.1 |
| commit | done | 0.0 |

Prepare: done, 40 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 6, 25 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 11 |
| 2 · Listing, no days | 45 |
| 3 · No listing of their own (goes to content) | 16 |
| Not researched | 28 |

### Plan by campaign (round)

**Plan: 142 people across 71 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 34 | 26 | 39% |
| C-suite podcast | 20% | 13 | 13 | 20% |
| C-suite mentorship | 20% | 13 | 13 | 20% |
| C-suite content | 10% | 6 | 14 | 21% |
| L3 sales slow-listing | 90% | 28 | 24 | 83% |
| L3 podcast | 10% | 1 | 5 | 17% |
| L2 sales slow-listing | 70% | 9 | 9 | 69% |
| L2 content | 30% | 4 | 4 | 31% |
| L1 sales intro | 70% | 22 | 20 | 65% |
| L1 content | 30% | 9 | 11 | 35% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 33% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 1 | 1 | 33% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 33% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite sales · with days: 8 of 34 fell back (8 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 4 of 28 fell back (4 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 2 of 22 fell back (2 to L1 content); the head's share covers its whole chain
- 22 small-level rounding gaps (each batch below lists its own)

Funnel: 838 people in the bank for these accounts → 44 no_persona → 503 level_taken (benched for later batches) → 0 no_row_fits → 149 other stops → 142 picks → 138 with email.

Lane totals: sales 81, podcast 19, mentorship 13, content 29. Channel: Email 139, LinkedIn 3.

## cursor-oct22b-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct22b-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-22-cursor-oct22b-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed | 160 banked of 164 found |
| Picks in the final plan ≥ 48 | missed | 33 |
| Email picks with a verified email ≥ 38 | missed | 30 |
| Personalised emails rendered for review ≥ 20 | met | 21; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.02 (finder $1.27 · lookups $0.54 · presence $0.07 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | missed | 3 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Karthik Kandavel | review:missing_variable | outreach_hook |
| Karthik Kandavel | identify:collision |  |
| JC Davis | identify:collision |  |
| mango real estate llc | accounts:not_available | Exhausted |
| Hearthstone Realty, Inc | accounts:not_available | Exhausted |
| Alliance Rental Homes | accounts:nobody_found | people_found_at 2026-10-22 |
| AmTrust Realty Property Management | accounts:nobody_found | people_found_at 2026-10-22 |

Not holds: 8 content picks (template copy, go out with the approval), 3 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.6 |
| contact | done | 14.2 |
| contact2 | done | 0.8 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.4 |

Waiting on judgment tasks between stages: prepare → contact 15.4, contact → contact2 16.5, contact2 → hooks-write 7.5, hooks-write → hooks-judge 7.8, hooks-judge → finish 6.8.
Batch wall clock (first stage start to in review): 1 h 11 m.
Email lookups: 7 rounds, $0.54, 30 found. Listing research Exa calls from subagents: $1.52 (279 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 2: Mayfair Real Estate LLC, Teamwork Real Estate Solutions |
| 2 · Listing, no days | 11: Norhart, Marketplace Homes, Rk Securities, CHARLESGATE, WOGAN GROUP, SYNC, CWS Capital, The Alexander Company, Bci Management, Red Rock Realty Group, IPI Property Management |
| 3 · No listing of their own (goes to content) | 8: The Davis Companies, Strata Equity Group, PK Companies, LNWA, Insite Properties, AW Perry, mango real estate llc, Hearthstone Realty, Inc |
| Not researched | 4: ROOST Real Estate Co, Alliance Rental Homes, Legacy PM LLC, AmTrust Realty Property Management |

### Plan by campaign

**Plan: 33 people across 20 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 5 | 29% |
| C-suite podcast | 20% | 3 | 3 | 18% |
| C-suite mentorship | 20% | 3 | 3 | 18% |
| C-suite content | 10% | 2 | 6 | 35% |
| L3 sales slow-listing | 90% | 6 | 5 | 83% |
| L3 podcast | 10% | 0 | 1 | 17% |
| L2 sales slow-listing | 70% | 2 | 2 | 67% |
| L2 content | 30% | 1 | 1 | 33% |
| L1 sales intro | 70% | 3 | 3 | 75% |
| L1 content | 30% | 1 | 1 | 25% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 33% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 1 | 1 | 33% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 33% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite: 3 people, 9% of them is 0.3, rounded to 1 on C-suite li
- C-suite: 3 people, 15% of them is 0.5, rounded to 1 on C-suite li
- C-suite: 3 people, 8% of them is 0.2, rounded to 1 on C-suite li
- C-suite: 3 people, 8% of them is 0.2, rounded to 0 on C-suite li
- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 5 people, 90% of them is 4.5, rounded to 5 on L3 sales slow-listing
- Head of operations: 5 people, 10% of them is 0.5, rounded to 0 on L3 podcast
- Leasing agent: 4 people, 70% of them is 2.8, rounded to 3 on L1 sales intro
- Leasing agent: 4 people, 30% of them is 1.2, rounded to 1 on L1 content
- C-suite sales · with days: 4 of 9 fell back (4 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 6 fell back (1 to L3 podcast); the head's share covers its whole chain

Funnel: 172 people in the bank for these accounts → 9 no_persona → 95 level_taken (benched for later batches) → 0 no_row_fits → 35 other stops → 33 picks → 31 with email.

Lane totals: sales 17, podcast 5, mentorship 3, content 8. Channel: Email 30, LinkedIn 3.
Content picks (template copy, go out with the approval): 8; with an email: Carlos Michan (Strata Equity Group), Davonta Nathan-Miller (Marketplace Homes), Beatrice Bray (CHARLESGATE), Jacob Blatt (SYNC), Jay Blanton (Insite Properties), Siobhan Oday (AW Perry), Sean Kelly (LNWA), Jeff Monfils (Teamwork Real Estate Solutions).

## cursor-oct22b-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct22b-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-22-cursor-oct22b-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 299 banked of 300 found |
| Picks in the final plan ≥ 48 | missed | 35 |
| Email picks with a verified email ≥ 38 | missed | 34 |
| Personalised emails rendered for review ≥ 20 | met | 24; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.42 (finder $1.56 · lookups $0.77 · presence $0.00 · hooks Exa $0.09) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Richard Bray | review:missing_variable | outreach_hook |
| Allen Chan | review:no_email | 7073ef18-9ac3-41a8-9cc1-890258a4ea62 |
| Mahbod Nia | review:missing_variable | outreach_hook |
| Mahbod Nia | judge:hold | Gone from the company. The May 27, 2026 8-K (item 5.02) closed the Affinius sale, and the filing summary says all prior directors and officers ceased their roles at closing. His July 2, 2026 LinkedIn post is past tense: since completing the sale he needed a minute, looking back on the board, the tea |
| Richard Bray | openers:held_by_writer | listing is not his book: he is Commercial Acquisitions & Leasing Manager, industrial acquisitions and commercial leasing, and the Cambridge 1-bed at Acero at Algodon Center is a residential apartment, so the listing in the subject line is not his |
| Lemmond Farm | accounts:nobody_found | people_found_at 2026-10-22 |
| Blue Tusk Home Solutions | accounts:nobody_found | people_found_at 2026-10-22 |
| Real Property Management Valley | accounts:nobody_found | people_found_at 2026-10-22 |
| American Property Management | accounts:nobody_found | people_found_at 2026-10-22 |
| InvestPro Realty | accounts:not_available | Exhausted |
| Bridgestone Property Solutions LLC | accounts:nobody_found | people_found_at 2026-10-22 |
| Magnolia Terrace | accounts:nobody_found | people_found_at 2026-10-22 |

Not holds: 8 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.1 |
| contact | done | 16.9 |
| contact2 | done | 2.1 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.0 |

Waiting on judgment tasks between stages: prepare → contact 14.9, contact → contact2 13.8, contact2 → hooks-write 6.1, hooks-write → hooks-judge 7.8, hooks-judge → finish 6.9.
Batch wall clock (first stage start to in review): 1 h 11 m.
Email lookups: 8 rounds, $0.77, 36 found. Listing research Exa calls from subagents: $1.52 (279 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 4: Real Property Management Sugarland, Home Rentals Depot, SunCastles Management Inc, Alden Brown & Co., LLC |
| 2 · Listing, no days | 11: Walton Communities, Student Quarters has joined together with The Scion Group, Veris Residential, The Galman Group, Sage Ventures, Fore Property, fred-inc.com, Lindy Communities, Capodagli, IDM Companies, Telos Properties |
| 3 · No listing of their own (goes to content) | 3: HDC Mid Atlantic, Ingerman, InvestPro Realty |
| Not researched | 7: Lemmond Farm, Blue Tusk Home Solutions, Real Property Management Valley, American Property Management, Complete Property Management, Bridgestone Property Solutions LLC, Magnolia Terrace |

### Plan by campaign

**Plan: 35 people across 16 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 8 | 7 | 47% |
| C-suite podcast | 20% | 3 | 3 | 20% |
| C-suite mentorship | 20% | 3 | 3 | 20% |
| C-suite content | 10% | 1 | 2 | 13% |
| L3 sales slow-listing | 90% | 4 | 4 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 sales slow-listing | 70% | 4 | 4 | 67% |
| L2 content | 30% | 2 | 2 | 33% |
| L1 sales intro | 70% | 7 | 6 | 60% |
| L1 content | 30% | 3 | 4 | 40% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of operations: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- C-suite sales · with days: 1 of 8 fell back (1 to C-suite content); the head's share covers its whole chain
- L1 sales intro: 1 of 7 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 315 people in the bank for these accounts → 20 no_persona → 194 level_taken (benched for later batches) → 0 no_row_fits → 66 other stops → 35 picks → 34 with email.

Lane totals: sales 21, podcast 3, mentorship 3, content 8. Channel: Email 35, LinkedIn 0.
Content picks (template copy, go out with the approval): 8; with an email: Daniah Clark (Sage Ventures), Laura Christianson (fred-inc.com), Candice Ford (fred-inc.com), Jon Brennan (Capodagli), Dana Hanchin (HDC Mid Atlantic), Bret Ingerman (Ingerman), Shane Ryan (Veris Residential), Dawn McCreary (Ingerman).

## cursor-oct22b-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct22b-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-22-cursor-oct22b-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed | 153 banked of 156 found |
| Picks in the final plan ≥ 48 | missed | 37 |
| Email picks with a verified email ≥ 38 | missed | 37 |
| Personalised emails rendered for review ≥ 20 | met | 30; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.13 (finder $1.31 · lookups $0.65 · presence $0.00 · hooks Exa $0.17) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Forrest Bassett | review:missing_variable | outreach_hook |
| Townes at University | accounts:nobody_found | people_found_at 2026-10-22 |
| Woodglen Park | accounts:nobody_found | people_found_at 2026-10-22 |
| RNTED | accounts:nobody_found | people_found_at 2026-10-22 |
| Blue Cove Living | accounts:nobody_found | people_found_at 2026-10-22 |
| HomeCourt Property Management | accounts:nobody_found | people_found_at 2026-10-22 |

Not holds: 6 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.3 |
| contact | done | 12.5 |
| contact2 | done | 1.1 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.1 |

Waiting on judgment tasks between stages: prepare → contact 14.7, contact → contact2 7.5, contact2 → hooks-write 9.6, hooks-write → hooks-judge 8.1, hooks-judge → finish 7.7.
Batch wall clock (first stage start to in review): 1 h 04 m.
Email lookups: 4 rounds, $0.65, 37 found. Listing research Exa calls from subagents: $1.52 (279 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 3: Keyrenter Westchester, PMI Citrus Valley, Oak Street Property Management |
| 2 · Listing, no days | 11: The Prime Company, Wasatch Group, UPholdings, Shapell Properties, Inc, Delco Development, Regency Multifamily, Sandalwood Management, Dietz Property Group, Elm Grove Companies, Goodale & Barbieri Company, pmi of Tree City (Property Management Inc of Tree City) |
| 3 · No listing of their own (goes to content) | 3: Selig Enterprises, ensemble.net, Trillist Investment Group |
| Not researched | 8: Focused Property Management (FPM), Townes at University, The Key to Rentals, LLC, Woodglen Park, RNTED, Water Tower Realty Management, Blue Cove Living, HomeCourt Property Management |

### Plan by campaign

**Plan: 37 people across 19 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 8 | 42% |
| C-suite podcast | 20% | 4 | 4 | 21% |
| C-suite mentorship | 20% | 4 | 4 | 21% |
| C-suite content | 10% | 2 | 3 | 16% |
| L3 sales slow-listing | 90% | 8 | 6 | 67% |
| L3 podcast | 10% | 1 | 3 | 33% |
| L2 sales slow-listing | 70% | 1 | 1 | 100% |
| L2 content | 30% | 0 | 0 | 0% |
| L1 sales intro | 70% | 6 | 5 | 62% |
| L1 content | 30% | 2 | 3 | 38% |

- Head of leasing: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of leasing: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- Head of operations: 6 people, 90% of them is 5.4, rounded to 5 on L3 sales slow-listing
- Head of operations: 6 people, 10% of them is 0.6, rounded to 1 on L3 podcast
- Leasing manager: 1 people, 70% of them is 0.7, rounded to 1 on L2 sales slow-listing
- Leasing manager: 1 people, 30% of them is 0.3, rounded to 0 on L2 content
- Leasing agent: 8 people, 70% of them is 5.6, rounded to 6 on L1 sales intro
- Leasing agent: 8 people, 30% of them is 2.4, rounded to 2 on L1 content
- C-suite sales · with days: 1 of 9 fell back (1 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 8 fell back (2 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 1 of 6 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 156 people in the bank for these accounts → 3 no_persona → 100 level_taken (benched for later batches) → 0 no_row_fits → 16 other stops → 37 picks → 37 with email.

Lane totals: sales 20, podcast 7, mentorship 4, content 6. Channel: Email 37, LinkedIn 0.
Content picks (template copy, go out with the approval): 6; with an email: Paul Rowan (The Key to Rentals, LLC), Olivia Thorman (Dietz Property Group), Mindy Selig (Selig Enterprises), William P West (Shapell Properties, Inc), Kimberly Boardman (Selig Enterprises), Daniel Babaoff (ensemble.net).

## cursor-oct22b-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct22b-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-22-cursor-oct22b-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed | 185 banked of 188 found |
| Picks in the final plan ≥ 48 | missed | 37 |
| Email picks with a verified email ≥ 38 | missed | 36 |
| Personalised emails rendered for review ≥ 20 | met | 29; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.09 (finder $1.36 · lookups $0.63 · presence $0.00 · hooks Exa $0.10) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Nyeesha Caldwell | review:no_email | 234cd109-4ee2-4ee5-8965-8a9adc1b9819 |
| Ray Kawas | review:missing_variable | outreach_hook |
| Ray Kawas | judge:hold | Gone from the company. LinkedIn indexed 2026-09-19 headlines Director, Commercial Leasing at Lefrak, not Vice President at BLDG. LoopNet lists him Commercial Leasing Director at LeFrak Property Management in Jersey City, and the May 6, 2025 Real Estate NJ piece calls him director of leasing with LeF |
| Trinity Property Management | accounts:nobody_found | people_found_at 2026-10-22 |
| United States Realty Fund | accounts:nobody_found | people_found_at 2026-10-22 |
| On Pointe Property Management | accounts:nobody_found | people_found_at 2026-10-22 |
| Royce Realty & Property Management | accounts:nobody_found | people_found_at 2026-10-22 |
| RPM Vitality | accounts:nobody_found | people_found_at 2026-10-22 |
| A Saccone & Sons | accounts:not_available | Exhausted |
| Safe Harbor Property Management | accounts:nobody_found | people_found_at 2026-10-22 |

Not holds: 6 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.6 |
| contact | done | 16.3 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.2 |

Waiting on judgment tasks between stages: prepare → contact 14.4, contact → hooks-write 14.4, hooks-write → hooks-judge 8.2, hooks-judge → finish 7.8.
Batch wall clock (first stage start to in review): 1 h 04 m.
Email lookups: 7 rounds, $0.63, 36 found. Listing research Exa calls from subagents: $1.52 (279 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 2: Priority One Property Management, Flow Property Management |
| 2 · Listing, no days | 12: Ackermann Group, BLDG Management, Engel Realty Company, LLC, LBC Boston, Saturday Properties, Legacy Varin, Daniel, Golub, Time Equities Inc, Sierra Pacific Properties, Fath Management Co, City Property Management |
| 3 · No listing of their own (goes to content) | 2: M. Shapiro Real Estate Group, RB Realty Group |
| Not researched | 9: Trinity Property Management, United States Realty Fund, On Pointe Property Management, Royce Realty & Property Management, PMI Beverly Hills, RPM Vitality, A Saccone & Sons, Safe Harbor Property Management, Town Center Crossing |

### Plan by campaign

**Plan: 37 people across 16 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 8 | 6 | 40% |
| C-suite podcast | 20% | 3 | 3 | 20% |
| C-suite mentorship | 20% | 3 | 3 | 20% |
| C-suite content | 10% | 1 | 3 | 20% |
| L3 sales slow-listing | 90% | 10 | 9 | 90% |
| L3 podcast | 10% | 0 | 1 | 10% |
| L2 sales slow-listing | 70% | 2 | 2 | 67% |
| L2 content | 30% | 1 | 1 | 33% |
| L1 sales intro | 70% | 6 | 6 | 67% |
| L1 content | 30% | 3 | 3 | 33% |

- Head of leasing: 5 people, 90% of them is 4.5, rounded to 5 on L3 sales slow-listing
- Head of leasing: 5 people, 10% of them is 0.5, rounded to 0 on L3 podcast
- Head of operations: 5 people, 90% of them is 4.5, rounded to 5 on L3 sales slow-listing
- Head of operations: 5 people, 10% of them is 0.5, rounded to 0 on L3 podcast
- C-suite sales · with days: 2 of 8 fell back (2 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 10 fell back (1 to L3 podcast); the head's share covers its whole chain

Funnel: 195 people in the bank for these accounts → 12 no_persona → 114 level_taken (benched for later batches) → 0 no_row_fits → 32 other stops → 37 picks → 36 with email.

Lane totals: sales 23, podcast 4, mentorship 3, content 7. Channel: Email 37, LinkedIn 0.
Content picks (template copy, go out with the approval): 7; with an email: Melanie Davis-Manning (BLDG Management), Lindsay Hayes (Legacy Varin), Kathryn Rudney (BLDG Management), William Butler (Engel Realty Company, LLC), Adam Salzberg (RB Realty Group), Mark Kassab (M. Shapiro Real Estate Group); no email yet: Nyeesha Caldwell (M. Shapiro Real Estate Group).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct22b-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 21 rendered greetings in `tools/ingest/runs/2026-10-22-cursor-oct22b-b1-review.json` are full first names: Matt Teichman, Kolby Knickerbocker, Will Vann, Holyce Hornischer, Oshin Lliuya Arrega, Marco Mendoza, Jonathan Wogan, Chris McAllister, Juan Pablo Peralta, Christopher Kennedy, Michael Dimella, Keith Dixon, Lindsey Klug, Ken Weiner, Gary Carmell, Chas Nichol, Leah Panagopoulos, Cayla Nichol, Anthony Prear, Tanja Pierce, Jared Clement.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Ken Weiner | ipisandiego.com | ipipropertymanagement.com | Luka decides |

Answer: confirmed. Hit, Luka decides (domain not changed):
- Ken Weiner, ken@ipisandiego.com vs ipipropertymanagement.com, in `tools/planner/runs/2026-10-06-cursor-oct22b-b1-final-plan.json`

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-22-cursor-oct22b-b1-review.json` has no `review:no_email` stop (the stops are `review:not_email` 3, `review:missing_variable` 1, `review:not_personalized` 8).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| The Davis Companies | listing category none | no listing of their own | Luka decides |
| Strata Equity Group | listing category none | no listing of their own | Luka decides |
| PK Companies | listing category none | no listing of their own | Luka decides |
| LNWA | listing category none | no listing of their own | Luka decides |
| Insite Properties | listing category none | no listing of their own | Luka decides |
| AW Perry | listing category none | no listing of their own | Luka decides |
| mango real estate llc | listing category none | no listing of their own | Luka decides |
| Hearthstone Realty, Inc | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- The Davis Companies: not a pure out. Category none. The RentCafe portal loaded as a search shell with no units. Callia is a Toll Brothers joint venture, in `tools/research/runs/2026-10-22-cursor-oct22b-b1-listings/responses/listings-01.json`.
- Strata Equity Group: not a pure out. Category none. The portfolio page says it manages multifamily, and the vacancies found are managed by Cushman & Wakefield, in `listings-02.json`. Person on the content lane: Carlos Michan.
- PK Companies: borderline. Category none. The housing search did not render a vacant unit. A third-party listing for Courtwood Apartments is age-restricted with a rental-subsidy waiting list and was not used, in `listings-02.json`. Person in review: Lindsey Klug.
- LNWA (Leon N. Weiner & Associates): Out, subsidized and public housing. Category none. Arbor Management's property list is Section 8, tax credit, USDA rural, and public housing, and the pages say accepting applications, in `listings-02.json`. Person on the content lane: Sean Kelly.
- Insite Properties: Out, commercial. Category none. The site describes a Charlotte and Nashville commercial firm (small-bay office, industrial, medical). The homepage mentions residential among asset types they invest in, and no residential rental was found, in `listings-03.json`. Person on the content lane: Jay Blanton.
- AW Perry: Out, commercial. Category none. The site lists commercial office and flex, plus for-sale home sites. AppFolio listings is page-not-found, in `tools/research/runs/2026-10-22-cursor-oct22b-b1-listings2/responses/listings-01.json`. Person on the content lane: Siobhan Oday.
- mango real estate llc: not a pure out. Category none. mangonc.com/rentals said all rentals are currently leased, in `listings-04.json`. Account exhausted, nobody going out.
- Hearthstone Realty, Inc: not a pure out. Category none. The site describes residential and condo-association management and has no rentals page, in `listings-04.json`. Account exhausted, nobody going out.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 23 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-22-cursor-oct22b-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b1-hooks/state.json`.

Answer: confirmed, no hits. 15 openers are listing lines (Matt Teichman, Will Vann, Holyce Hornischer, Oshin Lliuya Arrega, Marco Mendoza, Juan Pablo Peralta, Christopher Kennedy, Keith Dixon, Ken Weiner, Gary Carmell, Chas Nichol, Cayla Nichol, Anthony Prear, Tanja Pierce, Jared Clement). Marco, Juan, and Cayla (L1) and Oshin and Keith (L2) do not give a day count. Christopher states listed since mid August and the price drop. 6 rendered hooks end on the lane ask (Kolby Knickerbocker, Jonathan Wogan, Chris McAllister, Michael Dimella, Lindsey Klug, Leah Panagopoulos). Mike Kaeding and John Fabirkiewicz are stamped and not in the rendered email set (LinkedIn). Karthik Kandavel and JC Davis have no hook. Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-22-cursor-oct22b-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b1-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct22b-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 24 rendered greetings in `tools/ingest/runs/2026-10-22-cursor-oct22b-b2-review.json` are full first names: Christine Lanno, Brandy Herschbach, Frank Lindy, DeAndre Green-Roos, Robert H Clegg, Leann Johnstone, Tamika Morgan, Valerie Tovar, Chidera Ogbu, Alicia Porter, Kaya Banton, Jeff Gordon, Bill Arpe, Gil Horwitz, Janet Pursley, Joseph Eisenstein, George M Capodagli, Tom Wilkes, Christopher New, Brett Goldenhorn, Michael Gustin, Brandon Brown, Eric Baggett, Josh Gorokhovsky.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Kaya Banton | comehometolindy.com | lindyproperty.com | Luka decides |

Answer: confirmed. Hit, Luka decides (domain not changed):
- Kaya Banton, kb@comehometolindy.com vs lindyproperty.com, in `tools/planner/runs/2026-10-06-cursor-oct22b-b2-final-plan.json`

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. Hit:
- Allen Chan, IDM Companies, stopped `review:no_email` (record `7073ef18-9ac3-41a8-9cc1-890258a4ea62`) and was not rendered. File: `tools/ingest/runs/2026-10-22-cursor-oct22b-b2-review.json`. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Mahbod Nia | judge:hold | Gone from the company. The May 27, 2026 8-K (item 5.02) closed the Affinius sale, and the filing summary says all prior directors and officers ceased their roles at closing. His July 2, 2026 LinkedIn  | Luka decides |
| HDC Mid Atlantic | listing category none | no listing of their own | Luka decides |
| Ingerman | listing category none | no listing of their own | Luka decides |
| InvestPro Realty | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Mahbod Nia / Veris Residential: not an ICP out. He left the firm. The judge held him (May 27, 2026 8-K, prior officers ceased; July 2, 2026 LinkedIn farewell), in `tools/research/runs/2026-10-22-cursor-oct22b-b2-hooks/state.json`. Not rendered (`review:missing_variable`).
- HDC Mid Atlantic: Out, income-restricted housing. Category none. The community pages are waiting lists or income-limited Section 8 applications, not an open rental, in `tools/research/runs/2026-10-22-cursor-oct22b-b2-listings/responses/listings-02.json`. Person on the content lane: Dana Hanchin.
- Ingerman: Out, affordable housing, and the firm says management moved. Category none. The homepage says development and property management are now part of MRK (May 13, 2026), in `listings-02.json`. People on the content lane: Bret Ingerman, Dawn McCreary.
- InvestPro Realty: not a pure out. Category none. The only rental, 6544 Timberview Ct, shows leased on MLS on 2026-07-02 and is over 70 days, so it was not used, in `listings-04.json`. Account exhausted, nobody going out.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 24 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-22-cursor-oct22b-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b2-hooks/state.json`.

Answer: confirmed, no hits. 19 openers are listing lines (Christine Lanno, DeAndre Green-Roos, Robert H Clegg, Leann Johnstone, Tamika Morgan, Valerie Tovar, Chidera Ogbu, Alicia Porter, Kaya Banton, Jeff Gordon, Bill Arpe, Janet Pursley, Joseph Eisenstein, Tom Wilkes, Brett Goldenhorn, Michael Gustin, Brandon Brown, Eric Baggett, Josh Gorokhovsky). Tamika, Valerie, Chidera, Alicia, and Kaya (L1) and DeAndre, Robert, and Leann (L2) do not give a day count. Christine states up since early September. Janet states mid September. 5 rendered hooks end on the lane ask (Brandy Herschbach, Frank Lindy, Gil Horwitz, George M Capodagli, Christopher New). Mahbod Nia's hook is judge:hold and was not rendered. Richard Bray was held by the opener writer and was not rendered. Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-22-cursor-oct22b-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b2-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct22b-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 30 rendered greetings in `tools/ingest/runs/2026-10-22-cursor-oct22b-b3-review.json` are full first names: Vikki Carter, Nicholas Karris, Chris Elsey, Jessica Berzac, Kannon Callis, Hadi Darvish, Jim Saine, Janie Caroom, Bill Duffy, Kimberly Grubb, Maya Dailey, Tanner Ross, Michael Moskowitz, David L Schleyer, Brandon Brugal, Dell Loy Hansen, William Juliano, Kristi Allen, Seth Giersdorf, James Haverfield, Brittney Warters, Carly Dietz, David Peterson, Joel Ospovat, Beau May, Kaci Owens, Ryan Oberg, Kelly Brown, Joe Pergine, Jeff Holt.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| James Haverfield | netwasatch.com | wasatchgroup.com | Luka decides |
| Jeff Holt | netwasatch.com | wasatchgroup.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- James Haverfield, james.haverfield@netwasatch.com vs wasatchgroup.com, in `tools/planner/runs/2026-10-06-cursor-oct22b-b3-final-plan.json`
- Jeff Holt, jeffrey.holt@netwasatch.com vs wasatchgroup.com, in the same plan

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-22-cursor-oct22b-b3-review.json` has no `review:no_email` stop (the stops are `review:missing_variable` 1, `review:not_personalized` 6).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Selig Enterprises | listing category none | no listing of their own | Luka decides |
| ensemble.net | listing category none | no listing of their own | Luka decides |
| Trillist Investment Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Selig Enterprises: not a pure out. Category none. The public search is retail and commercial, and Westbound at The Works is leased by RangeWater, in `tools/research/runs/2026-10-22-cursor-oct22b-b3-listings/responses/listings-01.json`. People on the content lane: Mindy Selig, Kimberly Boardman.
- ensemble.net: not a pure out. Category none. The site lists multifamily developments. AVE Santa Clara is leased by Korman's AVE brand, and 442 Residences is marked Developed/Sold, in `listings-01.json`. Person on the content lane: Daniel Babaoff.
- Trillist Investment Group: not a pure out. Category none. The site is an investment portfolio (condos at AQUA). No vacancy feed names Trillist as the manager, in `listings-03.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 30 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-22-cursor-oct22b-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b3-hooks/state.json`.

Answer: confirmed. Hit:
- Forrest Bassett, copy rule (mentorship hook uses "podcast"). The hook in `tools/research/runs/2026-10-22-cursor-oct22b-b3-hooks/state.json` is tier mentorship and ends "Would love to have you unpack that choice on my podcast." Status is `tiered`, not stamped, and the email was not rendered (`review:missing_variable`).

The other 30 rendered emails are clean. 20 openers are listing lines (Vikki Carter, Jessica Berzac, Kannon Callis, Hadi Darvish, Janie Caroom, Bill Duffy, Kimberly Grubb, Maya Dailey, Tanner Ross, David L Schleyer, Brandon Brugal, Seth Giersdorf, James Haverfield, Brittney Warters, Carly Dietz, Beau May, Kaci Owens, Ryan Oberg, Kelly Brown, Jeff Holt). Kimberly, Maya, Tanner, James, and Ryan (L1) and Bill Duffy (L2) do not give a day count. Vikki and Hadi state mid September. Brandon states mid August. 10 rendered hooks end on the lane ask (Nicholas Karris, Chris Elsey, Jim Saine, Michael Moskowitz, Dell Loy Hansen, William Juliano, Kristi Allen, David Peterson, Joel Ospovat, Joe Pergine). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-22-cursor-oct22b-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b3-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct22b-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 29 rendered greetings in `tools/ingest/runs/2026-10-22-cursor-oct22b-b4-review.json` are full first names: Melissa Cohen, Brent Rogers, Kevin Crawford, Harry Fath, Rachel Gill, Yana Lutsenko, Brooklyn Johnson, Jordan Thompson, Carter Jenkins, Delaney Coleman, Britany Geidl, Greg Long, Rachel Precilla, Patrick Henry, Michael Newman, Francis Greenburger, Dobbs Ackermann, Margarita Casto, Douglas Messner, Michael Johnson, Francesca Zito, Stutts Everette, Jordann Morgan, Jayme Shin, Evan Kupferberg, Kim Cunningham, David Nankin, Gus Villalobos, Lilia Nath.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Kevin Crawford | pmibeverlyhills.com | beverlyhillspropertymanagementinc.com | Luka decides |
| Rachel Gill | junipersquare.com | golubandcompany.com | Luka decides |
| Brooklyn Johnson | costar.com | ackermanngroup.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Kevin Crawford, kevin@pmibeverlyhills.com vs beverlyhillspropertymanagementinc.com, in `tools/planner/runs/2026-10-06-cursor-oct22b-b4-final-plan.json`
- Rachel Gill, rachel@junipersquare.com vs golubandcompany.com, in the same plan
- Brooklyn Johnson, bjohnson@costar.com vs ackermanngroup.com, in the same plan

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. Hit:
- Nyeesha Caldwell, M. Shapiro Real Estate Group, stopped `review:no_email` (record `234cd109-4ee2-4ee5-8965-8a9adc1b9819`) and was not rendered. File: `tools/ingest/runs/2026-10-22-cursor-oct22b-b4-review.json`. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Ray Kawas | judge:hold | Gone from the company. LinkedIn indexed 2026-09-19 headlines Director, Commercial Leasing at Lefrak, not Vice President at BLDG. LoopNet lists him Commercial Leasing Director at LeFrak Property Manage | Luka decides |
| M. Shapiro Real Estate Group | listing category none | no listing of their own | Luka decides |
| RB Realty Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Ray Kawas / BLDG Management: not an ICP out of the account. He left the firm. The judge held him (LinkedIn and a May 2025 Real Estate NJ piece put him in commercial leasing at LeFrak), in `tools/research/runs/2026-10-22-cursor-oct22b-b4-hooks/state.json`. Not rendered (`review:missing_variable`).
- M. Shapiro Real Estate Group: borderline, manufactured-home sales. Category none. The availability pages are homes for sale, not rentals, in `tools/research/runs/2026-10-22-cursor-oct22b-b4-listings/responses/listings-02.json`. Person on the content lane: Mark Kassab. No email yet: Nyeesha Caldwell.
- RB Realty Group: not a pure out. Category none. The Propertyware widget returned 403, and the one WordPress listing says no current vacancies, in `listings-04.json`. Person on the content lane: Adam Salzberg.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 29 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-22-cursor-oct22b-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b4-hooks/state.json`.

Answer: confirmed, no hits. 23 openers are listing lines (Melissa Cohen, Harry Fath, Rachel Gill, Yana Lutsenko, Brooklyn Johnson, Jordan Thompson, Carter Jenkins, Delaney Coleman, Britany Geidl, Greg Long, Rachel Precilla, Patrick Henry, Michael Newman, Margarita Casto, Michael Johnson, Francesca Zito, Stutts Everette, Jordann Morgan, Jayme Shin, Evan Kupferberg, David Nankin, Gus Villalobos, Lilia Nath). Brooklyn, Jordan, Carter, Delaney, Britany, and Rachel Precilla (L1) and Rachel Gill and Yana (L2) do not give a day count. Melissa states listed since early September and the price drop. 6 rendered hooks end on the lane ask (Brent Rogers, Kevin Crawford, Francis Greenburger, Dobbs Ackermann, Douglas Messner, Kim Cunningham). Ray Kawas is judge:hold and was not rendered. Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-22-cursor-oct22b-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-22-cursor-oct22b-b4-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
