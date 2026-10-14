# People search v2: cut the cost per account in half

Date: 2026-10-14. For: Luka. Status: **approved by Luka 2026-10-14** ("approved for future batches, expecting 50% cost savings"): the 50% version, agents uncapped. A random 60-account out-of-sample check, on round cursor-oct14a accounts not used in the tests, runs instead of the shadow round, before the switch goes live. Open: the Apify usage limit and the plan.

## Do this first

1. **Apify usage limit, urgent.**
   - The limit is $199 a month. This cycle (10-06 to 11-05) has used $144.45 already.
   - At this week's pace, every LinkedIn search will be refused within 2-3 round-days.
   - Refused accounts get re-searched later, so we pay for them again.
   - Raise the limit or slow the rounds. This is needed whatever you decide below.
2. **Rule on agents.** The new search fetches every leasing agent at a firm, not just the first 5. Details in the section on your rules.
3. **Approve the shadow test.** It costs about $3.70 and runs on 60 random accounts in the next real round.

## The recommendation in one line

Run ONE LinkedIn search per company instead of five. It uses one list of 48 job titles, no seniority filter, and one company per run. Cost per 100 accounts goes from **$12.63 to about $5.70** (a 48-56% cut). Recall holds: 90 of 90 L3/L4 in the live test, and 0 new wrong attributions.

## Why it works (first principles)

- **We pay per search, not per person.**
  - Each search costs a $0.02 start fee plus $0.0025 per person.
  - Today runs 5 searches per firm. Start fees are 80% of the bill.
  - Most searches return 0 to 2 people. The leasing-manager search came back empty 60 of 102 times last round, operations 68 of 102.
- **LinkedIn reads a title list as "any of these".**
  - One search holding every title returns everyone the leasing-manager, agent, owner and operations searches return.
  - The difference is that it pays one start fee instead of four.
- **The owner search doesn't need its own run.**
  - It finds people by seniority tag, so it can't be merged.
  - But 98% of the owners it finds already carry a title on the list (Owner, President, CEO, Founder, Principal...).
- **Keep one company per search.**
  - Yesterday's batching test lost 15% of people.
  - The cause was LinkedIn handling multi-company searches differently, mostly the seniority-exclusion filter.
  - One company per search uses exactly the engine path today's searches already use.
- **Title-only searches are more repeatable.**
  - Run twice, they return the same people about 100% of the time.
  - The seniority searches they replace return only 86-96% of the same people.

## Cost

Prices are on our current Apify tier (Silver): $0.02 per start, $0.0025 per profile. People-search spend only.

| Volume | Today | After (point) | After (range) |
|---|---|---|---|
| Per 100 accounts | $12.63 | $5.70 | $5.60-6.60 |
| Remaining In-ICP pool, about 1,100 accounts | $139 | $63 | $62-73 |
| 5,000 accounts (TAM scale) | $632 | $285 | $280-330 |

How "after" is built:
- **Starting point:** the live-test projection at the round's real size mix (51 accounts at 11-50, 46 at 51-250): $6.21 per 100 with the owner backstop.
- **Minus the backstop:** dropping it saves about $0.60, since it recovered nobody. That gives about $5.6-5.7.
- **Pessimistic end:** the test sample's own ratio. The sample is skewed to big firms, which gives about $6.6.
- **By band:** about 60% cheaper at 11-50 and about 45% cheaper at 51-250.
- **Where the money goes now:** profiles are about 60% of the new bill, start fees the rest.
- **Not counted above:** relaunch repeats. 460 of 1,475 runs since 10-12 ($11.44 of $36.31) were the same company searched again, mostly the Cursor box on 10-13. The 3-day cache in the build removes these, on top of the figures above.

### The Apify plan changes the real cash saving

- **Scale plan:** $199 a month of prepaid usage. Unused usage lapses each month. Last cycle we used $51.84, so about $147 lapsed.
- **Cash floor:** below $199 a month of usage, cheaper searches save no cash on Scale.
- **The billing rule:** Scale is a recurring subscription whose credits lapse, which goes against your billing rule as written.

Estimated monthly Apify cash. This assumes about $82 a month of other Apify usage, which is an estimate.

| Accounts per month | Today, Scale | New design, Scale | New design, Starter ($19, profiles $0.003) |
|---|---|---|---|
| about 500 | $199 | $199 | about $117 |
| about 1,100 | about $221 | $199 | about $152 |
| about 2,000 | higher | about $206 | about $221 |

- **Below about 1,600-2,000 accounts a month:** Starter plus the new design is the cheapest in cash.
- **Above that:** Scale wins.
- **Gold plan:** $999 a month. Never worth it at our volume.

## Test results

### Live test 1: one merged search per company (survived both skeptics)

- **Setup:** 20 accounts (10 at 11-50, 10 at 51-250), 23 Apify runs, $1.8475 billed, re-read from Apify.
- **Reference:** the same accounts' 5 single searches on 10-14, and the 10-13 round.

| Measure | Against 10-14 searches | Against 10-13 searches |
|---|---|---|
| People at the firm | 249/254 (98.0%) | 247/251 (98.4%) |
| Target people | 159/160 | 156/157 |
| L3/L4 | 90/90 (100%) | 87/87 |
| L4 / L3 | 70/70 / 20/20 | |
| L2 / L1 | 12/12 / 57/58 | |
| New wrong attributions | 0 | |
| Rerun stability | 112/112 | |

- **Noise floor:** today's own searches, repeated a day later, find only 86/90 L3/L4. The merged search beats a rerun of the current setup.
- **The one lost target** is an L1 agent, and the rerun found him. The other "lost" people are non-targets (a board member, 2 Senior Managing Directors, "Property Management") or people not at the firm.
- **Extras:** 108 people at the firm that neither day's searches found. 58 are agents beyond the old cap of 5, and 3 are new L4s (a Partner and a COO at Coro, a Chief People Officer at Prescott).
- **Attribution:** every run searched exactly 1 company. The 4 mismatched company ids (Landmark sister page, Bronstein CFO) also appear in today's searches.
- **Owner backstop:** fired on 4 small firms, cost $0.0975, and recovered 0 people. It is dropped.
- **Skeptic corrections:**
  - The cost cut is a range (45-55%), not a point.
  - 90 of 90 gives a 95% lower bound of about 96.7%.
  - The 20 accounts were hand-picked, so a random shadow test is needed.

### Live test 2: ten companies per run (recall passed, design refuted)

| Measure | Result |
|---|---|
| People in the reference set | 185/187 (98.9%) |
| L3/L4 | 113/114 (99.1%) |
| Same people, linked to the firm's page only | 149/151, L3/L4 81/82 |
| Wrong attributions | 0 |
| Single merged-search control | 145/145, L3/L4 89/89 |
| Projected cost per 100 | $3.70 (-71%) |

- **Why it is refuted as written:**
  - In the 12-page batched run (9 firms at 51-250), the actor listed 290 people but returned only 286.
  - The 4 dropped included an L3 (Jean Merenda) and a leasing professional.
  - None of the existing guards catches this.
  - The 5-page small-firm batch dropped 0.
  - There is one run per band.
- **Status:** unproven. It is the phase 2 lever once a drift check and smaller chunks are built and re-tested.

### Earlier evidence that agrees

- **Simulation** on 228 real five-search accounts: banked 99.5%, L4 98.8-99.5%, L3 100%, no account loses all its L3/L4.
- **Out of sample** on 583 older accounts: L4 99.4%, L3 100%.
- **10-05 calibration:** owner titles without the seniority exclusion returned 283 of the 287 C-suite people the owner search found.
- **Treg bake-off on the same LinkedIn engine** (45 titles, one search per company): 126/131 found, L3/L4 75/76.

## What to build

Both batch systems go through context/process/workflows/batch/find.sh, which calls `python3 -m tools.finder find`. All changes are in tools/finder. Effort is about half a day plus the shadow round.

1. **tools/finder/config.json, plus the DEFAULT copy in tools/finder/config.py**
   - Add persona_pulls.pulls.M: the 48 titles, maxItems 200 and maxItemsPerCompany 200, with no seniority or exclusion keys.
   - Set active = ["M"].
   - Keep E, L, A, O and X defined, so rollback is one line.
   - Set expected_profiles.M to about 22.
   - The 48 titles:
     - **Leasing managers and heads:** Leasing Manager, Manager of Leasing, Leasing Team Lead, Leasing Lead, Leasing Supervisor, Leasing Director, Director of Leasing, Head of Leasing, VP Leasing, VP of Leasing, Vice President of Leasing, SVP Leasing, Regional Leasing.
     - **Agents:** Leasing Agent, Leasing Consultant, Leasing Specialist, Leasing Professional, Leasing Associate.
     - **Owners and C-suite:** Owner, Co-Owner, President, CEO, Chief Executive Officer, COO, Chief Operating Officer, CFO, Chief Financial Officer, Chief, Founder, Co-Founder, Designated Broker, Managing Broker, Broker/Owner, Broker of Record, Managing Partner, Partner, Managing Member, Principal.
     - **Added:** Operations, Leasing, CIO, CMO, CTO, EVP, Executive VP, Proprietor, Presidente, Propietario.
2. **tools/finder/pulls.py**
   - PULL_KEYS comes from the active list.
   - Write each single run to the page+filter_hash cache, and read it for 3 days even when batching is off.
3. **tools/finder/find.py**
   - Repair, sources, cost and the report loop over the active keys.
   - Flag linkedin:capped if a search returns 200.
4. **Tests**
   - Update test_config, test_find, find_fixtures and test_apify.
   - Check that M has 50 titles or fewer and no seniority or exclusion keys.
   - Check that the cache is read when batching is off.
5. **Docs**
   - tools/finder/CLAUDE.md: the "Searches are limited" line.
   - docs/find-path.md: the cost model.
   - decisions.md: your rulings.
   - outbound-kpis.md: the new baseline.
6. **Shadow round** before switching
   - M runs on 60 random accounts beside the normal 5 searches.
   - Switch only if all of these hold:
     - L3/L4 recall is 98% or more, with at most 1 loss whose title is on the list.
     - At most 2 accounts lose an L3/L4.
     - 0 new wrong attributions.
     - Profiles come in at 1.10x the prediction or less.

## Your rules, checked

- **Leasing roles only:** unchanged. Levels still come from titles through the persona rules, so property managers and community managers are still stopped.
- **Bank everyone found:** unchanged. The share of paid profiles that get banked actually rises.
- **L/A split (agents never crowd out a leasing manager):**
  - The goal still holds, because no search has come near the cap (max 83, cap 200).
  - But agents are no longer limited to 5 per firm: about 8.8 per 51-250 firm, up to about 20 at big ones.
  - **Needs your OK.** If you say no, agents keep their own capped search, and the cut becomes about 46%.
  - Email spend doesn't grow either way, because emails are bought only for picks.
- **Pay-as-you-go billing:** no new vendor or subscription. The existing Apify Scale plan itself breaks the rule (see the plan section).
- **Quality over volume:** L3/L4 recall was 90/90, and the test found 3 new L4s.
- **Both batch systems:** both are covered through the shared tools/finder.

## Risks

- **Profiles now drive the bill.** 36-49% of paid profiles are not targets ("President" matches "Vice President of Construction"). An exclusion can't fix this without also cutting "Vice President of Leasing". Each 10% more profiles than predicted costs about 3 points of the cut.
- **Small, hand-picked sample.** 20 accounts, the same in both tests. The shadow test fixes this.
- **About 1.2% of banked owners** have typo or foreign titles only the old owner search finds. Accepted: that search itself only repeats 85-94%.
- **Same vendor as today.** If the actor is repriced, the same 48-title list runs as a HarvestAPI lead search through treg (96-97% recall in the bake-off).

## Alternatives considered

| Option | Cut | Why it lost |
|---|---|---|
| 10 companies per run | about -70% | Silent drops in deep runs, one run per band. Unproven; phase 2 |
| Merged search plus the owner backstop | about -51% | Costs about $0.60 per 100, recovered 0 people |
| Merged search plus agents capped at 5 (2 runs) | about -46% | Fallback if you keep the agent cap |
| Drop searches (O or E) | -17 to -22% | L3 recall falls to 65% without O, L4 to 20% without E |
| Whole staff list for small firms | -26% at 11-50 | Small saving, needs the employee count first |
| Treg / HarvestAPI lead search | 0 to -50% | Same engine, priced per page. Observed $0.05 vs listed $0.10; one-founder vendor. Kept as the fallback |
| Sales Navigator cookie or seat; Unipile outreach seats | - | Subscriptions and account risk; LinkedIn's search limits |
| Databases / Google-indexed profiles | about -85% | Stale or noisy (39 of 42 wrong extras); untested |
| Apify Gold plan | about -27% | $999 a month |

## Evidence that would raise confidence

1. **Shadow round** on 60 random accounts (about $3.70).
2. **First production round:** profiles per account against the prediction, capped flags, and banked L3/L4 per account. Baselines: 11-50 has 2.4 L4 and 0.4 L3; 51-250 has 3.2 L4 and 0.9 L3.
3. **Batching phase 2:** a drift check plus chunks of 125 profiles or fewer, about $1.50.
4. **Your accounts per month,** which decides Scale against Starter.
5. **A free check:** how many pool accounts were searched in the last 31 days and can be reused.

## Sources

- **Live test 1:** /private/tmp/claude-501/people-search-v2/test-1/ (run_m.py, raw_runs.json, score_report_live.json, analysis.json). Skeptic recounts are in skeptic-1/.
- **Live test 2:** /private/tmp/claude-501/people-search-v2/test-2/ (livetest_m.py, livetest/runs.json, summary.json). The drift evidence is in skeptic-m/ (BjtpKtRwUiqba4XIh.log).
- **Dataset and simulator:** /private/tmp/claude-501/people-search-v2/data/ (pulls_dataset.json, simulate.py, sim_results.json, stats.json; raw/runs.jsonl covers 5,265 runs).
- **Designs:**
  - designer-recall/: round_replay_rule.json, natexp_summary.json
  - designer-simple/: final_sim.json
  - mincost/: round_cost.json
  - judge_sim.py
- **Why batching lost:** why-batch-lost/ (findings_data.json, all_parsed.json).
- **Planner needs:** planner-needs/ (picks.json, drop_band.json, attrib_picks2.json).
- **Vendors:** vendor-scan/ (vendor_table.json, acts/) and nonapify/ (bakeoff_union_recall.json, harvest_subscriptions_info.json).
- **Apify plan and limits:** critic/ (usage_monthly.json, act.json, runs_list.json).
- **Repo:**
  - context/research/cost-reduction-2026-10-14.md. Its section 3 says the tier prices are unpublished; they are in fact published.
  - context/research/treg-bakeoff-results-2026-10-13.md
  - tools/finder/config.json
  - tools/finder/pulls.py
  - tools/finder/find.py
  - context/process/workflows/batch/find.sh
