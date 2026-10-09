Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-08-loop-oct08-b11-openers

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

### 49a09864-2413-439f-8d9d-28d680b6754c
- first name: Michelle
- job title: Vice President of Operations
- persona / level: Head of operations / L3
- firm domain: humphreymanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; humphreymanagement.com's homepage features '300 North Apartments' as a Featured Community; its own site (300northapartments.com) and an AffordableHousing.com listing both show Studio/1/2/3-bedroom units marked 'Available Now' as of today, with the 2BR unit at $1,297/mo. · source: (derived, no url)
  - listing_name: the 2-bed at 300 North Apartments · evidence: 300 North Apartments is listed as one of 4 'Featured Communities' on humphreymanagement.com's own homepage. Still on the firm feed today. · source: https://www.affordablehousing.com/baltimore-md/300-north-apartments-493222/

### aa566767-69de-4604-b85c-759f26beb09b
- first name: Andrew
- job title: Consultant
- persona / level: Leasing agent / L1
- firm domain: thehamiltoncompany.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Zillow's price history for 160 East Berkeley St Apt 501 shows the latest 'Listed for rent' event on 8/19/2026 (an 8/28/2026 row is a price change, not a relist), giving 50 days as of today 10/8/2026, still marked 'Available now'. 150 Camden St (listed 7/30/2026, 70 days) and 62 Boylston St (184 days) were checked and excluded as too old; 1078 Boylston St / MBH Apartments (listed 9/15/2026, 23 days) was too young for with_days. · source: (derived, no url)
  - listing_name: 160 East Berkeley Street · evidence: Matches Hamilton's own feed entry 'East Berkeley Street, 160' (160 East Berkeley Street, Boston, MA, $3,500-$5,575, phone 857-475-7943) on thehamiltoncompany.com/community-search-photo-view.aspx. Still on the firm feed today. · source: https://www.zillow.com/homes/160-East-Berkeley-Street-Boston,-MA-02118_rb/
  - listing_days: 50 · evidence: zillow_listed_for_rent; 2026-10-08 minus listed 2026-08-19 · source: https://www.zillow.com/homes/160-East-Berkeley-Street-Boston,-MA-02118_rb/

### cce34c7f-e3e7-487e-a5bf-c5ad6f3e9939
- first name: Ronald
- job title: Application Specialist
- persona / level: Leasing agent / L1
- firm domain: markrent.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; markrent.com/availability and markrent.com/home-2/ list 12 live rental addresses on the firm's own site: 20865 E Shetland St, 5833 W Chicago St, 3882 E Jasper Dr, 451 S Hawes Rd #77, 270 W Dana Drive, 1346 S Sabino Dr, 21657 Dietz Dr, 36413 N Tahanta Trail, 4025 W Carol Ave, 1073 S Hawk Lane, 7347 E Navarro Ave, 4813 N 73rd St #37. Checked three of these on Zillow (20865 E Shetland St, 5833 W Chicago St, 3882 E Jasper Dr); all three show only as off-market Zestimate pages, not active rental listings there, so no dated days signal could be sourced from Zillow/MLS/Zumper/HotPads within budget. The firm's Rentvine public-listings portal (markbrowerproperties.rentvine.com/portals/public/listings) is JS-rendered and returned no static listing content via curl. · source: (derived, no url)
  - listing_name: 20865 E Shetland St · evidence: Listed on markrent.com's own rentals page (markrent.com/rentals/20865-e-shetland-st/), the firm's branded listing feed, with 'Apply today!' CTA and Mark Brower Properties fee schedule. Still on the firm feed today. · source: https://markrent.com/rentals/20865-e-shetland-st/

### 5918076d-3154-41e9-abe0-17217ca3091c
- first name: Peter
- job title: Director of Leasing
- persona / level: Head of leasing / L3
- firm domain: thekregroup.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; KRE Group is an apartment-community operator (apartments.com: 25 communities, 8,261 units across NJ/PA); thekregroup.com/portfolio/residential/ lists ~19 of its own communities including 18 Park, 351 Marin, 485 Marin, Bay 151, Journal Squared. No per-unit days-on-market figures exist for this model, so category is no_days per the method's rule for apartment-community operators. · source: (derived, no url)
  - listing_name: 18 Park · evidence: 18 Park is listed on thekregroup.com/portfolio/residential/ as a KRE Group community ('With KRE Since 2014'); apartments.com's KRE Group PMC page shows it actively priced (Studio-1Bed $3,143-$3,845). Still on the firm feed today. · source: https://www.apartments.com/pmc/the-kre-group/snvpk97/

### d10953dc-9166-473e-abe2-f767cfb7a2c6
- first name: Richard
- job title: Director of Operations
- persona / level: Head of operations / L3
- firm domain: markrent.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; markrent.com/availability and markrent.com/home-2/ list 12 live rental addresses on the firm's own site: 20865 E Shetland St, 5833 W Chicago St, 3882 E Jasper Dr, 451 S Hawes Rd #77, 270 W Dana Drive, 1346 S Sabino Dr, 21657 Dietz Dr, 36413 N Tahanta Trail, 4025 W Carol Ave, 1073 S Hawk Lane, 7347 E Navarro Ave, 4813 N 73rd St #37. Checked three of these on Zillow (20865 E Shetland St, 5833 W Chicago St, 3882 E Jasper Dr); all three show only as off-market Zestimate pages, not active rental listings there, so no dated days signal could be sourced from Zillow/MLS/Zumper/HotPads within budget. The firm's Rentvine public-listings portal (markbrowerproperties.rentvine.com/portals/public/listings) is JS-rendered and returned no static listing content via curl. · source: (derived, no url)
  - listing_name: 20865 E Shetland St · evidence: Listed on markrent.com's own rentals page (markrent.com/rentals/20865-e-shetland-st/), the firm's branded listing feed, with 'Apply today!' CTA and Mark Brower Properties fee schedule. Still on the firm feed today. · source: https://markrent.com/rentals/20865-e-shetland-st/

### cea0745b-7a0f-4897-ad90-ab3439495cc6
- first name: Maureen
- job title: Leasing Director
- persona / level: Head of leasing / L3
- firm domain: nordblom.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; nordblom.com/property/linea-cambridge/ identifies Linea Cambridge (1 Whittemore Ave, Cambridge) as a Nordblom property; lineacambridge.com/floorplans/a1 shows one live, bookable unit with no explicit days-on-market figure, matching the apartment-community no_days rule. Nordblom's RentCafe test instance (nordblom.reslisting.com) appeared to be an unconfigured demo page, not used for attribution. · source: (derived, no url)
  - listing_name: the A1 1-bedroom at Linea Cambridge · evidence: Linea Cambridge is listed on nordblom.com/property/linea-cambridge/ as a Nordblom-managed community; its own leasing site lineacambridge.com shows Floor Plan A1 with '1 Apartment Available' (Apartment #412, starting $3,391). Still on the firm feed today. · source: https://www.lineacambridge.com/floorplans/a1

### 058d8299-4dc5-4660-9796-a9504695c337
- first name: Alison
- job title: Principal
- persona / level: C-suite / L4
- firm domain: keenermanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Keener Management's own site lists 58 currently available residences across its 17 historic Washington DC buildings. The Asher #203 (2BD/2BA, 850 sq ft, Dupont Circle) is marked 'Available Now' on Keener's own availability page and has a dedicated unit page confirming the firm's management. · source: (derived, no url)
  - listing_name: The Asher #203 · evidence: Listed directly on Keener Management's own availability page (keenermanagement.com/availability/), and the unit's own page states 'Professionally managed by Keener Management.' Still on the firm feed today. · source: https://keenermanagement.com/availability/listing/a1470989-c631-4897-b88c-a252f1f0e68c/

### 33744b44-0a95-4d8c-90f6-d8d1db8bafbb
- first name: Ashley
- job title: Director of Property Operations Louisiana & Mississippi
- persona / level: Head of operations / L3
- firm domain: stoagroup.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; stoagroup.com homepage/communities page lists Stoa's current portfolio including The Waters at Heritage; many other Stoa-built communities (e.g. Silver Oaks, Sweetwater, The Heights) are explicitly tagged 'Year Sold' on stoagroup.com, meaning Stoa no longer manages them, but The Waters at Heritage carries no such sold tag. · source: (derived, no url)
  - listing_name: The Waters at Heritage · evidence: stoagroup.com's own site lists The Waters at Heritage (Year Built 2023, no 'Year Sold' tag) among its current communities, and Apartments.com's dedicated 'Stoa Group' PMC page confirms it as part of Stoa's current 11-community, 3,070-unit portfolio with live 1-3BR pricing ($1,327-$1,902). Still on the firm feed today. · source: https://www.apartments.com/pmc/stoa-group/dvc9hdl/

### f4975bff-9f6b-4988-96ab-d5a6a3d91810
- first name: Katie
- job title: Director of Multifamily Operations
- persona / level: Head of operations / L3
- firm domain: thornhillproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; Thornhill Properties (Baltimore, est. 1986) manages a mix of named apartment communities (St. James Place at 301/319 W Franklin St, Whitelock Apartments, 1817 Maryland Ave) and scattered townhomes/offices, all on one AppFolio feed with ~20 current listings. Unit #311 at 301 W Franklin St shows 'Available 9/1/26', one of the oldest available-dates on the feed, but Zillow's page for this unit showed no rent price history/listing data to confirm a days-on-market figure. · source: (derived, no url)
  - listing_name: a 1-bed at St. James Place Apartments · evidence: Listed directly on Thornhill Properties' own AppFolio feed (thornhill.appfolio.com/listings), which is linked from thornhillproperties.com's 'Multifamily Leasing' section. Still on the firm feed today. · source: https://thornhill.appfolio.com/listings

### 1e197bcd-f666-4f30-9953-4ee3326f6e23
- first name: Cynthia
- job title: Designated Broker
- persona / level: C-suite / L4
- firm domain: northpacificproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Fetched northpacificpm.appfolio.com/listings directly on 2026-10-08 and confirmed 14 live listings, all per-address homes/units (no apartment-community feed). Checked Zillow (via Exa fetch, ZIP-qualified URLs) for the 6 oldest-looking candidates (20031 6th Ave NE Shoreline 98155, 12022 32nd Ave NE Unit B Seattle 98125, 2821 14th Ave W Unit 5 Seattle 98119, 8116 Linden Ave N Seattle 98103, 2231 Franklin Ave E 301 Seattle 98102, 406 NE 80th St Seattle 98115): each resolved to an 'Off market'/sale page or the wrong listing type, not a current Zillow rental price history. HotPads showed 20031 6th Ave NE as 'Listed Feb 3 ... taken off the market on 04/28/26' -- a prior, already-ended rental cycle, not the current live listing. Zumper's page for 20031 6th Ave NE (single-family) carries no 'Days on market' stat (that field only appears on Zumper's multi-unit building pages). No MLS mirror (Redfin/eXp/Coldwell Banker/Realtor.com) turned up a List Date for any of the checked addresses. · source: (derived, no url)
  - listing_name: 20031 6th Ave NE · evidence: Appears on North Pacific Properties' own AppFolio feed (northpacificpm.appfolio.com/listings); contact is karen@northpacificproperties.com per the listing description, matching the account domain. Still on the firm feed today. · source: https://northpacificpm.appfolio.com/listings

This batch has 10 people; your people array must have exactly 10 entries with these record_ids: 49a09864-2413-439f-8d9d-28d680b6754c, aa566767-69de-4604-b85c-759f26beb09b, cce34c7f-e3e7-487e-a5bf-c5ad6f3e9939, 5918076d-3154-41e9-abe0-17217ca3091c, d10953dc-9166-473e-abe2-f767cfb7a2c6, cea0745b-7a0f-4897-ad90-ab3439495cc6, 058d8299-4dc5-4660-9796-a9504695c337, 33744b44-0a95-4d8c-90f6-d8d1db8bafbb, f4975bff-9f6b-4988-96ab-d5a6a3d91810, 1e197bcd-f666-4f30-9953-4ee3326f6e23.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-b11-openers/responses/openers-03.json
Write that JSON file and nothing else.
