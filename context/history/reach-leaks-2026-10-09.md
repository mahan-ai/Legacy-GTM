# Reach-leak hunt, 9 Oct 2026

What stops us contacting more in-ICP people, traced stage by stage over b1-b12 and rc1-rc3. Verified by a second agent. Companion to `bug-sweep-2026-10-09.md`.

## [accounts-to-people] A banking rule skips finder people when anyone in Attio has the same name, even at another company, and nobody ever reviews them
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** 57 blocked rows across 12 batches is correct (4.75 per batch). Reading the 56 blocking records from Attio by id splits them three ways.
- About 25 are clearly unrelated namesakes, never banked (about 2.1 per batch). Up to 5 more are ambiguous: Engelhart, Moussa, Stasiulatis, Simmons, and 'Jane Smith', which looks like a placeholder. In b11/b12, 4 of 6 are clear: Chris Martin, Matt Evans, John Young, John Baker.
- 24 are the same person under a duplicate company record: 303rent.com x4, highfidelityrealty/hifipm x6, specialized247/specializedpropertymanagementdallas x9, legendsre/legendsrealty x3, avenuewest x1, lapmg x1. They are not lost.
- Only 4 match the same record at the same account, not 6. Three are real: Mary Mason McClure (L3 Leasing), Rita Alejandra M (L1 Leasing), Hallie Mobley Anderegg. The fourth is a junk row whose person name is 'Triumph Property Management'.
After the email gate, the loss is probably about 1 sendable person per batch.
- **Evidence:** Source: the write stage of /Users/lukaeric/.superset/projects/gtm-hub/tools/ingest/runs/2026-10-0[78]-loop-oct0*-b*-bank.json, which records 'name+domain only; no linkedin/email match on <id>'. Existing records were read from Attio by id.
- b6, goldfarbproperties.com: Christopher Miller, Director of Leasing, was blocked by record ff6aadf6 (Christopher Miller, CTO, keysoftwaresystems.com).
- b6, goldfarbproperties.com: John Coleman, Leasing Manager, was blocked by b3e778f6 (CIO, aduiepyle.com).
- b12, rockwellmgmt.com: Matt Evans, Commercial Leasing Director, was blocked by c39f995b (President and COO, amh1979.com).
- b12, zidans.com: John Baker, Chief Investment Officer, was blocked by 39600bb6 (sprayboothservices.net).
- b11, grandpeaks.com: Chris Martin, Leasing Consultant, was blocked by 659939b3 (SVP, atlanticunionbank.com).
- Same person, same account: Mary Mason McClure (Associate Director, Leasing, northwoodoffice.com, record 6f1cc564) and Rita Alejandra M (Leasing Coordinator, realwise.com, record a40e6069) both end at fill:no_persona title:unknown.
- **Root cause:** In tools/ingest/resolve.py (lines 286-297), the fuzzy name match returns a person at the same company, or else the one person with that exact name anywhere in the roughly 38,000-person index. Any hit sends the row to review. pipeline.py line 147 then stops it as write:conflicting_identity and queue:no_person_record, and nothing ever processes the review pile. test_bank.py line 523 deliberately tests this case ('Flo Grant: only at another company'). Separately, _linkedin_compatible treats a stored public LinkedIn link and the finder's Short-mode ID link (ACwAA...) as two different profiles. That sends the same person at the same company to review too.
- **Minimal fix:** 1. In the fallback branch only (resolve.py 286-297), for name_match rows: when the stored record's job_title differs from the row's title (case-insensitive; a blank title counts as different), return Resolution() so a new person is created. Keep the review when the titles match.
   - Simply dropping the fallback, as the finding proposes, would also duplicate the 24 people already filed under the other company record, most of them with Verified emails.
   - In this data the title test separates all 25 clear namesakes. It still sends 4 of the 24 duplicates to creation: Angela Healy, Stewart Hoy, Dan Lopez, David Crown.
2. In _linkedin_compatible, an ACwAA member-id URL against a public slug counts as compatible ('can't tell').
3. Update test_bank.py row:5.

## [accounts-to-people] The team-page reader only tries 13 fixed paths and never follows the homepage's own team link
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** Lower than the finding says.
- 105 accounts across b1-b12 ended at website:no_people (88) or website:no_team_page (17). For 90 of them the homepage loaded on my recheck.
- 15 of the 90 have a same-host link from the homepage, outside the 13 fixed paths, to a page that names target roles. That is about 1.25 accounts per batch, and 1-2 of the 15 are noisy (for example /join-our-team).
- 13 of the 15 already had 1-8 people from LinkedIn, so the gain is mostly filling missing levels. Example: rpmmidwest had only an L1, and the page adds the Owner.
- homesteadatlanta.com and loftyrealestate.com had 0 people.
Estimate: about 1-2 new level fills per batch before the email gate, not 2-4.
- **Evidence:** - Code: tools/finder/teampage.py line 207 builds the page list as the homepage plus config team_pages.paths only. The Exa fallback runs only when no page passes the keyword filter, and the homepage nearly always passes ('manager', 'owner').
- Recheck: each of these was website:no_people in its find report, and each page lists target roles:
  - ipm-tahoe.com/about/our-team: President Larry Wodarski, CFO Ashley Suzuki
  - rpmmidwest.com/about-us/meet-team: Owner Sam Thompson, Leasing Agent
  - ourcommunityrealty.com/management-team: CEO, Owner, Leasing Agent
  - thehamiltoncompany.com/About-us/Management: CEO, CFO, Founder
  - fcpg.com/meet-the-fcpg-team: Director of Operations, Sales & Leasing Associates
  - capstone-properties.com/meet-our-brokers: Founder, President, Principal
  - quorumrealestate.com/about-us/meet-team: CEO, Managing Broker
- **Root cause:** Pages are chosen from a fixed list of paths. The homepage's own navigation links (for example /agents, /about-us/meet-team, /management-team, /team-1, /our-company/leadership) are never read. These accounts are then stamped as searched, and the never-re-search rule keeps them that way.
- **Minimal fix:** In gather_pages, also fetch up to 3 same-host homepage links whose path contains team, staff, leadership, agents, people, meet, professionals or management, and skip the fixed paths. Add 'management' because /About-us/Management is missed otherwise. The pages go through the same keyword filter and extraction call. The fetches are free.

## [accounts-to-people] At the $0.20 cap, big accounts spend everything on LinkedIn pulls, so the near-free persona check is skipped, people fail closed, and the account is re-searched forever
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** 91 unanswered label rows in total, which matches the finding.
- b11: 35 rows at purepm.co 18, thekregroup.com 12 and grandpeaks.com 5. 21 are label:unchecked, meaning the rule had already guessed a target persona and only the company check was missing. 14 are label:unclassified.
- b8-b10 under the $0.10 cap: 56 rows at ajhco 26, millerprop 16, blockmultifamily 8 and centrerealtygroup 6.
I could not re-verify the finding's 19 target titles in b11 without the Apify datasets. The 21 rule-guessed rows are a floor for the target-role count. Averaged over the new-process batches, that is roughly 10 target-role people per batch.
- **Evidence:** - Reports: /Users/lukaeric/.superset/projects/gtm-hub/tools/finder/runs/2026-10-08-loop-oct08-b11-find-{purepm-co,thekregroup-com,grandpeaks-com}.json.
  - spent_usd 0.2 equals cap_usd 0.2, all of it on profiles (by_kind persona_profile 0.2).
  - model.label.skipped shows budget 17 / 12 / 5.
  - result:source_failed with website:budget_exceeded.
- Titles: read from the Apify datasets of those pulls (read-only).
- Cap: batch-to-review-v5.js line 51 hard-codes --cap-usd 0.20.
- **Root cause:** Each account has one budget. LinkedIn pulls charge their real usage, which can run past the estimate (purepm's owner-title pull returned 17 people against 7 expected). Later, persona.py line 297 (would_exceed('llm_persona'), about $0.00005 a row) and the website extraction gate (about $0.003) refuse to run. The unanswered rows stop as label:unchecked or label:unclassified, which fails closed.
- **Minimal fix:** Exempt the llm_persona and llm_extract charges from the cap check (persona.py:297 and teampage.py:505), since they cost about $0.003 per account. The pure settings alternative is to raise --cap-usd in batch-to-review-v5.js:51 (for example 0.30). That shrinks the problem but does not remove it, because pulls overrun their estimate.

## [accounts-to-people] Leasing staff titles get dropped by gaps in the persona rules, by a model that answers inconsistently, and by the planner
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** Breakdown across the 12 batches:
- Rule drops: about 25 leasing-staff rows, excluding property-manager combos. Leasing Administrator 12, sales-and-leasing associate variants 7, Leasing Coordinator + REALTOR 3, Lease Renewals Coordinator 2, Leasing Operations Manager 1. That is about 2 per batch, which matches the finding's 26.
- Model drops: the claimed 18 rows could not be reproduced from the run files, because the report detail is just 'model'.
- Planner: 4 banked records, which matches. Skylar Pentz (Leasing Coordinator, L1 Leasing), Rita Alejandra M (L1 Leasing), Mary Mason McClure (Associate Director Leasing, L3 Leasing) and Camilo Lema-Adarve (Commercial Leasing Coordinator, L1 Leasing, Verified email).
- Rita and Mary are the same people as in the identity finding; don't count them twice.
The finding's 6-8 near-term picks were not recounted.
- **Evidence:** - Finder label stops in tools/finder/runs/*-find-*.json, for example almarealty.com 'Leasing Administrator' x3, fcpg.com 'Sales And Leasing Associate', rpmlv.com 'Leasing Coordinator, REALTOR'.
- Model drops matched to Apify titles: Specialized 247 'Leasing Coordinator' and 'Leasing Supervisor', tamcmail.com and realtymortgageco.com 'Leasing Coordinator', tradewindproperties.net 'Leasing Assistant'.
- Same titles kept as Leasing agent in the people CSVs: 11 leasing associate, 6 leasing assistant, 3 leasing coordinator.
- Planner: no_persona ids in the *-final.json fill stages; Attio by-id reads show the titles plus L1/L3 Leasing.
- **Root cause:** - In tools/finder/personas.json, the not_target patterns carry a 'not if the title says leasing' exception for coordinator, assistant, marketing and agent, but not for administrator, sales, realtor or operations manager.
- The Leasing agent include rule lists only agent, consultant, specialist and professional. Coordinator, assistant, associate and supervisor are left to the cheap model, which flips between answers.
- The planner has no model. It drops 'unknown' titles and ignores the record's level and role unless the title is blank.
- **Minimal fix:** 1. Planner, one line in fill.resolve_persona: treat why == 'unknown' like 'no_title', so it falls through to persona_from_level_role. That recovers all 4 records, including Associate Director Leasing, which a personas.json change misses because the include guard excludes titles starting with 'associate'.
2. After Luka confirms the titles: in personas.json, add the leasing exception to the administrator, sales and realtor not_target patterns, and include leasing coordinator, assistant and associate as Leasing agent.

## [accounts-to-people] Bare VP / SVP / EVP titles: the model picks a different persona each run, and some heads of operations are dropped for naming a second department
- **Verdict:** uncertain · **Kind:** setting
- **People lost:** The planner count is overstated: 5 L3 records, not 7, and 3 have Verified emails, not 4.
- Brandon Czoer (VP, goebelrealty.com, Verified)
- Cara Boldizar (VP, phoenixpropertymgmt.com, Verified)
- Randal Dix (VP, transwest.us, Verified)
- Thomas Pizzo (EVP, northwoodoffice.com, email Invalid)
- Henry Pineiro (SVP, allenmorris.com, no email)
The other 2 of the 11 title:unknown records are a Chief Engineer and a Property Management Specialist, which are not targets.
The 23 model drops could not be reproduced from the run files. About 6-7 dual-role operations titles are cut by rule at the finder.
- **Evidence:** - Model drops matched to Apify profiles (read-only):
  - Related Beal: EVP x2, VP x2, SVP
  - Nordblom: VP, EVP
  - MGR Real Estate: VP x2
  - Stoltz: VP, SVP
  - Allen Morris: VP x2
- Kept versions are in the b1-b12 people CSVs.
- The planner VP records are in the no_persona sets of the *-final.json plans.
- **Root cause:** Luka's persona list names neither bare VP titles nor EVP, so no rule covers them and the cheap model guesses. The other_department_heads pattern drops any director/VP title that mentions finance, people, IT, accounting or compliance anywhere, even when operations is the main role.
- **Minimal fix:** No code change until Luka rules.
1. If he says a bare VP, SVP or EVP at a PM firm is Head of operations (L3), add one include to personas.json.
2. Optionally, let other_department_heads skip titles where 'operations' is itself one of the named roles.

## [accounts-to-people] Accounts whose only domain is a site-builder (ueniweb) subdomain keep taking batch slots and are never searched
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** 0 people. 3 account slots were wasted once: 2 in the b6 cohort, and 1 run under the b7 label that is not in the b7 cohort file.
The claim that they keep coming back is not observed yet. The 'later planner files' are b6's own re-plans plus a b6 recover probe, and no b7-b12 cohort includes them. The mechanism would let a future fresh plan pick them again.
Neither srgpromgmt.com nor vhphomefinders.com resolves, so there is no real domain hiding behind them. Very low impact.
- **Evidence:** - Finder reports: 2026-10-07-loop-oct07-b6-find-{srgpromgmt-com-ueniweb-com, vhp-homefinders-llc-1-ueniweb-com}.json and 2026-10-08-loop-oct07-b7-find-215-management-inc-ueniweb-com.json, all account:no_domain.
- Batch index: people_found_at is still None for a2bf0f4f and b92c5db2.
- **Root cause:** tools/finder/models.bare_domain treats *.ueniweb.com as having no domain (this is intended). Because such an account is never written to the accounts CSV, its people_found_at stays blank, and the planner keeps treating it as never searched.
- **Minimal fix:** In find, write a no-domain (ueniweb) account to the accounts CSV with people_found=0. The bank then stamps it, and the planner's existing accounts:nobody_found gate (accounts.py:278) skips it from then on.

## [people-to-picks] L3/L2/L1 sales rows have no Fallback, so at accounts with no listing the level's chosen person stops no_row_fits and the whole level gets nobody
- **Verdict:** confirmed · **Kind:** setting
- **People lost:** Recounted on the last plan of each of the 15 runs (b1-b12, rc1-rc3): 44 no_row_fits stops. That is 36 unique people at 36 account-levels: L1 17, L3 15, L2 4. The claim said 34. 8 of them appear in more than one plan, because the rc runs re-plan old cohorts. None of the 36 was routed in any later plan. In the new process (b11, b12, rc1-3 final2) there are 19 such levels (b11 1, b12 4, rc1 3, rc2 5, rc3 6), so about 3 per 25-account batch. Not re-checked: how many already hold a Verified email, and the In-sequence counts. Both need Attio, and another session was dispatching.
- **Evidence:** - Fill stop details, verbatim: 'head row 7 sales/Leasing/L3/Head/11-250/slow-listing: row 7 missing listing_name' (22), row 11 sales/Leasing/L1/Agent/11-250/intro (18), row 9 sales/Leasing/L2/Manager (4). Files: tools/planner/runs/2026-10-08-loop-oct08-b12-final2.json, 2026-10-08-loop-oct08-rc2-final2.json and the other finals.
- Live Campaigns tab (read with GsheetsCLI dry_run): rows 7, 9 and 11 have a blank Fallback. The L4 chain 2 -> 3 -> 6 (content) exists.
- Facts files (listing_category 'none', expires 2026-10-10) for shamcomanagement.com, hornigcompanies.com, chicagoapartmentfinders.com, northwoodoffice.com, dominorealty.com, realtymortgageco.com.
- Examples: shamco (b12) lost L3, L2 and L1 at once: Mary Cricco c7828890-00b3-4c1e-8cf3-03c356fcf5d4 'Director of Leasing & Marketing' and Gregory Lucas 34966b77-cf87-4a27-9a8b-e1c85f550443 'Leasing & Marketing Manager' (Verified). Also Sara Blood 8064ba22-41e4-40f1-87a3-17538d9d6f48 (Verified, hornig, b12); Kate Urey 69d5b61b-85b1-4047-8bba-dc3061955315 'SVP Leasing' (northwoodoffice, rc1); Brandon Loiseau 16929e70-2b4f-4565-a7e3-2f7a71ad772f and Jerry Palacios b08e8efb-1416-4182-94b6-915ccda9862a (both Verified, chicagoapartmentfinders, rc2, 17 L1 colleagues benched); Sydney Negoski 7e64a85b-153f-4a7d-988c-668c20814c32 (Verified, realtymortgageco, rc1).
- **Root cause:** - Luka, 2026-10-05 (decisions.md): a researched 'no listing' account (category 3) sends its people to unpersonalized campaigns (content).
- 16-research-driven-allocation.md R2 says the L3/L2 rows get the same chain as L4. Only the L4 chain was built: the L3/L2 sales rows got no Fallback, and the L1 intro row also needs listing_name and has none either.
- allocate.py splits Share % across the whole batch without looking at each account's facts. So 70-90% of each level's chosen people go to the sales head. At a 'none' account the chain walk ends there: fill:no_row_fits.
- fill._choose_per_level has already used the one-per-level slot, so no colleague can take it.
- **Minimal fix:** Campaigns tab only, no code. Luka approves, since the sheet is his:
- Row 9 Fallback = content/Leasing/L2/Manager/11-250/advice.
- Row 11 Fallback = content/Leasing/L1/Agent/11-250/advice.
- Row 7: Luka picks either podcast/Leasing/L3/Head/11-250/guest-invite (row 8) or a new L3 content row.
- resolve_chain accepts each of these links (same level, same channel, not Archived).

## [people-to-picks] Contact stops after round 3, so the final plan freezes a level holder nobody looked up and that level goes out with no email
- **Verdict:** confirmed · **Kind:** setting
- **People lost:** New process: 10 final picks have no email and were never looked up in any contact run in tools/finder/runs (b11 2, b12 4, rc1 1, rc2 2, rc3 1). 8 are L1. 2 are L4: Nicholas D'Agnillo, CEO, nexuspropertymanagement.com, and Jaimi Miller, Owner, millerprop.com. That is about 2 empty level slots per batch, matching the claim. In b5-b10 I count 7 final picks still never looked up today (b5 1, b7 3, b9 3), not 12; some may have been looked up later by recover runs. Not re-verified: that the dispatched accounts are now In sequence (needs Attio, and a dispatch was running in another session) and the 81 benched colleagues.
- **Evidence:** - All 10 appear only in the final/final2 contact files, never in the c2/c3 inputs. Example: tools/planner/runs/2026-10-06-loop-oct08-b12-final-contact.json against 2026-10-06-loop-oct08-b12-c3-input.json.
- Examples: Suzannah Wyatt 5dc41f36-d94a-457f-a94d-b1ff6457232d 'Leasing Professional', humphreymanagement.com (b11; account now In sequence, 3 leasing pros benched). Bridget Robinson 5284f3ca-3beb-4d63-856c-00edea18e096, dawnhomes.com (b12, 10 benched). Lizette Edeza a6a15274-1722-451d-85e3-4bc741490fc3, purepm.co (b11). Mary Roach f7c7a1b2-15e8-4fc4-a6ca-9c6deb032f82 'Broker, Owner', capstone-properties.com (b9; her colleague, a President with a Verified email, is benched).
- Budget was not the limit: b11 spent $0.46 and b12 $0.68 of the $2 cap. Round 3 still found 3 of 10 people (tools/finder/runs/2026-10-08-loop-oct08-b1{1,2}-c3-contact.json).
- **Root cause:** - context/process/workflows/batch-to-review-v5.js (contactPrompt) says: 'Contact rounds ... at most 3 ... Stop when no untried pick needs contact, or after round 3'.
- The final plan runs after round 3's misses and moves the next colleague into each failed slot. That person is frozen without a lookup.
- Dispatch then sends the account's other levels and the account goes In sequence. Under Luka's cycle rule (decisions.md 2026-10-05) the empty level then waits for the next cycle.
- **Minimal fix:** In batch-to-review-v5.js contactPrompt, replace 'at most 3 ... or after round 3' with: repeat rounds until the latest plan's contact file has no untried pick, with a hard stop at 6 rounds. Keep the per-round cap and the $2 per-batch cap. Give the final2 re-plan the same rule: one contact round on its contact file if any pick in it is untried, before freezing. Expected unlock: about 0.8-1 emailable person per batch.

## [people-to-picks] An address that comes back Invalid ends the email lookup and locks the person out for 30 days, with 1-3 paid email vendors never asked
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** New process (b11, b12, rc1-3): 13 Invalid outcomes, all with later rungs never asked (about 2.6 per run): 6 found by Prospeo (Anymailfinder, Icypeas, Enrow unasked), 5 by Anymailfinder (Icypeas, Enrow unasked), 2 by Icypeas (Enrow unasked). 25 people's latest October lookup is Invalid; 15 of them are held fill:lookup_failed in the oct08 final plans (the claim said 17). Recovery is lower than claimed, about 0.3-0.6 per batch: 5 of the 13 are at domains where colleagues verified on the same address pattern (mosserco, amgnevada, dawnhomes, asdenproperties, mpcres), so later pattern-based vendors likely return the same dead address. The best odds are purepm.co (4), rentpure (1), pelicanmgt (1) and northwoodoffice (2).
- **Evidence:** - purepm.co (b11), 5 leasing people: Jayci Holton b35b3243-e7c0-4646-9ee0-c19ec5fa6ddc (Director of Leasing), Laura Schulte 7ddfdf57-b204-44ba-8155-5caffa74dc1c, plus 5aac7f80, 207ca09e, 8c929769. Vendor calls: Findymail not_found, then Prospeo found a guess, then verify:invalid. Writes: contact_checked_at + Invalid. Anymailfinder, Icypeas and Enrow were never called (tools/finder/runs/2026-10-08-loop-oct08-b11-c1-contact.json, -c2, -c3).
- Joseph Rector 522078c3-1559-46d6-8a2b-d275f92e4d8d, CEO, pelicanmgt.com: Anymailfinder found joe@, it came back Invalid, and Icypeas and Enrow were never asked.
- 5 more guesses from the domain's email pattern were rejected with zero vendors asked, e.g. 3a69bdea (suburbanrealty.com) and 470ab0ce (americanprfd.com).
- Window total: 28 Invalid outcomes, 23 of them with rungs unasked.
- **Root cause:** - tools/finder/finders.py run_waterfall takes a person out at the first 'found'. The check with vulnv only runs afterwards, in contact.py.
- A pattern-guessed address goes straight to that check and skips the vendors entirely.
- An Invalid result writes contact_checked_at (contact._planned_write), and fill._screen_stop then holds the person out for LOOKUP_RETRY_DAYS (30).
- The re-check path for an address already on file does fall through to the next source on Invalid ('invalid falls through'). A freshly found address does not, which looks unintended.
- **Minimal fix:** In tools/finder/contact.py, after the verify stage, take people whose fresh vendor find was stopped verify:invalid. Drop the dead address and run them once more through finders.run_waterfall with only the vendors after the one that found it. Ignore a result that repeats the same dead address. Verify again, under the same budget. Write Invalid + contact_checked_at only if that also fails. For pattern guesses, do the same with all five vendors.

## [picks-to-sent] Email-pattern guesses go to the website domain when the firm's mail is on a different domain
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** My recount from all 69 contact reports: 36 of 285 looked-up account domains (13%) get their verified mail on another domain. At those accounts, 50 people at 20 accounts end with no email (finding said 52 at 21). 13 level slots at 11 accounts have nobody sendable, which matches the finding exactly. At these accounts, 0 of 90 pattern guesses verified, against 94 of 473 (20%) elsewhere. What it costs in sends is smaller than 50: only the 13 empty slots lose a send this cycle. The other no-email people sit at levels someone else already fills. At the usual 20-30% guess hit rate, the fix would fill roughly 3-6 of those slots across about 15 batches, about 0.2-0.4 sends per batch, plus more people on the bench for later cycles. The finding's 6-12 more emails (0.5-0.8 per batch) counts found emails, not sends.
- **Evidence:** - First guess valid 3 of 52 times at these accounts, against 77 of 276 elsewhere. 68 guesses were rejected on the wrong domain.
- humphreymanagement.com: the pattern flast was learned in loop-oct08-b11-c2 from mdevastey@hrehllc.com and smcgowan@hrehllc.com. Then LaRetia Thompson (3fccc0d2, b11-c3) was guessed as lthompson@humphreymanagement.com, rejected, and all 5 vendors missed. Jessica Zuniga Sanabria (CEO, L4, 25994fc1) and Frank Fudala (VP Ops, L3, 354c568c) are still without an email.
- texasbmg.com: the real domain is baymgmtgroup.com (adicamillo, afussell and srigney verified there). 12 guesses on texasbmg.com were rejected. Walt Sieg, Ian Fitzpatrick and Sharon Hart Fanelli (Owners, L4) and Cindy Chatham (Dir Ops, L3) have no email.
- liveatmagnolia.com: the real domain is mpcres.com (rprimrose@, lori@, jnalle@ verified). Elizabeth Porter (Owner, L4) has no email.
- Run reports: tools/finder/runs/2026-10-08-loop-oct08-b11-c3-contact.json, 2026-10-08-recover-failed-contact.json, 2026-10-08-retry-oct08-5rung-contact.json.
- **Root cause:** tools/finder/accounts.py load_known_emails (L108-139) loads every Verified address linked to the account, including ones on other domains. tools/finder/convention.py learn() (L123-150) compares only the part before the @, so it learns a pattern from hrehllc.com addresses. apply_convention (L343-360) then builds the guess on account.domain, the website domain, where that mailbox does not exist. vulnv rightly rejects it. The real mail domain is never stored or used. Once Attio holds email_convention, learn() never runs again.
- **Minimal fix:** In convention.apply_convention, build the guess on the domain that at least 2 of the account's Verified known_emails share. Otherwise use account.domain. 18 of the 36 accounts qualify, including hrehllc, baymgmtgroup and mpcres. The 2-address minimum keeps a one-off match to another firm from redirecting the guesses. The stored pattern does not need re-learning: flast is right for hrehllc.com, only the domain was wrong. About 8 lines and one test. One-off: re-run the untried guesses at those accounts for about $0.10 of vulnv.

## [picks-to-sent] Picks with a fresh Verified email who are not in the Campaign queue never get queued, so dispatch drops them
- **Verdict:** confirmed · **Kind:** bug
- **People lost:** 5 picks, and all 5 are now lost in live dispatches: Seth Kramer (b9, L3), Vivian Wu (b11, L4), Justin Morrison (rc1, L4), Michelle Gipson (rc2, L4; rc2 has since run live) and Amy Davis (rc3, L3; the rc3 --apply dispatch finished today and lists her in picks_not_in_queue). That is about 0.33 per batch over 15 batches. One correction to the finding: these are not September people who were benched. All 5 were sent Instantly campaigns in June 2026 ('Completed - no reply'). They were re-verified on 2026-09-15 and the planner picked them again, correctly, under the 90-day re-contact rule (RECONTACT_DAYS=90). The leak is time-boxed for this group. Once their 09-15 verification is older than BENCH_MAX_AGE_DAYS=30 (about 10-15), the planner marks them needs_contact and the contact step re-checks and queues them. After that, it recurs only for picks verified by something other than the contact step.
- **Evidence:** - Final plans show needs_contact False and the planner flag fill:not_in_queue: tools/planner/runs/2026-10-08-loop-oct08-b11-final.json, rc1/rc2/rc3-final.json and loop-oct07-b9-final.json.
- Dispatch picks_not_in_queue: tools/ingest/runs/2026-10-09-loop-oct08-b11-dispatch.json (ec16c302), 2026-10-09-loop-oct08-rc1-dispatch.json (67cc7f0d), 2026-10-09-loop-oct08-rc2-dispatch-dry.json (23ecbf95), and the b9 dispatch runs (ae2d94e6).
- A queue read confirms Vivian Wu and Seth Kramer are absent. None of the five is in Smartlead.
- **Root cause:** tools/planner/run.py (about L370) sends only needs_contact picks to the contact step. The contact step is the only thing that queues a pick: _queue_stage queues contact:on_file and found picks. Dispatch queues nobody, by design. tools/planner/CLAUDE.md (about L845) still lists 'how a planner pick reaches the queue' as an open issue.
- **Minimal fix:** One line in tools/planner/run.py L369: contact_dicts = [d for d in pick_dicts if (d.get('needs_contact') or not d.get('queued')) and d['campaign_ids'] and d.get('channel') == 'Email']. The contact step then stops them at contact:on_file with no vendor spend and queues them. The 5 already lost need nothing extra: their slots were used this cycle.

## [picks-to-sent] The 3-round contact cap leaves the final plan's last refill picks un-looked-up; they hold the slot and drop at dispatch
- **Verdict:** confirmed · **Kind:** setting
- **People lost:** 17 final-plan picks never got an email lookup: b5 1, b7 3, b9 3, b11 2, b12 4, rc1 1, rc2 2, rc3 1. All 17 have now been dropped as picks_not_in_queue in live dispatches. The finding said 14; rc2 and rc3 have since run live, and b5 dropped Daisy Ayala. That is about 1.1 per batch. Late-round find rates on the new process: round 2 found 24 of 46, round 3 found 5 of 17 (about 29%). One more round would add about 5 emails, about 0.3 sends per batch, for about $0.10 per batch.
- **Evidence:** - tools/planner/runs/2026-10-06-loop-oct08-b12-final-contact.json lists Bridget Robinson, Isabella Bordinhao, Courtney Z and Shelbie Miller. They appear in no tools/finder/runs/*-contact.json. The same 4 are the b12 picks_not_in_queue in tools/ingest/runs/2026-10-09-loop-oct08-b12-dispatch.json.
- The same pattern shows in b11 (Lizette Edeza, Suzannah Wyatt), rc1 (Saree Gordon) and the b7/b9 final-contact files.
- Several of these accounts are also hit by the wrong-domain bug: humphreymanagement.com, apertoliving.com, clearworthresidential.com, patricianmanagement.com.
- **Root cause:** context/process/workflows/batch-to-review-v5.js L88 says 'Contact rounds ... at most 3 ... Stop ... after round 3'. L89 then re-plans for the final plan, which refills the replaced slots with new people who need an email. No contact round runs after that final plan. Spend is far below the $2.00 batch cap (b11 $0.46, b12 $0.68).
- **Minimal fix:** In batch-to-review-v5.js, after the frozen final plan (and after final2 when the listings2 re-plan runs), run one more contact round on the final contact file's untried picks (label c4, cap 0.10 x n). Do not re-plan afterwards. The contact step queues what it finds, and dispatch reads the email from Attio, not from the plan. Re-freezing would only add new untried refills.
