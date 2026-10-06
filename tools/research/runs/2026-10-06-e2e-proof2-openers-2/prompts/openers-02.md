Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-06-e2e-proof2-openers-2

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

### 3209e723-9aa5-4c13-b0fb-754f4d29c816
- first name: Bruce
- job title: CPM and Chief Executive Officer
- persona / level: C-suite / L4
- firm domain: beaumontco.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Beaumont Co.'s homepage and /properties/ page feature 3 Encino apartment buildings (5500, 5300, 5254 Newcastle Ave), each with its own property detail page on the firm's own site (e.g. beaumontco.com/property/casa-verde/, /property/encino-verde/). These are whole-building listings, not per-unit, consistent with an apartment-community operator. · source: (derived, no url)
  - listing_name: 5500 Newcastle Ave · evidence: Listed as a Featured Property on Beaumont Co.'s own homepage and /properties/ page, with its own property detail page ('casa-verde') at the same address and the same contact (Simon, 818-609-0808) given in both places. Still on the firm feed today. · source: https://www.beaumontco.com/property/casa-verde/

### cd48d4f7-d5a8-4d7c-a64d-e298b8378d9a
- first name: Paul
- job title: Leasing Executive
- persona / level: Leasing agent / L1
- firm domain: statewideenterprises.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Statewide Enterprises (LA apartments, AppFolio feed statewideenterprises.appfolio.com/listings/listings, ~122 listing entries in the feed's own JSON) manages many scattered small apartment buildings per-address. Of 12 addresses checked on Zillow, most had no active Zillow rental page (off-market/price-unknown); 733 S. Coronado St #302 showed 'Listed for rent' 2026-09-01 (35 days, within the 30-69 window) and 669 S. Union Ave #312 showed 'Listed for rent' 9/17/2026 (19 days, too recent to count as with_days). · source: (derived, no url)
  - listing_name: 733 S. Coronado St. #302 · evidence: Address appears verbatim in Statewide Enterprises' own AppFolio feed JSON (listing_id 3665, rent_range $1,450) fetched 2026-10-06; Zillow's current price ($1,450 as of 9/25/2026) matches exactly, and the ad text matches Statewide's boilerplate ('6 or 12 month lease...on approved credit'). Still on the firm feed today. · source: https://www.zillow.com/homes/733-S-Coronado-St-302-Los-Angeles,-CA-90057_rb/
  - listing_days: 35 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-09-01 · source: https://www.zillow.com/homes/733-S-Coronado-St-302-Los-Angeles,-CA-90057_rb/

### 9f796948-14ab-403d-af3a-3a7a4f9a521f
- first name: Joe
- job title: Director of Operations, San Diego
- persona / level: Head of operations / L3
- firm domain: lrspropertymanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; LRS Realty & Management (lrsrm.appfolio.com/listings) has 99 live units today. 18550 Prairie St #6, Northridge CA was 'Listed for rent' on Zillow 8/7/2026 (60 days as of 2026-10-06), matching LRS's own AppFolio feed entry for the same address and rent. · source: (derived, no url)
  - listing_name: 18550 Prairie St #6 · evidence: Address (18550 Prairie St. - 6, Northridge, CA 91324) and rent ($1,695) match LRS's own AppFolio feed listing (lrsrm.appfolio.com/listings/detail/512a7a03-e8b1-4ace-8dc6-392bb09f5cab) scraped today; DRE#01832464 and the 'gated property with community pool' description template also match. Still on the firm feed today. · source: https://www.zillow.com/homes/18550-Prairie-St-6-Northridge,-CA-91324_rb/
  - listing_days: 60 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-07 · source: https://www.zillow.com/homes/18550-Prairie-St-6-Northridge,-CA-91324_rb/

### 78370396-3e9e-4f4a-8984-f59dbd657c92
- first name: Gail
- job title: Principal
- persona / level: C-suite / L4
- firm domain: lrspropertymanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; LRS Realty & Management (lrsrm.appfolio.com/listings) has 99 live units today. 18550 Prairie St #6, Northridge CA was 'Listed for rent' on Zillow 8/7/2026 (60 days as of 2026-10-06), matching LRS's own AppFolio feed entry for the same address and rent. · source: (derived, no url)
  - listing_name: 18550 Prairie St #6 · evidence: Address (18550 Prairie St. - 6, Northridge, CA 91324) and rent ($1,695) match LRS's own AppFolio feed listing (lrsrm.appfolio.com/listings/detail/512a7a03-e8b1-4ace-8dc6-392bb09f5cab) scraped today; DRE#01832464 and the 'gated property with community pool' description template also match. Still on the firm feed today. · source: https://www.zillow.com/homes/18550-Prairie-St-6-Northridge,-CA-91324_rb/
  - listing_days: 60 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-07 · source: https://www.zillow.com/homes/18550-Prairie-St-6-Northridge,-CA-91324_rb/

This batch has 4 people; your people array must have exactly 4 entries with these record_ids: 3209e723-9aa5-4c13-b0fb-754f4d29c816, cd48d4f7-d5a8-4d7c-a64d-e298b8378d9a, 9f796948-14ab-403d-af3a-3a7a4f9a521f, 78370396-3e9e-4f4a-8984-f59dbd657c92.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-proof2-openers-2/responses/openers-02.json
Write that JSON file and nothing else.
