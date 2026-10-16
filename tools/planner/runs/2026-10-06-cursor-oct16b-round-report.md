# Round cursor-oct16b: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-16, plan today 2026-10-16. Batches: cursor-oct16b-b1, cursor-oct16b-b2. LinkedIn batch: cursor-oct16b-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (6)**
- Findymail: 258 calls and 0 finds in the last 24h
- Findymail: 258 refusals in the last 24h (402 refused ×258)
- Prospeo: 50 errors in the last 7d (400 error ×50)
- Icypeas: 1 errors in the last 7d (200 error ×1)
- Findymail: balance -8,822 credits is under the 500 floor
- InboxKit: renewal 2026-10-17 in 1 days (143 mailboxes prepaid to 2026-10-17 17:28Z; 429 credits needed, auto top-up off; Luka funds it on Oct 16)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                   258      0    258      0    0.00  |   1191    338    258      0    4.71  -8,822 credits
Prospeo                     651    148      0      0    2.46  |   1267    177      0     50    2.86  1,774 credits (STARTER)
Anymailfinder               531    141      0      0    2.82  |   1129    194      0      0    3.82  9,749 credits
Icypeas                     189     18      0      0    0.34  |    759     33      0      1    0.63  no free balance read wired
Enrow                       189     17      0      0    0.29  |    759     46      0      0    0.77  900 credits
vulnv (Apify verifier)      445    398      0      0    4.54  |   1178   1065      0      0   15.94  –
Apify (LinkedIn pulls)      141   1199      0      0    7.50  |   2462   6127      0      0   80.08  $26.50
Exa                         219      –      0      0    2.04  |    517      –      0      0    5.63  no balance API
OpenRouter                    –      –      0      0    0.10  |      –      –      0      0    0.54  $5.15
InboxKit (mailboxes)                                          |                                      430 credits, auto top-up off
```
- Spend guard: Findymail has no capacity (balance -8822, has_capacity false): the waterfall skips it
- Plan day 2026-10-16: Email P 450; LinkedIn P 12.
- LinkedIn engine: 8 of 16 campaigns live, seats sending luka-main, mahan-main; dryRun not readable from the facade.
- From `tools/planner/runs/2026-10-06-cursor-oct16b-preflight.json` (batch.py check, 2026-10-16T19:38:41Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

None found in the listing facts, the pre-check, the opener holds or the judge holds.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

None.

## Headline

75 personalised emails are in Luka's Attio review across 2 of 2 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 11 met, 2 missed, 1 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 50 |
| People found (finder) | 619 |
| People banked | 610 |
| Picks in the final plans | 94 |
| Email picks with a verified email | 92 |
| Personalised emails rendered for review | 75 |
| LinkedIn picks | 1 |
| Vendor spend | $6.91 (pre-check $0.0091, subagent Exa $0.58 included) |
| Subagent Exa (listing research, identify, opener checks) | $0.58 (106 calls) |
| Round wall clock (prepare start to last batch in review) | 1 h 36 m |

### Bars by batch

| Bar | b1 | b2 |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met · 194 banked of 195 found | met · 416 banked of 424 found |
| Picks in the final plan ≥ 48 | missed · 46 | met · 48 |
| Email picks with a verified email ≥ 38 | met · 45 | met · 47 (46 in the frozen plan + 1 verified by the last lookup round, in Attio) |
| Personalised emails rendered for review ≥ 20 | met · 38; 0 stopped review:no_email | met · 37; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $2.85 (finder $1.51 · lookups $1.16 · presence $0.01 · hooks Exa $0.17) | met · $3.46 (finder $2.09 · lookups $1.22 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | missed · 1 | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.2 |
| sweep | done | 0.8 |
| pick | done | 6.8 |
| find | done | 4.7 |
| bank | done | 12.6 |
| commit | done | 0.0 |

Prepare: done, 25 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 6, 19 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 12 |
| 2 · Listing, no days | 28 |
| 3 · No listing of their own (goes to content) | 4 |
| Not researched | 6 |

### Plan by campaign (round)

**Plan: 94 people across 46 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 20 | 19 | 46% |
| C-suite podcast | 20% | 9 | 9 | 22% |
| C-suite mentorship | 20% | 8 | 8 | 20% |
| C-suite content | 10% | 4 | 5 | 12% |
| L3 sales slow-listing | 90% | 20 | 18 | 82% |
| L3 podcast | 10% | 2 | 4 | 18% |
| L2 sales slow-listing | 70% | 5 | 5 | 71% |
| L2 content | 30% | 2 | 2 | 29% |
| L1 sales intro | 70% | 16 | 15 | 65% |
| L1 content | 30% | 7 | 8 | 35% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 1 | 1 | 100% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 0 | 0 | 0% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite sales · with days: 1 of 20 fell back (1 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 20 fell back (2 to L3 podcast); the head's share covers its whole chain
- L1 sales intro: 1 of 16 fell back (1 to L1 content); the head's share covers its whole chain
- 7 small-level rounding gaps (each batch below lists its own)

Funnel: 603 people in the bank for these accounts → 45 no_persona → 347 level_taken (benched for later batches) → 0 no_row_fits → 117 other stops → 94 picks → 92 with email.

Lane totals: sales 58, podcast 13, mentorship 8, content 15. Channel: Email 93, LinkedIn 1.

## cursor-oct16b-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct16b-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-16-cursor-oct16b-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 194 banked of 195 found |
| Picks in the final plan ≥ 48 | missed | 46 |
| Email picks with a verified email ≥ 38 | met | 45 |
| Personalised emails rendered for review ≥ 20 | met | 38; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $2.85 (finder $1.51 · lookups $1.16 · presence $0.01 · hooks Exa $0.17) |
| LinkedIn picks 4-12 (LinkedIn batch only) | missed | 1 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| phoac.com | accounts:not_available | Exhausted |

Not holds: 7 content picks (template copy, go out with the approval), 1 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.5 |
| contact | done | 15.3 |
| contact2 | done | 1.0 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.0 |
| finish | done | 1.1 |

Waiting on judgment tasks between stages: prepare → contact 15.4, contact → contact2 5.5, contact2 → hooks-write 6.8, hooks-write → hooks-judge 10.5, hooks-judge → finish 7.4.
Batch wall clock (first stage start to in review): 1 h 04 m.
Email lookups: 5 rounds, $1.16, 45 found. Listing research Exa calls from subagents: $0.58 (106 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 8: Pabst Kinney and Associates, Inc, Yale Management Services, PURE Property Management Company, HMRE, Innovative Realty LLC, Rize Property Management, Stokley Properties, Inc, Live Reszi |
| 2 · Listing, no days | 14: RHM Real Estate Group, Community Roots Housing, Standard Asset Management & Investments, Argo Real Estate, ML Property Group, Indus Communities, Sinatra & Co, YMP Real Estate, Metric Property Management, NorthStar Management & Consulting, Bay Property Group, novapn.com, North Terrace Property Management, Vintage Apartments with an Urban Feel |
| 3 · No listing of their own (goes to content) | 2: Partnership Property Management, The Sherman Agency |
| Not researched | 1: phoac.com |

### Plan by campaign

**Plan: 46 people across 23 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 9 | 8 | 42% |
| C-suite podcast | 20% | 4 | 4 | 21% |
| C-suite mentorship | 20% | 4 | 4 | 21% |
| C-suite content | 10% | 2 | 3 | 16% |
| L3 sales slow-listing | 90% | 10 | 8 | 73% |
| L3 podcast | 10% | 1 | 3 | 27% |
| L2 sales slow-listing | 70% | 3 | 3 | 75% |
| L2 content | 30% | 1 | 1 | 25% |
| L1 sales intro | 70% | 8 | 8 | 73% |
| L1 content | 30% | 3 | 3 | 27% |
| li/sales/L4/luka/no-note (LinkedIn) | 9% | 1 | 1 | 100% |
| li/sales/L4/luka/note (LinkedIn) | 9% | 0 | 0 | 0% |
| li/sales/L4/mahan/no-note (LinkedIn) | 9% | 0 | 0 | 0% |
| li/podcast/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/podcast/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/no-note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/luka/note (LinkedIn) | 8% | 0 | 0 | 0% |
| li/mentorship/L4/mahan/no-note (LinkedIn) | 8% | 0 | 0 | 0% |

- C-suite: 1 people, 9% of them is 0.1, rounded to 1 on C-suite li
- C-suite: 1 people, 9% of them is 0.1, rounded to 0 on C-suite li
- C-suite: 1 people, 8% of them is 0.1, rounded to 0 on C-suite li
- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- Leasing manager: 4 people, 70% of them is 2.8, rounded to 3 on L2 sales slow-listing
- Leasing manager: 4 people, 30% of them is 1.2, rounded to 1 on L2 content
- C-suite sales · with days: 1 of 9 fell back (1 to C-suite content); the head's share covers its whole chain
- L3 sales slow-listing: 2 of 10 fell back (2 to L3 podcast); the head's share covers its whole chain

Funnel: 197 people in the bank for these accounts → 29 no_persona → 73 level_taken (benched for later batches) → 0 no_row_fits → 49 other stops → 46 picks → 46 with email.

Lane totals: sales 28, podcast 7, mentorship 4, content 7. Channel: Email 45, LinkedIn 1.
Content picks (template copy, go out with the approval): 7; with an email: Jason Hanson (HMRE), La' Shae Alexander (Bay Property Group), Yeni Aleman (Metric Property Management), Breanna Rodriguez (YMP Real Estate), Ann-Marie Richards (Argo Real Estate), Hal Naiman (The Sherman Agency), Brandon Laughridge (North Terrace Property Management).

## cursor-oct16b-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct16b-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-16-cursor-oct16b-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | met | 416 banked of 424 found |
| Picks in the final plan ≥ 48 | met | 48 |
| Email picks with a verified email ≥ 38 | met | 47 (46 in the frozen plan + 1 verified by the last lookup round, in Attio) |
| Personalised emails rendered for review ≥ 20 | met | 37; 1 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $3.46 (finder $2.09 · lookups $1.22 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Justin Wilson | review:no_email | 2edd00be-2512-414e-85cf-5d0ac9da0a37 |
| Nathan Martinez | review:missing_variable | outreach_hook |
| Mark Moody | review:missing_variable | outreach_hook |
| Joel Altman | review:missing_variable | outreach_hook |
| Mark Moody | judge:hold | Deceased. The Preferred Management about page lists him Co-Founder, In Memoriam, 1964-2023, and names Patti Tine Moody as CEO. Obituary: Mark Alan Moody of Tomball died 15 March 2023. LinkedIn still listing him as CEO is stale. Do not email. |
| Joel Altman | judge:hold | Gone from the company. Baptist Health, 10 December 2023, says he recently sold the firm he founded in 1968. Seth Wise is CEO on the company site and in Florida Trend, 17 June 2026. The record title CEO does not hold. A January 2023 buyout left a deferred employment term, but he is not the operator a |
| birchstoneres.com | accounts:not_available | Exhausted |
| macphersonspm.com | accounts:not_available | Exhausted |

Not holds: 7 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.2 |
| contact | done | 17.2 |
| contact2 | done | 2.4 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.0 |
| finish | done | 1.0 |

Waiting on judgment tasks between stages: prepare → contact 15.7, contact → contact2 11.4, contact2 → hooks-write 8.2, hooks-write → hooks-judge 7.4, hooks-judge → finish 6.5.
Batch wall clock (first stage start to in review): 1 h 10 m.
Email lookups: 8 rounds, $1.22, 47 found. Listing research Exa calls from subagents: $0.58 (106 calls) at round level only (not tagged per batch).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 4: Atlas Real Estate, West Coast Property Management, McCaw Property Management, Guide Property Services |
| 2 · Listing, no days | 14: stuartco.com, University Partners, TI Communities, unitedpropertymgt.com, Rose Valley Management, Community Investment Strategies, Inc, Altman, Abbey Residential, Genesis Properties, RHO Residential, Topanga Management Company, Royse + Brinkmeyer, Lexington Property Management, Titan Property Management |
| 3 · No listing of their own (goes to content) | 2: Terrus Real Estate Group, Pivotal |
| Not researched | 5: birchstoneres.com, CWD Real Estate Investment, macphersonspm.com, Carydale, preferredmgt.com |

### Plan by campaign

**Plan: 48 people across 23 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite sales · with days | 50% | 11 | 11 | 50% |
| C-suite podcast | 20% | 5 | 5 | 23% |
| C-suite mentorship | 20% | 4 | 4 | 18% |
| C-suite content | 10% | 2 | 2 | 9% |
| L3 sales slow-listing | 90% | 10 | 10 | 91% |
| L3 podcast | 10% | 1 | 1 | 9% |
| L2 sales slow-listing | 70% | 2 | 2 | 67% |
| L2 content | 30% | 1 | 1 | 33% |
| L1 sales intro | 70% | 8 | 7 | 58% |
| L1 content | 30% | 4 | 5 | 42% |

- Head of leasing: 1 people, 90% of them is 0.9, rounded to 1 on L3 sales slow-listing
- Head of leasing: 1 people, 10% of them is 0.1, rounded to 0 on L3 podcast
- L1 sales intro: 1 of 8 fell back (1 to L1 content); the head's share covers its whole chain

Funnel: 406 people in the bank for these accounts → 16 no_persona → 274 level_taken (benched for later batches) → 0 no_row_fits → 68 other stops → 48 picks → 46 with email.

Lane totals: sales 30, podcast 6, mentorship 4, content 8. Channel: Email 48, LinkedIn 0.
Content picks (template copy, go out with the approval): 8; with an email: Melanie Steele (McCaw Property Management), Victoria Antunes (RHO Residential), Tara Johnson (Royse + Brinkmeyer), Collin Carlier (Royse + Brinkmeyer), Darrius McClain (Pivotal), Hope Schneider (Guide Property Services), Joan Hilgenberg (Terrus Real Estate Group); no email yet: Justin Wilson (University Partners).

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct16b-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 38 rendered greetings in `tools/ingest/runs/2026-10-16-cursor-oct16b-b1-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Yeni Aleman | livewithmetric.com | metricpropertymanagement.com | Luka decides |

Answer: confirmed, 1 hit. Yeni Aleman, `yeni@livewithmetric.com` vs `metricpropertymanagement.com`, in `tools/planner/runs/2026-10-06-cursor-oct16b-b1-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. No pick stopped `review:no_email` in `tools/ingest/runs/2026-10-16-cursor-oct16b-b1-review.json`, and every rendered row had an email in the frozen plan.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Argo Real Estate | pre-check unclear | property management services for your NYC condo or cooperative. | Luka decides |
| Partnership Property Management | listing category none | no listing of their own | Luka decides |
| The Sherman Agency | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Argo Real Estate: not a pure out. Pre-check verdict unclear, evidence "property management services for your NYC condo or cooperative," in `tools/finder/runs/2026-10-16-cursor-oct16b-precheck-identity.csv`. A live rental, 562 West End Avenue #12E, is in `tools/research/runs/2026-10-16-cursor-oct16b-b1-listings/responses/listings-01.json`.
- Partnership Property Management: borderline. Category none. The site is a community directory with no unit or floor-plan feed, in `listings-02.json` in that same listings run.
- The Sherman Agency: borderline. AppFolio showed no vacancies, the residential page's one listing is a condo for sale, and the homepage featured commercial leases, in `listings-05.json`.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 39 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-16-cursor-oct16b-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16b-b1-hooks/state.json`.

Answer: confirmed, no hits. 27 openers are listing lines. Of 12 stamped hooks, 7 end on a podcast invite and 4 on the mentorship lead-in; John Joyce's hook is the LinkedIn sales line (no-note, not an email). The 38 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-16-cursor-oct16b-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16b-b1-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.

### cursor-oct16b-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 37 rendered greetings in `tools/ingest/runs/2026-10-16-cursor-oct16b-b2-review.json` are full first names.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Daniel Rosenthal | rosevalleycapital.com | rosevalleymanagement.com | Luka decides |

Answer: confirmed, 1 hit. Daniel Rosenthal, `rosevalleycapital.com` vs `rosevalleymanagement.com`, in `tools/planner/runs/2026-10-06-cursor-oct16b-b2-final-plan.json`. Luka decides.

**3. Review rows without an email** (0 expected).

1 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, 1 hit, not rendered. Justin Wilson (`2edd00be-2512-414e-85cf-5d0ac9da0a37`, University Partners), stopped `review:no_email` in `tools/ingest/runs/2026-10-16-cursor-oct16b-b2-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| unitedpropertymgt.com | pre-check unclear |  | Luka decides |
| preferredmgt.com | pre-check unclear | This website is currently inactive. | Luka decides |
| Terrus Real Estate Group | listing category none | no listing of their own | Luka decides |
| Pivotal | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- unitedpropertymgt.com: not an out hit. Pre-check verdict unclear with empty evidence (the Attio name shares no word with the domain) in `tools/finder/runs/2026-10-16-cursor-oct16b-precheck-identity.csv`. A live rental, the Model E studio at Fontainebleau Milton Apartments, is in `tools/research/runs/2026-10-16-cursor-oct16b-b2-listings/responses/listings-01.json`.
- preferredmgt.com: borderline. Pre-check evidence is "This website is currently inactive," in the identity CSV. Not researched for listings.
- Terrus Real Estate Group: not a pure out. Category none because five residential addresses are marked No Vacancies; the commercial page has office, retail, industrial, and land, in `listings-02.json`. Mixed counts as In.
- Pivotal: borderline. Category none. The site describes consulting and operations for other owners and has no rental feed, in `listings-03.json`. Pre-check (in_icp) names student, multifamily, and military housing.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 37 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-16-cursor-oct16b-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16b-b2-hooks/state.json`.

Answer: confirmed, no hits. 29 openers are listing lines. Of 8 stamped hooks, 5 end on a podcast invite and 3 on the mentorship lead-in. Mark Moody's and Joel Altman's hooks were not stamped (judge holds). The 37 rendered emails each ask a question in the template body. Files: `tools/research/runs/2026-10-16-cursor-oct16b-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-16-cursor-oct16b-b2-hooks/state.json`.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits.
