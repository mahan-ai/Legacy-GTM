# Round cursor-oct19a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-19, plan today 2026-10-19. Batches: cursor-oct19a-b1, cursor-oct19a-b2, cursor-oct19a-b3, cursor-oct19a-b4. LinkedIn batch: cursor-oct19a-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (6)**
- Findymail: 326 refusals in the last 7d (402 refused ×326)
- Prospeo: 50 errors in the last 7d (400 error ×50)
- Icypeas: 1 errors in the last 7d (200 error ×1)
- Findymail: balance -8,822 credits is under the 500 floor
- InboxKit: balance 1 credits is under the 429 floor (auto top-up off)
- InboxKit: renewal date 2026-10-17 has passed; update the watchlist once it is paid

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                     0      0      0      0    0.00  |   1259    338    326      0    4.71  -8,822 credits
Prospeo                       0      0      0      0    0.00  |   1430    218      0     50    3.54  1,733 credits (STARTER)
Anymailfinder                 0      0      0      0    0.00  |   1261    238      0      0    4.70  9,705 credits
Icypeas                       0      0      0      0    0.00  |    759     33      0      1    0.63  no free balance read wired
Enrow                         0      0      0      0    0.00  |    759     46      0      0    0.77  900 credits
vulnv (Apify verifier)        0      0      0      0    0.00  |   1292   1168      0      0   16.71  –
Apify (LinkedIn pulls)        0      0      0      0    0.00  |   2072   5886      0      0   71.35  $21.98
Exa                           0      –      0      0    0.00  |    563      –      0      0    5.84  no balance API
OpenRouter                    –      –      0      0    0.00  |      –      –      0      0    0.51  $4.81
InboxKit (mailboxes)                                          |                                      1 credits, auto top-up off
```
- Spend guard: Findymail has no capacity (balance -8822, has_capacity false): the waterfall skips it
- Plan day 2026-10-19: Email P 388; LinkedIn P 12.
- LinkedIn engine: 8 of 16 campaigns live, seats sending luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct19a-preflight.json` (batch.py check, 2026-10-19T13:38:17Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

None found in the listing facts, the pre-check, the opener holds or the judge holds.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

| Batch | Person | Company | Flag | Notes |
|---|---|---|---|---|
| b3 | Matthew DeMaria | NYC Property Management Company XL-RPM | Do not treat | Same person, still Director of Operations in New York. LinkedIn indexed 2026-10-15 lists Director of Operations at XL Real Property Management since November 2022. The bio body still calls him a property manager under the Director of Operations heading. Source city was blank. The July 27, 2023 Lasse |

## Headline

100 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 16 met, 9 missed, 3 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 99 |
| People found (finder) | 922 |
| People banked | 911 |
| Picks in the final plans | 156 |
| Email picks with a verified email | 147 |
| Personalised emails rendered for review | 100 |
| LinkedIn picks | 5 |
| Vendor spend | $11.60 (pre-check $0.0217, subagent Exa $1.67 included) |
| Subagent Exa (listing research, identify, opener checks) | $1.67 (324 calls) |
| Round wall clock (prepare start to last batch in review) | 2 h 15 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | missed · 24 accounts (7 at 51-250, 17 at 11-50) |
| Target-role people banked ≥ 190 | met · 208 banked of 209 found | met · 292 banked of 294 found | met · 261 banked of 265 found | missed · 150 banked of 154 found |
| Picks in the final plan ≥ 48 | missed · 34 | missed · 35 | met · 49 | missed · 38 |
| Email picks with a verified email ≥ 38 | missed · 28 | missed · 33 (32 in the frozen plan + 1 verified by the last lookup round, in Attio) | met · 48 | met · 38 |
| Personalised emails rendered for review ≥ 20 | missed · 18; 1 stopped review:no_email | missed · 19; 2 stopped review:no_email | met · 36; 1 stopped review:no_email | met · 27; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $2.58 (finder $1.51 · lookups $0.72 · presence $0.16 · hooks Exa $0.20) | met · $2.45 (finder $1.64 · lookups $0.69 · presence $0.00 · hooks Exa $0.11) | met · $2.77 (finder $1.70 · lookups $0.94 · presence $0.00 · hooks Exa $0.14) | met · $2.11 (finder $1.24 · lookups $0.74 · presence $0.00 · hooks Exa $0.13) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 5 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.2 |
| sweep | done | 3.0 |
| pick | done | 12.1 |
| find | done | 15.9 |
| bank | done | 25.4 |
| commit | done | 0.1 |

Prepare: done, 57 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 7, 28 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 19 |
| 2 · Listing, no days | 43 |
| 3 · No listing of their own (goes to content) | 21 |
| Not researched | 16 |

### Plan by campaign (round)

**Plan: 156 people across 86 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 40 | 27 | 35% |
| C-suite podcast | 20% | 15 | 15 | 19% |
| C-suite mentorship | 20% | 15 | 15 | 19% |
| C-suite content | 10% | 8 | 21 | 27% |
| L3 sales slow-listing | 90% | 25 | 20 | 77% |
| L3 podcast | 10% | 1 | 6 | 23% |
| L2 sales slow-listing | 70% | 8 | 5 | 42% |
| L2 content | 30% | 4 | 7 | 58% |
| L1 sales intro | 70% | 24 | 23 | 66% |
| L1 content | 30% | 11 | 12 | 34% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 2 | 2 | 40% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 2 | 2 | 40% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 20% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite sales · with days: 13 of 40 fell back (13 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 5 of 25 fell back (5 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 3 of 8 fell back (3 to L2 content); the head's share covers its whole chain
- L1 sales intro: 1 of 24 fell back (1 to L1 content); the head's share covers its whole chain
- 17 small-level rounding gaps (each batch below lists its own)

Funnel: 959 people in the bank for these accounts → 58 no_persona → 528 level_taken (benched for later batches) → 0 no_row_fits → 217 other stops → 156 picks → 146 with email.

Lane totals: sales 80, podcast 21, mentorship 15, content 40. Channel: Email 151, LinkedIn 5.

## cursor-oct19a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct19a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-19-cursor-oct19a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 208 banked of 209 found |
| Picks in the final plan ≥ 48 | missed | 34 |
| Email picks with a verified email ≥ 38 | missed | 28 |
| Personalised emails rendered for review ≥ 20 | missed | 18; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.58 (finder $1.51 · lookups $0.72 · presence $0.16 · hooks Exa $0.20) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 5 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Stephen Holler | review:missing_variable | outreach_hook |
| Aliyah Gomez | review:no_email | d3e73a3d-1575-4cbc-a046-b68feabda3e2 |
| Yvette Lee | review:missing_variable | outreach_hook |
| John O'Neill | review:missing_variable | outreach_hook |
| Lisa Riniker | review:missing_variable | outreach_hook |
| Ricardo Concial | identify:collision |  |
| Yvette Lee | judge:hold | Firm is outside the ICP. The about page says the shop has managed associations for more than 40 years, and she is a member of the California Association of Community Managers. That is HOA management. Luka cancelled HOA leads on 2026-10-10 and those companies are Out - HOA. She is still CEO on the co |
| James Hannan | judge:hold | Gone from the company. Midloch's 4 December 2025 post says he joined as director of asset management, multifamily, in Minneapolis, and he replied the next day, Glad to be here. The record is vice president of operations at Investment Property Group. LinkedIn still listing that role on 13 October 202 |
| John O'Neill | judge:hold | Gone from the seat. On 29 April 2025 Evernest said the third-party property management portion of 33 Realty, leasing and maintenance included, would fold into Evernest that summer. The 33 Realty site now sends property management, leasing, and maintenance to evernest.co, and brokerage is what stayed |
| Stephen Holler | openers:held_by_writer | firm outside the ICP: vacation-rental catalog only, Moose Meadows Reserve is a Breckenridge short-stay rental, not a long-term lease |
| Lisa Riniker | openers:held_by_writer | firm outside the ICP: vacation-rental catalog only, Moose Meadows Reserve is a Breckenridge short-stay rental, not a long-term lease |
| Legacy Partners | accounts:nobody_found | people_found_at 2026-10-19 |

Not holds: 6 content picks (template copy, go out with the approval), 5 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.3 |
| contact | done | 14.4 |
| contact2 | done | 1.6 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.1 |

Waiting on judgment tasks between stages: prepare → contact 16.8, contact → contact2 8.7, contact2 → hooks-write 11.8, hooks-write → hooks-judge 8.5, hooks-judge → finish 8.0.
Batch wall clock (first stage start to in review): 1 h 11 m.
Email lookups: 8 rounds, $0.72, 28 found. Listing research Exa calls from subagents: $1.67 (324 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 7: RESICAP, Home365, Property Advantage, Five Star Property Management, Salt Lake County Property Management and Property Managers, Utah, Falcon Property Company, Plum Property Management |
| 2 · Listing, no days | 10: ipgliving.com, Berger Communities, Moving Mountains, Dominion Realty Services & Real Estate Advisors, Doorstead, bayshoreprop.com, Altair Real Estate Services, Property Solutions & Services, Inc, Cresten Communities, Optivo Group |
| 3 · No listing of their own (goes to content) | 4: Belmont Management Company, 33 Realty, ACE Property Management, Inc, Finger Management |
| Not researched | 4: Legacy Partners, Mediate Management Company, MGR Real Estate, Green Residential |

### Plan by campaign

**Plan: 34 people across 21 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 6 | 35% |
| C-suite podcast | 20% | 3 | 3 | 18% |
| C-suite mentorship | 20% | 3 | 3 | 18% |
| C-suite content | 10% | 2 | 5 | 29% |
| L3 sales slow-listing | 90% | 6 | 4 | 67% |
| L3 podcast | 10% | 0 | 2 | 33% |
| L2 sales slow-listing | 70% | 1 | 1 | 100% |
| L2 content | 30% | 0 | 0 | 0% |
| L1 sales intro | 70% | 4 | 4 | 80% |
| L1 content | 30% | 1 | 1 | 20% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 2 | 2 | 40% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 2 | 2 | 40% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 1 | 1 | 20% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite: 2 people, 9% of them is 0.2, rounded to 1 on C-suite li
- C-suite: 2 people, 9% of them is 0.2, rounded to 0 on C-suite li
- C-suite: 2 people, 8% of them is 0.2, rounded to 0 on C-suite li
- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 5 people, 90% of them is 4.5, rounded to 5 on L3 sales slow-listing
- Head of operations: 5 people, 10% of them is 0.5, rounded to 0 on L3 podcast
- Head of operations: 3 people, 9% of them is 0.3, rounded to 1 on C-suite li
- Head of operations: 3 people, 8% of them is 0.2, rounded to 0 on C-suite li
- Leasing manager: 1 people, 70% of them is 0.7, rounded to 1 on L2 sales slow-listing
- Leasing manager: 1 people, 30% of them is 0.3, rounded to 0 on L2 content
- Leasing agent: 5 people, 70% of them is 3.5, rounded to 4 on L1 sales intro
- Leasing agent: 5 people, 30% of them is 1.5, rounded to 1 on L1 content
- C-suite sales · with days: 3 of 9 fell back (3 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 6 fell back (2 to L3 podcast); the head's share covers its whole chain

Funnel: 217 people in the bank for these accounts → 16 no_persona → 105 level_taken (benched for later batches) → 0 no_row_fits → 62 other stops → 34 picks → 28 with email.

Lane totals: sales 20, podcast 5, mentorship 3, content 6. Channel: Email 29, LinkedIn 5.
Content picks (template copy, go out with the approval): 6; with an email: Kevin Slight (ipgliving.com), Steve Berger (Berger Communities), Sean Connelly (33 Realty), Rhonda Nicholson (Belmont Management Company), Ron Finger (Finger Management), Jeremiah Maughan (Salt Lake County Property Management and Property Managers, Utah).

## cursor-oct19a-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct19a-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-19-cursor-oct19a-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 292 banked of 294 found |
| Picks in the final plan ≥ 48 | missed | 35 |
| Email picks with a verified email ≥ 38 | missed | 33 (32 in the frozen plan + 1 verified by the last lookup round, in Attio) |
| Personalised emails rendered for review ≥ 20 | missed | 19; 2 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.45 (finder $1.64 · lookups $0.69 · presence $0.00 · hooks Exa $0.11) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Adi Peery | review:missing_variable | outreach_hook |
| Monticarlo Vegas | review:no_email | 194a40fa-4984-46c7-ae8e-b23c93749136 |
| Arianna L | review:no_email | 892d730b-1502-4fee-9014-d8cd7fc11800 |
| Kash Mathur | review:missing_variable | outreach_hook |
| Scott Bunce | review:missing_variable | outreach_hook |
| Adi Peery | judge:hold | Firm is outside the ICP. The homepage is commercial real estate asset and property management: 189 commercial properties, retail and office, no residential management. Pure commercial is Out - Commercial. She is still Senior Vice President and Director of Operations on the team page, but the firm sh |
| Scott Bunce | judge:hold | Gone from the company. LinkedIn indexed 2026-09-17 lists President at Cabins For You from Jul 2017 to Aug 2025, not current. The live leadership page lists Matthew S. as Chief Operating Officer and does not list Scott. The firm is also a Smoky Mountain vacation rental manager, which is Out - STR. Do |
| Chelsea Management | accounts:nobody_found | people_found_at 2026-10-19 |
| keyrenter.com | accounts:nobody_found | people_found_at 2026-10-19 |
| reedyandcompany.com | accounts:not_available | Exhausted |

Not holds: 11 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.8 |
| contact | done | 20.7 |
| contact2 | done | 1.8 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.7 |

Waiting on judgment tasks between stages: prepare → contact 16.2, contact → contact2 15.7, contact2 → hooks-write 6.8, hooks-write → hooks-judge 8.0, hooks-judge → finish 7.2.
Batch wall clock (first stage start to in review): 1 h 18 m.
Email lookups: 8 rounds, $0.69, 33 found. Listing research Exa calls from subagents: $1.67 (324 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 2: Auben Realty, Marshall Reddick Real Estate |
| 2 · Listing, no days | 10: Buckingham Properties, Bungalow, Investments Limited, Tzadik Management, Wellington Advisors, Confluence Companies, LLC, Perry Reid Properties, TDI Properties, evansrealty.net, RentLife |
| 3 · No listing of their own (goes to content) | 8: Cabins For You, Bettina Equities, Ventana, myhomespot.com, nasassets.com, Relocation Realty Inc, NAI UCR Properties, Trillium Prop. Mgmt |
| Not researched | 5: Chelsea Management, cgcrents.net, keyrenter.com, SDK Apartments, reedyandcompany.com |

### Plan by campaign

**Plan: 35 people across 20 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 5 | 26% |
| C-suite podcast | 20% | 4 | 4 | 21% |
| C-suite mentorship | 20% | 4 | 4 | 21% |
| C-suite content | 10% | 2 | 6 | 32% |
| L3 sales slow-listing | 90% | 5 | 4 | 80% |
| L3 podcast | 10% | 0 | 1 | 20% |
| L2 sales slow-listing | 70% | 1 | 0 | 0% |
| L2 content | 30% | 1 | 2 | 100% |
| L1 sales intro | 70% | 6 | 6 | 67% |
| L1 content | 30% | 3 | 3 | 33% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 4 people, 90% of them is 3.6, rounded to 4 on L3 sales slow-listing
- Head of operations: 4 people, 10% of them is 0.4, rounded to 0 on L3 podcast
- Leasing manager: 2 people, 70% of them is 1.4, rounded to 1 on L2 sales slow-listing
- Leasing manager: 2 people, 30% of them is 0.6, rounded to 1 on L2 content
- C-suite sales · with days: 4 of 9 fell back (4 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 5 fell back (1 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 1 fell back (1 to L2 content); the head's share covers its whole chain

Funnel: 299 people in the bank for these accounts → 12 no_persona → 184 level_taken (benched for later batches) → 0 no_row_fits → 68 other stops → 35 picks → 32 with email.

Lane totals: sales 15, podcast 5, mentorship 4, content 11. Channel: Email 35, LinkedIn 0.
Content picks (template copy, go out with the approval): 11; with an email: Bettina Equities (Bettina Equities), Lisa Brookman (Bettina Equities), Maria Lopez (Investments Limited), Michelle Cruz (SDK Apartments), Joshua Dixon (Auben Realty), Glenn Dorsey (myhomespot.com), Micah McCullough (NAI UCR Properties), David Butler (Relocation Realty Inc), Joseph Martignetti (Ventana), Elizabeth Christiansen (Wellington Advisors), Oliver Calza (nasassets.com).

## cursor-oct19a-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct19a-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-19-cursor-oct19a-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 261 banked of 265 found |
| Picks in the final plan ≥ 48 | met | 49 |
| Email picks with a verified email ≥ 38 | met | 48 |
| Personalised emails rendered for review ≥ 20 | met | 36; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.77 (finder $1.70 · lookups $0.94 · presence $0.00 · hooks Exa $0.14) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Albert Ealy | review:no_email | dbb01530-e92b-4ee0-9c8b-c3be18fed331 |
| falkenberg-gilliam.com | accounts:not_available | Exhausted |

Not holds: 12 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.5 |
| contact | done | 20.1 |
| contact2 | done | 1.8 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.0 |
| finish | done | 1.0 |

Waiting on judgment tasks between stages: prepare → contact 16.5, contact → contact2 16.3, contact2 → hooks-write 6.9, hooks-write → hooks-judge 8.0, hooks-judge → finish 7.3.
Batch wall clock (first stage start to in review): 1 h 18 m.
Email lookups: 8 rounds, $0.94, 48 found. Listing research Exa calls from subagents: $1.67 (324 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 5: 2B Living, reedermgt.com, Coastal Realty Services, OCF Realty, Texcen Realty, Sales, Leasing And Property Management |
| 2 · Listing, no days | 14: Haverkamp Properties, Sparrow Partners, Brick Lane LLC, Hillpointe, Yarco Property Management, Ogden & Company, M.d. Atkinson Company, Contemporary Management Concepts, Fairfield Property Management, Anterra Management, JSM Living, Laurel Real Estate, Parakeet Communities, mbgprop.com |
| 3 · No listing of their own (goes to content) | 4: Capital Growth Properties, Inc, falkenberg-gilliam.com, NYC Property Management Company XL-RPM, TrueDoor Property Management |
| Not researched | 2: Aya, Flaum Management Company |

### Plan by campaign

**Plan: 49 people across 23 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 11 | 9 | 43% |
| C-suite podcast | 20% | 4 | 4 | 19% |
| C-suite mentorship | 20% | 4 | 4 | 19% |
| C-suite content | 10% | 2 | 4 | 19% |
| L3 sales slow-listing | 90% | 9 | 8 | 80% |
| L3 podcast | 10% | 1 | 2 | 20% |
| L2 sales slow-listing | 70% | 4 | 3 | 50% |
| L2 content | 30% | 2 | 3 | 50% |
| L1 sales intro | 70% | 8 | 7 | 58% |
| L1 content | 30% | 4 | 5 | 42% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- C-suite sales · with days: 2 of 11 fell back (2 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 9 fell back (1 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 4 fell back (1 to L2 content); the head's share covers its whole chain
- L1 sales intro: 1 of 8 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 281 people in the bank for these accounts → 22 no_persona → 154 level_taken (benched for later batches) → 0 no_row_fits → 56 other stops → 49 picks → 48 with email.

Lane totals: sales 27, podcast 6, mentorship 4, content 12. Channel: Email 49, LinkedIn 0.
Content picks (template copy, go out with the approval): 12; with an email: Mahir Patel (TrueDoor Property Management), Danny Byrne (NYC Property Management Company XL-RPM), Zach Paris (2B Living), Emma Turkki (Contemporary Management Concepts), Jack Wolkomir (Ogden & Company), Gavin Curtner (TrueDoor Property Management), Jilyn Alberto (Coastal Realty Services), Sonia Fox (Contemporary Management Concepts), Dylan Pichulik (NYC Property Management Company XL-RPM), Alexandra Sotelo (Aya), Vincent Korta (2B Living), Anita Hansen (Capital Growth Properties, Inc).

## cursor-oct19a-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct19a-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-19-cursor-oct19a-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 24 accounts (7 at 51-250, 17 at 11-50) |
| Target-role people banked ≥ 190 | missed | 150 banked of 154 found |
| Picks in the final plan ≥ 48 | missed | 38 |
| Email picks with a verified email ≥ 38 | met | 38 |
| Personalised emails rendered for review ≥ 20 | met | 27; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.11 (finder $1.24 · lookups $0.74 · presence $0.00 · hooks Exa $0.13) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

None found in the review, judge, opener or planner reports.

Not holds: 11 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 1.1 |
| contact | done | 11.5 |
| contact2 | done | 1.0 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 1.0 |

Waiting on judgment tasks between stages: prepare → contact 16.0, contact → contact2 2.3, contact2 → hooks-write 8.1, hooks-write → hooks-judge 13.4, hooks-judge → finish 8.5.
Batch wall clock (first stage start to in review): 1 h 03 m.
Email lookups: 3 rounds, $0.74, 38 found. Listing research Exa calls from subagents: $1.67 (324 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 5: Spaces Management, Sundance Rental Management, La Costa Sales & Rentals, Vintage Real Estate Services, Real Property Management Express |
| 2 · Listing, no days | 9: Hubbell Realty Company, Dvora Life, Inh Properties, Crm Rental Management, R.w. Selby &, Brg Apartments, Professional Asset Management & Sales, Westside Habitats, Vesteco Real Estate Management Services, LLC |
| 3 · No listing of their own (goes to content) | 5: Brigs, Ajb Consulting, Tkr Property Services, Pristine Property Management LLC, Nrs Real Estate |
| Not researched | 5: Welease Property Management, Real Estate Direct, Dwell Realty, Cambridge Management Group, Touchstone Property Management |

### Plan by campaign

**Plan: 38 people across 22 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 11 | 7 | 33% |
| C-suite podcast | 20% | 4 | 4 | 19% |
| C-suite mentorship | 20% | 4 | 4 | 19% |
| C-suite content | 10% | 2 | 6 | 29% |
| L3 sales slow-listing | 90% | 5 | 4 | 80% |
| L3 podcast | 10% | 0 | 1 | 20% |
| L2 sales slow-listing | 70% | 2 | 1 | 33% |
| L2 content | 30% | 1 | 2 | 67% |
| L1 sales intro | 70% | 6 | 6 | 67% |
| L1 content | 30% | 3 | 3 | 33% |

- Head of operations: 5 people, 90% of them is 4.5, rounded to 5 on L3 sales slow-listing
- Head of operations: 5 people, 10% of them is 0.5, rounded to 0 on L3 podcast
- C-suite sales · with days: 4 of 11 fell back (4 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 5 fell back (1 to L3 podcast); the head's share covers its whole chain
- L2 sales slow-listing: 1 of 2 fell back (1 to L2 content); the head's share covers its whole chain

Funnel: 162 people in the bank for these accounts → 8 no_persona → 85 level_taken (benched for later batches) → 0 no_row_fits → 31 other stops → 38 picks → 38 with email.

Lane totals: sales 18, podcast 5, mentorship 4, content 11. Channel: Email 38, LinkedIn 0.
Content picks (template copy, go out with the approval): 11; with an email: Steven Gouletas (Nrs Real Estate), Chris Guinn (Dwell Realty), Todd Trumbo (Ajb Consulting), Megan Johnson (Nrs Real Estate), Macy Donaldson (Spaces Management), Skyla polk (Spaces Management), Marwan Elsaid (Dvora Life), Eddie Miller (Pristine Property Management LLC), Rick Tollakson (Hubbell Realty Company), Olivia VonHaden (Real Property Management Express), Andy Mirsky (Brigs).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct19a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 18 rendered greetings in `tools/ingest/runs/2026-10-19-cursor-oct19a-b1-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. Rechecked `tools/planner/runs/2026-10-06-cursor-oct19a-b1-final-plan.json`: every pick that has an email uses the account domain.

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 1 hit, not rendered. Aliyah Gomez (`d3e73a3d-1575-4cbc-a046-b68feabda3e2`, bayshoreprop.com), stopped `review:no_email` in `tools/ingest/runs/2026-10-19-cursor-oct19a-b1-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| 33 Realty | pre-check unclear | The investment brokerage continues here | Luka decides |
| Altair Real Estate Services | pre-check unclear | Brokerage and management | Luka decides |
| Yvette Lee | judge:hold | Firm is outside the ICP. The about page says the shop has managed associations for more than 40 years, and she is a member of the California Association of Community Managers. That is HOA management.  | Luka decides |
| Belmont Management Company | listing category none | no listing of their own | Luka decides |
| 33 Realty | listing category none | no listing of their own | Luka decides |
| ACE Property Management, Inc | listing category none | no listing of their own | Luka decides |
| Finger Management | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- 33 Realty: out signal. Pre-check verdict unclear, evidence "The investment brokerage continues here," in `tools/finder/runs/2026-10-19-cursor-oct19a-precheck-identity.csv`. Listing category none: the site says property management, leasing, and maintenance were acquired by Evernest in 2025 and the remaining brokerage operates as BAUVISTA, in `tools/research/runs/2026-10-19-cursor-oct19a-b1-listings/responses/listings-01.json`.
- Altair Real Estate Services: not a pure out. Pre-check unclear, "Brokerage and management," in the identity CSV. A live apartment feed, the 1-bed at Lovell Place (10 units from $1,067), is in `listings-03.json` in that same listings run.
- Yvette Lee (ACE Property Management): out. Judge hold: the shop has managed associations for more than 40 years and she is a CACM member, HOA, in `tools/research/runs/2026-10-19-cursor-oct19a-b1-hooks/state.json`. The AppFolio feed had no vacancies, in `listings-03.json`.
- Belmont Management Company: out signal. Category none. The communities feed lists 111 properties typed LIHTC, USDA Rural Development, or HUD, and no unit is marked available, in `listings-01.json`.
- Finger Management: borderline. Category none. AppFolio and the availability page showed no vacancies on 2026-10-19. The site is co-ops, condos, and HDFC, in `listings-04.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 21 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-19-cursor-oct19a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b1-hooks/state.json`.

Answer: confirmed, no hits. 12 openers are listing lines. Of 6 stamped email hooks, 3 end on a podcast invite and 3 on the mentorship lead-in. Pam Jacobs, Kevin Slocum, and Rene Dittrich are LinkedIn sales lines (not emails). Yvette Lee, James Hannan, and John O'Neill were not stamped (judge holds); Ricardo Concial stopped at identify. The 18 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-19-cursor-oct19a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b1-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct19a-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 19 rendered greetings in `tools/ingest/runs/2026-10-19-cursor-oct19a-b2-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Zac Monahan | bungalow.com | livebungalow.com | Luka decides |

Answer: confirmed, 1 hit. Zac Monahan, `zac@bungalow.com` vs `livebungalow.com`, in `tools/planner/runs/2026-10-06-cursor-oct19a-b2-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

2 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 2 hits, not rendered. Monticarlo Vegas (`194a40fa-4984-46c7-ae8e-b23c93749136`, investmentslimited.com) and Arianna L (`892d730b-1502-4fee-9014-d8cd7fc11800`, wellingtonadvisors.com), stopped `review:no_email` in `tools/ingest/runs/2026-10-19-cursor-oct19a-b2-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Ventana | pre-check unclear | Property Management | Luka decides |
| Adi Peery | judge:hold | Firm is outside the ICP. The homepage is commercial real estate asset and property management: 189 commercial properties, retail and office, no residential management. Pure commercial is Out - Commerc | Luka decides |
| Cabins For You | listing category none | no listing of their own | Luka decides |
| Bettina Equities | listing category none | no listing of their own | Luka decides |
| Ventana | listing category none | no listing of their own | Luka decides |
| myhomespot.com | listing category none | no listing of their own | Luka decides |
| nasassets.com | listing category none | no listing of their own | Luka decides |
| Relocation Realty Inc | listing category none | no listing of their own | Luka decides |
| NAI UCR Properties | listing category none | no listing of their own | Luka decides |
| Trillium Prop. Mgmt | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Ventana: borderline. Pre-check unclear, "Property Management," in `tools/finder/runs/2026-10-19-cursor-oct19a-precheck-identity.csv`. Category none. The availability page says to call the office, and LoopNet lists office, retail, and medical space, in `tools/research/runs/2026-10-19-cursor-oct19a-b2-listings2/responses/listings-01.json`.
- Adi Peery: out. Judge hold: commercial only, 189 commercial properties, retail and office, no residential management, in `tools/research/runs/2026-10-19-cursor-oct19a-b2-hooks/state.json`.
- Cabins For You: out. Category none. Nightly cabin stays in Gatlinburg and Pigeon Forge, no long-term lease feed, in `tools/research/runs/2026-10-19-cursor-oct19a-b2-listings/responses/listings-01.json`.
- Bettina Equities: not a pure out. Category none because the availabilities page and the apartments API returned 0 open units on 2026-10-19. Residential apartments, nothing live, in `listings-01.json` of the listings2 run.
- myhomespot.com: borderline. Category none. The Tenant Turner widget returned no listing rows, in `listings-02.json`.
- nasassets.com: out signal. The site describes a commercial property manager and has no residential rentals page. A Buildium feed under a similar name is a different Virginia Beach firm, in `listings-03.json`.
- Relocation Realty Inc: borderline. Category none. The rental search page has no listings and the Zillow profile shows none active, in `listings-03.json`.
- NAI UCR Properties: out. Category none. The Buildout inventory was 30 office, retail, industrial, flex, or multifamily-for-sale listings, no residential rental, in `listings-03.json`.
- Trillium Prop. Mgmt: out signal. Category none. Affordable-housing portfolio, referral or waitlist, no priced vacant unit, in `listings-04.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 19 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-19-cursor-oct19a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b2-hooks/state.json`.

Answer: confirmed, no hits. 13 openers are listing lines. Of 6 stamped hooks, 2 end on a podcast invite and 4 on the mentorship lead-in. Adi Peery and Scott Bunce were not stamped (judge holds). The 19 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-19-cursor-oct19a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b2-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct19a-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 36 rendered greetings in `tools/ingest/runs/2026-10-19-cursor-oct19a-b3-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Janeah Bell | haverkampgroup.com | haverkamp-properties.com | Luka decides |
| Sade Lang | illinois.edu | jsmliving.com | Luka decides |
| Shannon Hollier | fairfieldpropmgmt.com | fairfieldmanagement.com | Luka decides |

Answer: confirmed, 3 hits. Janeah Bell (`janeahb@haverkampgroup.com` vs `haverkamp-properties.com`), Sade Lang (`sl10@illinois.edu` vs `jsmliving.com`), and Shannon Hollier (`shollier@fairfieldpropmgmt.com` vs `fairfieldmanagement.com`), in `tools/planner/runs/2026-10-06-cursor-oct19a-b3-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 1 hit, not rendered. Albert Ealy (`dbb01530-e92b-4ee0-9c8b-c3be18fed331`, fairfieldmanagement.com), stopped `review:no_email` in `tools/ingest/runs/2026-10-19-cursor-oct19a-b3-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Capital Growth Properties, Inc | pre-check unclear |  | Luka decides |
| Yarco Property Management | pre-check unclear | one of our properties | Luka decides |
| Capital Growth Properties, Inc | listing category none | no listing of their own | Luka decides |
| falkenberg-gilliam.com | listing category none | no listing of their own | Luka decides |
| NYC Property Management Company XL-RPM | listing category none | no listing of their own | Luka decides |
| TrueDoor Property Management | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Capital Growth Properties, Inc: out. Pre-check unclear with empty evidence in `tools/finder/runs/2026-10-19-cursor-oct19a-precheck-identity.csv`. The for-lease page lists 10 flex, retail, lab/medical, and office spaces, no home or apartment, in `tools/research/runs/2026-10-19-cursor-oct19a-b3-listings2/responses/listings-01.json`.
- Yarco Property Management: not a pure out. Pre-check unclear, "one of our properties." A live floor plan, the studio and the one-bedroom at John Calvin Manor, each with one vacant apartment, is in `tools/research/runs/2026-10-19-cursor-oct19a-b3-listings/responses/listings-02.json`.
- falkenberg-gilliam.com: out. Category none. The properties page says HUD-subsidized senior buildings, each with its own waitlist, and no vacant unit was listed, in `listings-03.json`.
- NYC Property Management Company XL-RPM: not a pure out. Category none. The site describes Manhattan and Brooklyn apartments and townhomes and has no public vacancy feed, in `listings-03.json`.
- TrueDoor Property Management: borderline. Category none. The rental-search page embeds LetHub and that page did not return listings, in `listings-04.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 36 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-19-cursor-oct19a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b3-hooks/state.json`.

Answer: confirmed, no hits. 26 openers are listing lines. Of 10 stamped hooks, 6 end on a podcast invite and 4 on the mentorship lead-in. The 36 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-19-cursor-oct19a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b3-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct19a-b4

**1. Greeting names.** No greeting may be one letter or an initial.

| Person | Greeting / first name | Where |
|---|---|---|
| David M. Sigler | 'David M.' | rendered greeting |

Answer: confirmed, 1 hit. David M. Sigler, rendered greeting "David M." ("Hi David M.,"), in `tools/ingest/runs/2026-10-19-cursor-oct19a-b4-review.json`. The other 26 greetings are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Chris Guinn | dwellpmpdx.org | dwellrealtors.com | Luka decides |
| Christine Church | crmrentalmgmt.com | crmrentalmanagement.com | Luka decides |

Answer: confirmed, 2 hits. Chris Guinn (`chris@dwellpmpdx.org` vs `dwellrealtors.com`) and Christine Church (`christine.church@crmrentalmgmt.com` vs `crmrentalmanagement.com`), in `tools/planner/runs/2026-10-06-cursor-oct19a-b4-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. No pick stopped `review:no_email` in `tools/ingest/runs/2026-10-19-cursor-oct19a-b4-review.json`, and every rendered row had an email in the frozen plan.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Ajb Consulting | pre-check unclear | Ajb Consulting | Luka decides |
| Brigs | listing category none | no listing of their own | Luka decides |
| Ajb Consulting | listing category none | no listing of their own | Luka decides |
| Tkr Property Services | listing category none | no listing of their own | Luka decides |
| Pristine Property Management LLC | listing category none | no listing of their own | Luka decides |
| Nrs Real Estate | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Ajb Consulting: out. Pre-check unclear, evidence "Ajb Consulting," in `tools/finder/runs/2026-10-19-cursor-oct19a-precheck-identity.csv`. The site is a Yardi and MRI software consulting firm with no rental feed, in `tools/research/runs/2026-10-19-cursor-oct19a-b4-listings/responses/listings-02.json`.
- Brigs: borderline. Category none. The site describes Boston-area association, apartment, and investment management, and the renters page is a portal, not a vacancy feed, in `listings-01.json`.
- Tkr Property Services: borderline. Category none. The Brooklyn site points at a portal, and the TenantCloud find page rendered the firm name and no rental addresses, in `listings-03.json`.
- Pristine Property Management LLC: not a pure out. Category none. The Miami homes-for-rent page says no listings found, in `listings-03.json`.
- Nrs Real Estate: borderline. Category none. The Illinois listings page points at an Aptly embed that returned no addresses, in `listings-04.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 27 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-19-cursor-oct19a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b4-hooks/state.json`.

Answer: confirmed, no hits. 18 openers are listing lines. Of 9 stamped hooks, 5 end on a podcast invite and 4 on the mentorship lead-in. The 27 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-19-cursor-oct19a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-19-cursor-oct19a-b4-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
