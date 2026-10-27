# Round cursor-oct20a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-20, plan today 2026-10-20. Batches: cursor-oct20a-b1, cursor-oct20a-b2, cursor-oct20a-b3, cursor-oct20a-b4. LinkedIn batch: cursor-oct20a-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (8)**
- Findymail: 176 calls and 0 finds in the last 24h
- Findymail: 176 refusals in the last 24h (402 refused ×176)
- Prospeo: 50 errors in the last 7d (400 error ×50)
- Icypeas: 1 errors in the last 7d (200 error ×1)
- Findymail: balance read failed (HTTP 402: Your last payment failed. Fix the payment or cancel your subscription to keep us)
- Apify (LinkedIn pulls): balance $11.31 is under the 20 floor ($187.69 of $199 monthly cap used)
- InboxKit: balance 1 credits is under the 429 floor (auto top-up off)
- InboxKit: renewal date 2026-10-17 has passed; update the watchlist once it is paid

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                   176      0    176      0    0.00  |   1107    219    502      0    3.54  read failed: HTTP 402: Your last payment failed. Fix the payment or cancel your subscription to keep us
Prospeo                     281     51      0      0    0.85  |   1494    261      0     50    4.33  1,682 credits (STARTER)
Anymailfinder               238     48      0      0    0.96  |   1288    265      0      0    5.28  9,657 credits
Icypeas                       0      0      0      0    0.00  |    561     29      0      1    0.55  no free balance read wired
Enrow                         0      0      0      0    0.00  |    561     39      0      0    0.66  900 credits
vulnv (Apify verifier)      228    211      0      0    2.56  |   1242   1112      0      0   13.77  –
Apify (LinkedIn pulls)      162   1169      0      0    8.10  |   1951   6627      0      0   72.09  $11.31
Exa                         129      –      0      0    1.28  |    623      –      0      0    6.54  no balance API
OpenRouter                    –      –      0      0    0.11  |      –      –      0      0    0.59  $4.34
InboxKit (mailboxes)                                          |                                      1 credits, auto top-up off
```
- Spend guard: Findymail balance not read (HTTP 402: Your last payment failed. Fix the payment or cancel your subscription to keep us); the waterfall skips it if it refuses
- Plan day 2026-10-20: Email P 388; LinkedIn P 12.
- LinkedIn engine: 10 of 17 campaigns live, seats sending filip-main, luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct20a-preflight.json` (batch.py check, 2026-10-20T08:52:41Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

None found in the listing facts, the pre-check, the opener holds or the judge holds.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

| Batch | Person | Company | Flag | Notes |
|---|---|---|---|---|
| b1 | Ryan Reid | Ultimate Properties, Inc | Do not treat | Same person, still President / Broker. LinkedIn indexed 2026-10-14 lists Ryan Reid as President / Broker at Ultimate Properties, Inc., Peoria, current since March 2023. Zillow and Wiza match that seat. Source city was blank. Peoria matches. A February 18, 2020 post says he was interviewed by Top Age |

## Headline

11 personalised emails are in Luka's Attio review across 1 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 5 met, 17 missed, 6 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 15 |
| People found (finder) | 92 |
| People banked | 90 |
| Picks in the final plans | 28 |
| Email picks with a verified email | 16 |
| Personalised emails rendered for review | 11 |
| LinkedIn picks | 12 |
| Vendor spend | $1.54 (pre-check $0.0031, subagent Exa $0.33 included) |
| Subagent Exa (listing research, identify, opener checks) | $0.33 (57 calls) |
| Round wall clock (prepare start to last batch in review) | 1 h 04 m (1 of 4 in review) |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed · 15 accounts (0 at 51-250, 15 at 11-50) | missed · 0 accounts (0 at 51-250, 0 at 11-50) | missed · 0 accounts (0 at 51-250, 0 at 11-50) | missed · 0 accounts (0 at 51-250, 0 at 11-50) |
| Target-role people banked ≥ 190 | missed · 90 banked of 92 found | n/a · not attributable per batch: no bank rows | n/a · not attributable per batch: no bank rows | n/a · not attributable per batch: no bank rows |
| Picks in the final plan ≥ 48 | missed · 28 | missed · 0 | missed · 0 | missed · 0 |
| Email picks with a verified email ≥ 38 | missed · 16 | missed · 0 | missed · 0 | missed · 0 |
| Personalised emails rendered for review ≥ 20 | missed · 11; 0 stopped review:no_email | missed · no review render report | missed · no review render report | missed · no review render report |
| Vendor spend ≤ $4.50 | met · $1.20 (finder $0.58 · lookups $0.22 · presence $0.17 · hooks Exa $0.22) | met · $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) | met · $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) | met · $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 12 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.1 |
| sweep | done | 4.2 |
| pick | done | 4.9 |
| find | done | 2.0 |
| bank | done | 9.5 |
| commit | done | 0.0 |

Prepare: done, 21 m.

### Failures, retries, waves

Failed batches: b2 at prepare: round prepare has not finished: finder reports tools/finder/runs/*-cursor-oct20a-b2-find-*.json; b3 at prepare: round prepare has not finished: finder reports tools/finder/runs/*-cursor-oct20a-b3-find-*.json; b4 at prepare: round prepare has not finished: finder reports tools/finder/runs/*-cursor-oct20a-b4-find-*.json.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 4, 9 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 9 |
| 2 · Listing, no days | 1 |
| 3 · No listing of their own (goes to content) | 3 |
| Not researched | 2 |

### Plan by campaign (round)

**Plan: 28 people across 15 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 3 | 2 | 33% |
| C-suite podcast | 20% | 1 | 1 | 17% |
| C-suite mentorship | 20% | 1 | 1 | 17% |
| C-suite content | 10% | 1 | 2 | 33% |
| L3 sales slow-listing | 90% | 1 | 0 | 0% |
| L3 podcast | 10% | 0 | 1 | 100% |
| L2 sales slow-listing | 70% | 2 | 2 | 67% |
| L2 content | 30% | 1 | 1 | 33% |
| L1 sales intro | 70% | 4 | 4 | 67% |
| L1 content | 30% | 2 | 2 | 33% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 1 | 1 | 8% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 1 | 1 | 8% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 2 | 2 | 17% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 3 | 3 | 25% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 1 | 1 | 8% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 2 | 2 | 17% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 2 | 2 | 17% |

- C-suite sales · with days: 1 of 3 fell back (1 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 1 fell back (1 to L3 podcast); the head's share covers its whole chain
- 9 small-level rounding gaps (each batch below lists its own)

Funnel: 100 people in the bank for these accounts → 9 no_persona → 39 level_taken (benched for later batches) → 0 no_row_fits → 24 other stops → 28 picks → 17 with email.

Lane totals: sales 15, podcast 5, mentorship 3, content 5. Channel: Email 16, LinkedIn 12.

## cursor-oct20a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct20a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-20-cursor-oct20a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 15 accounts (0 at 51-250, 15 at 11-50) |
| Target-role people banked ≥ 190 | missed | 90 banked of 92 found |
| Picks in the final plan ≥ 48 | missed | 28 |
| Email picks with a verified email ≥ 38 | missed | 16 |
| Personalised emails rendered for review ≥ 20 | missed | 11; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $1.20 (finder $0.58 · lookups $0.22 · presence $0.17 · hooks Exa $0.22) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 12 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Judah R | identify:no_match |  |

Not holds: 5 content picks (template copy, go out with the approval), 12 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.3 |
| contact | done | 5.9 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.0 |
| finish | done | 0.9 |

Waiting on judgment tasks between stages: prepare → contact 13.8, contact → hooks-write 9.1, hooks-write → hooks-judge 5.3, hooks-judge → finish 8.0.
Batch wall clock (first stage start to in review): 43 m.
Email lookups: 3 rounds, $0.22, 16 found. Listing research Exa calls from subagents: $0.33 (57 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 9: Ultimate Properties, Inc, Rylan Realty Group, Real Property Associates, Longstreet Property Management, Maple Leaf Property Management, Incity Properties Holdings, Market South Management, Sage Door Property Management, Jmw Group |
| 2 · Listing, no days | 1: Newman Properties |
| 3 · No listing of their own (goes to content) | 3: Blank Family Communities, Justus Property Management, Solstice Residential Group |
| Not researched | 2: Southern Dreams Realty, J&d Management |

### Plan by campaign

**Plan: 28 people across 15 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 3 | 2 | 33% |
| C-suite podcast | 20% | 1 | 1 | 17% |
| C-suite mentorship | 20% | 1 | 1 | 17% |
| C-suite content | 10% | 1 | 2 | 33% |
| L3 sales slow-listing | 90% | 1 | 0 | 0% |
| L3 podcast | 10% | 0 | 1 | 100% |
| L2 sales slow-listing | 70% | 2 | 2 | 67% |
| L2 content | 30% | 1 | 1 | 33% |
| L1 sales intro | 70% | 4 | 4 | 67% |
| L1 content | 30% | 2 | 2 | 33% |
| li/sales/L4/luka/no-note (LinkedIn) | 4.5% | 1 | 1 | 8% |
| li/sales/L4/luka/note (LinkedIn) | 4.5% | 1 | 1 | 8% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 2 | 2 | 17% |
| li/sales/L4/filip/no-note (LinkedIn) | 15% | 3 | 3 | 25% |
| li/podcast/L4/luka/no-note (LinkedIn) | 4% | 1 | 1 | 8% |
| li/podcast/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 2 | 2 | 17% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 4% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 2 | 2 | 17% |

- C-suite: 6 people, 10% of them is 0.6, rounded to 1 on C-suite content
- C-suite: 8 people, 4.5% of them is 0.4, rounded to 1 on C-suite li
- C-suite: 8 people, 15% of them is 1.2, rounded to 2 on C-suite li
- C-suite: 8 people, 4% of them is 0.3, rounded to 1 on C-suite li
- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Head of operations: 4 people, 9% of them is 0.4, rounded to 1 on C-suite li
- Head of operations: 4 people, 15% of them is 0.6, rounded to 1 on C-suite li
- Head of operations: 4 people, 8% of them is 0.3, rounded to 1 on C-suite li
- C-suite sales · with days: 1 of 3 fell back (1 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 1 of 1 fell back (1 to L3 podcast); the head's share covers its whole chain

Funnel: 100 people in the bank for these accounts → 9 no_persona → 39 level_taken (benched for later batches) → 0 no_row_fits → 24 other stops → 28 picks → 17 with email.

Lane totals: sales 15, podcast 5, mentorship 3, content 5. Channel: Email 16, LinkedIn 12.
Content picks (template copy, go out with the approval): 5; with an email: Maddy Weeks (Real Property Associates), Breah Harris (Jmw Group), Haley Maurer (Sage Door Property Management), Steve Walters (Justus Property Management), Ozell Owens (Incity Properties Holdings).

## cursor-oct20a-b2 (NOT in review)

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct20a-b2-final-plan.json` · review report `none`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 0 accounts (0 at 51-250, 0 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: no bank rows |
| Picks in the final plan ≥ 48 | missed | 0 |
| Email picks with a verified email ≥ 38 | missed | 0 |
| Personalised emails rendered for review ≥ 20 | missed | no review render report |
| Vendor spend ≤ $4.50 | met | $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

None found in the review, judge, opener or planner reports.

Not holds: 0 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | failed | 0.1 |
Batch wall clock (first stage start to in review): n/a.
Email lookups: 0 rounds, $0.00, 0 found. Listing research Exa calls from subagents: $0.33 (57 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 0 |
| 2 · Listing, no days | 0 |
| 3 · No listing of their own (goes to content) | 0 |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|

Lane totals: sales 0, podcast 0, mentorship 0, content 0. Channel: Email 0, LinkedIn 0.
Content picks (template copy, go out with the approval): 0.

## cursor-oct20a-b3 (NOT in review)

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct20a-b3-final-plan.json` · review report `none`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 0 accounts (0 at 51-250, 0 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: no bank rows |
| Picks in the final plan ≥ 48 | missed | 0 |
| Email picks with a verified email ≥ 38 | missed | 0 |
| Personalised emails rendered for review ≥ 20 | missed | no review render report |
| Vendor spend ≤ $4.50 | met | $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

None found in the review, judge, opener or planner reports.

Not holds: 0 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | failed | 0.1 |
Batch wall clock (first stage start to in review): n/a.
Email lookups: 0 rounds, $0.00, 0 found. Listing research Exa calls from subagents: $0.33 (57 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 0 |
| 2 · Listing, no days | 0 |
| 3 · No listing of their own (goes to content) | 0 |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|

Lane totals: sales 0, podcast 0, mentorship 0, content 0. Channel: Email 0, LinkedIn 0.
Content picks (template copy, go out with the approval): 0.

## cursor-oct20a-b4 (NOT in review)

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct20a-b4-final-plan.json` · review report `none`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 0 accounts (0 at 51-250, 0 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: no bank rows |
| Picks in the final plan ≥ 48 | missed | 0 |
| Email picks with a verified email ≥ 38 | missed | 0 |
| Personalised emails rendered for review ≥ 20 | missed | no review render report |
| Vendor spend ≤ $4.50 | met | $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

None found in the review, judge, opener or planner reports.

Not holds: 0 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | failed | 0.1 |
Batch wall clock (first stage start to in review): n/a.
Email lookups: 0 rounds, $0.00, 0 found. Listing research Exa calls from subagents: $0.33 (57 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 0 |
| 2 · Listing, no days | 0 |
| 3 · No listing of their own (goes to content) | 0 |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|

Lane totals: sales 0, podcast 0, mentorship 0, content 0. Channel: Email 0, LinkedIn 0.
Content picks (template copy, go out with the approval): 0.

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct20a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 11 rendered greetings in `tools/ingest/runs/2026-10-20-cursor-oct20a-b1-review.json` are full first names (Brent, Gary, Ryan, Kelly, Kevin, Joni, Cyrus, Chris, Bill, Stacy, Christy).

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Maddy Weeks | rpapm.com | rentseattle.com | Luka decides |
| Breah Harris | windermere.com | windermere-pm.com | Luka decides |
| Cyrus Rojas | rpapm.com | rentseattle.com | Luka decides |
| Chris Boyd | longstreetpm.com | longstreetpropertymanagement.com | Luka decides |
| Christy Rice | windermere.com | windermere-pm.com | Luka decides |

Answer: confirmed. Hits, Luka decides (domains not changed):
- Maddy Weeks: rpapm.com vs rentseattle.com, in `tools/planner/runs/2026-10-06-cursor-oct20a-b1-final-plan.json` (content pick, not rendered).
- Breah Harris: windermere.com vs windermere-pm.com, in that plan (content pick, not rendered).
- Cyrus Rojas: rpapm.com vs rentseattle.com, in that plan; rendered in `tools/ingest/runs/2026-10-20-cursor-oct20a-b1-review.json`.
- Chris Boyd: longstreetpm.com vs longstreetpropertymanagement.com, in that plan; rendered in that review file.
- Christy Rice: windermere.com vs windermere-pm.com, in that plan; rendered in that review file.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-20-cursor-oct20a-b1-review.json` has no `review:no_email` stop (the stops are `review:not_email` 12 and `review:not_personalized` 5).

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Blank Family Communities | listing category none | no listing of their own | Luka decides |
| Justus Property Management | listing category none | no listing of their own | Luka decides |
| Solstice Residential Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Blank Family Communities: not a pure out. Pre-check in_icp, "Manufactured Home Community Management," in `tools/finder/runs/2026-10-20-cursor-oct20a-precheck-identity.csv`. Category none: no available-rentals page; the MHVillage page is homes for sale, in `tools/research/runs/2026-10-20-cursor-oct20a-b1-listings/responses/listings-01.json`.
- Justus Property Management: borderline. Pre-check in_icp, "operates more than 190 affordable apartment communities," in the identity CSV. The listing file says almost all LIHTC, USDA, or HUD, with no unit-level vacancy, in `listings-02.json`. Those files do not call it a housing authority or a nonprofit.
- Solstice Residential Group: not a pure out. Pre-check in_icp, cooperative, condominium, and luxury rental, in the identity CSV. The rental line keeps it in. Category none: no public rental feed, in `listings-02.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 22 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-20-cursor-oct20a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-20-cursor-oct20a-b1-hooks/state.json`.

Answer: confirmed, no hits. 8 openers are listing lines. Of 14 stamped hooks, Gary Kornegay and Stacy Clark end on a podcast invite (email); Steven B, Natalie Powell, and Jeff Brian Gates end on a podcast invite (LinkedIn); Ryan J Phillips, Matthew Newman, and Shannon Marshall end on the mentorship lead-in. Gordon Stephenson, Amber Jovanelly, Joshua Bunton, Ryan Reid, Matt Watson, and Landon M are LinkedIn sales lines. Judah R was not stamped (identify:no_match). The 11 rendered emails each ask a question in the template body. No em or en dash, and no "came across / saw / noticed". Files: `tools/research/runs/2026-10-20-cursor-oct20a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-20-cursor-oct20a-b1-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct20a-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. Prepare failed before a review render. No `tools/ingest/runs/2026-10-20-cursor-oct20a-b2-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. No frozen plan at `tools/planner/runs/2026-10-06-cursor-oct20a-b2-final-plan.json`.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

Code found no candidate in the pre-check, planner, judge or listing files.

Answer: confirmed, no hits.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 0 stamped openers and hooks for the last two rules: no stamp files.

Answer: confirmed, no hits. No stamp files and no rendered emails.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct20a-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. Prepare failed before a review render. No `tools/ingest/runs/2026-10-20-cursor-oct20a-b3-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. No frozen plan at `tools/planner/runs/2026-10-06-cursor-oct20a-b3-final-plan.json`.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

Code found no candidate in the pre-check, planner, judge or listing files.

Answer: confirmed, no hits.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 0 stamped openers and hooks for the last two rules: no stamp files.

Answer: confirmed, no hits. No stamp files and no rendered emails.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct20a-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. Prepare failed before a review render. No `tools/ingest/runs/2026-10-20-cursor-oct20a-b4-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. No frozen plan at `tools/planner/runs/2026-10-06-cursor-oct20a-b4-final-plan.json`.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

Code found no candidate in the pre-check, planner, judge or listing files.

Answer: confirmed, no hits.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 0 stamped openers and hooks for the last two rules: no stamp files.

Answer: confirmed, no hits. No stamp files and no rendered emails.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
