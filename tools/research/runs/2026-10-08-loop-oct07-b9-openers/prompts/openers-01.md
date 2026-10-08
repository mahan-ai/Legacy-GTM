Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 2 · run 2026-10-08-loop-oct07-b9-openers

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

### 039f6e9d-bd27-40b6-816b-af0d58123749
- first name: Debbie
- job title: President/Owner
- persona / level: C-suite / L4
- firm domain: realtyroundup.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Realty Roundup's own feed (realtyroundup.api.findigs.com/listings), fetched 2026-10-08, lists 4003 Ews Woods Blvd, Stockton, CA 95206 as 'Available Now' at $2,695. Zillow's price history for that address (https://www.zillow.com/homes/4003-Ews-Woods-Blvd-Stockton,-CA-95206_rb/) shows '8/7/2026 Listed for rent $2,750' then '9/9/2026 Price change $2,695', with no removal event since -- today (2026-10-08) minus 8/7/2026 = 62 days, inside the 30-69 window. · source: (derived, no url)
  - listing_name: 4003 Ews Woods Blvd · evidence: Address, rent, and description match Realty Roundup's own live feed (realtyroundup.api.findigs.com/listings, listed as 'Spacious Four Bedroom Home in Western Ranch'), which carries DRE#00656926 (Realty Roundup's license). Zillow's current rent ($2,695, after the 9/9/2026 price change) matches the feed's listed rent exactly. Still on the firm feed today. · source: https://www.zillow.com/homes/4003-Ews-Woods-Blvd-Stockton,-CA-95206_rb/
  - listing_days: 62 · evidence: zillow_listed_for_rent; 2026-10-08 minus listed 2026-08-07 · source: https://www.zillow.com/homes/4003-Ews-Woods-Blvd-Stockton,-CA-95206_rb/

### c50fd096-3cb8-4e4b-9db1-e8a94f1b8eb9
- first name: Kenneth
- job title: Owner
- persona / level: C-suite / L4
- firm domain: mo2properties.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Mo2's own AppFolio feed (motwoprop.appfolio.com/listings) shows 5 real unit listings (excluding two $0 'General Application' placeholder entries). The Cortland St #3R unit's description notes it is 'Available as early as 9/14 and flexible until 10/31' with an unusually long acceptable lease-end window (spring/summer 2027 or 2028), suggesting it has been sitting open longer than the other units, which made it the pick. Zillow has no active rental listing for this address (shows 'Off market'), and no MLS/Zumper/HotPads days figure was found within budget, so no explicit days number could be sourced. · source: (derived, no url)
  - listing_name: 3043 W. Cortland St. #3R · evidence: Listed on Mo2 Properties' own AppFolio rental-listings feed (motwoprop.appfolio.com/listings), linked from mo2properties.com/available-rentals/. Still on the firm feed today. · source: https://motwoprop.appfolio.com/listings/detail/745c22a2-d03a-4bc2-8c03-1cdbcd44adc4

### d5b4e8df-f979-441f-817e-9eee7e7b7e11
- first name: Mike
- job title: Owner
- persona / level: C-suite / L4
- firm domain: transwest.us
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Transwest Properties' own map page (transwest.us/map/) is a JS-rendered search widget that did not expose community names to the fetch tool, but CollegeRentals.com's Transwest company page lists 'Rio Cancion' (East River Road, Tucson, AZ 85701) as '1-2 Bed Available Now', attributed to Transwest Properties, Inc. Transwest is an apartment-community operator (per its own homepage and LinkedIn profile), so no per-unit days-on-market figure exists. · source: (derived, no url)
  - listing_name: Rio Cancion · evidence: Listed under Transwest Properties, Inc.'s company profile on CollegeRentals.com, which names Transwest as the managing company for this community, consistent with Transwest's own site describing itself as managing multifamily communities in Arizona and Oklahoma. Still on the firm feed today. · source: https://www.collegerentals.com/company-transwest-properties-inc

### 20504e05-cfc1-4487-a269-a043056f8098
- first name: Mason
- job title: Leasing Manager
- persona / level: Leasing manager / L2
- firm domain: sylopm.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; SYLO (Portland, OR) is a boutique apartment-community operator with 8 named properties found on its own site (BD52, Sunshine, Monroe, 30K, Weidler, 2424, Northwood, Holmes Park Townhomes); the 2424 page markets it as a currently leasing 9-unit building, but no street number or per-unit days figure is published. · source: (derived, no url)
  - listing_name: 2424 · evidence: sylopm.com/2424 is SYLO's own property page for a building it manages and leases directly; the page shares the same contact details (hello@sylopm.com, 971-347-3166) as SYLO's main site. Still on the firm feed today. · source: http://www.sylopm.com/2424

### 37b6f640-12c9-4953-acd8-2a788c6169dd
- first name: Brooke
- job title: Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: icmproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; icm.appfolio.com/listings/ shows dozens of scattered-site Chicago units under ICM's own feed; this unit has no future 'Available <date>' caveat (implying already available) and no posted days-on-market figure. Zillow's profile for the same address (zillow.com/homes/3708-N-Sheffield-Ave-307-Chicago,-IL-60613_rb/) shows 'Off market' with no price history or Listed-for-rent row. · source: (derived, no url)
  - listing_name: 3708 N. Sheffield Ave #307 · evidence: Listed on ICM Properties' own AppFolio feed (icm.appfolio.com); the detail page footer reads 'ICM Properties has been proudly managing apartments since 1966. Call ICM Properties for details or to arrange a showing at 773 549-5443,' matching the firm's own phone number. Still on the firm feed today. · source: https://icm.appfolio.com/listings/detail/6910b0c7-369b-4f81-92c5-7961280140b8

### b2fe6443-4dcc-4374-ba74-0e419364bb9e
- first name: Meena
- job title: leasing consultant
- persona / level: Leasing agent / L1
- firm domain: sylopm.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; SYLO (Portland, OR) is a boutique apartment-community operator with 8 named properties found on its own site (BD52, Sunshine, Monroe, 30K, Weidler, 2424, Northwood, Holmes Park Townhomes); the 2424 page markets it as a currently leasing 9-unit building, but no street number or per-unit days figure is published. · source: (derived, no url)
  - listing_name: 2424 · evidence: sylopm.com/2424 is SYLO's own property page for a building it manages and leases directly; the page shares the same contact details (hello@sylopm.com, 971-347-3166) as SYLO's main site. Still on the firm feed today. · source: http://www.sylopm.com/2424

### d648f51b-96a8-4ce8-bb84-2ff9e0495183
- first name: Jamie
- job title: Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: realtyroundup.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Realty Roundup's own feed (realtyroundup.api.findigs.com/listings), fetched 2026-10-08, lists 4003 Ews Woods Blvd, Stockton, CA 95206 as 'Available Now' at $2,695. Zillow's price history for that address (https://www.zillow.com/homes/4003-Ews-Woods-Blvd-Stockton,-CA-95206_rb/) shows '8/7/2026 Listed for rent $2,750' then '9/9/2026 Price change $2,695', with no removal event since -- today (2026-10-08) minus 8/7/2026 = 62 days, inside the 30-69 window. · source: (derived, no url)
  - listing_name: 4003 Ews Woods Blvd · evidence: Address, rent, and description match Realty Roundup's own live feed (realtyroundup.api.findigs.com/listings, listed as 'Spacious Four Bedroom Home in Western Ranch'), which carries DRE#00656926 (Realty Roundup's license). Zillow's current rent ($2,695, after the 9/9/2026 price change) matches the feed's listed rent exactly. Still on the firm feed today. · source: https://www.zillow.com/homes/4003-Ews-Woods-Blvd-Stockton,-CA-95206_rb/
  - listing_days: 62 · evidence: zillow_listed_for_rent; 2026-10-08 minus listed 2026-08-07 · source: https://www.zillow.com/homes/4003-Ews-Woods-Blvd-Stockton,-CA-95206_rb/

### f7c7a1b2-15e8-4fc4-a6ca-9c6deb032f82
- first name: Mary
- job title: Broker, Owner
- persona / level: C-suite / L4
- firm domain: capstone-properties.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Capstone's own site markets current availability at Wayland Manor (500 Angell St); third-party listing sites (apartments.com, apartmentfinder.com) show it as an active ~109-unit community with units open now, but as an apartment-community operator Capstone has no per-unit days-on-market figure on its own channel. · source: (derived, no url)
  - listing_name: Wayland Manor · evidence: capstone-properties.com/wayland-square advertises 'Available in busy Wayland Square - 500 Angell Street'; the property's own contact page (waylandmanor.com/contact) lists the email office.wayland@capstone-properties.com, confirming Capstone manages this community directly. Still on the firm feed today. · source: https://capstone-properties.com/wayland-square/

### 51164417-085b-4e22-a658-f1ad41916a26
- first name: Myia
- job title: Leasing Agent
- persona / level: Leasing agent / L1
- firm domain: yourmetropolitan.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; yourmetropolitan.appfolio.com/listings/listings shows dozens of units across multiple named apartment communities (Bala, Narberth Square, Highgate, Doylestown, Runnemede, Marlton, etc.) with only forward-looking 'Available <date>' fields, consistent with an apartment-community operator that carries no per-unit days-on-market signal. · source: (derived, no url)
  - listing_name: the one-bedroom at Metropolitan Bala · evidence: Listed on yourmetropolitan.appfolio.com, Metropolitan Management's own AppFolio feed; the unit's description explicitly names 'metropolitan bala' as the community, matching the firm's branding and its contact page listing a Bala property manager. Still on the firm feed today. · source: https://yourmetropolitan.appfolio.com/listings/listings

### 87c8a33c-0704-4a08-8e43-e7885bceac6e
- first name: Keegan
- job title: Leasing Agent
- persona / level: Leasing agent / L1
- firm domain: mo2properties.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Mo2's own AppFolio feed (motwoprop.appfolio.com/listings) shows 5 real unit listings (excluding two $0 'General Application' placeholder entries). The Cortland St #3R unit's description notes it is 'Available as early as 9/14 and flexible until 10/31' with an unusually long acceptable lease-end window (spring/summer 2027 or 2028), suggesting it has been sitting open longer than the other units, which made it the pick. Zillow has no active rental listing for this address (shows 'Off market'), and no MLS/Zumper/HotPads days figure was found within budget, so no explicit days number could be sourced. · source: (derived, no url)
  - listing_name: 3043 W. Cortland St. #3R · evidence: Listed on Mo2 Properties' own AppFolio rental-listings feed (motwoprop.appfolio.com/listings), linked from mo2properties.com/available-rentals/. Still on the firm feed today. · source: https://motwoprop.appfolio.com/listings/detail/745c22a2-d03a-4bc2-8c03-1cdbcd44adc4

This batch has 10 people; your people array must have exactly 10 entries with these record_ids: 039f6e9d-bd27-40b6-816b-af0d58123749, c50fd096-3cb8-4e4b-9db1-e8a94f1b8eb9, d5b4e8df-f979-441f-817e-9eee7e7b7e11, 20504e05-cfc1-4487-a269-a043056f8098, 37b6f640-12c9-4953-acd8-2a788c6169dd, b2fe6443-4dcc-4374-ba74-0e419364bb9e, d648f51b-96a8-4ce8-bb84-2ff9e0495183, f7c7a1b2-15e8-4fc4-a6ca-9c6deb032f82, 51164417-085b-4e22-a658-f1ad41916a26, 87c8a33c-0704-4a08-8e43-e7885bceac6e.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/d67b67e4-73e7-48d3-a66b-5b1f1e45e542/scratchpad/wt-b9/tools/research/runs/2026-10-08-loop-oct07-b9-openers/responses/openers-01.json
Write that JSON file and nothing else.
