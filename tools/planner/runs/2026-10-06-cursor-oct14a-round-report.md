# Round cursor-oct14a: Cursor round v3 (Grok 4.7)

System: **Cursor round v3 (Grok 4.7)**, for the comparison with the Claude Code system. Plan date 2026-10-06, today 2026-10-14, plan today 2026-10-14. Batches: cursor-oct14a-b1, cursor-oct14a-b2, cursor-oct14a-b3, cursor-oct14a-b4. LinkedIn batch: cursor-oct14a-b1.
Every number below is computed from the run files by round_report.py.

## Headline

102 personalised emails are in Luka's Attio review across 4 of 4 batches, each with an email address (the render stops review:no_email first). Holds and their reasons are listed per batch below.

Bars: 13 met, 8 missed, 7 n/a.

## Round totals

| Measure | Result |
|---|---|
| Accounts | 98 |
| People found (finder) | 656 |
| People banked | n/a (people CSV missing for birgorealty.com, naiemoryhill.com) |
| Picks in the final plans | 172 |
| Email picks with a verified email | 157 |
| Personalised emails rendered for review | 102 |
| LinkedIn picks | 10 |
| Vendor spend | $12.96 (pre-check $0.0246 included) |
| Round wall clock (prepare start to last batch in review) | 2 h 34 m |

### Bars by batch

| Bar | b1 | b2 | b3 | b4 |
|---|---|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | met · 25 (12 at 51-250, 13 at 11-50) | missed · 23 accounts (10 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a · not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 176 | n/a · not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 164 | n/a · not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 150 | n/a · not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 166 |
| Picks in the final plan ≥ 48 | missed · 40 | missed · 45 | missed · 45 | missed · 42 |
| Email picks with a verified email ≥ 38 | missed · 30 | met · 45 | met · 45 | missed · 37 |
| Personalised emails rendered for review ≥ 20 | missed · 19; 0 stopped review:no_email | met · 29; 0 stopped review:no_email | met · 28; 0 stopped review:no_email | met · 26; 4 stopped review:no_email |
| Vendor spend ≤ $4.50 | met · $3.22 (finder $2.37 · lookups $0.48 · presence $0.15 · hooks Exa $0.21) | met · $3.26 (finder $2.46 · lookups $0.61 · presence $0.00 · hooks Exa $0.18) | met · $3.14 (finder $2.31 · lookups $0.67 · presence $0.00 · hooks Exa $0.15) | met · $3.32 (finder $2.45 · lookups $0.70 · presence $0.00 · hooks Exa $0.17) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met · 10 | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) | n/a · not the LinkedIn batch (0) |

### Prepare (shared steps, once for the round)

| Step | Status | Minutes |
|---|---|---|
| check | done | 0.1 |
| sweep | done | 1.1 |
| pick | done | 11.8 |
| find | done | 13.7 |
| bank | done | 14.8 |
| commit | done | 0.0 |

Prepare: done, 41 m.

### Failures, retries, waves

Failed batches: none.
Prompts re-issued: 0. Gave up (picks held): none.
Subagent waves: 7, 29 jobs.

### Listing groups (round)

| Group | Accounts |
|---|---|
| 1 · Listing with days | 12 |
| 2 · Listing, no days | 51 |
| 3 · No listing of their own (goes to content) | 25 |
| Not researched | 10 |

### Plan by campaign (round)

| Level | Lane | Use case | People |
|---|---|---|---|
| L4 | sales | slow-listing | 19 |
| L4 | podcast | guest-invite | 14 |
| L4 | mentorship | advice | 12 |
| L4 | content | advice | 19 |
| L3 | sales | slow-listing | 22 |
| L3 | podcast | guest-invite | 16 |
| L2 | sales | slow-listing | 7 |
| L2 | content | advice | 8 |
| L1 | sales | intro | 24 |
| L1 | content | advice | 21 |
| L4 | sales (LinkedIn) | sales | 3 |
| L4 | podcast (LinkedIn) | podcast | 3 |
| L4 | mentorship (LinkedIn) | mentorship | 2 |
| L3 | sales (LinkedIn) | sales | 2 |

Lane totals: sales 77, podcast 33, mentorship 14, content 48. Channel: Email 162, LinkedIn 10.

## cursor-oct14a-b1

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct14a-b1-final-plan.json` · review report `tools/ingest/runs/2026-10-14-cursor-oct14a-b1-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 176 |
| Picks in the final plan ≥ 48 | missed | 40 |
| Email picks with a verified email ≥ 38 | missed | 30 |
| Personalised emails rendered for review ≥ 20 | missed | 19; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $3.22 (finder $2.37 · lookups $0.48 · presence $0.15 · hooks Exa $0.21) |
| LinkedIn picks 4-12 (LinkedIn batch only) | met | 10 |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Phee-Atlas Langley | review:missing_variable | outreach_hook |
| John DiMarco | review:missing_variable | outreach_hook |
| Tom Maregni | review:missing_variable | outreach_hook |
| Cr K | judge:hold | Identity does not hold. The LinkedIn is an Australia profile named CR K that claims Owner at CLK since 1976, after an executive assistant role. CLK's leadership page lists Craig Koenigsberg as founder and CEO in Woodbury, and CR K is not on it. |
| John DiMarco | judge:hold | Identity does not hold. Baldwin still lists John L. DiMarco Sr. as CEO at john@dimarcogroup.com, but this pick's LinkedIn is Joel DiMarco and the verified email jdimarco@ is not john@, jld2@, or joel@. A June 2025 Rochester Business Journal profile says the companies are now led by John II and Joel. |
| James B | identify:no_match |  |
| Tom Maregni | openers:held_by_writer | listing is not his book: he is Vice President of Commercial Leasing, and House A at Catherine's Landing is a residential house, so the listing in the subject line is not his |
| Ozzy Properties | accounts:nobody_found | people_found_at 2026-10-13 |

Not holds: 8 content picks (template copy, go out with the approval), 10 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.4 |
| contact | done | 30.6 |
| contact2 | done | 1.8 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.0 |
| finish | done | 0.8 |

Waiting on judgment tasks between stages: prepare → contact 20.1, contact → contact2 17.6, contact2 → hooks-write 9.4, hooks-write → hooks-judge 11.3, hooks-judge → finish 11.2.
Batch wall clock (first stage start to in review): 1 h 43 m.
Email lookups: 6 rounds, $0.48, 30 found. Listing research Exa calls from subagents are not in any run report.

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 5: Bartlein & Company, T.r. Lawing Realty, American Heritage Property Management, Sacramento Delta Property Management, Countryside Property Management |
| 2 · Listing, no days | 15: Clk Properties, Blvd Residential, Palladium Real Estate Services, Baldwin Real Estate, John Flatley Company, Madison Apartment Group, Reside Living, Fdi Management Group, Capano Management, Redpeak, First Montgomery Group, Excelsior Communities, Collegetown Properties, Bridge Homes, My Niche Apartments |
| 3 · No listing of their own (goes to content) | 3: Schottenstein Property Group, The Hakimian Organization, Accredited Property Management (apm) |
| Not researched | 2: Ozzy Properties, Birgo Realty |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|
| L4 | sales | slow-listing | 2 |
| L4 | podcast | guest-invite | 2 |
| L4 | mentorship | advice | 1 |
| L4 | content | advice | 3 |
| L3 | sales | slow-listing | 5 |
| L3 | podcast | guest-invite | 1 |
| L2 | sales | slow-listing | 3 |
| L2 | content | advice | 2 |
| L1 | sales | intro | 8 |
| L1 | content | advice | 3 |
| L4 | sales (LinkedIn) | sales | 3 |
| L4 | podcast (LinkedIn) | podcast | 3 |
| L4 | mentorship (LinkedIn) | mentorship | 2 |
| L3 | sales (LinkedIn) | sales | 2 |

Lane totals: sales 23, podcast 6, mentorship 3, content 8. Channel: Email 30, LinkedIn 10.

## cursor-oct14a-b2

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct14a-b2-final-plan.json` · review report `tools/ingest/runs/2026-10-14-cursor-oct14a-b2-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 164 |
| Picks in the final plan ≥ 48 | missed | 45 |
| Email picks with a verified email ≥ 38 | met | 45 |
| Personalised emails rendered for review ≥ 20 | met | 29; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $3.26 (finder $2.46 · lookups $0.61 · presence $0.00 · hooks Exa $0.18) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Dave Sweyer | review:missing_variable | outreach_hook |
| Dennis Sheehan | review:missing_variable | outreach_hook |
| Judi McKinney | review:missing_variable | outreach_hook |
| Joshua Zaremba | review:missing_variable | outreach_hook |
| Dave Sweyer | judge:hold | gone from the company: WilmingtonBiz on 2025-12-17 calls Dave Sweyer former owner of Community Association Management Services and founder of Vantaca, and names Ben Currin as that software company's CEO; Sweyer Property Management named Brad Johnson CEO in August 2022, and the current SPM about page |
| Dennis Sheehan | identify:no_match |  |
| Judi McKinney | identify:collision |  |
| Joshua Zaremba | identify:no_match |  |

Not holds: 12 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.6 |
| contact | done | 21.9 |
| contact2 | done | 1.9 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.0 |
| finish | done | 0.8 |

Waiting on judgment tasks between stages: prepare → contact 19.9, contact → contact2 8.0, contact2 → hooks-write 16.4, hooks-write → hooks-judge 11.2, hooks-judge → finish 11.3.
Batch wall clock (first stage start to in review): 1 h 32 m.
Email lookups: 5 rounds, $0.61, 45 found. Listing research Exa calls from subagents are not in any run report.

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 2: Spm Residential Services, Rl Property Management |
| 2 · Listing, no days | 15: Axis-Residential, Prime Companies, College Town Communities, Mckinney Properties, Mandel Group, Zaremba Management Company, Comstock Companies, Beanstalk Real Estate Solutions, Bronstein Properties, Rainier Properties Atx, Lakeview Associates, Tandem, Summit Properties, Kenmore Development, Investek Management Services |
| 3 · No listing of their own (goes to content) | 6: The Bernstein Companies, The Lovett Group, Lemle & Wolff Companies, Prescott Group, Tessier Group, Hh Red Stone Properties |
| Not researched | 2: Nai Emory Hill, Sheehan Property Management |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|
| L4 | sales | slow-listing | 6 |
| L4 | podcast | guest-invite | 4 |
| L4 | mentorship | advice | 3 |
| L4 | content | advice | 5 |
| L3 | sales | slow-listing | 7 |
| L3 | podcast | guest-invite | 5 |
| L2 | sales | slow-listing | 2 |
| L2 | content | advice | 2 |
| L1 | sales | intro | 6 |
| L1 | content | advice | 5 |

Lane totals: sales 21, podcast 9, mentorship 3, content 12. Channel: Email 45, LinkedIn 0.

## cursor-oct14a-b3

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct14a-b3-final-plan.json` · review report `tools/ingest/runs/2026-10-14-cursor-oct14a-b3-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | met | 25 (12 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 150 |
| Picks in the final plan ≥ 48 | missed | 45 |
| Email picks with a verified email ≥ 38 | met | 45 |
| Personalised emails rendered for review ≥ 20 | met | 28; 0 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $3.14 (finder $2.31 · lookups $0.67 · presence $0.00 · hooks Exa $0.15) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Sidney Noblitt | review:missing_variable | outreach_hook |

Not holds: 16 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.2 |
| contact | done | 23.9 |
| contact2 | done | 1.6 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.0 |
| finish | done | 0.6 |

Waiting on judgment tasks between stages: prepare → contact 20.3, contact → contact2 24.2, contact2 → hooks-write 9.6, hooks-write → hooks-judge 11.3, hooks-judge → finish 11.2.
Batch wall clock (first stage start to in review): 1 h 43 m.
Email lookups: 5 rounds, $0.67, 45 found. Listing research Exa calls from subagents are not in any run report.

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 3: Marcus Realty, Central Florida Property Management, Reedy Property Group |
| 2 · Listing, no days | 10: Triple Crown, Fci Residential, Jcmliving, Ardent Communities, Foshee Residential Management Company, The Rosenblum Companies, Calibrate Property Management, Sympatico Real Estate, Canvas Property Group, Watchtower Property |
| 3 · No listing of their own (goes to content) | 8: Gbt Realty, The Schochet Companies, American Assets Trust, Rpm Group, Quadrangle Development, Whitney Management, Michael Development, Specialized Real Estate Group |
| Not researched | 4: Dreyfuss Management, Eyde Development, T&h Investment Properties, Sunstates Management |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|
| L4 | sales | slow-listing | 5 |
| L4 | podcast | guest-invite | 4 |
| L4 | mentorship | advice | 4 |
| L4 | content | advice | 6 |
| L3 | sales | slow-listing | 5 |
| L3 | podcast | guest-invite | 4 |
| L2 | sales | slow-listing | 2 |
| L2 | content | advice | 2 |
| L1 | sales | intro | 5 |
| L1 | content | advice | 8 |

Lane totals: sales 17, podcast 8, mentorship 4, content 16. Channel: Email 45, LinkedIn 0.

## cursor-oct14a-b4

Frozen plan `tools/planner/runs/2026-10-06-cursor-oct14a-b4-final-plan.json` · review report `tools/ingest/runs/2026-10-14-cursor-oct14a-b4-review.json`.

| Bar | Result | Number |
|---|---|---|
| Accounts: 25 = 12 at 51-250 + 13 at 11-50 | missed | 23 accounts (10 at 51-250, 13 at 11-50) |
| Target-role people banked ≥ 190 | n/a | not attributable per batch: people CSV missing for birgorealty.com, naiemoryhill.com; finder found 166 |
| Picks in the final plan ≥ 48 | missed | 42 |
| Email picks with a verified email ≥ 38 | missed | 37 |
| Personalised emails rendered for review ≥ 20 | met | 26; 4 stopped review:no_email |
| Vendor spend ≤ $4.50 | met | $3.32 (finder $2.45 · lookups $0.70 · presence $0.00 · hooks Exa $0.17) |
| LinkedIn picks 4-12 (LinkedIn batch only) | n/a | not the LinkedIn batch (0) |

### Holds

| Who | Reason | Detail |
|---|---|---|
| Dick Hovde | review:no_email | b4f9daea-ba27-4411-ab90-b432291a1970 |
| JaLynn Moreland | review:no_email | 0556f053-e412-41bc-b655-b36bb7edf9a8 |
| Candice Welsh | review:no_email | c1222561-754c-4c81-a807-f558cab1953f |
| William Kargman | review:no_email | cdcd606c-3563-40a6-8473-e3fe6c0e5a87 |

Not holds: 12 content picks (template copy, go out with the approval), 0 LinkedIn picks (to the engine).

### Minutes

| Stage | Status | Minutes |
|---|---|---|
| prepare | done | 0.8 |
| contact | done | 38.9 |
| contact2 | done | 1.8 |
| hooks-write | done | 0.0 |
| hooks-judge | done | 0.0 |
| finish | done | 0.6 |

Waiting on judgment tasks between stages: prepare → contact 19.7, contact → contact2 20.4, contact2 → hooks-write 9.5, hooks-write → hooks-judge 11.2, hooks-judge → finish 9.8.
Batch wall clock (first stage start to in review): 1 h 53 m.
Email lookups: 6 rounds, $0.70, 38 found. Listing research Exa calls from subagents are not in any run report.

### Group | Accounts

| Group | Accounts |
|---|---|
| 1 · Listing with days | 2: Wilbur Properties, Rentals America |
| 2 · Listing, no days | 11: Ogden Cap Properties, Indus Communities, Stonehenge Advisors, Crawford Hoying, Nexus Real Estate, Landmark Realty, First Realty Management, Watts Group, Berg Management Company, Waukesha, Wi, Coro Realty, Hovde Properties |
| 3 · No listing of their own (goes to content) | 8: Davidson Property Management, Cullinan Properties, Rivercrest Realty Investors, Shannon Property Management, Mecca, Appleton, Multiversity Housing Partners, United Residential Properties |
| Not researched | 2: Jmsred, Real Estate Opportunity |

### Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|
| L4 | sales | slow-listing | 6 |
| L4 | podcast | guest-invite | 4 |
| L4 | mentorship | advice | 4 |
| L4 | content | advice | 5 |
| L3 | sales | slow-listing | 5 |
| L3 | podcast | guest-invite | 6 |
| L2 | content | advice | 2 |
| L1 | sales | intro | 5 |
| L1 | content | advice | 5 |

Lane totals: sales 16, podcast 10, mentorship 4, content 12. Channel: Email 42, LinkedIn 0.

## Output checks (agent fills this in)

For each batch, confirm every item from the files named and fill in its Answer line. List every hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, a run file or icp_status yourself.

### cursor-oct14a-b1

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed. No hits. No plan first name is one letter or an initial, and no rendered greeting is either. Checked `tools/planner/runs/2026-10-06-cursor-oct14a-b1-final-plan.json` and `tools/ingest/runs/2026-10-14-cursor-oct14a-b1-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Taylor Maddox | capanoinc.com | capanomanagement.com | Luka decides |
| Zane Mead | dimarcogroup.com | baldwinrealestatecorp.com | Luka decides |
| John DiMarco | dimarcogroup.com | baldwinrealestatecorp.com | Luka decides |
| Celeste Cheeks | clkmm.com | clk-properties.com | Luka decides |
| Alejandro White | sacdelta.net | sacdelt.com | Luka decides |
| Alex Demars | maglp.com | madisonapartmentgroup.com | Luka decides |

Answer: confirmed. Hits, Luka decides, all in `tools/planner/runs/2026-10-06-cursor-oct14a-b1-final-plan.json`:
- Taylor Maddox, capanoinc.com vs capanomanagement.com
- Zane Mead, dimarcogroup.com vs baldwinrealestatecorp.com
- John DiMarco, dimarcogroup.com vs baldwinrealestatecorp.com
- Celeste Cheeks, clkmm.com vs clk-properties.com
- Alejandro White, sacdelta.net vs sacdelt.com
- Alex Demars, maglp.com vs madisonapartmentgroup.com

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. No hits. 0 stopped `review:no_email`. None of the 19 rendered rows had an empty email on the frozen pick. `tools/ingest/runs/2026-10-14-cursor-oct14a-b1-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Schottenstein Property Group | listing category none | no listing of their own | Luka decides |
| The Hakimian Organization | listing category none | no listing of their own | Luka decides |
| Accredited Property Management (apm) | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides. Listing category none in `tools/research/runs/2026-10-13-cursor-oct14a-b1-listings-facts.json`:
- Schottenstein Property Group
- The Hakimian Organization
- Accredited Property Management (apm)

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 27 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-14-cursor-oct14a-b1-openers-openers-stamp.json`, `tools/research/runs/2026-10-14-cursor-oct14a-b1-hooks/state.json`.

Answer: confirmed. No hits. Read the 27 stamped lines in `tools/research/runs/2026-10-14-cursor-oct14a-b1-openers-openers-stamp.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b1-hooks/state.json`. None explain their business to them. Every rendered email in `tools/ingest/runs/2026-10-14-cursor-oct14a-b1-review.json` ends on a question.

### cursor-oct14a-b2

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed. No hits. No plan first name is one letter or an initial, and no rendered greeting is either. Checked `tools/planner/runs/2026-10-06-cursor-oct14a-b2-final-plan.json` and `tools/ingest/runs/2026-10-14-cursor-oct14a-b2-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Dave Sweyer | sweyerrentals.com | wilmingtonforrent.com | Luka decides |
| Josh Feinberg | theprimecompanies.com | primecompanies.com | Luka decides |
| Katie Handwerker | zaremba.net | zarembamanagement.com | Luka decides |
| Mary Hull | theprimecompanies.com | primecompanies.com | Luka decides |
| Eric Griffin | nmrk.com | comstock.com | Luka decides |
| Ken Raymond | theprimecompanies.com | primecompanies.com | Luka decides |
| Jori O'Neal | dyckoneal.com | prescottgroup.com | Luka decides |
| Anne Wielgopolski | investek.net | investekmanagement.com | Luka decides |
| Tavia Kelley | sweyerrentals.com | wilmingtonforrent.com | Luka decides |
| Joshua Zaremba | zaremba.net | zarembamanagement.com | Luka decides |
| Stephanie Halloran | zaremba.net | zarembamanagement.com | Luka decides |

Answer: confirmed. Hits, Luka decides, all in `tools/planner/runs/2026-10-06-cursor-oct14a-b2-final-plan.json`:
- Dave Sweyer, sweyerrentals.com vs wilmingtonforrent.com
- Josh Feinberg, theprimecompanies.com vs primecompanies.com
- Katie Handwerker, zaremba.net vs zarembamanagement.com
- Mary Hull, theprimecompanies.com vs primecompanies.com
- Eric Griffin, nmrk.com vs comstock.com
- Ken Raymond, theprimecompanies.com vs primecompanies.com
- Jori O'Neal, dyckoneal.com vs prescottgroup.com
- Anne Wielgopolski, investek.net vs investekmanagement.com
- Tavia Kelley, sweyerrentals.com vs wilmingtonforrent.com
- Joshua Zaremba, zaremba.net vs zarembamanagement.com
- Stephanie Halloran, zaremba.net vs zarembamanagement.com

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. No hits. 0 stopped `review:no_email`. None of the 29 rendered rows had an empty email on the frozen pick. `tools/ingest/runs/2026-10-14-cursor-oct14a-b2-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Comstock Companies | pre-check unclear | investing in designing, developing, acquiring, owning, and operating virtually every type of real estate asset | Luka decides |
| Prescott Group | pre-check unclear | construction and property management | Luka decides |
| The Bernstein Companies | listing category none | no listing of their own | Luka decides |
| The Lovett Group | listing category none | no listing of their own | Luka decides |
| Lemle & Wolff Companies | listing category none | no listing of their own | Luka decides |
| Prescott Group | listing category none | no listing of their own | Luka decides |
| Tessier Group | listing category none | no listing of their own | Luka decides |
| Hh Red Stone Properties | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides.
Pre-check unclear in `tools/finder/runs/2026-10-13-cursor-oct14a-precheck-identity.csv`:
- Comstock Companies, "investing in designing, developing, acquiring, owning, and operating virtually every type of real estate asset"
- Prescott Group, "construction and property management"
Listing category none in `tools/research/runs/2026-10-13-cursor-oct14a-b2-listings-facts.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b2-listings2-facts.json`:
- The Bernstein Companies
- The Lovett Group
- Lemle & Wolff Companies
- Prescott Group
- Tessier Group
- Hh Red Stone Properties

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 29 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-14-cursor-oct14a-b2-openers-openers-stamp.json`, `tools/research/runs/2026-10-14-cursor-oct14a-b2-hooks/state.json`.

Answer: confirmed. No hits. Read the 29 stamped lines in `tools/research/runs/2026-10-14-cursor-oct14a-b2-openers-openers-stamp.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b2-hooks/state.json`. None explain their business to them. Every rendered email in `tools/ingest/runs/2026-10-14-cursor-oct14a-b2-review.json` ends on a question.

### cursor-oct14a-b3

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed. No hits. No plan first name is one letter or an initial, and no rendered greeting is either. Checked `tools/planner/runs/2026-10-06-cursor-oct14a-b3-final-plan.json` and `tools/ingest/runs/2026-10-14-cursor-oct14a-b3-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Amber Pierson | ardentpm.com | ardentcommunities.com | Luka decides |
| Sarah Beth Holloway | reedypg.com | reedypropertygroup.com | Luka decides |
| Thomas Morrison | costargroup.com | sympaticorealestate.com | Luka decides |
| Christopher Gladstone | quad1.com | quadrangledevelopment.com | Luka decides |
| Jeff French | ardentpm.com | ardentcommunities.com | Luka decides |
| Amy LeFaivre-Dolan | quad1.com | quadrangledevelopment.com | Luka decides |
| Alden Ducazau | quad1.com | quadrangledevelopment.com | Luka decides |
| Olivia Tucker | reedypg.com | reedypropertygroup.com | Luka decides |
| Sidney Noblitt | ardentpm.com | ardentcommunities.com | Luka decides |

Answer: confirmed. Hits, Luka decides, all in `tools/planner/runs/2026-10-06-cursor-oct14a-b3-final-plan.json`:
- Amber Pierson, ardentpm.com vs ardentcommunities.com
- Sarah Beth Holloway, reedypg.com vs reedypropertygroup.com
- Thomas Morrison, costargroup.com vs sympaticorealestate.com
- Christopher Gladstone, quad1.com vs quadrangledevelopment.com
- Jeff French, ardentpm.com vs ardentcommunities.com
- Amy LeFaivre-Dolan, quad1.com vs quadrangledevelopment.com
- Alden Ducazau, quad1.com vs quadrangledevelopment.com
- Olivia Tucker, reedypg.com vs reedypropertygroup.com
- Sidney Noblitt, ardentpm.com vs ardentcommunities.com

**3. Review rows without an email** (0 expected).

0 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. No hits. 0 stopped `review:no_email`. None of the 28 rendered rows had an empty email on the frozen pick. `tools/ingest/runs/2026-10-14-cursor-oct14a-b3-review.json`.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Gbt Realty | pre-check unclear | GBT Realty is a Nashville-based institutional real estate platform delivering disciplined development and investment management since 1987. | Luka decides |
| Gbt Realty | listing category none | no listing of their own | Luka decides |
| The Schochet Companies | listing category none | no listing of their own | Luka decides |
| American Assets Trust | listing category none | no listing of their own | Luka decides |
| Rpm Group | listing category none | no listing of their own | Luka decides |
| Quadrangle Development | listing category none | no listing of their own | Luka decides |
| Whitney Management | listing category none | no listing of their own | Luka decides |
| Michael Development | listing category none | no listing of their own | Luka decides |
| Specialized Real Estate Group | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides.
Pre-check unclear in `tools/finder/runs/2026-10-13-cursor-oct14a-precheck-identity.csv`:
- Gbt Realty, "GBT Realty is a Nashville-based institutional real estate platform delivering disciplined development and investment management since 1987."
Listing category none in `tools/research/runs/2026-10-13-cursor-oct14a-b3-listings-facts.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b3-listings2-facts.json`:
- Gbt Realty
- The Schochet Companies
- American Assets Trust
- Rpm Group
- Quadrangle Development
- Whitney Management
- Michael Development
- Specialized Real Estate Group

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 28 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-14-cursor-oct14a-b3-openers-openers-stamp.json`, `tools/research/runs/2026-10-14-cursor-oct14a-b3-hooks/state.json`.

Answer: confirmed. No hits. Read the 28 stamped lines in `tools/research/runs/2026-10-14-cursor-oct14a-b3-openers-openers-stamp.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b3-hooks/state.json`. None explain their business to them. Every rendered email in `tools/ingest/runs/2026-10-14-cursor-oct14a-b3-review.json` ends on a question.

### cursor-oct14a-b4

**1. Greeting names.** No greeting may be one letter or an initial.

Code found no candidate in the plan names or the rendered greetings.

Answer: confirmed. No hits. No plan first name is one letter or an initial, and no rendered greeting is either. Checked `tools/planner/runs/2026-10-06-cursor-oct14a-b4-final-plan.json` and `tools/ingest/runs/2026-10-14-cursor-oct14a-b4-review.json`.

**2. Email domain differs from the account domain.** Luka decides.

| Person | Email domain | Account domain |  |
|---|---|---|---|
| Gregory Shannon | shannonmgt.com | shannonpropertymanagement.com | Luka decides |
| Mike Tchang | cullprop.com | cullinanproperties.com | Luka decides |
| Leonardo Sanchez | shannonmgt.com | shannonpropertymanagement.com | Luka decides |
| Abigail Black Elbaum | ogdencap.com | ogdencapproperties.com | Luka decides |
| Galia Wild | ogdencap.com | ogdencapproperties.com | Luka decides |
| Johana Cruz | indusmgmt.com | induscommunities.com | Luka decides |
| Michael Publicover | reopohio.com | realestateop.com | Luka decides |
| Michael Owens | cullprop.com | cullinanproperties.com | Luka decides |
| Shannon Walton | unitedrp.com | unitedresidentialproperties.com | Luka decides |
| Samantha Reyes | shannonmgt.com | shannonpropertymanagement.com | Luka decides |
| Eric Okleshen | cullprop.com | cullinanproperties.com | Luka decides |
| Patty Puma | ogdencap.com | ogdencapproperties.com | Luka decides |
| Matthew LeBlanc | indusmgmt.com | induscommunities.com | Luka decides |
| Pete Yuan | indusmgmt.com | induscommunities.com | Luka decides |

Answer: confirmed. Hits, Luka decides, all in `tools/planner/runs/2026-10-06-cursor-oct14a-b4-final-plan.json`:
- Gregory Shannon, shannonmgt.com vs shannonpropertymanagement.com
- Mike Tchang, cullprop.com vs cullinanproperties.com
- Leonardo Sanchez, shannonmgt.com vs shannonpropertymanagement.com
- Abigail Black Elbaum, ogdencap.com vs ogdencapproperties.com
- Galia Wild, ogdencap.com vs ogdencapproperties.com
- Johana Cruz, indusmgmt.com vs induscommunities.com
- Michael Publicover, reopohio.com vs realestateop.com
- Michael Owens, cullprop.com vs cullinanproperties.com
- Shannon Walton, unitedrp.com vs unitedresidentialproperties.com
- Samantha Reyes, shannonmgt.com vs shannonpropertymanagement.com
- Eric Okleshen, cullprop.com vs cullinanproperties.com
- Patty Puma, ogdencap.com vs ogdencapproperties.com
- Matthew LeBlanc, indusmgmt.com vs induscommunities.com
- Pete Yuan, indusmgmt.com vs induscommunities.com

**3. Review rows without an email** (0 expected).

4 picks stopped review:no_email and were not rendered. Rendered rows whose frozen pick had no email: none (expected only when the last lookup round found the email after the freeze).

Answer: confirmed. Hits are the 4 unrendered stops, not rendered rows. `tools/ingest/runs/2026-10-14-cursor-oct14a-b4-review.json` stopped `review:no_email` for Dick Hovde, JaLynn Moreland, Candice Welsh, and William Kargman (empty email on the frozen pick in `tools/planner/runs/2026-10-06-cursor-oct14a-b4-final-plan.json`). None of the 26 rendered rows had an empty email.

**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed commercial and residential counts as In.

| Account / person | Signal | Evidence |  |
|---|---|---|---|
| Cullinan Properties | pre-check unclear | currently developed, leased, and managed | Luka decides |
| Watts Group | pre-check unclear |  | Luka decides |
| Davidson Property Management | listing category none | no listing of their own | Luka decides |
| Cullinan Properties | listing category none | no listing of their own | Luka decides |
| Rivercrest Realty Investors | listing category none | no listing of their own | Luka decides |
| Shannon Property Management | listing category none | no listing of their own | Luka decides |
| Mecca | listing category none | no listing of their own | Luka decides |
| Appleton | listing category none | no listing of their own | Luka decides |
| Multiversity Housing Partners | listing category none | no listing of their own | Luka decides |
| United Residential Properties | listing category none | no listing of their own | Luka decides |

Answer: confirmed. Hits, Luka decides.
Pre-check unclear in `tools/finder/runs/2026-10-13-cursor-oct14a-precheck-identity.csv`:
- Cullinan Properties, "currently developed, leased, and managed"
- Watts Group, evidence cell is blank in that file
Listing category none in `tools/research/runs/2026-10-13-cursor-oct14a-b4-listings-facts.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b4-listings2-facts.json`:
- Davidson Property Management
- Cullinan Properties
- Rivercrest Realty Investors
- Shannon Property Management
- Mecca
- Appleton
- Multiversity Housing Partners
- United Residential Properties

**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business to them, a clear ask where the template requires one.

Code found no dash or banned phrase in the rendered emails or the stamped lines.

Read the 26 stamped openers and hooks for the last two rules: `tools/research/runs/2026-10-14-cursor-oct14a-b4-openers-openers-stamp.json`, `tools/research/runs/2026-10-14-cursor-oct14a-b4-hooks/state.json`.

Answer: confirmed. No hits. Read the 26 stamped lines in `tools/research/runs/2026-10-14-cursor-oct14a-b4-openers-openers-stamp.json` and `tools/research/runs/2026-10-14-cursor-oct14a-b4-hooks/state.json`. None explain their business to them. Every rendered email in `tools/ingest/runs/2026-10-14-cursor-oct14a-b4-review.json` ends on a question.
