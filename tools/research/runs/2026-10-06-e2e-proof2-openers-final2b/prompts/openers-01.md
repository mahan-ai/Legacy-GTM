Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-06-e2e-proof2-openers-final2b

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

### c7e0f008-258e-4e96-9e9a-229d39db9e4c
- first name: Lauri
- job title: President
- persona / level: C-suite / L4
- firm domain: centerstonemgt.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; centerstonemgt.com/contact_us.html names StoneLake, The Fountains and Savannah Oaks (Lubbock) plus Bent Oaks and Centre Oaks (Dallas/Fort Worth) as Centerstone's own apartment communities, each with its own community email/phone. Two of those communities' own leasing sites show live, dated availability today: stonelakeapartments.net (Floor Plan F, 2 units available, $920-$975/mo) and The Fountains' prospectportal.com page (2BD-2BA floor plan, 3 units available, $990-$1,090/mo). As an apartment-community operator, no per-unit days-on-market figure exists for any of these. · source: (derived, no url)
  - listing_name: the 1-bed at Stonelake Apartment Homes · evidence: centerstonemgt.com/contact_us.html lists StoneLake (7414 Elgin Avenue, Lubbock, TX, phone 806-745-6884, email info@stonelakeapartments.net) as one of Centerstone Management Corporation's own Lubbock communities; the community's own site stonelakeapartments.net shows Floor Plan F (1bd/1ba) with 2 available units priced $920-$975/month as of this check. Realtor.com's listing for the same address (7414 Elgin Ave) also names 'Managed By Centerstone Management Corp'. Still on the firm feed today. · source: https://www.stonelakeapartments.net/lubbock/stonelake-apartment-homes/conventional/

### 3cb83bdb-6a7d-43b0-9f35-2bf8a58fe4d5
- first name: Martin
- job title: Broker in Charge
- persona / level: C-suite / L4
- firm domain: pointerealtygroup.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; pointerentals.com/south-hill-homes-for-rent (Pointe Realty Group's live rental feed, run by property manager Kim Smiley out of South Hill, VA) lists 19 current rental addresses. Checking the oldest-looking ones against Zillow (zip-qualified _rb URLs, city confirmed as South Hill/Clarksville/Chase City/Bracey/Red Oak VA): 110 N Mecklenburg Ave's price-history table shows 'Listed for rent $1,850' on 8/4/2026 with no later relist row, so today (2026-10-06) minus that date = 63 days, inside the 30-69 window and the oldest such figure found among the firm's listings. Other checked listings were either too young (201 South Hill Ave 5 days, 112 N Maple Lane 24 days, 1114 Goodes Ferry 46 days, 762 Lakefront Dr 8 days, 201 Lost Forest Rd 11 days, 3464 Plank Rd 21 days, 177 Staunton River Rd 11 days) or too old to ever pick (283 Whitetail Run 125 days, 1712 Draper Rd 77 days, 610 Virginia Ave #109/The Royster 113 days, 1035 Roark St clearly 70+ days of continuous unreset price changes). · source: (derived, no url)
  - listing_name: 110 N Mecklenburg Ave · evidence: Address appears on pointerentals.com/south-hill-homes-for-rent (Pointe Realty Group's own rental feed) as a $1,500/mo 1bd/1ba single-family home; the matching Zillow rental page's own description states 'Pointe Realty Group requires all prospective applicants to complete the rental application before any showings are scheduled.' Still on the firm feed today. · source: https://www.zillow.com/homes/110-N-Mecklenburg-Avenue-South-Hill,-VA-23970_rb/
  - listing_days: 63 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-04 · source: https://www.zillow.com/homes/110-N-Mecklenburg-Avenue-South-Hill,-VA-23970_rb/

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: c7e0f008-258e-4e96-9e9a-229d39db9e4c, 3cb83bdb-6a7d-43b0-9f35-2bf8a58fe4d5.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-proof2-openers-final2b/responses/openers-01.json
Write that JSON file and nothing else.
