# UAE LinkedIn target list: account map + people (2026-11-02)

**Result: 368 people at 226 Dubai firms.** That beats the 300 target. Every row has been checked twice against LinkedIn: once by the live LinkedIn search showing the person's current role, then again on a fresh profile pull showing that role still running ("Present"). Total spend was **$5.25 of the $25 cap**.

## Vendor failures and refusals (read first)

- **treg MCP connector: "not signed in, or token expired".** The treg CLI was signed in to the same account (team `naironai`, $9.58), so every treg call went through the CLI instead. No money lost. The MCP token still needs `treg mcp install` to be refreshed.
- **Bayut (second directory) is blocked.** A plain fetch gets a 503 "Security check" page. Exa fetch returns 403. treg's routed page extractor (served by AnyAPI) **charged $0.0014 and returned only the "Security check" page.** Bayut is not used anywhere in this list.
- **HarvestAPI profile search ($0.002 × 2): not usable.** It hid almost every result as "LinkedIn Member" with no URL, and one call returned a provider 500 ("Failed to load the search results"). I switched to HarvestAPI lead search.
- **Blitz employee finder ($0.003 total): too thin.** It returned 0 people for haus & haus and 3 for Allsopp, none of them the CEO. Not used.
- **HarvestAPI lead search: 4 calls refused (400, not charged).** Two batches each had one bad company URL (`apex-homes-llc`, `indus-real`) and each was refused twice before the bad URL was removed and the batch re-ran.
- **Blitz domain → LinkedIn:** 48 of 246 domains found nothing (not charged). 4 matches were wrong and were replaced:
  - Dacha → a person's page
  - Barnes → Arabian Estates
  - WOW → Vista Developments
  - Metropolitan → an Arabic duplicate page
- **Nothing in any CSV was invented.** Every row traces back to a tool result: the PF page JSON, a lead-search row, or a profile pull.

## Step 1: account map (accounts.csv)

- **Source:** Property Finder's Dubai broker directory (`/en/find-broker/search?location_id=1`). Each page embeds JSON with the agent count and listing counts. It was fetched directly with no vendor and no cost.
  - Hand test: page 1 returned 20 brokers. The total was 3,142 Dubai records across 158 pages, all of which were scraped.
- **Branches merged:** PF lists branches separately (fäm has 27 records, Betterhomes 9, Engel & Völkers 16). Records were grouped by PF parent ID and by shared company email domain, then agents and listings were summed.
  - ISP mail domains such as `eim.ae` were not used for grouping, because they wrongly merge unrelated firms.
  - The result: 3,142 records became **2,957 firms**.
- **Size rule (10+ agents on PF): 293 firms pass.** Two were removed: Arenco (listed on PF as a developer) and Smart Creation (a business center). That leaves **291 PF firms**.
  - Size mix: 166 firms with 10–19 agents, 89 with 20–49, 21 with 50–99, 15 with 100+.
  - None of the 14 giant developers or their arms appear in the list. The two names containing "Al Dar" (Rekaz Al Dar, Al Dar Aljadeed) are small brokerages, not Aldar.
- **Rent and sale listings** are PF residential + commercial counts, summed across branches.
- **Company LinkedIn pages:** found for 270 of the 291 firms.
  - 191 came from the PF email domain through Blitz domain → LinkedIn ($0.0005 per hit). Hand test: 3/3 correct (Allsopp, haus & haus, Driven).
  - 79 came from HarvestAPI company search ($0.002 per call). A match only counted if the name matched on its distinctive words and the page was in Dubai/UAE. Lookalikes in other countries were rejected (Springfield Ohio, Barnes Portugal, ihome Tokyo and others).
  - 21 small firms have no page that could be confirmed.
- **The 13 extra rows in accounts.csv** are firms that are not on PF. They came from the old Exa list, and their size was checked on their LinkedIn page (11+).
- **company_size** is the firm's LinkedIn employee band, from the company page ($0.002 each, firms with people only).

## Step 2: people (people.csv)

- **Tool:** HarvestAPI LinkedIn lead search through treg. This is Sales Navigator data: it filters on *current* company and UAE location (geo 104305776). It takes 50 firms per call, returns 25 rows per page, and was billed at $0.05 per call (the listed price is $0.10).
  - Hand test: one call on Allsopp, haus & haus and Driven. It found Carl Allsopp (Founder & CEO), Luke Remington and Simon Baker (haus & haus founders), and Driven's founder and COO, all with current positions and UAE locations.
- **Pass A (all 270 firms):** seniority = Director / VP / CXO / Owner-Partner.
  - Excluded functions: marketing, HR, accounting, IT, design.
  - Also excluded: anyone who additionally holds an agent title (consultant, agent, specialist).
  - 57 paid calls.
- **Pass B (leasing heads):** title search for Head of Leasing / Property Management / Rentals / Lettings, Leasing Director, Director of Property Management, and General Manager. 9 calls.
- **Fix-up batch:** re-ran 3 firms where the first LinkedIn page was wrong:
  - E&V → the global page, replaced with Engel & Völkers Dubai
  - Indus → a bad URL, replaced with its 3 Dubai pages
  - Nexus → the right Nexus Properties page
- **Raw pool:** 1,168 unique people. 1,152 of them were tied back to a mapped firm.
- **Title rules applied (Luka's list only):**
  - Kept: CEO, Founder, Co-Founder, Owner, MD, Managing Partner, Partner, COO, GM, President, any Director, Head of Leasing / PM / Rentals.
  - Dropped:
    - Agents and consultants (also "Partner" when the same person holds a consultant title at that firm)
    - Marketing, HR, finance, IT and legal roles
    - Assistants and PAs
    - VP, Deputy and Chairman-only titles
    - Head of Sales / Off-plan
    - Chief Strategy / Commercial / Sales Officer
    - Associate Partner / Associate Director (a senior-agent tier at Dubai brokerages)
- **Max 2 per firm:** the best top exec first (CEO/Founder/Owner, then MD, then Managing Partner, then President), then the best leasing lead, otherwise the next best.
- **Second check: a fresh profile pull** (HarvestAPI profile, $0.002 each) for every pick. A pick was kept only if the profile shows the role at that firm with end date "Present", a UAE location, and a title still on the list.
  - 34 of 374 first picks failed. Most were **shell duplicate profiles** (0–2 connections, one job entry). Linda Muldoon, for example, has a real profile with 11,680 connections plus a shell. Some were company-named accounts ("Coldwell Banker UAE", "Hayat Luxury"). 3 had moved on (one is now Sales Manager at Binghatti).
  - **Profiles with under 10 connections were dropped as shells:** 12 dropped. This filter was my call, not a rule from the brief.
  - Replacement round: the next-best candidates at 22 short firms were pulled and verified, which added 28.
  - 4 people appeared with two profiles at the same firm. The one with more connections was kept.
- **first_name** is the greeting name from the fresh profile. 42 rows carry a `name_flag`:
  - Some are cleanups, each recorded in the flag: trailing initial or "Bin" removed, nickname in brackets removed, ALL CAPS fixed, "Dr." removed.
  - 19 are multi-word first names left as written for a human check (e.g. "Kelly Rose", "Muhammad Umair").
- **Extra column:** `linkedin_connections`, so shells and low-activity profiles can be spotted.

## Old Exa list (leads_raw.csv, 181 rows) re-verified

Every row has a verdict in `leads_raw_reverify.csv`.

| Verdict | Rows |
|---|---|
| Kept: in people.csv under the old source | 26 |
| Kept: the same person was also found by the new search (in people.csv under the new source) | 13 |
| Dropped: firm not in Dubai (Abu Dhabi 29, Sharjah 8, Ajman 8, other emirates 3) | 48 |
| Dropped: firm is on Property Finder with fewer than 10 agents | 35 |
| Dropped: firm not on PF and LinkedIn size 1–10 (old data) | 30 |
| Dropped: firm already has 2 better-ranked people | 12 |
| Dropped: firm size unverifiable (not on PF, no LinkedIn company page) | 7 |
| Dropped: title not on the list (Chairman) | 5 |
| Dropped: fresh LinkedIn company page says 2–10 staff (More Properties, Veritas) | 2 |
| Dropped: fresh profile shows no current role at the firm | 2 |
| Dropped: current title is now "Chairman" only | 1 |
| **Total** | **181** |

Old rows were profile-pulled only after passing the free checks (Dubai, size, title): 63 pulls.

## Spend per vendor

All of it was pay-as-you-go from the treg prepaid balance ($9.58 → $4.33). No subscriptions.

| Vendor (via treg) | Calls | Spend |
|---|---|---|
| HarvestAPI lead search | 72 (4 refused, free) | $3.40 |
| HarvestAPI profile pull | 471 | $0.94 |
| HarvestAPI company profile | 228 | $0.46 |
| HarvestAPI company search | 171 | $0.34 |
| HarvestAPI profile search (test) | 2 | $0.004 |
| Blitz domain → LinkedIn + employee finder (test) | 251 | $0.10 |
| AnyAPI page extract (Bayut test, useless) | 1 | $0.0014 |
| Property Finder (direct fetch) | 158 pages | $0 |
| Exa (1 Bayut fetch, 403) | 1 | ~$0 |
| **Total** | | **$5.25** |

## 10 sample rows

| first_name | Full name | Title | Group | Firm | PF agents | LinkedIn ID | Flag |
|---|---|---|---|---|---|---|---|
| Richard | Richard Grieve | Chief Executive Officer | top_exec | Luxfolio | 105 | richard-grieve | |
| Payal Sethi | Payal Sethi Monteiro | Head of Property Management | leasing_lead | Banke | 77 | payal-sethi-monteiro-b2923611 | multi-word first name |
| Gaurav | Gaurav Aidasanii | Founder and Managing Director | top_exec | Union Square House | 60 | gaurav-aidasani-ushre | |
| Rana | Rana Ali Furqan | Chief Operating Officer | director_other | Housess | 44 | ranalifurqan00 | |
| Shaad | Shaad Haji | Partner | director_other | Prime Capital | 21 | shaad-haji-054a2939 | |
| Yogesh | Yogesh (Yogi) Khemani | Executive Director | director_other | Creative Homes | 18 | yogeshkhemani | nickname "Yogi" |
| Shayan | Shayan Ahmad | Sales Director | director_other | K Estates | 17 | shayan-ahmad-000779394 | |
| Mohamed Khalifa | Mohamed Khalifa Saddam | Founder | top_exec | Laforet | 12 | mohamed-khalifa-saddam-366a31136 | multi-word first name |
| Inna | Inna Liashenko | Генеральный директор (CEO) | top_exec | Park Lane Premium | 11 | inna-liashenko-570914343 | |
| Rachna | Rachna Bhatia | Managing Director | top_exec | One Stop Realty | 10 | rachna-bhatia-154403363 | |

Big firms: Allsopp (Carl Allsopp + Chloe Kempton, Residential Leasing Director), haus & haus (Simon Baker + Louisa Bridge, Head of PM), Driven (Abdullah Alajaji + Cristina Georgescu), fäm (Firas Al Msaddi + Aboubakar Njoya), Betterhomes (Louis Harding + Amanda Hourieh), White & Co (Calum White + Kelly Rose Hibbert).

## Doubts about data quality

- **Few leasing leads: 30 of 368.** Only 19 firms have both a top exec and a leasing lead. Most small Dubai brokerages have no "Head of Leasing" on LinkedIn, so the second slot is usually a Sales Director, COO or GM (121 rows are `director_other`, 42 of them "Sales Director").
- **"Sales Director" and "Partner" at brokerages can be senior agents** running a team rather than management. Associate tiers and consultant-Partners were filtered out, but some team-leader directors remain.
- **Holiday-home operators and pure property managers are under-represented.** They list few agents on PF (only 1 short-term operator has 10+), and pure PM firms often don't list on PF at all. The few in the list came through the old Exa list. A LinkedIn-size pass for those two segments would add more, but that is a rule change for Luka to make.
- **CBRE was dropped** because PF shows CBRE Brokerage with 8 agents. That is correct under the rule, but CBRE is obviously bigger than 10 staff. Same pattern for Colife (7 agents on PF).
- **PF agent count ≠ headcount.** 19 people sit at firms whose LinkedIn band is 2–10 while PF shows 10+ agents. They were kept because PF is the size rule.
- **54 PF firms (10+ agents) have no one in the list.** For 21 no LinkedIn page could be confirmed. The other 33 are mostly small brokerages whose staff don't link the company page in their profile.
- **Location:** 75 profiles say only "United Arab Emirates" with no city, and 4 are in Abu Dhabi (e.g. Driven's Abu Dhabi branch head). All are UAE-based and work at a Dubai firm, which meets the rule.
- **Lead search totals jumped between pages** on the biggest batch (620 vs 694). A few people at the largest firms may have been skipped, but each of those firms still has 2 people.
- **10 people have 10–49 connections.** They are real profiles but may be low-activity.

## Files

- `accounts.csv` — 304 firms: 291 from PF (10+ agents) plus 13 non-PF firms from the old list (LinkedIn 11+). Includes the PF branch record names and `people_in_list`.
- `people.csv` — 368 people, with all requested columns plus `name_flag` and `linkedin_connections`.
- `leads_raw_reverify.csv` — a verdict for each of the 181 old Exa rows.
- `pipeline/` — the scripts that built this, so it can be re-run or extended (e.g. Abu Dhabi). The paid raw responses were not copied; they live in the session scratchpad, which is wiped overnight.

## Compact summary

- **Sources:**
  - Property Finder Dubai directory: direct JSON, hand test passed, free.
  - Bayut: blocked (503 / 403 / paid extract returned only a captcha page), not used.
  - Blitz domain → LinkedIn: 3/3 on hand test.
  - HarvestAPI company search: correct on hand test (Dacha).
  - HarvestAPI lead search: 3-firm hand test found the real CEOs and founders.
  - HarvestAPI profile pull: vanity ID plus current role.
  - Rejected: HarvestAPI profile search (anonymized results) and Blitz employee finder (thin).
- **Firms:** 3,142 PF records → 2,957 firms → 291 with 10+ agents (after removing a developer and a business center). 270 have a LinkedIn page and 213 have people. Plus 13 non-PF firms from the old list.
- **People:** 368 total across 226 firms (142 firms with 2 people, 84 with 1).
  - By title group: top_exec 217, director_other 121, leasing_lead 30.
  - By source: 342 new, 26 from the old list.
- **Old Exa list:** 39 of 181 still qualify (26 kept as-is, 13 re-found by the new search). 142 dropped: 48 not Dubai, 35 under 10 agents on PF, 32 at LinkedIn 1–10 firms, 12 over the per-firm cap, 7 size unverifiable, 6 title not on the list, 2 no longer at the firm.
- **Spend:** $5.25 total. HarvestAPI $5.14, Blitz $0.10, AnyAPI $0.0014, Exa ~$0, PF $0. treg balance left: $4.33.
- **Main doubts:** few leasing heads exist (30), so the second slot is often a Sales Director. Holiday-home and PM operators are under-counted by the PF agent-count rule. CBRE was dropped on the rule.
