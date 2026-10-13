# cursor-oct13-b1 report

Plan date 2026-10-06. Run date 2026-10-13. Cohort `tools/planner/runs/2026-10-06-cursor-oct13-b1-cohort.txt`. Frozen plan `tools/planner/runs/2026-10-06-cursor-oct13-b1-final-plan.json`.

## 1. Headline

16 personalised emails are in Luka's Attio review. All 16 have a verified email.

Holds:

| Who | Reason |
|---|---|
| Eagle Rock Properties (`eaglerockproperties.com`, 51–250) | `accounts:nobody_found`. Finder people 0. `people_found` 0. No pick. |
| Manhattan Skyline Management (`manhattanskyline.com`, 51–250) | `accounts:nobody_found`. Finder people 0. `people_found` 0. No pick. |
| DLR Properties (`dlrproperties.net`, 11–50) | `accounts:nobody_found`. Finder people 0. `people_found` 0. No pick. |
| Mangold Property Management (`mangoldproperties.com`, 11–50) | `accounts:nobody_found`. Finder people 0. `people_found` 0. No pick. |
| Mike Zakhem, Jason Kono, Joel Kestenbaum, Devon Eckman, Steve Taylor, Jim Mattingly | Research hold. Podcast or mentorship: dispatch waits until `hook_status` is approved. All six are in the review, each with a verified email. |
| Blake Taylor, Alex Turley, Matt Hayden, William Rodriguez | `review:not_personalized`. Content lane, template copy, no personal line. Each has a verified email. They were not written to the review view. |

Judge holds: 0. Two hooks were rewritten and the rewrite was stamped (Steve Taylor, Jim Mattingly). See section 8.

## 2. Bars

| Bar | Result | Number |
|---|---|---|
| 25 accounts (12 at 51–250 + 13 at 11–50) | met | Cohort 25 = 12 at 51–250 + 13 at 11–50. Plan after `nobody_found`: 21 (10 at 51–250 + 11 at 11–50). |
| Target-role people banked ≥ 190 | missed | 67. Finder `people` 67. Bank `write` passed 67 (`tools/ingest/runs/2026-10-13-cursor-oct13-bank.json`). |
| Picks in the final plan ≥ 48 | missed | 20. |
| Email picks with a verified email ≥ 38 | missed | 20. All 20 picks are Email, `verification` Verified. |
| Personalised emails rendered ≥ 20 | missed | 16 rendered and written. 4 stopped `review:not_personalized`. |
| Vendor spend ≤ $4.50 | met | $2.04 recorded (finder $1.3206 + email lookups $0.6364 + hooks Exa $0.084). |

The people, picks, verified-email, and rendered bars miss together: the finder returned 67 people across 24 searched accounts (2.79 per account), four accounts returned nobody, and `max_per_level` on this plan is 1 (`rules_tab`).

## 3. Minutes

Stage times are `started` to `ended` in `tools/planner/runs/2026-10-06-cursor-oct13-b1-cursor-state.json`.

| Stage | Minutes |
|---|---|
| prepare | 12m 23s |
| contact | 8m 26s |
| contact2 | 0m 36s |
| hooks-write | 0m 0s |
| hooks-judge | 0m 0s |
| finish | 0m 47s |

Wall clock, state `created` 2026-10-13T14:58:03Z to `updated` 2026-10-13T16:07:09Z: 69m 6s.

Time between stages (the judgment tasks), from the same timestamps:

| Between | Minutes |
|---|---|
| prepare → contact (listings) | 20m 13s |
| contact → contact2 (listings again) | 4m 15s |
| contact2 → hooks-write (openers + identify) | 9m 16s |
| hooks-write → hooks-judge (write) | 4m 44s |
| hooks-judge → finish (judge) | 8m 9s |

## 4. Output checks

Greeting names in the 16 rendered emails: Bryan, Mike, Porsha, Hannah, Jason, Jeff, Harvey, Joel, Devon, Greg, Allison, Walt, Karyn, Steve, Arend, Jim. Every one is a full first name.

Email domain differs from the account domain. Luka decides.

| Person | Email domain | Account domain |
|---|---|---|
| Bryan Burkentine | burkentine.com | burkentinerentals.com |
| Hannah Mayberry | burkentine.com | burkentinerentals.com |
| Mike Zakhem | zakhemgroup.com | zakhemrealestate.com |
| Devon Eckman | surewaypm.com | surewaypropertymanagement.com |
| Walt Stawaris | surewaypm.com | surewaypropertymanagement.com |
| Karyn Baust | severncos.com | severncompanies.com |

Review rows without an email: 0. All 16 rendered picks have a verified email. The 4 content picks that were not rendered also have a verified email.

Out of ICP or borderline. `icp_status` was not changed in this report. Luka decides.

| Account | Evidence |
|---|---|
| Boyle Investment Company (`boyle.com`) | Listings category `none`. Availability page lists office and retail suites plus for-sale homesites. Apartment communities Boyle developed are leased by Greystar or Northwood Ravin. Matt Hayden is the content pick. |
| The Severn Companies (`severncompanies.com`) | Sales opener for Karyn Baust: "The 1-bed at Sharpe Square is a senior apartment in Frederick." The properties page lists 22 communities, including Sharpe Square senior apartments. |
| Fortis Property Group (`fortispropertygroup.com`) | Listings category `none`. Site portfolio is for-sale condos and townhomes (Polhemus Residences, Polhemus Townhouses). No public residential rental feed. Hook judge kept Joel Kestenbaum as owner-operator, in ICP. |
| Gildred (`gildredco.com`), Quasar (`quasarrealestate.com`), LBA Logistics (`lbalogistics.com`) | Stopped in precheck before the cohort, `icp:out_commercial`. Precheck wrote `icp_status` Out - Commercial. They are not in this batch. |

Altos Realty Advisors has commercial-looking cards on its AppFolio feed. Those were excluded. The pick uses a residential listing (4719 W 7th Avenue). Mixed residential and commercial stays in ICP.

Copy, scanned on all 16 rendered emails:

- No em dash and no en dash.
- No "came across", "saw", or "noticed".
- Karyn Baust's sales line tells her what Sharpe Square is ("a senior apartment in Frederick"). That is the line that explains their listing back to them.

Steve Taylor and Jim Mattingly are the rewritten hooks. The rendered text matches the judge's rewrite.

## 5. Group | Accounts

Counts are over the 21 accounts in the final plan, from the plan's `facts_paths`.

| Group | Accounts |
|---|---|
| 1 · Listing with days | 3. Sureway Property Management, Altos Realty Advisors, Pilot Property Management. |
| 2 · Listing, no days | 8. Rise, Burkentine, Luma Residential, Paramount Assets, Ratner Property Management, P3 Properties, Drexel Properties, Severn Management Company. |
| 3 · No listing of their own (goes to content) | 3. Fortis Property Group, Boyle Investment Company, Brownstone NYC. |
| Not researched | 7. Hills Properties, Henry Turley Company, Red Tail Residential, GCI Residential, Zakhem Real Estate, Wolfe & Taylor, Metes and Bounds. |

`uncovered` after contact2 is 0. The seven were never in a facts-needed file.

## 6. Level | Lane | Use case | People

| Level | Lane | Use case | People |
|---|---|---|---|
| L4 | sales | slow-listing | 6 |
| L4 | podcast | guest-invite | 3 |
| L4 | mentorship | advice | 3 |
| L4 | content | advice | 2 |
| L3 | sales | slow-listing | 1 |
| L2 | sales | slow-listing | 1 |
| L2 | content | advice | 1 |
| L1 | sales | intro | 2 |
| L1 | content | advice | 1 |

Lane totals: sales 10, podcast 3, mentorship 3, content 4. Channel: Email 20, LinkedIn 0.

## 7. Spend

Finder: $1.3206 across 25 finder reports. 24 accounts searched, 67 people. `rtresi.com` has `accounts_searched` 0 and $0 (precheck `identity:homepage_unread`, homepage 403).

Email lookups: 4 rounds, $0.6364, 18 verified finds, 30 not found, 0 vendor errors.

| Round | Picks | Spend | Verified |
|---|---|---|---|
| 1 | 26 | $0.2823 | 7 |
| 2 | 15 | $0.2754 | 5 |
| 3 | 6 | $0.0785 | 5 |
| 4 | 1 | $0.0002 | 1 |

Exa recorded on the hooks run: $0.084, 12 searches, $0.014 per person (`tools/research/runs/2026-10-13-cursor-oct13-b1-hooks-stamp.json`). Listing research called Exa from the subagents. That spend is not in a run report.

Precheck ICP model: $0.0027, inside the prepare log, outside the $2.04 sum above.

Recorded vendor total: $2.0410.

## 8. What went wrong

The finder yield is the miss. 67 target-role people banked, four in-ICP accounts with zero people (Eagle Rock, Manhattan Skyline, DLR, Mangold), and the final plan has 20 picks. Nothing was rerun around that. The accounts stayed stopped `accounts:nobody_found`.

`rtresi.com` was left in the cohort after the homepage returned 403. This run's finder report shows it was not searched. It is one of the seven accounts with no listing fact.

Two hooks failed the judge as written. Steve Taylor: the Columbia Star merger is real, and "two shops merging between college roommates" did not say he and his college roommate merged the shops and he took management. Jim Mattingly: "operators who learned every job on site" is not a real search, and "your bio" did not name the team page. Both came back `verdict: rewrite`. Ingest flagged `judge:rewritten` and `judge:model_reject`, the rewritten hooks passed the regex judge, and stamp passed 6 of 6. The review emails use the rewritten lines.

Openers ingest stopped 10 of 20 on purpose: 6 `openers:held` (podcast and mentorship, they take hooks) and 4 `openers:not_sales` (content). The 10 sales openers were stamped.

`.env` is absent on this machine. The scripts' "No such file" lines are the expected case. Secrets came from the environment.

Every `batch.py` checkpoint failed until this report commit. The precheck run report stored the OpenRouter model name, and this machine treats that value as a secret, so the commit hook blocked the whole batch's run files. The `icp.model` field in `tools/finder/runs/2026-10-13-cursor-oct13-precheck.json` is now `redacted`. The verdicts in that file are unchanged.
