Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 2 · run 2026-10-06-e2e-proof2-openers-2

Write ONE opener per person below: the single personalized line of a sales email.

- One or two sentences, written fresh for this prospect from the facts. Never a fill-in-the-blank sentence.
- Name exactly one listing, the listing_name given (the body that follows says "that listing").
- Use only the facts below. No invented numbers: every number you write must appear in that person's facts. Never round, never guess a day count.
- No em dashes or en dashes.
- Never explain their business to them: state the fact, never diagnose why it happened.
- Never a question: no question mark anywhere. The body asks the email's one question at the end.
- Pick the one fact that makes the strongest plain observation for this firm; do not recite every fact.
- Leasing managers and leasing agents (level L2 or L1): only say the listing is up, with the listing as the subject of the sentence ("829 Blue Hill Ln is up for rent over in Atlanta."). No how long it has been up, no day count, no price cuts, no vacancy count: to them it reads like a dig at their team. Owners and heads of leasing (L4, L3) may say how long it has been up or mention price cuts.
- A day count is true on the research date and grows every day after. Prefer the listed month ("listed since mid July") when the facts give the date, or give the count as is; never add days.
- Never narrate how you found it (no saw / read / noticed / came across / caught / stumbled on / checked out).
- Vary the sentence shape across the batch: no two openers start with the same three words.
- Keep the case you would type it in: the opener is its own paragraph, sent exactly as written.

For this batch: State the fact; never diagnose why it happened, and never ask a question (the email asks its one question at the end). Pick the one fact that makes the strongest plain observation for this firm; do not recite every fact.

## The people

### 470fe3a8-000d-4771-9665-0a48e61a0c7a
- first name: Keith
- job title: Owner
- persona / level: C-suite / L4
- firm domain: progressiveurban.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Progressive Urban Property Management (clevelandpupm.com, a division of Progressive Urban Real Estate, Cleveland OH since 1986) lists live rentals on Buildium (progressiveurbanpm.managebuilding.com/Resident/Public/Rentals). 664 East 96th Street, Cleveland OH was 'Listed for rent' on Zillow 8/6/2026 (61 days as of 2026-10-06), matching PUPM's own feed listing for the same address, rent, and description. · source: (derived, no url)
  - listing_name: 664 East 96th Street · evidence: Address, rent ($1,295), and description ('Beautifully Updated 5-Bedroom Single-Family Home...Voucher Friendly') match verbatim between Progressive Urban Property Management's own Buildium feed listing and the Zillow for-rent listing for the same address. Still on the firm feed today. · source: https://www.zillow.com/homes/664-E-96th-St-Cleveland,-OH-44108_rb/
  - listing_days: 61 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-06 · source: https://www.zillow.com/homes/664-E-96th-St-Cleveland,-OH-44108_rb/

### 7852fa48-6763-45dd-aa37-4f9e3300d9a7
- first name: Mary
- job title: Owner
- persona / level: C-suite / L4
- firm domain: statewideenterprises.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Statewide Enterprises (LA apartments, AppFolio feed statewideenterprises.appfolio.com/listings/listings, ~122 listing entries in the feed's own JSON) manages many scattered small apartment buildings per-address. Of 12 addresses checked on Zillow, most had no active Zillow rental page (off-market/price-unknown); 733 S. Coronado St #302 showed 'Listed for rent' 2026-09-01 (35 days, within the 30-69 window) and 669 S. Union Ave #312 showed 'Listed for rent' 9/17/2026 (19 days, too recent to count as with_days). · source: (derived, no url)
  - listing_name: 733 S. Coronado St. #302 · evidence: Address appears verbatim in Statewide Enterprises' own AppFolio feed JSON (listing_id 3665, rent_range $1,450) fetched 2026-10-06; Zillow's current price ($1,450 as of 9/25/2026) matches exactly, and the ad text matches Statewide's boilerplate ('6 or 12 month lease...on approved credit'). Still on the firm feed today. · source: https://www.zillow.com/homes/733-S-Coronado-St-302-Los-Angeles,-CA-90057_rb/
  - listing_days: 35 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-09-01 · source: https://www.zillow.com/homes/733-S-Coronado-St-302-Los-Angeles,-CA-90057_rb/

### 7de4c076-ca87-4e4f-b732-e0b032d9e528
- first name: Nesterine
- job title: Broker/Owner
- persona / level: C-suite / L4
- firm domain: blairrealtygroup.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Orchestrator review (gtm-hub-5d, 2026-10-06): the worker found no own feed (Blair is MLS-only). MLS mirrors show 7633 Waterscape Dr, Groveland FL, status Active, list date Aug 18, 2026 (eXp "Aug 18, 2026 List Date"; Coldwell Banker "8/18/2026 Listed $2,200"), price cut to $2,000 on 8/22/2026 (raveis.com price history). New-build 3-bed townhome, Waterstone Townhomes. · source: (derived, no url)
  - listing_name: 7633 Waterscape Dr · evidence: MLS O6434639 "Listed by Blair Realty Group Inc" (coldwellbankerhomes.com/fl/groveland/7633-waterscape-dr/pid_73130160); Blair lists only through Stellar/MidFlorida MLS, no own feed. · source: https://www.exprealty.com/groveland-fl-real-estate/waterstone/7633-waterscape-dr
  - listing_days: 49 · evidence: mls_list_date; 2026-10-06 minus listed 2026-08-18 · source: https://www.exprealty.com/groveland-fl-real-estate/waterstone/7633-waterscape-dr

### d6e99697-e8bf-4a73-9ce7-dc37ef556b5e
- first name: Jan
- job title: Co Owner
- persona / level: C-suite / L4
- firm domain: texasbmg.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Bay Property Management Group Texas (BMG Texas, Austin + San Antonio) runs its own ShowMojo feed ('BMG Austin') plus baymanagementgroupaustin.appfolio.com, both per-address single-family/duplex rentals. Of several Austin addresses checked, 1507 Grayford Dr and 501 W 26th St #214 showed signs of being stale/very old listings (conflicting aggregator prices, 203+ days on one mirror) and were excluded as too old; 810 Banister Ln was only 17 days (too recent). 2906 Sweeney Lane #C showed Zillow 'Listed for rent' 2026-08-25 (42 days), within the 30-69 window and still live on BMG's own feed today. · source: (derived, no url)
  - listing_name: 2906 Sweeney Lane - C · evidence: ShowMojo listing titled '2906 Sweeney Lane - C, Austin, TX 78723 | BMG Austin' (agent David Andrade, BMG Austin), fetched 2026-10-06 showing 'Available now' at $975/mo; Zillow's description text matches verbatim and its latest price ($975 as of 9/30/2026) matches exactly. Still on the firm feed today. · source: https://www.zillow.com/homes/2906-Sweeney-Ln-C-Austin,-TX-78723_rb/
  - listing_days: 42 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-25 · source: https://www.zillow.com/homes/2906-Sweeney-Ln-C-Austin,-TX-78723_rb/

### 3ad3f83b-cb92-407f-b1e3-484d2e403058
- first name: Christopher
- job title: Leasing Manager
- persona / level: Leasing manager / L2
- firm domain: meetatrium.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; Atrium Management Company (meetatrium.com, Orlando FL; Irwin-style multi-community operator across FL/VA/TN/GA) lists ~300 live units on AppFolio, split between apartment-community buildings (unit-numbered addresses like Mission Club Blvd, Lake Margaret Drive, 500 Maury St, 7557 Arlington Expressway) and single-family/BTR homes with distinct street numbers. No per-address listing with an explicit 30-69 day signal was found: candidates were either under 30 days (2012 Chapman Oaks Dr, 7 days) or over 70 days (5125 Alumni Pl San Diego, 105 days; 5347 Blackwelder St #3, 131 days). · source: (derived, no url)
  - listing_name: 2012 Chapman Oaks Dr · evidence: Zillow listing text states 'This property is professionally managed by Atrium Management'; address and rent match Atrium's own AppFolio feed entry (atriummanagement.appfolio.com/listings, uid 82c9074a-9332-491d-8da8-9af9d12bfe88) scraped today. Still on the firm feed today. · source: https://www.zillow.com/homes/2012-Chapman-Oaks-Dr-Oviedo,-FL-32765_rb/

### be63ef73-0c1f-4178-b295-9bc1848e4c48
- first name: Donicia
- job title: Sales and Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: lrspropertymanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; LRS Realty & Management (lrsrm.appfolio.com/listings) has 99 live units today. 18550 Prairie St #6, Northridge CA was 'Listed for rent' on Zillow 8/7/2026 (60 days as of 2026-10-06), matching LRS's own AppFolio feed entry for the same address and rent. · source: (derived, no url)
  - listing_name: 18550 Prairie St #6 · evidence: Address (18550 Prairie St. - 6, Northridge, CA 91324) and rent ($1,695) match LRS's own AppFolio feed listing (lrsrm.appfolio.com/listings/detail/512a7a03-e8b1-4ace-8dc6-392bb09f5cab) scraped today; DRE#01832464 and the 'gated property with community pool' description template also match. Still on the firm feed today. · source: https://www.zillow.com/homes/18550-Prairie-St-6-Northridge,-CA-91324_rb/
  - listing_days: 60 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-07 · source: https://www.zillow.com/homes/18550-Prairie-St-6-Northridge,-CA-91324_rb/

### f2ad1014-0bfe-42a4-9649-a3de7bec2018
- first name: Solimar
- job title: Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: meetatrium.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; Atrium Management Company (meetatrium.com, Orlando FL; Irwin-style multi-community operator across FL/VA/TN/GA) lists ~300 live units on AppFolio, split between apartment-community buildings (unit-numbered addresses like Mission Club Blvd, Lake Margaret Drive, 500 Maury St, 7557 Arlington Expressway) and single-family/BTR homes with distinct street numbers. No per-address listing with an explicit 30-69 day signal was found: candidates were either under 30 days (2012 Chapman Oaks Dr, 7 days) or over 70 days (5125 Alumni Pl San Diego, 105 days; 5347 Blackwelder St #3, 131 days). · source: (derived, no url)
  - listing_name: 2012 Chapman Oaks Dr · evidence: Zillow listing text states 'This property is professionally managed by Atrium Management'; address and rent match Atrium's own AppFolio feed entry (atriummanagement.appfolio.com/listings, uid 82c9074a-9332-491d-8da8-9af9d12bfe88) scraped today. Still on the firm feed today. · source: https://www.zillow.com/homes/2012-Chapman-Oaks-Dr-Oviedo,-FL-32765_rb/

### 14672f22-3744-474d-8984-bbef9bb38142
- first name: David
- job title: Senior Leasing Agent
- persona / level: Leasing agent / L1
- firm domain: texasbmg.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Bay Property Management Group Texas (BMG Texas, Austin + San Antonio) runs its own ShowMojo feed ('BMG Austin') plus baymanagementgroupaustin.appfolio.com, both per-address single-family/duplex rentals. Of several Austin addresses checked, 1507 Grayford Dr and 501 W 26th St #214 showed signs of being stale/very old listings (conflicting aggregator prices, 203+ days on one mirror) and were excluded as too old; 810 Banister Ln was only 17 days (too recent). 2906 Sweeney Lane #C showed Zillow 'Listed for rent' 2026-08-25 (42 days), within the 30-69 window and still live on BMG's own feed today. · source: (derived, no url)
  - listing_name: 2906 Sweeney Lane - C · evidence: ShowMojo listing titled '2906 Sweeney Lane - C, Austin, TX 78723 | BMG Austin' (agent David Andrade, BMG Austin), fetched 2026-10-06 showing 'Available now' at $975/mo; Zillow's description text matches verbatim and its latest price ($975 as of 9/30/2026) matches exactly. Still on the firm feed today. · source: https://www.zillow.com/homes/2906-Sweeney-Ln-C-Austin,-TX-78723_rb/
  - listing_days: 42 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-25 · source: https://www.zillow.com/homes/2906-Sweeney-Ln-C-Austin,-TX-78723_rb/

### 5e534d9e-723e-4c7c-bbd9-660e47f7e1fd
- first name: James
- job title: Senior Leasing Agent
- persona / level: Leasing agent / L1
- firm domain: cclmanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Checked Zillow price history for 9 of CCL's oldest-looking live addresses. 1237 Sunfield St #2 (listed 6/15/2026 = 113 days), 1612 Packers Ave (listed 7/13/2026 = 85 days), and 333 W Mifflin St #3060 (listed 5/14/2026 = 145 days) are all 70+ days and were excluded per the rule against ever using a 70+ day listing. 1206 Spring St, Black Earth (listed 7/31/2026) computes to 67 days today (2026-10-06) — the oldest attributable live listing still under 70 — and it remains on CCL's own feed today with matching price and description. 7640 Valley View Rd, Verona (listed 8/20/2026 = 47 days) was also valid but younger. · source: (derived, no url)
  - listing_name: 1206 Spring St · evidence: CCL Management's own rental-properties page (cclmanagement.com/rental-properties/) lists this exact address as a 1 bed/1 bath upper unit at $1,150/month, 'AVAILABLE NOW' in Black Earth, WI. Zillow's rental page for the same address shows 'Listed for rent' on 7/31/2026 at $1,150, the same price, confirming the same listing. Still on the firm feed today. · source: https://www.zillow.com/homes/1206-Spring-St-Black-Earth,-WI-53515_rb/
  - listing_days: 67 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-07-31 · source: https://www.zillow.com/homes/1206-Spring-St-Black-Earth,-WI-53515_rb/

### 744bad53-b060-441b-9179-fb18e1848bd9
- first name: Chad
- job title: CEO/President
- persona / level: C-suite / L4
- firm domain: cclmanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Checked Zillow price history for 9 of CCL's oldest-looking live addresses. 1237 Sunfield St #2 (listed 6/15/2026 = 113 days), 1612 Packers Ave (listed 7/13/2026 = 85 days), and 333 W Mifflin St #3060 (listed 5/14/2026 = 145 days) are all 70+ days and were excluded per the rule against ever using a 70+ day listing. 1206 Spring St, Black Earth (listed 7/31/2026) computes to 67 days today (2026-10-06) — the oldest attributable live listing still under 70 — and it remains on CCL's own feed today with matching price and description. 7640 Valley View Rd, Verona (listed 8/20/2026 = 47 days) was also valid but younger. · source: (derived, no url)
  - listing_name: 1206 Spring St · evidence: CCL Management's own rental-properties page (cclmanagement.com/rental-properties/) lists this exact address as a 1 bed/1 bath upper unit at $1,150/month, 'AVAILABLE NOW' in Black Earth, WI. Zillow's rental page for the same address shows 'Listed for rent' on 7/31/2026 at $1,150, the same price, confirming the same listing. Still on the firm feed today. · source: https://www.zillow.com/homes/1206-Spring-St-Black-Earth,-WI-53515_rb/
  - listing_days: 67 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-07-31 · source: https://www.zillow.com/homes/1206-Spring-St-Black-Earth,-WI-53515_rb/

This batch has 10 people; your people array must have exactly 10 entries with these record_ids: 470fe3a8-000d-4771-9665-0a48e61a0c7a, 7852fa48-6763-45dd-aa37-4f9e3300d9a7, 7de4c076-ca87-4e4f-b732-e0b032d9e528, d6e99697-e8bf-4a73-9ce7-dc37ef556b5e, 3ad3f83b-cb92-407f-b1e3-484d2e403058, be63ef73-0c1f-4178-b295-9bc1848e4c48, f2ad1014-0bfe-42a4-9649-a3de7bec2018, 14672f22-3744-474d-8984-bbef9bb38142, 5e534d9e-723e-4c7c-bbd9-660e47f7e1fd, 744bad53-b060-441b-9179-fb18e1848bd9.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-proof2-openers-2/responses/openers-01.json
Write that JSON file and nothing else.
