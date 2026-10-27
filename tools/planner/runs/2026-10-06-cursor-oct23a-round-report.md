# Round cursor-oct23a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-23, plan today 2026-10-23. Batches: cursor-oct23a-b1, cursor-oct23a-b2, cursor-oct23a-b3, cursor-oct23a-b4. LinkedIn batch: cursor-oct23a-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (3)**
- Findymail: 445 refusals in the last 7d (402 refused ×445)
- OpenRouter: balance $2.78 is under the 3 floor
- InboxKit: balance 1 credits is under the 429 floor (auto top-up off)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                   206     95      0      0    1.58  |    921    235    445      0    3.90  8,588 credits
Prospeo                     112      1      0      0    0.02  |   1076    183      0      0    3.04  1,674 credits (STARTER)
Anymailfinder               111      5      0      0    0.10  |    926    201      0      0    4.02  19,623 credits
Icypeas                       0      0      0      0    0.00  |      0      0      0      0    0.00  no free balance read wired
Enrow                         0      0      0      0    0.00  |      0      0      0      0    0.00  900 credits
vulnv (Apify verifier)      148    143      0      0    1.30  |    924    865      0      0    9.50  –
Apify (LinkedIn pulls)       21      0      0      0    0.64  |    757   4317      0      0   32.42  $95.42
Exa                          72      –      0      0    0.50  |    531      –      0      0    7.86  no balance API
OpenRouter                    –      –      0      0    0.00  |      –      –      0      0    0.49  $2.78
InboxKit (mailboxes)                                          |                                      1 credits, auto top-up off
```
- Plan day 2026-10-23: Email P 388; LinkedIn P 12.
- LinkedIn engine: 10 of 17 campaigns live, seats sending filip-main, luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct23a-preflight.json` (batch.py check, 2026-10-23T12:47:08Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

| Batch | Person | Company | Rule | Evidence | Status |
|---|---|---|---|---|---|
| b2 | Teresa Ribaudo | Jennette Properties | listing over 70 days | listing facts: listing_days 69 on 2026-10-23, so 70 days by 2026-10-24 | rejected in Attio (hook_status draft -> rejected) |
| b2 | Laurie Francey | Jennette Properties | listing over 70 days | listing facts: listing_days 69 on 2026-10-23, so 70 days by 2026-10-24 | rejected in Attio (hook_status draft -> rejected) |
| b2 | Tehaera Carr | Mccaffery | listing gone or not theirs | opener writer hold: listing is not hers: she is Leasing Manager at Lincoln Common, and the studio at The Yards is a Pittsburgh community, so the listing in the subject line is not hers | held already: no email draft |
| b2 | Christi Hoekstra | Mccaffery | listing gone or not theirs | opener writer hold: listing is not hers: she is Leasing Consultant at Tapestry Naperville, and the studio at The Yards is a Pittsburgh community, so the listing in the subject line is not hers | held already: no email draft |
| b2 | Riley Snell | Jl Properties | listing gone or not theirs | opener writer hold: no live unit: Jillian Square's floor-plan page does not mark a unit available or give a list date, and the homepage is a standing welcome with no vacancy, so nothing is up for rent | held already: no email draft |
| b2 | Picerne The View | Picerne | listing gone or not theirs | opener writer hold: not a person, and the listing is not theirs: the record is the community mailbox for The View (picerne@picernefl.com, name Picerne The View), while Apt 2108 is at Level 25 at The Curve in Las Vegas | held already: no email draft |
| b3 | Benjamin Brody | Philips International | listing gone or not theirs | opener writer hold: listing is not his book: he is Vice President, Leasing for the Southeast Region, big box and retail leasing out of Miami, and unit 207 at 670 Bedford Street is a residential apartment in Whitman, MA | held already: no email draft |

Rejection log: `tools/ingest/runs/2026-10-24-cursor-oct23a-rule-rejects.json`.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

| Batch | Person | Company | Flag | Notes |
|---|---|---|---|---|
| b1 | John Hanna | Continental Real Estate Management | Do not treat | Same person, still president. The team page lists John Hanna, President. The our-story page says 2025, three partners, and names John Hanna, thirty-eight years, founding partner. Record title matches. Source city was blank. State College matches, 403 S. Allen St. Suite 206. Scott Hanna, vice preside |
| b2 | Randy Herron | Campus Realty Advisors | Do not treat | Same person, still principal and chief executive. The team page at crm-living.com/our-team lists Randy Herron, Principal Chief Executive Officer. Equilar, sourced to the firm on July 11, 2025, uses that title and marks it current. LinkedIn /in/randy-herron-6358089, indexed October 17, 2026, says Pri |
| b2 | Bennett Borsuk | Cabrio Properties | Do not treat | Same person, still listed as a principal. No page shows a departure, a retirement, or a death. LinkedIn /in/bennettborsuk, indexed October 15, 2026, shows Ann Arbor and no experience section, so it neither confirms nor contradicts the seat. The Org lists him principal owner at Cabrio and also presid |
| b2 | Tynika Duckett | Campus Realty Advisors | Do not treat | Same person, still at the firm. Campus Realty Advisors (the record, campusrealtyadvisors.com) and Campus Realty Management (her LinkedIn) are the same Atlanta student-housing group. The team page at crm-living.com lists Tynika Duckett, Senior Director of Operations, under Development and Operations. |
| b3 | Seth Pilevsky | Philips International | Do not treat | Same person, still co-president. LinkedIn /in/seth-pilevsky-964b2b31, indexed October 17, 2026, lists Co-President of Philips International, current, Great Neck, New York. Record title matches. Source city was blank. Great Neck matches the office at 40 Cutter Mill Road. The 2017 column says Manhatta |
| b3 | RJ Sabatino | T&r Properties | Do not treat | Same person, still Director of Operations. trprop.com/management lists RJ Sabatino, Director of Operations, beside P. Ronald Sabatino, CEO. Do not use the founder's 1983 origin story or the 40th-anniversary spotlight. The company LinkedIn post on November 26, 2025 wishes a happy birthday to Director |

## Headline

123 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 19 met, 6 missed, 3 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 100 |
| People found (finder) | 732 |
| People banked | 716 |
| Picks in the final plans | 175 |
| Email picks with a verified email | 164 |
| Personalised emails rendered for review | 123 |
| LinkedIn picks | 8 |
| Vendor spend | $10.67 (pre-check $0.0000, subagent Exa $1.53 included) |
| Subagent Exa (listing research, identify, opener checks) | $1.53 (281 calls; identify $0.61 / 122; judge $0.02 / 8; listings $0.90 / 149; openers $0.01 / 2) |
| Round wall clock (prepare start to last batch in review) | 28 h 48 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met · 212 banked of 213 found | missed · 185 banked of 196 found | missed · 189 banked of 191 found | missed · 130 banked of 132 found |
| Picks in the final plan ≥ 48 | met · 49 | met · 48 | missed · 42 | missed · 36 |
| Email picks with a verified email ≥ 38 | met · 40 (39 in the frozen plan + 1 verified by the last lookup round, in Attio) | met · 48 | met · 41 | missed · 35 |
| Personalised emails rendered for review ≥ 20 | met · 30; 1 stopped review:no_email | met · 30; 0 stopped review:no_email | met · 35; 1 stopped review:no_email | met · 28; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $2.18 (finder $1.16 · lookups $0.84 · presence $0.00 · hooks Exa $0.18) | met · $2.30 (finder $1.22 · lookups $0.89 · presence $0.00 · hooks Exa $0.20) | met · $2.52 (finder $1.21 · lookups $1.14 · presence $0.00 · hooks Exa $0.17) | met · $2.13 (finder $1.13 · lookups $0.85 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 8 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.5 |
| sweep | done | 2.9 |
| pick | done | 10.0 |
| find | done | 9.0 |
| bank | done | 18.0 |
| commit | done | 0.0 |

Prepare: done, 41 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 19. Gave up (picks held): none.
Subagent waves: 10, 51 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 21 |
| 2 · Listing, no days | 57 |
| 3 · No listing of their own (goes to content) | 12 |
| Not researched | 10 |

### Plan by campaign (round)

**Plan: 175 people across 92 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 38 | 32 | 42% |
| C-suite podcast | 20% | 16 | 16 | 21% |
| C-suite mentorship | 20% | 14 | 14 | 18% |
| C-suite content | 10% | 8 | 14 | 18% |
| L3 sales slow-listing | 90% | 32 | 26 | 74% |
| L3 podcast | 10% | 3 | 9 | 26% |
| L2 sales slow-listing | 70% | 15 | 13 | 62% |
| L2 content | 30% | 6 | 8 | 38% |
| L1 sales intro | 70% | 24 | 20 | 57% |
| L1 content | 30% | 11 | 15 | 43% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 2 | 2 | 25% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 3 | 3 | 38% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 2 | 2 | 25% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 12% |

- C-suite sales · with days: 6 of 38 fell back (6 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 6 of 32 fell back (6 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 2 of 15 fell back (2 to L2 content); the head's share covers its whole chain
- L1 sales intro: 4 of 24 fell back (4 to L1 content); the head's share covers its whole chain
- 22 small-level rounding gaps (each batch below lists its own)

Funnel: 746 people in the bank for these accounts → 56 no_persona → 309 level_taken (benched for later batches) → 0 no_row_fits → 206 other stops → 175 picks → 164 with email.

Lane totals: sales 96, podcast 27, mentorship 15, content 37. Channel: Email 167, LinkedIn 8.

## cursor-oct23a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct23a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-24-cursor-oct23a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 212 banked of 213 found |
| Picks in the final plan ≥ 48 | met | 49 |
| Email picks with a verified email ≥ 38 | met | 40 (39 in the frozen plan + 1 verified by the last lookup round, in Attio) |
| Personalised emails rendered for review ≥ 20 | met | 30; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.18 (finder $1.16 · lookups $0.84 · presence $0.00 · hooks Exa $0.18) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 8 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Serenity Lee | review:no_email | d42a5441-ee90-4fb5-8c3e-8d2cb342c09f |
| Richland Residential | accounts:not_available | Exhausted |

Not holds: 10 content picks (template copy, go out with the approval), 8 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.7 |
| contact | done | 17.5 |
| contact2 | done | 1.7 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.0 |
| finish | done | 1.3 |

Waiting on judgment tasks between stages: prepare → contact 1615.2, contact → contact2 8.1, contact2 → hooks-write 7.7, hooks-write → hooks-judge 9.6, hooks-judge → finish 11.6.
Batch wall clock (first stage start to in review): 27 h 53 m.
Email lookups: 8 rounds, $0.84, 40 found. Listing research Exa calls from subagents: $1.53 (281 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 7: Second Avenue, Continental Real Estate Management, Urban Sites, Sterling Land, Atwood Management, Kingston Management Group, Fusilier Management Group |
| 2 · Listing, no days | 14: Richland Residential, Hometeam Properties, Book & Ladder, Ironstate Properties, S.c. Swiderski, Premium Properties, Pepper Pike Capital Partners, Styles Property Management, Elandis, Sc Bodner Company, Hajjar Management, Busboom Group, Pearl Properties Commercial Management, F X Messina Enterprises |
| 3 · No listing of their own (goes to content) | 2: Dasmen Residential, The Mitchell Company |
| Not researched | 2: Michigan Management And Property Maintenance, Jamm Real Estate |

### Plan by campaign

**Plan: 49 people across 23 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 8 | 7 | 44% |
| C-suite podcast | 20% | 3 | 3 | 19% |
| C-suite mentorship | 20% | 3 | 3 | 19% |
| C-suite content | 10% | 2 | 3 | 19% |
| L3 sales slow-listing | 90% | 5 | 5 | 100% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 sales slow-listing | 70% | 7 | 6 | 60% |
| L2 content | 30% | 3 | 4 | 40% |
| L1 sales intro | 70% | 7 | 6 | 60% |
| L1 content | 30% | 3 | 4 | 40% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 2 | 2 | 25% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 3 | 3 | 38% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 2 | 2 | 25% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 1 | 1 | 12% |

- C-suite: 4 people, 9% of them is 0.4, rounded to 1 on C-suite li
- C-suite: 4 people, 15% of them is 0.6, rounded to 1 on C-suite li
- C-suite: 4 people, 8% of them is 0.3, rounded to 1 on C-suite li
- Head of leasing: 2 people, 90% of them is 1.8, rounded to 2 on L3 sales slow-listing
- Head of leasing: 2 people, 10% of them is 0.2, rounded to 0 on L3 podcast
- Head of leasing: 1 people, 9% of them is 0.1, rounded to 0 on C-suite li
- Head of leasing: 1 people, 15% of them is 0.1, rounded to 1 on C-suite li
- Head of leasing: 1 people, 8% of them is 0.1, rounded to 0 on C-suite li
- Head of operations: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of operations: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- Head of operations: 3 people, 9% of them is 0.3, rounded to 1 on C-suite li
- Head of operations: 3 people, 15% of them is 0.5, rounded to 1 on C-suite li
- Head of operations: 3 people, 8% of them is 0.2, rounded to 1 on C-suite li
- Head of operations: 3 people, 8% of them is 0.2, rounded to 0 on C-suite li
- C-suite sales · with days: 1 of 8 fell back (1 to C-suite content); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 7 fell back (1 to L2 content); the head's share covers its whole chain
- L1 sales intro: 1 of 7 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 217 people in the bank for these accounts → 4 no_persona → 91 level_taken (benched for later batches) → 0 no_row_fits → 73 other stops → 49 picks → 40 with email.

Lane totals: sales 29, podcast 5, mentorship 4, content 11. Channel: Email 41, LinkedIn 8.
Content picks (template copy, go out with the approval): 11; with an email: shawn Shawn Mitchell (The Mitchell Company), Tiffany Swartz (Urban Sites), Avery Baker (Sterling Land), Sharon Konopka (Jamm Real Estate), Michael Rothman (Second Avenue), Emilee Poehner (Urban Sites), Yiseth Veronica Bermudez (Ironstate Properties), Jake Ryan (F X Messina Enterprises), Jeffrey Scott (Michigan Management And Property Maintenance); no email yet: Madison Orr (Dasmen Residential), Serenity Lee (Dasmen Residential).

## cursor-oct23a-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct23a-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-24-cursor-oct23a-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed | 185 banked of 196 found |
| Picks in the final plan ≥ 48 | met | 48 |
| Email picks with a verified email ≥ 38 | met | 48 |
| Personalised emails rendered for review ≥ 20 | met | 30; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.30 (finder $1.22 · lookups $0.89 · presence $0.00 · hooks Exa $0.20) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Tehaera Carr | review:missing_variable | outreach_hook |
| Christi Hoekstra | review:missing_variable | outreach_hook |
| Riley Snell | review:missing_variable | outreach_hook |
| Picerne The View | review:missing_variable | outreach_hook |
| Tehaera Carr | openers:held_by_writer | listing is not hers: she is Leasing Manager at Lincoln Common, and the studio at The Yards is a Pittsburgh community, so the listing in the subject line is not hers |
| Christi Hoekstra | openers:held_by_writer | listing is not hers: she is Leasing Consultant at Tapestry Naperville, and the studio at The Yards is a Pittsburgh community, so the listing in the subject line is not hers |
| Riley Snell | openers:held_by_writer | no live unit: Jillian Square's floor-plan page does not mark a unit available or give a list date, and the homepage is a standing welcome with no vacancy, so nothing is up for rent |
| Picerne The View | openers:held_by_writer | not a person, and the listing is not theirs: the record is the community mailbox for The View (picerne@picernefl.com, name Picerne The View), while Apt 2108 is at Level 25 at The Curve in Las Vegas |
| Pk Companies | accounts:not_available | Exhausted |

Not holds: 14 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.2 |
| contact | done | 13.3 |
| contact2 | done | 0.7 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.9 |

Waiting on judgment tasks between stages: prepare → contact 1615.6, contact → contact2 4.5, contact2 → hooks-write 7.1, hooks-write → hooks-judge 9.3, hooks-judge → finish 9.6.
Batch wall clock (first stage start to in review): 27 h 41 m.
Email lookups: 5 rounds, $0.89, 48 found. Listing research Exa calls from subagents: $1.53 (281 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 4: Potential Property Group -ppgmiami-, Cabrio Properties, Jennette Properties, City Realty Group |
| 2 · Listing, no days | 12: Intermark Management, Mccaffery, Picerne, Rlj Management, Jl Properties, Caliber Living, Wolverine Crossing, Chason Affinity Companies, Campus Realty Advisors, Paramount Investments, Daylight Properties, Mountain-n-plains |
| 3 · No listing of their own (goes to content) | 7: Andrews Organization, Ad-west Realty Services, Benchmark Management, Avr Realty Company, Continental Properties, National Home Rentals, Sima |
| Not researched | 2: Pk Companies, Evergreen Property Management |

### Plan by campaign

**Plan: 48 people across 24 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 6 | 33% |
| C-suite podcast | 20% | 4 | 4 | 22% |
| C-suite mentorship | 20% | 3 | 3 | 17% |
| C-suite content | 10% | 2 | 5 | 28% |
| L3 sales slow-listing | 90% | 10 | 5 | 45% |
| L3 podcast | 10% | 1 | 6 | 55% |
| L2 sales slow-listing | 70% | 7 | 7 | 70% |
| L2 content | 30% | 3 | 3 | 30% |
| L1 sales intro | 70% | 6 | 3 | 33% |
| L1 content | 30% | 3 | 6 | 67% |

- Head of leasing: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of leasing: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- C-suite sales · with days: 3 of 9 fell back (3 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 5 of 10 fell back (5 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 3 of 6 fell back (3 to L1 content); the head's share covers its whole chain

Funnel: 181 people in the bank for these accounts → 8 no_persona → 81 level_taken (benched for later batches) → 0 no_row_fits → 44 other stops → 48 picks → 48 with email.

Lane totals: sales 21, podcast 10, mentorship 3, content 14. Channel: Email 48, LinkedIn 0.
Content picks (template copy, go out with the approval): 14; with an email: Katie Rose (Evergreen Property Management), Josephine Cullerton (National Home Rentals), Megan Billiel (Continental Properties), Racheal Maillet (Continental Properties), Brandon Hampton (Caliber Living), Doug Fenton (Benchmark Management), Brittney Pedersen (Jl Properties), Angela Findley (Sima), Roland Stewart (Paramount Investments), Adam Haughawout (Wolverine Crossing), Alex Westad (Ad-west Realty Services), Michael Jacobs (Avr Realty Company), Eric Kager (Benchmark Management), Mark Stuckey (Intermark Management).

## cursor-oct23a-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct23a-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-24-cursor-oct23a-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed | 189 banked of 191 found |
| Picks in the final plan ≥ 48 | missed | 42 |
| Email picks with a verified email ≥ 38 | met | 41 |
| Personalised emails rendered for review ≥ 20 | met | 35; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.52 (finder $1.21 · lookups $1.14 · presence $0.00 · hooks Exa $0.17) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Laronnda pearson | review:no_email | 7f5f6d31-1306-47ac-b27a-166d91bf6cd7 |
| Benjamin Brody | review:missing_variable | outreach_hook |
| Benjamin Brody | openers:held_by_writer | listing is not his book: he is Vice President, Leasing for the Southeast Region, big box and retail leasing out of Miami, and unit 207 at 670 Bedford Street is a residential apartment in Whitman, MA |
| Churchill & Banks Companies | accounts:not_available | Exhausted |

Not holds: 5 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.5 |
| contact | done | 18.5 |
| contact2 | done | 2.1 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.9 |

Waiting on judgment tasks between stages: prepare → contact 1627.1, contact → contact2 14.4, contact2 → hooks-write 9.5, hooks-write → hooks-judge 7.3, hooks-judge → finish 7.3.
Batch wall clock (first stage start to in review): 28 h 08 m.
Email lookups: 8 rounds, $1.14, 41 found. Listing research Exa calls from subagents: $1.53 (281 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 4: Olympus Properties, Valley Income Properties, Plus Property Management - California, Solano Property Management |
| 2 · Listing, no days | 18: Land & Company, Barvin, Philips International, Commonwealth Real Estate Services, The Eagle Point Companies, Home Leasing, T&r Properties, Phillips Management Group, Taft Family Ventures, Blue Ridge Companies, Micozzi Management, The Copley Group, Jacobson Equities, Zocalo Community Development, Churchill & Banks Companies, Tm Realty Services, Questar Properties, Dalcor Management |
| 3 · No listing of their own (goes to content) | 0 |
| Not researched | 3: Park Properties Management Company, Celtic Property Management, City Habitat |

### Plan by campaign

**Plan: 42 people across 23 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 11 | 11 | 50% |
| C-suite podcast | 20% | 5 | 5 | 23% |
| C-suite mentorship | 20% | 4 | 4 | 18% |
| C-suite content | 10% | 2 | 2 | 9% |
| L3 sales slow-listing | 90% | 9 | 9 | 90% |
| L3 podcast | 10% | 1 | 1 | 10% |
| L1 sales intro | 70% | 7 | 7 | 70% |
| L1 content | 30% | 3 | 3 | 30% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast

Funnel: 209 people in the bank for these accounts → 23 no_persona → 87 level_taken (benched for later batches) → 0 no_row_fits → 57 other stops → 42 picks → 41 with email.

Lane totals: sales 27, podcast 6, mentorship 4, content 5. Channel: Email 42, LinkedIn 0.
Content picks (template copy, go out with the approval): 5; with an email: Bobbie Abbott (Home Leasing), Skylar Foster (Celtic Property Management), Larry Jacobson (Jacobson Equities), Angie Woodward (Park Properties Management Company), Chris Dunbar (Blue Ridge Companies).

## cursor-oct23a-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct23a-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-24-cursor-oct23a-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | missed | 130 banked of 132 found |
| Picks in the final plan ≥ 48 | missed | 36 |
| Email picks with a verified email ≥ 38 | missed | 35 |
| Personalised emails rendered for review ≥ 20 | met | 28; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.13 (finder $1.13 · lookups $0.85 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Simone Smith | review:no_email | afa503f8-6f94-4562-91c2-36481b2553f6 |
| Sarah Borroto | review:missing_variable | outreach_hook |
| Sarah Borroto | judge:hold | Firm is outside the ICP. The featured listings are commercial: retail pads and centers, office, and warehouse, for sale or lease. Cherokee Apartments is a building for sale, not a home for rent. Cottages at Thrasher is a build-to-rent project in lease-up that RentCafe lists as managed by another fir |
| Charities Housing Development | accounts:not_available | Exhausted |
| Farnsworth Realty & Management Company | accounts:not_available | Exhausted |

Not holds: 6 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.8 |
| contact | done | 12.7 |
| contact2 | done | 1.6 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.1 |

Waiting on judgment tasks between stages: prepare → contact 1626.7, contact → contact2 10.6, contact2 → hooks-write 8.1, hooks-write → hooks-judge 11.5, hooks-judge → finish 7.3.
Batch wall clock (first stage start to in review): 28 h 01 m.
Email lookups: 8 rounds, $0.85, 35 found. Listing research Exa calls from subagents: $1.53 (281 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 6: Artcraft Management, Renu Property Management, Hunters Capital, Karpe Real Estate Center, Turner Brothers, Adr Preferred Business Properties |
| 2 · Listing, no days | 13: Summit Management Services, Kromer Investments, Arnel Commercial Properties, Eugene Burger Management, Titancorp, Manor Communities, The Apartment Company, Wsh Management, Hurd Real Estate Associates, First Amherst Development Group, Craigland Properties, Fti Property Management, Velair Property Management |
| 3 · No listing of their own (goes to content) | 3: Charities Housing Development, Rise Partners, Onicx Group |
| Not researched | 3: Brookwood Management, Farnsworth Realty & Management Company, Exit Realty Professionals |

### Plan by campaign

**Plan: 36 people across 22 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 10 | 8 | 40% |
| C-suite podcast | 20% | 4 | 4 | 20% |
| C-suite mentorship | 20% | 4 | 4 | 20% |
| C-suite content | 10% | 2 | 4 | 20% |
| L3 sales slow-listing | 90% | 8 | 7 | 78% |
| L3 podcast | 10% | 1 | 2 | 22% |
| L2 sales slow-listing | 70% | 1 | 0 | 0% |
| L2 content | 30% | 0 | 1 | 100% |
| L1 sales intro | 70% | 4 | 4 | 67% |
| L1 content | 30% | 2 | 2 | 33% |

- Head of leasing: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of leasing: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- Head of operations: 6 people, 90% of them is 5.4, rounded to 5 on L3 sales slow-listing
- Head of operations: 6 people, 10% of them is 0.6, rounded to 1 on L3 podcast
- Leasing manager: 1 people, 70% of them is 0.7, rounded to 1 on L2 sales slow-listing
- Leasing manager: 1 people, 30% of them is 0.3, rounded to 0 on L2 content
- C-suite sales · with days: 2 of 10 fell back (2 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 8 fell back (1 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 1 fell back (1 to L2 content); the head's share covers its whole chain

Funnel: 139 people in the bank for these accounts → 21 no_persona → 50 level_taken (benched for later batches) → 0 no_row_fits → 32 other stops → 36 picks → 35 with email.

Lane totals: sales 19, podcast 6, mentorship 4, content 7. Channel: Email 36, LinkedIn 0.
Content picks (template copy, go out with the approval): 7; with an email: Carter Smith (Rise Partners), Aaliyah Benjamin (Manor Communities), Dhvanit A Patel (Onicx Group), Jeff Tabor (Titancorp), John Tugman (Rise Partners), Justin Logan (Brookwood Management); no email yet: Simone Smith (Artcraft Management).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct23a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 30 rendered greetings in `tools/ingest/runs/2026-10-24-cursor-oct23a-b1-review.json` are full first names: Matthew Atwood, Steve Bodner, Keith Race, Rashad Smith, Camille Vito, Jessica Aikey, Camille Bianco, Michael Messina, Randi Stabile, Charles Hajjar, Jason Busboom, Ethan Jaffe, Pat Terpak, Jessica Martin, Michael Katz, Lisiana Dutka, Cassie Schmit, Frank Espinosa, Greg Olson, Ann Adams, John Hanna, Michael McSorley, Joseph Harnan, Doug Doty, Ilya Krivitskiy, Angel Oyola, James Ronga, Rob Hekler, Ana Smith, Michael Weafer.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Randi Stabile | htcolumbus.com | hometeamproperties.net | Luka decides |
| Ethan Jaffe | htcolumbus.com | hometeamproperties.net | Luka decides |
| Cassie Schmit | atwoodliving.com | atwoodmanagement.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Randi Stabile, rstabile@htcolumbus.com vs hometeamproperties.net, in `tools/planner/runs/2026-10-06-cursor-oct23a-b1-final-plan.json`
- Ethan Jaffe, ejaffe@htcolumbus.com vs hometeamproperties.net, in the same plan
- Cassie Schmit, cassie.schmit@atwoodliving.com vs atwoodmanagement.com, in the same plan

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. Hit: Serenity Lee, Dasmen Residential, stopped `review:no_email` (record `d42a5441-ee90-4fb5-8c3e-8d2cb342c09f`) and was not rendered. File: `tools/ingest/runs/2026-10-24-cursor-oct23a-b1-review.json`. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Dasmen Residential | listing category none | no listing of their own | Luka decides |
| The Mitchell Company | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Dasmen Residential: not a pure out. Category none. The site is an investor and team site with no rental feed, and a June 2026 article names an affiliate manager, in `tools/research/runs/2026-10-23-cursor-oct23a-b1-listings/responses/listings-01.json`. People: Michael Katz (podcast, rendered), Boruch Grossberger (LinkedIn), Madison Orr and Serenity Lee (content, no email).
- The Mitchell Company: mixed, counts as In. Category none. The apartments page is a management blurb and the commercial page is four shopping centers, in `tools/research/runs/2026-10-24-cursor-oct23a-b1-listings2/responses/listings-01.json`. Person on the content lane: Shawn Mitchell.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 36 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-24-cursor-oct23a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b1-hooks/state.json`.

Answer: confirmed, no hits. 24 openers are listing lines. 6 rendered hooks end on the lane ask (Steve Bodner, Keith Race, Michael Katz, Frank Espinosa, John Hanna, Joseph Harnan). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-24-cursor-oct23a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b1-hooks/state.json`. Katherine W is a LinkedIn pick, not in this render. Her stored hook in that state file is still unstamped and starts without a subject ("looking for operators...").

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct23a-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 30 rendered greetings in `tools/ingest/runs/2026-10-24-cursor-oct23a-b2-review.json` are full first names: Tom McCaffery, Carolina Preciado, Madi Eyre, Brenna Hudson, Jewell Spain, Lindsey August, Rachel Y., Danice Smith, Teresa Ribaudo, Jonathan Rubini, Steve Boone, David Picerne, Randy Herron, Divya Rashad, Jake Dzurino, Richard Jennette, Kevin Burnes, Myong Kim, Rachel Chuga, Debbie Schwartz, Nancy Whelan, Narineh North, Dezerin Grayer, Andrea Bradham, Laurie Francey, Jennifer Carman, Tynika Duckett, Bennett Borsuk, Carmen Raymond, Barry Mansour.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Katie Rose | evergreenproperty.net | ftcrent.com | Luka decides |
| Rachel Y. | mnpre.com | mountain-n-plains.com | Luka decides |
| Danice Smith | crm-living.com | campusrealtyadvisors.com | Luka decides |
| Picerne The View | picernefl.com | picerne.com | Luka decides |
| Steve Boone | rljmgmt.com | rljmgt.com | Luka decides |
| David Picerne | picerneaz.com | picerne.com | Luka decides |
| Myong Kim | crmpropertymanagement.com | cityrealtyboston.com | Luka decides |
| Nancy Whelan | chasoncos.com | chasonaffinitycompanies.com | Luka decides |
| Tynika Duckett | craliving.com | campusrealtyadvisors.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Katie Rose, katie@evergreenproperty.net vs ftcrent.com, in `tools/planner/runs/2026-10-06-cursor-oct23a-b2-final-plan.json`
- Rachel Y., rachely@mnpre.com vs mountain-n-plains.com, in the same plan
- Danice Smith, dsmith@crm-living.com vs campusrealtyadvisors.com, in the same plan
- Picerne The View, picerne@picernefl.com vs picerne.com, in the same plan (already held: not a person)
- Steve Boone, sboone@rljmgmt.com vs rljmgt.com, in the same plan
- David Picerne, dpicerne@picerneaz.com vs picerne.com, in the same plan
- Myong Kim, kim@crmpropertymanagement.com vs cityrealtyboston.com, in the same plan
- Nancy Whelan, nwhelan@chasoncos.com vs chasonaffinitycompanies.com, in the same plan
- Tynika Duckett, tduckett@craliving.com vs campusrealtyadvisors.com, in the same plan

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-24-cursor-oct23a-b2-review.json` has no `review:no_email` stop. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Andrews Organization | listing category none | no listing of their own | Luka decides |
| Ad-west Realty Services | listing category none | no listing of their own | Luka decides |
| Benchmark Management | listing category none | no listing of their own | Luka decides |
| Avr Realty Company | listing category none | no listing of their own | Luka decides |
| Continental Properties | listing category none | no listing of their own | Luka decides |
| National Home Rentals | listing category none | no listing of their own | Luka decides |
| Sima | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Andrews Organization: Out, co-op and condo board management. Category none. The portfolio is board case studies, not homes for rent, in `tools/research/runs/2026-10-23-cursor-oct23a-b2-listings/responses/listings-01.json`. People rendered: Divya Rashad (mentorship), Debbie Schwartz (podcast).
- Ad-West Realty Services: borderline, affordable communities. Category none. The site is a directory of affordable communities it manages, in `listings-01.json`. Not confirmed senior or nonprofit from that file. People: Barry Mansour (podcast, rendered), Alex Westad (content).
- Benchmark Management: mixed, counts as In. Category none. The listings page has apartment communities and commercial space, and the community sites checked had no dated vacant unit, in `listings-01.json`. People on the content lane: Doug Fenton, Eric Kager.
- AVR Realty Company: not a pure out. Category none. The portfolio lists multifamily communities and points leasing at other sites, in `listings-01.json`. People: Jennifer Carman (podcast, rendered), Michael Jacobs (content).
- Continental Properties: not a pure out. Category none. The site is an investment manager; its community pages publish no vacancies, and Durham Woods is leased from another site, in `tools/research/runs/2026-10-23-cursor-oct23a-b2-listings/responses/listings-04.json`. People: Narineh North (podcast, rendered), Megan Billiel and Racheal Maillet (content).
- National Home Rentals: not an ICP out. Category none. Homes still up on HotPads that name the firm are older than 70 days, so none was used, in `listings-04.json`. Person on the content lane: Josephine Cullerton.
- SIMA: Out, commercial. Category none. The leasing page has 13 spaces, each one office, retail, fitness, or a shopping center, in `tools/research/runs/2026-10-23-cursor-oct23a-b2-listings/responses/listings-05.json`. People rendered: Kevin Burnes (mentorship), Carmen Raymond (podcast). Content: Angela Findley.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 30 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-24-cursor-oct23a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b2-hooks/state.json`.

Answer: confirmed, no hits. 17 openers are listing lines. 13 rendered hooks end on the lane ask (Carolina Preciado, Jonathan Rubini, Randy Herron, Divya Rashad, Richard Jennette, Kevin Burnes, Debbie Schwartz, Narineh North, Jennifer Carman, Tynika Duckett, Bennett Borsuk, Carmen Raymond, Barry Mansour). Teresa Ribaudo and Laurie Francey are in the render and already rejected (listing over 70 days). Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-24-cursor-oct23a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b2-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct23a-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 35 rendered greetings in `tools/ingest/runs/2026-10-24-cursor-oct23a-b3-review.json` are full first names: Jeff Hanrath, Lawnae Hunter, Cristian Merdariu, Diane Medina, McKenzie James, Zachary Weinstein, Andriella Betts, Luis Cerda, Eric Barvin, Susan Maxwell, Marina Grossini, Jean Bernard, Matt Tucker, Norman Levenson, Laura Burns, Dale Dodson, Megan Houppert, Sean Griffin, Brian Strott, Robin Kenny, Maria Barker, Frankie Cash-Langley, Adam Cook, Seth Pilevsky, Ashleigh Peters, Melissa Gerard, Benjamin Levenson, Nicole Munsch, RJ Sabatino (greeted RJ, the first name on the plan), Jim Hellmich, Amanda Coleman, Vicki Price, Joseph Simeone, Jason Mitchell, Mikky Noble.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Andriella Betts | land-co.com | landcoapartments.com | Luka decides |
| Angie Woodward | ppmcva.com | goparkproperties.com | Luka decides |
| Frankie Cash-Langley | tfonc.com | taftfamilyventures.com | Luka decides |
| Ashleigh Peters | tfonc.com | taftfamilyventures.com | Luka decides |
| Jason Mitchell | land-co.com | landcoapartments.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Andriella Betts, abetts@land-co.com vs landcoapartments.com, in `tools/planner/runs/2026-10-06-cursor-oct23a-b3-final-plan.json`
- Angie Woodward, awoodward@ppmcva.com vs goparkproperties.com, in the same plan
- Frankie Cash-Langley, frankie@tfonc.com vs taftfamilyventures.com, in the same plan
- Ashleigh Peters, ashleigh@tfonc.com vs taftfamilyventures.com, in the same plan
- Jason Mitchell, jmitchell@land-co.com vs landcoapartments.com, in the same plan

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. Hit: Laronnda pearson, Blue Ridge Companies, stopped `review:no_email` (record `7f5f6d31-1306-47ac-b27a-166d91bf6cd7`) and was not rendered. File: `tools/ingest/runs/2026-10-24-cursor-oct23a-b3-review.json`. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

Code found no candidate in the pre-check, planner, judge or listing files.

Answer: confirmed, no hits. No out-of-ICP or borderline account in the pre-check, planner, judge, or listing files for this batch.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 35 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-24-cursor-oct23a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b3-hooks/state.json`.

Answer: confirmed, no hits. 25 openers are listing lines. 10 rendered hooks end on the lane ask (Lawnae Hunter, Cristian Merdariu, Norman Levenson, Laura Burns, Sean Griffin, Brian Strott, Adam Cook, Seth Pilevsky, RJ Sabatino, Mikky Noble). Benjamin Brody was held by the opener writer and was not rendered. Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-24-cursor-oct23a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b3-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct23a-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 28 rendered greetings in `tools/ingest/runs/2026-10-24-cursor-oct23a-b4-review.json` are full first names: Sam Hurd, Rachel Mullin, Tom Hubba, Karen Brigg, Terrance Pilgram, Gabrielle Neal, Terra Brock, Kylee Ambrasas, Traves Bonwell, Eugene Burger, Kim Pollack, Ben Obletz, Rick Nixon, Jill Cronauer, Alethea Parker, Douglas Rickard, Melissa Cullipher, Fernanda Flicker, Lisa Lynes, Alissa Morlan, Katie Murawski, Mercadez Cooper, Dawn Jones, Tara Keeler, Stephen Hale, Adam Watkins, Clint Savage, Brent Law.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Tom Hubba | exitrealtyhr.com | coastalhomesva.com | Luka decides |
| Rick Nixon | smsiliving.com | summitmanagementliving.com | Luka decides |
| Justin Logan | brookwoodmgt.com | brookwoodmanagementco.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Tom Hubba, thubba@exitrealtyhr.com vs coastalhomesva.com, in `tools/planner/runs/2026-10-06-cursor-oct23a-b4-final-plan.json`
- Rick Nixon, rnixon@smsiliving.com vs summitmanagementliving.com, in the same plan
- Justin Logan, jlogan@brookwoodmgt.com vs brookwoodmanagementco.com, in the same plan

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. Hit: Simone Smith, Artcraft Management, stopped `review:no_email` (record `afa503f8-6f94-4562-91c2-36481b2553f6`) and was not rendered. File: `tools/ingest/runs/2026-10-24-cursor-oct23a-b4-review.json`. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Sarah Borroto | judge:hold | Firm is outside the ICP. The featured listings are commercial: retail pads and centers, office, and warehouse, for sale or lease. Cherokee Apartments is a building for sale, not a home for rent. Cotta | Luka decides |
| Charities Housing Development | listing category none | no listing of their own | Luka decides |
| Rise Partners | listing category none | no listing of their own | Luka decides |
| Onicx Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Rise Partners / Sarah Borroto: Out, commercial. The featured listings are retail, office, and warehouse, for sale or lease. Cherokee Apartments is a building for sale. Cottages at Thrasher is in lease-up under another manager, in `tools/research/runs/2026-10-23-cursor-oct23a-b4-listings/responses/listings-03.json`. Sarah Borroto is judge:hold and was not rendered. Content picks with an email, same firm: Carter Smith, John Tugman.
- Charities Housing: Out, nonprofit affordable housing. Category none. The find-a-home page is waiting lists, in `tools/research/runs/2026-10-23-cursor-oct23a-b4-listings/responses/listings-01.json`. The account is exhausted, so nobody is going out.
- Onicx Group: not a rental manager. Category none. The site describes development and healthcare real estate, and the only multifamily page is a 2012 project, in `tools/research/runs/2026-10-24-cursor-oct23a-b4-listings2/responses/listings-01.json`. Person on the content lane: Dhvanit A Patel.
- Karpe: not a pure out. Category with_days. The AppFolio feed on karpe.com had 23 Bakersfield rentals, in `listings-03.json`. The hook writer flagged Stephen Hale (hard-money lender). He is rendered on the podcast lane.
- Turner Brothers: not a pure out. Category with_days. The rentals widget had 46 for-rent records, including houses, in `listings-03.json`. The hook writer flagged Clint Savage (commercial developer). People rendered: Terra Brock (sales), Clint Savage (mentorship).

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 28 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-24-cursor-oct23a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b4-hooks/state.json`.

Answer: confirmed, no hits. 19 openers are listing lines. 9 rendered hooks end on the lane ask (Rachel Mullin, Tom Hubba, Kim Pollack, Ben Obletz, Alethea Parker, Douglas Rickard, Stephen Hale, Adam Watkins, Clint Savage). Sarah Borroto is judge:hold and was not rendered. Each rendered email ends on a question. No em or en dash, and no "came across / saw / noticed". The openers state the listing fact. Files: `tools/research/runs/2026-10-24-cursor-oct23a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-24-cursor-oct23a-b4-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
