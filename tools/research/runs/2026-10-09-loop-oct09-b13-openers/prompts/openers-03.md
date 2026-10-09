Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-09-loop-oct09-b13-openers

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
- Hold instead of writing when this person must get no email: set "hold" to the reason and leave "opener" empty. Use hold when the person left the firm or is deceased, the listing is gone, not theirs, commercial or up 70+ days, or the firm is outside the ICP. Otherwise leave "hold" empty.

For this batch: State the fact; never diagnose why it happened, and never ask a question (the email asks its one question at the end). Pick the one fact that makes the strongest plain observation for this firm; do not recite every fact.

## The people

### 3b93bbec-f4cb-497d-8b47-f96a1e58d395
- first name: Ken
- job title: Director Of Leasing
- persona / level: Head of leasing / L3
- firm domain: trihill.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; ShowMeTheRent's Tri-Hill Management LLC company page lists '1810 Venango Street, LLC' at 1810 E Venango St, Philadelphia with 4 units. Zillow's price history for unit #103 shows the latest 'Listed for rent' event on 8/25/2026 (a prior Bright MLS listing from 7/1/2026 was removed 7/7/2026), giving 45 days as of 2026-10-09. Page also notes 'Available now' and '4 available units in this apartment building'. · source: (derived, no url)
  - listing_name: 1810 Venango St #103 · evidence: Zillow's building-details field names the owner/manager as '1810 Venango Street, LLC', which is one of the owning LLCs grouped on ShowMeTheRent.com's company page for Tri-Hill Management LLC (trihill.com's own availability page is JS-rendered and returned no listings to a direct fetch). Still on the firm feed today. · source: https://www.zillow.com/homes/1810-East-Venango-Street-Philadelphia,-PA-19134_rb/
  - listing_days: 45 · evidence: zillow_listed_for_rent; 2026-10-09 minus listed 2026-08-25 · source: https://www.zillow.com/homes/1810-East-Venango-Street-Philadelphia,-PA-19134_rb/

### 0648347b-f4e7-411b-ab27-e0fc2bd8a25f
- first name: Jake
- job title: Operations Director
- persona / level: Head of operations / L3
- firm domain: cornerstoneapartments.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Cornerstone Apartment Services (cornerstoneapartments.com) is a Denver apartment-community operator managing 325+ properties. University Hills Townhomes is a brand-new (2026-built) community on their own site with 9 available 3-bedroom units marked 'Available Now', and RentCafe's page for the same address confirms management by 'Cornerstone Apartment Services'. No per-unit days-on-market number exists, consistent with apartment-community = no_days. · source: (derived, no url)
  - listing_name: the 3-bed townhome at University Hills Townhomes · evidence: Cornerstone's own site (cornerstoneapartments.com/our-buildings/university-hills-townhomes/) lists University Hills Townhomes with 9 available units and 'Professionally managed by STOLADI' is not applicable here -- RentCafe's listing for this address explicitly states 'Property managed by: Cornerstone Apartment Services', matching the firm (cornerstoneapartments.com 'About Us' names itself 'Cornerstone Apartment Services'). Still on the firm feed today. · source: https://cornerstoneapartments.com/our-buildings/university-hills-townhomes/

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: 3b93bbec-f4cb-497d-8b47-f96a1e58d395, 0648347b-f4e7-411b-ab27-e0fc2bd8a25f.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b13-openers/responses/openers-03.json
Write that JSON file and nothing else.
