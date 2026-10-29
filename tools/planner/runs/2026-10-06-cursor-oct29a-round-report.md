# Round cursor-oct29a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-29, plan today 2026-10-29. Batches: cursor-oct29a-b1.
Every number below is computed from the run files by round_report.py.

## Vendor health (before the round)

**RED FLAGS (2)**
- InboxKit: balance 1 credits is under the 429 floor (auto top-up off)
- Prospeo: renewal 2026-11-08 in 10 days (STARTER plan renews)

```
                                       — last 24h —                  |              — last 7 days —              
Vendor                    calls  finds  refus errors       $  |  calls  finds  refus errors       $  balance
Findymail                     0      0      0      0    0.00  |    520    209      0      0    3.47  8,474 credits
Prospeo                       0      0      0      0    0.00  |    314     11      0      0    0.18  1,664 credits (STARTER)
Anymailfinder                 0      0      0      0    0.00  |    307     15      0      0    0.30  19,613 credits
Icypeas                       0      0      0      0    0.00  |      0      0      0      0    0.00  no free balance read wired
Enrow                         0      0      0      0    0.00  |      0      0      0      0    0.00  900 credits
vulnv (Apify verifier)        0      0      0      0    0.00  |    320    308      0      0    3.21  –
Apify (LinkedIn pulls)        0      0      0      0    0.00  |    131    732      0      0    5.63  $88.52
Exa                           0      –      0      0    0.00  |    171      –      0      0    1.41  no balance API
OpenRouter                    –      –      0      0    0.00  |      –      –      0      0    0.07  $11.08
InboxKit (mailboxes)                                          |                                      1 credits, auto top-up off
```
- Plan day 2026-10-29: Email P 418; LinkedIn P 18.
- From `tools/planner/runs/2026-10-06-cursor-oct29a-preflight.json` (batch.py check, 2026-10-29T12:36:04Z).

## Hold these before approving

Hard rule-breakers (batch-runbook.md steps 6-7: listing gone or not theirs, listing past its pair's listing_days max, listing over 70 days, senior/nonprofit housing, person left the firm). Their email drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as push:review_rejected.

None found in the listing facts, the pre-check, the opener, email1 or judge holds.

Research flags (identify notes doubting someone still going out; not rejected, Luka decides):

None.

## Headline

6 personalised emails are in Luka's Attio review across 1 of 1 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 1 met, 4 missed, 2 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 8 |
| People found (finder) | 0 |
| People banked | n/a (no bank report tools/ingest/runs/*-cursor-oct29a-bank*.json) |
| Picks in the final plans | 10 |
| Email picks with a verified email | 10 |
| Personalised emails rendered for review | 6 |
| LinkedIn picks | 0 |
| Vendor spend | $0.00 (pre-check $0.0000, subagent Exa not logged included) |
| Subagent Exa (listing research, identify, opener checks) | not logged (exa_cli.py logging started 2026-10-14) |
| Round wall clock (prepare start to last batch in review) | 2 h 52 m |

### Bars by batch

| Bar | b1 |
|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed · 8 accounts (4 at 51-250, 4 at 11-50) |
| Target-role people banked ≥ 190 | n/a · not attributable per batch: no bank report tools/ingest/runs/*-cursor-oct29a-bank*.json |
| Picks in the final plan ≥ 48 | missed · 10 |
| Email picks with a verified email ≥ 38 | missed · 10 |
| Personalised emails rendered for review ≥ 20 | missed · 6; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.2 |
| sweep | done | 16.4 |
| pick | done | 7.7 |
| find | done | 0.0 |
| bank | done | 0.0 |
| hiring | done | 0.7 |
| commit | done | 0.1 |

Prepare: done, 1 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 3, 4 jobs.

### Hook x magnet (round)

Config: outreach copy oc-41109fc5f0 (fresh), 2 live hook(s).
H2 (hiring): Live, hiring.py ran this round.

Email 1 runs: cursor-oct29a-b1 `2026-10-29-cursor-oct29a-b1-email1` (10 people).

| Hook | Magnet | L4 | L3 | L2 | L1 | Total |
|---|---|---|---|---|---|---|
| H90 | 92 | 2 | 1 | 0 | 0 | 3 |
| H90 | 93 | 0 | 2 | 0 | 0 | 2 |
| H92 | 92 | 0 | 1 | 0 | 0 | 1 |

Held before review: 4 (email1:held_by_writer 4)

| Record | Campaign | Pair | Subject |
|---|---|---|---|
| 0a1550ea-203d-4827-840e-d66c206673ed | sales/Leasing/L3/Head/11-250/magnet | H90 TEST · Direct x 93 TEST · Direct Question + Video | cold email |
| 1a2bd34d-6eb1-4642-8506-a6c5160c6f26 | sales/Leasing/L3/Head/11-250/magnet | H90 TEST · Direct x 93 TEST · Direct Question + Video | cold email |
| 49be509d-2715-4016-83a1-8cf94784106d | sales/Leasing/L3/Head/11-250/magnet | H92 TEST · Direct Hiring leasing agents x 92 TEST · Direct Pitch + Video | leasing calls while you hire |
| 5cce5dea-b812-465d-a14e-b2c9c33f53fa | sales/Leasing/L4/C-suite/11-250/magnet | H90 TEST · Direct x 92 TEST · Direct Pitch + Video | cold email |
| 7722d939-db93-4749-a702-d395a4cad5b0 | sales/Leasing/L4/C-suite/11-250/magnet | H90 TEST · Direct x 93 TEST · Direct Question + Video | cold email |
| 92834f03-3f2c-40db-a125-b33282d1b9d2 | sales/Leasing/L4/C-suite/11-250/magnet | H90 TEST · Direct x 92 TEST · Direct Pitch + Video | cold email |
| bd19d851-9b90-4f5f-b939-4d1471dcbf66 | sales/Leasing/L3/Head/11-250/magnet | H90 TEST · Direct x 92 TEST · Direct Pitch + Video | cold email |
| d7e0beea-e784-4230-9caa-0a9aeafcee8a | sales/Leasing/L3/Head/11-250/magnet | H90 TEST · Direct x 92 TEST · Direct Pitch + Video | cold email |
| f4f34762-4691-463d-887b-e4d8a0e1e46e | sales/Leasing/L4/C-suite/11-250/magnet | H90 TEST · Direct x 92 TEST · Direct Pitch + Video | cold email |
| fe2e6acb-275e-4560-b4fb-7497d3a982a5 | sales/Leasing/L3/Head/11-250/magnet | H90 TEST · Direct x 93 TEST · Direct Question + Video | cold email |

Email 1 rules: 0 hits (check 7 = 0; 6 verified email(s), 4 held before review)


### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 1 |
| 2 · Listing, no days | 4 |
| 3 · No listing of their own | 2 |
| Not researched | 1 |

### Plan by campaign (round)

**Plan: 10 people across 7 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite podcast | 20% | 2 | 2 | 25% |
| C-suite mentorship | 20% | 1 | 1 | 12% |
| C-suite content | 10% | 1 | 1 | 12% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 content | 30% | 2 | 2 | 33% |
| L1 content | 30% | 2 | 2 | 29% |
| C-suite sales magnet | 50% | 4 | 4 | 50% |
| L3 sales magnet | 90% | 6 | 6 | 100% |
| L2 sales magnet | 70% | 4 | 4 | 67% |
| L1 sales magnet | 70% | 5 | 5 | 71% |

- 6 small-level rounding gaps (each batch below lists its own)

Funnel: 123 people in the bank for these accounts → 4 no_persona → 60 level_taken (benched for later batches) → 0 no_row_fits → 49 other stops → 10 picks → 10 with email.

Lane totals: sales 10, podcast 0, mentorship 0, content 0. Channel: Email 10, LinkedIn 0.

## cursor-oct29a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct29a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-29-cursor-oct29a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 8 accounts (4 at 51-250, 4 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: no bank report tools/ingest/runs/*-cursor-oct29a-bank*.json |
| Picks in the final plan ≥ 48 | missed | 10 |
| Email picks with a verified email ≥ 38 | missed | 10 |
| Personalised emails rendered for review ≥ 20 | missed | 6; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $0.00 (finder $0.00 · lookups $0.00 · presence $0.00 · hooks Exa $0.00) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Tom McCaffery | review:no_email1 | : no verified email 1 for this person |
| John Tugman | review:no_email1 | : no verified email 1 for this person |
| Sarah Borroto | review:no_email1 | : no verified email 1 for this person |
| Matt Evans | review:no_email1 | : no verified email 1 for this person |

Not holds: 0 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.4 |
| contact | done | 1.3 |
| hooks-write | done | 0.1 |
| hooks-judge | done | 0.1 |
| finish | done | 0.2 |

Waiting on judgment tasks between stages: prepare → contact 12.1, contact → hooks-write 9.1, hooks-write → hooks-judge 9.0, hooks-judge → finish 0.1.
Batch wall clock (first stage start to in review): 32 m.
Email lookups: 1 rounds, $0.00, 10 found. Listing research Exa calls from subagents: not logged (exa_cli.py logging started 2026-10-14).

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 1: Urban Sites |
| 2 · Listing, no days | 4: Caliber Living, Dasmen Residential, The Copley Group, Rockwell Management |
| 3 · No listing of their own | 2: Mccaffery, Rise Partners |
| Not researched | 1: Second Avenue |

### Plan by campaign

**Plan: 10 people across 7 accounts**

| Campaign | Target % | Allotted | Final | Final % of level |
|---|---|---|---|---|
| C-suite podcast | 20% | 2 | 2 | 25% |
| C-suite mentorship | 20% | 1 | 1 | 12% |
| C-suite content | 10% | 1 | 1 | 12% |
| L3 podcast | 10% | 0 | 0 | 0% |
| L2 content | 30% | 2 | 2 | 33% |
| L1 content | 30% | 2 | 2 | 29% |
| C-suite sales magnet | 50% | 4 | 4 | 50% |
| L3 sales magnet | 90% | 6 | 6 | 100% |
| L2 sales magnet | 70% | 4 | 4 | 67% |
| L1 sales magnet | 70% | 5 | 5 | 71% |

- C-suite: 8 people, 20% of them is 1.6, rounded to 2 on C-suite podcast
- C-suite: 8 people, 20% of them is 1.6, rounded to 1 on C-suite mentorship
- Head of leasing: 2 people, 10% of them is 0.2, rounded to 0 on L3 podcast
- Head of leasing: 2 people, 90% of them is 1.8, rounded to 2 on L3 sales magnet
- Head of operations: 4 people, 10% of them is 0.4, rounded to 0 on L3 podcast
- Head of operations: 4 people, 90% of them is 3.6, rounded to 4 on L3 sales magnet

Funnel: 123 people in the bank for these accounts → 4 no_persona → 60 level_taken (benched for later batches) → 0 no_row_fits → 49 other stops → 10 picks → 10 with email.

Lane totals: sales 10, podcast 0, mentorship 0, content 0. Channel: Email 10, LinkedIn 0.
Content picks (template copy, go out with the approval): 0.

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see "Hold these before approving" at the top.

### cursor-oct29a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed, no hits. The 6 rendered greetings in `tools/ingest/runs/2026-10-29-cursor-oct29a-b1-review.json` are full first names: Norman Levenson, Greg Olson, Dezerin Grayer, Benjamin Levenson, Rob Hekler, Boruch Grossberger. Follow-ups use the same first names.

**2. Email domain differs from the account domain.** Luka decides.

Code found none in the frozen plan.

Answer: confirmed, no hits. All 10 frozen emails in `tools/planner/runs/2026-10-06-cursor-oct29a-b1-final-plan.json` use the account domain: mccafferyinc.com, thecopleygroup.com, urbansites.com, risepartners.net, caliberliving.com, rockwellmgmt.com, dasmenresidential.com.

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed, no hits. `tools/ingest/runs/2026-10-29-cursor-oct29a-b1-review.json` has no `review:no_email` stop. The 4 stops are `review:no_email1` (no verified email 1), listed under Holds. Rendered rows whose frozen pick had no email: none.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In; pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, nonprofit housing and senior living are Out.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Mccaffery | listing category none | no listing of their own | Luka decides |
| Rise Partners | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides (icp_status not changed):
- Mccaffery: listing category none. `tools/research/runs/2026-10-29-cursor-oct29a-b1-listings/responses/listings-01.json` says the property-leasing portfolio has no residential rental feed in McCaffery's name (Encore managed by Laurel, F1RST by JBG Smith, Twelve01West office).
- Rise Partners: listing category none. Same file: commercial real estate firm, featured listings page had no listing cards, no residential rental feed.

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

| Rule | Text | In |
|---|---|---|
| "saw" | est, this is a cold email. I saw Dasmen is hiring a leasing | Boruch Grossberger |

Read the 0 stamped openers and hooks for the last two rules: no stamp files.

Answer: confirmed. One hit: Boruch Grossberger, "I saw Dasmen is hiring a leasing consultant on LinkedIn." in email 1. That sentence is the H92 sheet example ("I saw Pure is hiring a leasing agent.") with his facts filled in. File: `tools/ingest/runs/2026-10-29-cursor-oct29a-b1-review.json`. No em or en dash in the 6 rendered emails. No other "came across / saw / noticed". No stamp files. Each email 1 ends on an ask.

**6. Full company names.** Never a company's full name in any email (Luka 10-12: "leasing at Atrium", not "Atrium Management Company").

Code found no full company name in the rendered emails or the stamped lines (tools/ingest/reply_text.has_full_company_name).

Answer: confirmed, no hits. The rendered emails use Copley, Urban Sites, Caliber Living, and Dasmen. File: `tools/ingest/runs/2026-10-29-cursor-oct29a-b1-review.json`.
