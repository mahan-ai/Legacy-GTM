# Round cursor-oct16a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-16, plan today 2026-10-16. Batches: cursor-oct16a-b1, cursor-oct16a-b2, cursor-oct16a-b3, cursor-oct16a-b4. LinkedIn batch: cursor-oct16a-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (6)**
- Findymail: 110 calls and 0 finds in the last 24h
- Findymail: 110 refusals in the last 24h (402 refused ×110)
- Prospeo: 71 errors in the last 7d (400 error ×71)
- Icypeas: 1 errors in the last 7d (200 error ×1)
- Findymail: balance -8,822 credits is under the 500 floor
- InboxKit: renewal 2026-10-17 in 1 days (143 mailboxes prepaid to 2026-10-17 17:28Z; 429 credits needed, auto top-up off; Luka funds it on Oct 16)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                   110      0    110      0    0.00  |   1294    413    110      0    5.96  -8,822 credits
Prospeo                     349     77      0      0    1.28  |   1144    117      0     71    1.86  1,845 credits (STARTER)
Anymailfinder               290     77      0      0    1.54  |   1060    144      0      0    2.82  9,813 credits
Icypeas                     189     18      0      0    0.34  |    922     40      0      1    0.76  no free balance read wired
Enrow                       189     17      0      0    0.29  |    922     58      0      0    0.97  900 credits
vulnv (Apify verifier)      241    203      0      0    2.48  |   1141   1024      0      0   15.89  –
Apify (LinkedIn pulls)      130   1124      0      0    6.61  |   2766   6208      0      0   86.68  $34.46
Exa                         122      –      0      0    1.32  |    564      –      0      0    5.66  no balance API
OpenRouter                    –      –      0      0    0.10  |      –      –      0      0    0.53  $5.34
InboxKit (mailboxes)                                          |                                      430 credits, auto top-up off
```
- Spend guard: Findymail has no capacity (balance -8822, has_capacity false): the waterfall skips it
- Plan day 2026-10-16: Email P 450; LinkedIn P 12.
- LinkedIn engine: 8 of 16 campaigns live, seats sending luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct16a-preflight.json` (batch.py check, 2026-10-16T15:57:54Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

| Batch | Person | Company | Rule | Evidence | Status |
|---|---|---|---|---|---|
| b3 | Howard Reef | Princeton Properties | person left the firm | judge hold: retired: the May 15, 2025 Princeton Properties note says Howard Reef retires as CFO effective June 30, 2025, and Tim White takes the books. Today is 2026-10-16. No later item puts him back in the seat. | held already: no email draft |
| b4 | Adria Haro | affinityproperty.com | listing gone or not theirs | opener writer hold: no live listing, and the open Highland Park is not theirs: Affinity's homepage only quotes a resident review of Highland Park Apartments, with no floor plan or rent. The Highland Park with units available now is 24050 SE Stark St, Gresham, managed by VCS, not Affinity (fetched 2026-10-16) | held already: no email draft |
| b4 | Fred Schor | Rohcs Management | listing gone or not theirs | opener writer hold: listing not the firm's: 8526 Saturn Street unit 01 is live at $3,599 under Hoffman Brothers Realty on ShowMojo, and Rohcs's AppFolio feed no longer lists zip 90035 or that address (fetched 2026-10-16) | held already: no email draft |
| b4 | Josh Gottlieb | Rohcs Management | listing gone or not theirs | opener writer hold: listing not the firm's: 8526 Saturn Street unit 01 is live at $3,599 under Hoffman Brothers Realty on ShowMojo, and Rohcs's AppFolio feed no longer lists zip 90035 or that address (fetched 2026-10-16) | held already: no email draft |
| b4 | Jessica Greenlee | affinityproperty.com | listing gone or not theirs | opener writer hold: no live listing, and the open Highland Park is not theirs: Affinity's homepage only quotes a resident review of Highland Park Apartments, with no floor plan or rent. The Highland Park with units available now is 24050 SE Stark St, Gresham, managed by VCS, not Affinity (fetched 2026-10-16) | held already: no email draft |
| b4 | Julie Brewen | Housing Catalyst | senior/nonprofit housing | judge hold: firm outside the ICP: Housing Catalyst is the public housing authority for Fort Collins, Wellington, and Larimer County (CHFA changemaker interview, and her 2018 testimony calling it the housing authority of the City of Fort Collins). Housing authorities are out. She is still CEO. | held already: no email draft |

Rejection log: `tools/ingest/runs/2026-10-16-cursor-oct16a-rule-rejects.json`.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

None.

## Headline

121 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 21 met, 4 missed, 3 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 100 |
| People found (finder) | 966 |
| People banked | 958 |
| Picks in the final plans | 181 |
| Email picks with a verified email | 172 |
| Personalised emails rendered for review | 121 |
| LinkedIn picks | 5 |
| Vendor spend | $12.75 (pre-check $0.0222, subagent Exa $1.65 included) |
| Subagent Exa (listing research, identify, opener checks) | $1.65 (310 calls) |
| Round wall clock (prepare start to last batch in review) | 2 h 18 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met · 206 banked of 207 found | met · 242 banked of 244 found | met · 299 banked of 300 found | met · 211 banked of 215 found |
| Picks in the final plan ≥ 48 | missed · 44 | missed · 45 | met · 51 | missed · 41 |
| Email picks with a verified email ≥ 38 | missed · 36 | met · 45 | met · 51 | met · 40 |
| Personalised emails rendered for review ≥ 20 | met · 24; 3 stopped review:no_email | met · 36; 0 stopped review:no_email | met · 36; 0 stopped review:no_email | met · 25; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $2.59 (finder $1.44 · lookups $0.86 · presence $0.08 · hooks Exa $0.21) | met · $2.92 (finder $1.64 · lookups $1.11 · presence $0.00 · hooks Exa $0.17) | met · $2.95 (finder $1.65 · lookups $1.16 · presence $0.00 · hooks Exa $0.14) | met · $2.61 (finder $1.41 · lookups $1.05 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 5 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.2 |
| sweep | done | 0.8 |
| pick | done | 10.8 |
| find | done | 15.0 |
| bank | done | 21.8 |
| commit | done | 0.0 |

Prepare: done, 49 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 7, 28 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 23 |
| 2 · Listing, no days | 47 |
| 3 · No listing of their own (goes to content) | 20 |
| Not researched | 10 |

### Plan by campaign (round)

**Plan: 181 people across 91 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 39 | 29 | 38% |
| C-suite podcast | 20% | 15 | 15 | 19% |
| C-suite mentorship | 20% | 15 | 15 | 19% |
| C-suite content | 10% | 8 | 18 | 23% |
| L3 sales slow-listing | 90% | 33 | 27 | 73% |
| L3 podcast | 10% | 4 | 10 | 27% |
| L2 sales slow-listing | 70% | 12 | 10 | 59% |
| L2 content | 30% | 5 | 7 | 41% |
| L1 sales intro | 70% | 30 | 25 | 56% |
| L1 content | 30% | 15 | 20 | 44% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 2 | 2 | 40% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 1 | 1 | 20% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 20% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 1 | 1 | 20% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite sales · with days: 10 of 39 fell back (10 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 6 of 33 fell back (6 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 2 of 12 fell back (2 to L2 content); the head's share covers its whole chain
- L1 sales intro: 5 of 30 fell back (5 to L1 content); the head's share covers its whole chain
- 14 small-level rounding gaps (each batch below lists its own)

Funnel: 1031 people in the bank for these accounts → 81 no_persona → 548 level_taken (benched for later batches) → 0 no_row_fits → 221 other stops → 181 picks → 172 with email.

Lane totals: sales 95, podcast 26, mentorship 15, content 45. Channel: Email 176, LinkedIn 5.

## cursor-oct16a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct16a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-16-cursor-oct16a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 206 banked of 207 found |
| Picks in the final plan ≥ 48 | missed | 44 |
| Email picks with a verified email ≥ 38 | missed | 36 |
| Personalised emails rendered for review ≥ 20 | met | 24; 3 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.59 (finder $1.44 · lookups $0.86 · presence $0.08 · hooks Exa $0.21) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 5 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Joe Lesak | review:no_email | b428f003-230e-40b6-aee5-e5b7406183a3 |
| Robert Cagann | review:missing_variable | outreach_hook |
| Erika Camposano | review:no_email | 607e4353-e721-40f3-afda-77e1237d082d |
| Christine Waltman | review:no_email | a032bf1f-5a68-482d-acb9-cb700824a423 |
| Robert Cagann | write:refused |  |
| realtyunlimited.com | accounts:not_available | Exhausted |

Not holds: 11 content picks (template copy, go out with the approval), 5 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.8 |
| contact | done | 16.0 |
| contact2 | done | 2.1 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.1 |
| finish | done | 1.1 |

Waiting on judgment tasks between stages: prepare → contact 14.7, contact → contact2 16.6, contact2 → hooks-write 7.0, hooks-write → hooks-judge 10.2, hooks-judge → finish 9.4.
Batch wall clock (first stage start to in review): 1 h 18 m.
Email lookups: 8 rounds, $0.86, 36 found. Listing research Exa calls from subagents: $1.65 (310 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 5: Young America Realty, PJ Morgan Real Estate, PRANDI Property Management, Home Basics Real Estate and property management, Evergreen Property Management |
| 2 · Listing, no days | 8: Broder Sachse Real Estate, Axiom Properties, Kohner Properties, Inc, Premier New York Real Estate, American Property Management, Daniel Management, Structure Properties, realtyunlimited.com |
| 3 · No listing of their own (goes to content) | 8: PRD, Guardian, CRM Residential, shippyproperties.com, GRC Realty, Legacy Real Estate, Complete Property Management Solutions Ltd, Housing Resource Corp |
| Not researched | 4: AWI, tmamgroup.com, Cilker, Realty Consultants Property Management |

### Plan by campaign

**Plan: 44 people across 21 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 8 | 5 | 31% |
| C-suite podcast | 20% | 3 | 3 | 19% |
| C-suite mentorship | 20% | 3 | 3 | 19% |
| C-suite content | 10% | 2 | 5 | 31% |
| L3 sales slow-listing | 90% | 6 | 4 | 57% |
| L3 podcast | 10% | 1 | 3 | 43% |
| L2 sales slow-listing | 70% | 3 | 2 | 50% |
| L2 content | 30% | 1 | 2 | 50% |
| L1 sales intro | 70% | 8 | 5 | 42% |
| L1 content | 30% | 4 | 7 | 58% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 2 | 2 | 40% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 1 | 1 | 20% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 20% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 1 | 1 | 20% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite: 4 people, 9% of them is 0.4, rounded to 1 on C-suite li
- C-suite: 4 people, 8% of them is 0.3, rounded to 1 on C-suite li
- C-suite: 4 people, 8% of them is 0.3, rounded to 0 on C-suite li
- Head of operations: 1 people, 9% of them is 0.1, rounded to 1 on C-suite li
- Head of operations: 1 people, 9% of them is 0.1, rounded to 0 on C-suite li
- Head of operations: 1 people, 8% of them is 0.1, rounded to 0 on C-suite li
- Leasing manager: 4 people, 70% of them is 2.8, rounded to 3 on L2 sales slow-listing
- Leasing manager: 4 people, 30% of them is 1.2, rounded to 1 on L2 content
- C-suite sales · with days: 3 of 8 fell back (3 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 6 fell back (2 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 3 fell back (1 to L2 content); the head's share covers its whole chain
- L1 sales intro: 3 of 8 fell back (3 to L1 content); the head's share covers its whole chain

Funnel: 222 people in the bank for these accounts → 18 no_persona → 106 level_taken (benched for later batches) → 0 no_row_fits → 54 other stops → 44 picks → 36 with email.

Lane totals: sales 20, podcast 7, mentorship 3, content 14. Channel: Email 39, LinkedIn 5.
Content picks (template copy, go out with the approval): 14; with an email: Amanda Hesser (Structure Properties), Robert Wasserman (Daniel Management), Brooks Jett (Structure Properties), Michelle Jean-Baptiste (GRC Realty), David Shippy (shippyproperties.com), Francine Aguirre (GRC Realty), Josiah Eberhart (GRC Realty), Brant McManamon (Legacy Real Estate), Ana Michelle Romero (CRM Residential), Kai Thomas (Premier New York Real Estate), Michael Leithead (CRM Residential); no email yet: Joe Lesak (Legacy Real Estate), Erika Camposano (shippyproperties.com), Christine Waltman (Axiom Properties).

## cursor-oct16a-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct16a-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-16-cursor-oct16a-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 242 banked of 244 found |
| Picks in the final plan ≥ 48 | missed | 45 |
| Email picks with a verified email ≥ 38 | met | 45 |
| Personalised emails rendered for review ≥ 20 | met | 36; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.92 (finder $1.64 · lookups $1.11 · presence $0.00 · hooks Exa $0.17) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

None found in the review, judge, opener or planner reports.

Not holds: 9 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.5 |
| contact | done | 24.7 |
| contact2 | done | 1.0 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.0 |

Waiting on judgment tasks between stages: prepare → contact 15.0, contact → contact2 17.0, contact2 → hooks-write 9.2, hooks-write → hooks-judge 9.4, hooks-judge → finish 10.9.
Batch wall clock (first stage start to in review): 1 h 29 m.
Email lookups: 7 rounds, $1.11, 45 found. Listing research Exa calls from subagents: $1.65 (310 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 6: cpm-apts.com, Tiner Properties, Mesa Properties, WrightDavis, Mid South Home Buyers, Tindell & Co |
| 2 · Listing, no days | 14: goldberg-realty.com, Chamberlin & Associates, LLC, thelighthousegroup.net, davlyninvestments.com, Epic Asset Management, Westhome Property Management, Eenhoorn, Thies & Talle, rentpmi.com, CIG Communities, Wilshire Skyline, AIY Properties, ODUrent, Patriot Properties |
| 3 · No listing of their own (goes to content) | 3: Zeller, Riverstone, AMC Property Services, LLC |
| Not researched | 2: Express Realty Inc, arrowheadhousing.com |

### Plan by campaign

**Plan: 45 people across 22 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 10 | 8 | 40% |
| C-suite podcast | 20% | 4 | 4 | 20% |
| C-suite mentorship | 20% | 4 | 4 | 20% |
| C-suite content | 10% | 2 | 4 | 20% |
| L3 sales slow-listing | 90% | 9 | 7 | 70% |
| L3 podcast | 10% | 1 | 3 | 30% |
| L2 sales slow-listing | 70% | 2 | 2 | 67% |
| L2 content | 30% | 1 | 1 | 33% |
| L1 sales intro | 70% | 8 | 8 | 67% |
| L1 content | 30% | 4 | 4 | 33% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- C-suite sales · with days: 2 of 10 fell back (2 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 9 fell back (2 to L3 podcast); the head's share covers its whole chain

Funnel: 257 people in the bank for these accounts → 19 no_persona → 124 level_taken (benched for later batches) → 0 no_row_fits → 69 other stops → 45 picks → 45 with email.

Lane totals: sales 25, podcast 7, mentorship 4, content 9. Channel: Email 45, LinkedIn 0.
Content picks (template copy, go out with the approval): 9; with an email: James Bellinson (Riverstone), Goldberg Bob (goldberg-realty.com), Sarah Barry (Chamberlin & Associates, LLC), Jacob Felter (rentpmi.com), Alicia Van Lith (Chamberlin & Associates, LLC), Rosalyn McCarty (Tiner Properties), Eric Kunkle (rentpmi.com), Sarah Payne (Zeller), Jeff Anderson (AMC Property Services, LLC).

## cursor-oct16a-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct16a-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-16-cursor-oct16a-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 299 banked of 300 found |
| Picks in the final plan ≥ 48 | met | 51 |
| Email picks with a verified email ≥ 38 | met | 51 |
| Personalised emails rendered for review ≥ 20 | met | 36; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.95 (finder $1.65 · lookups $1.16 · presence $0.00 · hooks Exa $0.14) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Howard Reef | review:missing_variable | outreach_hook |
| Chris Madrigal | review:missing_variable | outreach_hook |
| Justin Coleman | review:missing_variable | outreach_hook |
| Howard Reef | judge:hold | retired: the May 15, 2025 Princeton Properties note says Howard Reef retires as CFO effective June 30, 2025, and Tim White takes the books. Today is 2026-10-16. No later item puts him back in the seat. |
| Justin Coleman | judge:hold | firm outside the ICP: CLASS (classleasing.com) is a third-party apartment leasing vendor, the first name in third-party leasing. They deploy specialists onto other firms' communities and the onsite manager stays in control. Not a property management operator. He is still director of operations. |

Not holds: 12 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.3 |
| contact | done | 17.1 |
| contact2 | done | 1.2 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.9 |

Waiting on judgment tasks between stages: prepare → contact 15.2, contact → contact2 15.6, contact2 → hooks-write 7.8, hooks-write → hooks-judge 10.1, hooks-judge → finish 9.3.
Batch wall clock (first stage start to in review): 1 h 18 m.
Email lookups: 6 rounds, $1.16, 51 found. Listing research Exa calls from subagents: $1.65 (310 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 8: Excalibur, Jamico Properties, Scott Properties Group, OmniKey Property Management, AllView Real Estate, 901 Properties, Linnemann Realty, Doorby Property Management |
| 2 · Listing, no days | 11: Concordia Properties, pillarcommunities.com, Hegenes Properties, Scully Company, Princeton Property Management, Princeton Properties, Cambridge Management Services, Inc, liveoakwood.com, Founders 3 Management Company, Fiore, Emerald Housing Management, LLC |
| 3 · No listing of their own (goes to content) | 4: Cornerstone Managed Properties, bellevueliving.com, CLASS, Duke Management |
| Not researched | 2: Cityside Management, CasaMagna Realty LLC |

### Plan by campaign

**Plan: 51 people across 24 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 10 | 7 | 35% |
| C-suite podcast | 20% | 4 | 4 | 20% |
| C-suite mentorship | 20% | 4 | 4 | 20% |
| C-suite content | 10% | 2 | 5 | 25% |
| L3 sales slow-listing | 90% | 12 | 11 | 85% |
| L3 podcast | 10% | 1 | 2 | 15% |
| L2 sales slow-listing | 70% | 4 | 4 | 67% |
| L2 content | 30% | 2 | 2 | 33% |
| L1 sales intro | 70% | 8 | 7 | 58% |
| L1 content | 30% | 4 | 5 | 42% |

- Head of leasing: 3 people, 90% of them is 2.7, rounded to 3 on L3 sales slow-listing
- Head of leasing: 3 people, 10% of them is 0.3, rounded to 0 on L3 podcast
- C-suite sales · with days: 3 of 10 fell back (3 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 12 fell back (1 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 1 of 8 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 323 people in the bank for these accounts → 25 no_persona → 192 level_taken (benched for later batches) → 0 no_row_fits → 55 other stops → 51 picks → 51 with email.

Lane totals: sales 29, podcast 6, mentorship 4, content 12. Channel: Email 51, LinkedIn 0.
Content picks (template copy, go out with the approval): 12; with an email: Julia Class (CLASS), Trina Danielle Washington (liveoakwood.com), Gino Repuyan (liveoakwood.com), Jayla Gosey (Concordia Properties), Christopher Dolloff (Cityside Management), Alvia White (Excalibur), Victoria Swick (Cornerstone Managed Properties), Paul Panza (bellevueliving.com), Quentin Murphy (CLASS), Genesis Martinez (Scott Properties Group), Traci Denson (pillarcommunities.com), Jim Dixon (Cornerstone Managed Properties).

## cursor-oct16a-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct16a-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-16-cursor-oct16a-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 211 banked of 215 found |
| Picks in the final plan ≥ 48 | missed | 41 |
| Email picks with a verified email ≥ 38 | met | 40 |
| Personalised emails rendered for review ≥ 20 | met | 25; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.61 (finder $1.41 · lookups $1.05 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Adria Haro | review:missing_variable | outreach_hook |
| Todd Freitas | review:no_email | fd48ec70-c97f-474d-a509-88ba59974cb2 |
| Julie Brewen | review:missing_variable | outreach_hook |
| Fred Schor | review:missing_variable | outreach_hook |
| Tangela Crosby CMCA | review:missing_variable | outreach_hook |
| Josh Gottlieb | review:missing_variable | outreach_hook |
| Jessica Greenlee | review:missing_variable | outreach_hook |
| Julie Brewen | judge:hold | firm outside the ICP: Housing Catalyst is the public housing authority for Fort Collins, Wellington, and Larimer County (CHFA changemaker interview, and her 2018 testimony calling it the housing authority of the City of Fort Collins). Housing authorities are out. She is still CEO. |
| Tangela Crosby CMCA | judge:hold | firm outside the ICP: TNWLC is a Washington DC association manager. tnwlc.com/about says association management in every section, and the onsite seats are condominiums. HOA-only is out.; title does not hold: that page lists Tangela Crosby CMCA with an email and no title. Director of Operations is De |
| Adria Haro | openers:held_by_writer | no live listing, and the open Highland Park is not theirs: Affinity's homepage only quotes a resident review of Highland Park Apartments, with no floor plan or rent. The Highland Park with units available now is 24050 SE Stark St, Gresham, managed by VCS, not Affinity (fetched 2026-10-16) |
| Fred Schor | openers:held_by_writer | listing not the firm's: 8526 Saturn Street unit 01 is live at $3,599 under Hoffman Brothers Realty on ShowMojo, and Rohcs's AppFolio feed no longer lists zip 90035 or that address (fetched 2026-10-16) |
| Josh Gottlieb | openers:held_by_writer | listing not the firm's: 8526 Saturn Street unit 01 is live at $3,599 under Hoffman Brothers Realty on ShowMojo, and Rohcs's AppFolio feed no longer lists zip 90035 or that address (fetched 2026-10-16) |
| Jessica Greenlee | openers:held_by_writer | no live listing, and the open Highland Park is not theirs: Affinity's homepage only quotes a resident review of Highland Park Apartments, with no floor plan or rent. The Highland Park with units available now is 24050 SE Stark St, Gresham, managed by VCS, not Affinity (fetched 2026-10-16) |

Not holds: 9 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.0 |
| contact | done | 14.7 |
| contact2 | done | 1.5 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.7 |

Waiting on judgment tasks between stages: prepare → contact 14.5, contact → contact2 7.1, contact2 → hooks-write 9.3, hooks-write → hooks-judge 8.9, hooks-judge → finish 10.1.
Batch wall clock (first stage start to in review): 1 h 08 m.
Email lookups: 8 rounds, $1.05, 40 found. Listing research Exa calls from subagents: $1.65 (310 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 4: Blue Frog Property Management, Core 3, WSR Real Estate, Keyrenter Tulsa |
| 2 · Listing, no days | 14: First Pacific Group, The Neiders Company, Richmark Properties, Inc, affinityproperty.com, Blue Magma Residential, LLC, premierhousingmanagement.com, habitatamerica.com, Horizon Develop Build Manage, Cowgill, Soderberg Apartment Specialists, Palisade, mozartrents.com, Rohcs Management, 4 Lakes Properties |
| 3 · No listing of their own (goes to content) | 5: Ewing & Clark Inc, ppm-inc.com, TNWLC, HH Fund, Metropolitan Management |
| Not researched | 2: Housing Catalyst, Levine Management Group, Inc |

### Plan by campaign

**Plan: 41 people across 24 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 11 | 9 | 43% |
| C-suite podcast | 20% | 4 | 4 | 19% |
| C-suite mentorship | 20% | 4 | 4 | 19% |
| C-suite content | 10% | 2 | 4 | 19% |
| L3 sales slow-listing | 90% | 6 | 5 | 71% |
| L3 podcast | 10% | 1 | 2 | 29% |
| L2 sales slow-listing | 70% | 3 | 2 | 50% |
| L2 content | 30% | 1 | 2 | 50% |
| L1 sales intro | 70% | 6 | 5 | 56% |
| L1 content | 30% | 3 | 4 | 44% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 6 people, 90% of them is 5.4, rounded to 5 on L3 sales slow-listing
- Head of operations: 6 people, 10% of them is 0.6, rounded to 1 on L3 podcast
- Leasing manager: 4 people, 70% of them is 2.8, rounded to 3 on L2 sales slow-listing
- Leasing manager: 4 people, 30% of them is 1.2, rounded to 1 on L2 content
- C-suite sales · with days: 2 of 11 fell back (2 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 6 fell back (1 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 3 fell back (1 to L2 content); the head's share covers its whole chain
- L1 sales intro: 1 of 6 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 229 people in the bank for these accounts → 19 no_persona → 126 level_taken (benched for later batches) → 0 no_row_fits → 43 other stops → 41 picks → 40 with email.

Lane totals: sales 21, podcast 6, mentorship 4, content 10. Channel: Email 41, LinkedIn 0.
Content picks (template copy, go out with the approval): 10; with an email: Mike Hundman (Core 3), Madelynn Kass (Richmark Properties, Inc), Doris Zhang (HH Fund), Sarah Howell (habitatamerica.com), John McCabe (mozartrents.com), Stacey Huntington (Ewing & Clark Inc), Chad Traugott (TNWLC), Brittany Fagan (Core 3), Ray Russo (Metropolitan Management); no email yet: Todd Freitas (ppm-inc.com).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct16a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 24 rendered greetings in `tools/ingest/runs/2026-10-16-cursor-oct16a-b1-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. Rechecked `tools/planner/runs/2026-10-06-cursor-oct16a-b1-final-plan.json`: every pick that has an email uses the account domain.

**3. Review rows without an email** (0 expected).

3 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 3 hits, none rendered. Joe Lesak (`b428f003-230e-40b6-aee5-e5b7406183a3`, legacyre.com), Erika Camposano (`607e4353-e721-40f3-afda-77e1237d082d`, shippyproperties.com), and Christine Waltman (`a032bf1f-5a68-482d-acb9-cb700824a423`, axiomproperties.com), stopped `review:no_email` in `tools/ingest/runs/2026-10-16-cursor-oct16a-b1-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Cilker | pre-check unclear | Retail, office, multi-family, mixed-use, and agriculture | Luka decides |
| Legacy Real Estate | pre-check unclear | Property Management | Luka decides |
| Complete Property Management Solutions Ltd | pre-check unclear | Operating Residential Property Management, Estate Management, Block Property Management and Private Estate Management Solutions. | Luka decides |
| PRD | listing category none | no listing of their own | Luka decides |
| Guardian | listing category none | no listing of their own | Luka decides |
| CRM Residential | listing category none | no listing of their own | Luka decides |
| shippyproperties.com | listing category none | no listing of their own | Luka decides |
| GRC Realty | listing category none | no listing of their own | Luka decides |
| Legacy Real Estate | listing category none | no listing of their own | Luka decides |
| Complete Property Management Solutions Ltd | listing category none | no listing of their own | Luka decides |
| Housing Resource Corp | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- PRD: borderline. Affordable, senior, and conventional communities, and no public vacancy feed, in `tools/research/runs/2026-10-16-cursor-oct16a-b1-listings/responses/listings-01.json`.
- Guardian: borderline. Institutional preservation and single-family rentals for banks and servicers, no public inventory, in `listings-01.json` in that same run.
- shippyproperties.com: borderline. The domain did not resolve, and no Shippy vacancy was confirmed, in `listings-02.json`.
- GRC Realty: borderline. A waitlist application only, no open apartment, in `listings-02.json`.
- Legacy Real Estate: borderline brokerage. The site describes property management and lists no homes for rent; a Nashville Buildium feed was not attributed, in `listings-03.json`. Pre-check evidence is only "Property Management" in `tools/finder/runs/2026-10-16-cursor-oct16a-precheck-identity.csv`.
- Complete Property Management Solutions Ltd: borderline. Block and estate management, no homes-to-let feed, in `listings-04.json`.
- Housing Resource Corp: borderline. Hartford waiting list, no open units, in `listings-04.json`.
- CRM Residential: not an ICP hit. Apartment communities on a map, no open unit posted, in `listings-02.json`.
- Cilker: not an out hit. Pre-check lists retail, office, multi-family, mixed-use, and agriculture (mixed counts as In), in the identity CSV. Not researched for listings.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 29 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-16-cursor-oct16a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b1-hooks/state.json`.

Answer: confirmed, no hits. 16 openers are listing lines. Of 13 stamped hooks, 6 end on a podcast invite and 3 on the mentorship lead-in; 4 sales hooks are the artifact line, and the ask is the question in the email. Robert Cagann's hook is blank and was not rendered. The 24 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-16-cursor-oct16a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b1-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct16a-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 36 rendered greetings in `tools/ingest/runs/2026-10-16-cursor-oct16a-b2-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. Rechecked `tools/planner/runs/2026-10-06-cursor-oct16a-b2-final-plan.json`: every email domain matches the account domain.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. No pick stopped `review:no_email` in `tools/ingest/runs/2026-10-16-cursor-oct16a-b2-review.json`, and every rendered row had an email.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Wilshire Skyline | pre-check unclear | A Los Angeles based service-forward property management company, committed to quality in all things with all people — residents, vendors, and staff alike. | Luka decides |
| Zeller | listing category none | no listing of their own | Luka decides |
| Riverstone | listing category none | no listing of their own | Luka decides |
| AMC Property Services, LLC | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Zeller: out. Commercial office and industrial; the multifamily pages are development case studies, not a rental feed, in `tools/research/runs/2026-10-16-cursor-oct16a-b2-listings/responses/listings-02.json`.
- Riverstone: borderline. Manufactured-housing communities, and no resident rental feed on rivstone.com, in `listings-02.json`.
- AMC Property Services, LLC: not an ICP hit. The Boston AppFolio feed was empty on 2026-10-16, in `listings-04.json`.
- Wilshire Skyline: not an out hit. Apartment communities; The Line Lofts studio has no list date, in `listings-03.json`. The pre-check line is a generic property-management description in `tools/finder/runs/2026-10-16-cursor-oct16a-precheck-identity.csv`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 36 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-16-cursor-oct16a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b2-hooks/state.json`.

Answer: confirmed, no hits. 25 openers are listing lines; all 11 stamped hooks end on a podcast invite or the mentorship lead-in. The 36 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-16-cursor-oct16a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b2-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct16a-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 36 rendered greetings in `tools/ingest/runs/2026-10-16-cursor-oct16a-b3-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Noah Munoz | pillarmail.com | pillarcommunities.com | Luka decides |
| Alvia White | realtracs.com | excaliburhomes.com | Luka decides |
| Corey Kautzky | fioreco.com | fiorecompanies.com | Luka decides |

Answer: confirmed, 3 hits. Noah Munoz (`nmunoz@pillarmail.com` vs `pillarcommunities.com`), Alvia White (`awhite@realtracs.com` vs `excaliburhomes.com`), and Corey Kautzky (`ckautzky@fioreco.com` vs `fiorecompanies.com`), in `tools/planner/runs/2026-10-06-cursor-oct16a-b3-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. No pick stopped `review:no_email`. Howard Reef, Chris Madrigal, and Justin Coleman were not rendered (`review:missing_variable`); each has an email.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Justin Coleman | judge:hold | firm outside the ICP: CLASS (classleasing.com) is a third-party apartment leasing vendor, the first name in third-party leasing. They deploy specialists onto other firms' communities and the onsite ma | Luka decides |
| Cornerstone Managed Properties | listing category none | no listing of their own | Luka decides |
| bellevueliving.com | listing category none | no listing of their own | Luka decides |
| CLASS | listing category none | no listing of their own | Luka decides |
| Duke Management | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Justin Coleman / CLASS: out. A third-party apartment leasing vendor with no inventory of its own, in `tools/research/runs/2026-10-16-cursor-oct16a-b3-listings/responses/listings-03.json`. Judge hold in `tools/research/runs/2026-10-16-cursor-oct16a-b3-hooks/responses/judge-01.json`.
- Cornerstone Managed Properties: not an ICP hit. Ohio apartments; the floor-plans page marks no unit available, in `listings-02.json`.
- bellevueliving.com: not an ICP hit. An apartment map with no available unit in the page text, in `listings-03.json`.
- Duke Management: not an ICP hit. Duke Properties' AppFolio feed was empty on 2026-10-16, in `listings-04.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 36 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-16-cursor-oct16a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b3-hooks/state.json`.

Answer: confirmed, no hits. 28 openers are listing lines; all 8 stamped hooks end on a podcast invite or the mentorship lead-in. Howard Reef's and Justin Coleman's hooks are blank and were not rendered. The 36 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-16-cursor-oct16a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b3-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct16a-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 25 rendered greetings in `tools/ingest/runs/2026-10-16-cursor-oct16a-b4-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Stacey Huntington | windermere.com | ewingandclark.com | Luka decides |

Answer: confirmed, 1 hit. Stacey Huntington, `shuntington@windermere.com` vs `ewingandclark.com`, in `tools/planner/runs/2026-10-06-cursor-oct16a-b4-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 1 hit, not rendered. Todd Freitas (`fd48ec70-c97f-474d-a509-88ba59974cb2`, ppm-inc.com), stopped `review:no_email` in `tools/ingest/runs/2026-10-16-cursor-oct16a-b4-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Julie Brewen | judge:hold | firm outside the ICP: Housing Catalyst is the public housing authority for Fort Collins, Wellington, and Larimer County (CHFA changemaker interview, and her 2018 testimony calling it the housing autho | Luka decides |
| Tangela Crosby CMCA | judge:hold | firm outside the ICP: TNWLC is a Washington DC association manager. tnwlc.com/about says association management in every section, and the onsite seats are condominiums. HOA-only is out.; title does no | Luka decides |
| Ewing & Clark Inc | listing category none | no listing of their own | Luka decides |
| ppm-inc.com | listing category none | no listing of their own | Luka decides |
| TNWLC | listing category none | no listing of their own | Luka decides |
| HH Fund | listing category none | no listing of their own | Luka decides |
| Metropolitan Management | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Julie Brewen / Housing Catalyst: out. Public housing authority. Judge hold in `tools/research/runs/2026-10-16-cursor-oct16a-b4-hooks/responses/judge-01.json`. Already rejected; no email draft.
- Tangela Crosby CMCA / TNWLC: out. HOA, condominium, and cooperative association management, no rental feed, in `tools/research/runs/2026-10-16-cursor-oct16a-b4-listings/responses/listings-03.json`. Judge hold in `judge-01.json`. Not in the auto-reject table.
- Mick Hintz / Horizon Develop Build Manage: out. Greentree Glen Senior Apartments is for residents 62 and older, in `tools/research/runs/2026-10-16-cursor-oct16a-b4-listings/responses/listings-02.json`. The opener is stamped in `tools/research/runs/2026-10-16-cursor-oct16a-b4-openers-openers-stamp.json` and the email was rendered. The rule-breaker rejection did not include him.
- Ewing & Clark Inc: borderline brokerage. 767 NWMLS rentals, two name the firm; the residential one was listed 2026-08-07 (70 days), so the category is none, in `tools/research/runs/2026-10-16-cursor-oct16a-b4-listings2/responses/listings-01.json`.
- ppm-inc.com: not an ICP hit. The listings page showed 0 of 0, in `listings-02.json`.
- HH Fund: not an ICP hit. Student-housing portfolio page, no vacancy, in `listings-04.json`.
- Metropolitan Management: not an ICP hit. Building index, no vacant unit on the pages opened, in `listings-05.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 25 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-16-cursor-oct16a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b4-hooks/state.json`.

Answer: confirmed, no hits. 17 openers are listing lines, including Mick Hintz's senior-apartment line (an ICP hold, not a dash or a banned phrase). All 8 stamped hooks end on a podcast invite or the mentorship lead-in. Julie Brewen's and Tangela Crosby's hooks are blank and were not rendered. The 25 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-16-cursor-oct16a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16a-b4-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
