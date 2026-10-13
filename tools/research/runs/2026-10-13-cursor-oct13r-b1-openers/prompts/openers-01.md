Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-13-cursor-oct13r-b1-openers

Write ONE opener per person below: the single personalized line of a sales email.

- One or two sentences, written fresh for this prospect from the facts. Never a fill-in-the-blank sentence.
- Name exactly one listing, the listing_name given (the body that follows says "that listing").
- Use only the facts below. No invented numbers: every number you write must appear in that person's facts. Never round, never guess a day count.
- No em dashes or en dashes.
- If you name the firm at all, use the name people say ("Atrium"), never its full name ("Atrium Management Company"). Luka, 2026-10-12: never the entire company name in any email.
- Never explain their business to them: state the fact, never diagnose why it happened.
- Never a question: no question mark anywhere. The body asks the email's one question at the end.
- Pick the one fact that makes the strongest plain observation for this firm; do not recite every fact.
- Leasing managers and leasing agents (level L2 or L1): only say the listing is up, with the listing as the subject of the sentence ("829 Blue Hill Ln is up for rent over in Atlanta."). No how long it has been up, no day count, no price cuts, no vacancy count: to them it reads like a dig at their team. Owners and heads of leasing (L4, L3) may say how long it has been up or mention price cuts.
- A day count is true on the research date and grows every day after. Prefer the listed month ("listed since mid July") when the facts give the date, or give the count as is; never add days.
- Never narrate how you found it (no saw / read / noticed / came across / caught / stumbled on / checked out).
- Vary the sentence shape across the batch: no two openers start with the same three words.
- Keep the case you would type it in: the opener is its own paragraph, sent exactly as written.
- Hold instead of writing when this person must get no email: set "hold" to the reason and leave "opener" empty. Use hold when the person left the firm or is deceased, the listing is gone, not theirs, commercial or up 70+ days, or the firm is outside the ICP. Otherwise leave "hold" empty.

For this batch: State the fact; never diagnose why it happened, and never ask a question (the email asks its one question at the end). Pick the one fact that makes the strongest plain observation for this firm; do not recite every fact.

## The people

### 2e2ebeb8-2b69-45d0-a1f8-0b463a3a4f0e
- first name: Lexi
- job title: Leasing Manager
- persona / level: Leasing manager / L2
- firm domain: hillsproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; hillsproperties.com/apartments/in/fishers/wellington-place/ embeds a live RentCafeV2 floor-plan JSON blob (curl, 2026-10-13) showing 7 floor plans with vacancy counts: Gorham 3, Heritage 0, Lenox 12, Mikasa 6, Cartier 0, Wedgewood 1, Monroe Townhome 2 (24 vacant units total), with date_available_first for Lenox = 2026-08-08. HILLS Properties' own site lists 25+ apartment communities across IN, KY and OH. · source: (derived, no url)
  - listing_name: the Lenox floor plan at Wellington Place · evidence: Found on hillsproperties.com itself (the firm's own property page), which embeds live RentCafeV2 floor-plan data naming the community 'Wellington Place' at this exact address, confirming it is HILLS Properties' own feed. Still on the firm feed today. · source: https://www.hillsproperties.com/apartments/in/fishers/wellington-place/

### 128cb8d6-4e88-41da-8282-f25fda7d6df8
- first name: Andrew
- job title: Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: hillsproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; hillsproperties.com/apartments/in/fishers/wellington-place/ embeds a live RentCafeV2 floor-plan JSON blob (curl, 2026-10-13) showing 7 floor plans with vacancy counts: Gorham 3, Heritage 0, Lenox 12, Mikasa 6, Cartier 0, Wedgewood 1, Monroe Townhome 2 (24 vacant units total), with date_available_first for Lenox = 2026-08-08. HILLS Properties' own site lists 25+ apartment communities across IN, KY and OH. · source: (derived, no url)
  - listing_name: the Lenox floor plan at Wellington Place · evidence: Found on hillsproperties.com itself (the firm's own property page), which embeds live RentCafeV2 floor-plan data naming the community 'Wellington Place' at this exact address, confirming it is HILLS Properties' own feed. Still on the firm feed today. · source: https://www.hillsproperties.com/apartments/in/fishers/wellington-place/

### 78a48e70-3984-479c-89c1-a851c17d7d19
- first name: Ronnie
- job title: CEO
- persona / level: C-suite / L4
- firm domain: paramountassets.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; paramountassets.com links to 6 'Flats' buildings in Newark, NJ (Clinton, Halston, William, Netherwood, Frontier, Central) under The Flats Collection. williamflats.com is a JS-rendered Wix site that did not expose live unit data to curl/Exa fetch, so availability was confirmed via aggregators matching the same address: Zillow (zillow.com/apartments/newark-nj/williams-flats/CpTBXf/, 2 units available, e.g. Unit 210 available 'Now', Unit 410 available 9/1/2026) and HotPads (hotpads.com/williams-flats-newark-nj-07102-24skmrb/pad, 5 one-bedrooms available from $2,200). Clinton Flats similarly shows 2-6 available units on HotPads/Highrises/Realtor.com. · source: (derived, no url)
  - listing_name: a unit at William Flats · evidence: William Flats is one of 'The Flats Collection' promoted directly on paramountassets.com's homepage and /theflatscollection/ page; sibling buildings in the same collection (Clinton Flats, Halston Flats, same leasing phone 201-858-8182) are explicitly signed 'By: Paramount Assets LLC' on their own sites, and the William Flats address (15 William Street, Newark, NJ 07102) matches paramountassets.com's link exactly. · source: https://www.zillow.com/apartments/newark-nj/williams-flats/CpTBXf/

### 7707c6b0-61e9-434f-8b4b-1ae700077ce4
- first name: B
- job title: Vice President, Residential
- persona / level: Head of operations / L3
- firm domain: gciresidential.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Re-fetched the gciresidential.com Legacy Union Square floorplans page today (2026-10-13, Exa working, no 403 this time): confirmed live, full address 201 Kenbrook Way, Davenport, FL 33896, A1 1-bed/1-bath/772 sqft starting at $1,390. GCI operates several other 'Legacy'-branded communities on its own site with current availability: Legacy Rochester Hills (MI), Legacy Ballantyne (NC), Legacy Gateway (FL), Liberty Hill (OH), Cypress Grand (FL), and Legacy Concord (NC) -- an apartment-community operator, so no per-unit days-on-market figures exist anywhere on the site. · source: (derived, no url)
  - listing_name: the A1 1-bed at Legacy Union Square · evidence: Page is on GCI Residential's own domain (gciresidential.com), naming the community as theirs, with the A1 1-bedroom floor plan shown starting at $1,390/mo and a live 'Check Availability' action today. Still on the firm feed today. · source: https://www.gciresidential.com/apartments/fl/davenport/legacy-union-square-orlando-apartments/floorplans

### 71bdd704-6645-4411-8c03-f1f3b963995b
- first name: Javier
- job title: Director of Operations
- persona / level: Head of operations / L3
- firm domain: paramountassets.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; paramountassets.com links to 6 'Flats' buildings in Newark, NJ (Clinton, Halston, William, Netherwood, Frontier, Central) under The Flats Collection. williamflats.com is a JS-rendered Wix site that did not expose live unit data to curl/Exa fetch, so availability was confirmed via aggregators matching the same address: Zillow (zillow.com/apartments/newark-nj/williams-flats/CpTBXf/, 2 units available, e.g. Unit 210 available 'Now', Unit 410 available 9/1/2026) and HotPads (hotpads.com/williams-flats-newark-nj-07102-24skmrb/pad, 5 one-bedrooms available from $2,200). Clinton Flats similarly shows 2-6 available units on HotPads/Highrises/Realtor.com. · source: (derived, no url)
  - listing_name: a unit at William Flats · evidence: William Flats is one of 'The Flats Collection' promoted directly on paramountassets.com's homepage and /theflatscollection/ page; sibling buildings in the same collection (Clinton Flats, Halston Flats, same leasing phone 201-858-8182) are explicitly signed 'By: Paramount Assets LLC' on their own sites, and the William Flats address (15 William Street, Newark, NJ 07102) matches paramountassets.com's link exactly. · source: https://www.zillow.com/apartments/newark-nj/williams-flats/CpTBXf/

This batch has 5 people; your people array must have exactly 5 entries with these record_ids: 2e2ebeb8-2b69-45d0-a1f8-0b463a3a4f0e, 128cb8d6-4e88-41da-8282-f25fda7d6df8, 78a48e70-3984-479c-89c1-a851c17d7d19, 7707c6b0-61e9-434f-8b4b-1ae700077ce4, 71bdd704-6645-4411-8c03-f1f3b963995b.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-13-cursor-oct13r-b1-openers/responses/openers-01.json
Write that JSON file and nothing else.
