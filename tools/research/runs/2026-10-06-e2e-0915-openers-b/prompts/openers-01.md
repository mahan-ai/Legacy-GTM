Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-06-e2e-0915-openers-b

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

### 3a0a8d14-4341-4d37-b73f-4e7aac1be021
- first name: Robert
- job title: President / Owner
- persona / level: C-suite / L4
- firm domain: koelbelco.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; koelbelco.com's residential business is mostly a for-sale homebuilder (Violla, Montmere at Autrey Shores, Prelude at TAVA Waters, Rendezvous, The Keep, Grand Elk Golf Community are all homes/townhomes for sale, not rentals) plus a residential/affordable-rentals feed listing 10 properties, of which Forte at RidgeGate, Talus at RidgeGate, 8877 Eaton, Sienna on Sloans Lake, Garden Court at Yale Station, University Station and Ash Street are explicitly income-restricted/affordable or senior housing (subsidized waitlists, per each property's own koelbelco.com page). Tempo at Nine Mile Station is the one property confirmed as a market-rate (non-subsidized) rental, 255 units, actively advertised for lease on its own site temponinemileapts.com with a floor-plan/price search widget, but that widget is JS-rendered and returned no static per-unit availability or listed date. · source: (derived, no url)
  - listing_name: Tempo at Nine Mile Station · evidence: Linked from koelbelco.com/residential/affordable-rentals/ to koelbelco.com's own community page for Tempo, which links out to the community's own leasing site temponinemileapts.com (12150 E. Dartmouth Ave, Aurora CO, matching); Mile High Development's project page independently names Koelbel & Company as a developer partner and describes it as a '255 unit luxury market rate apartment community'. Still on the firm feed today. · source: https://www.koelbelco.com/communities/tempo/

### 70fbf108-5269-41dd-89a8-5587b2d455dc
- first name: Tanesha
- job title: Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: gallinacos.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; gallinacos.com redirects to www.gallinacompanies.com, whose title is 'Apartment Homes For Rental in Wisconsin & Florida | Gallina Companies' and whose /apartments/ page lists 15 owned communities across WI and FL (e.g. The Ideal, Hoff Apartments, LeSilve, Woodmere). Each community runs its own external leasing microsite (e.g. idealapartmentsmadison.com, hoffapartments.com) that is JS-rendered and shows no static per-unit availability or move-in dates, so no days-on-market figure could be sourced for any unit. · source: (derived, no url)
  - listing_name: The Ideal · evidence: Listed on gallinacompanies.com's own /apartments/ community directory (domain gallinacos.com redirects to gallinacompanies.com) and on the firm's own community page gallinacompanies.com/apartment/the-ideal-downtown/; the community's leasing site idealapartmentsmadison.com (901 Drake St, Madison WI) matches. Still on the firm feed today. · source: https://www.gallinacompanies.com/apartment/the-ideal-downtown/

### 038430df-6138-4265-af43-0c3fcf27135b
- first name: Joe
- job title: CEO
- persona / level: C-suite / L4
- firm domain: gallinacos.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; gallinacos.com redirects to www.gallinacompanies.com, whose title is 'Apartment Homes For Rental in Wisconsin & Florida | Gallina Companies' and whose /apartments/ page lists 15 owned communities across WI and FL (e.g. The Ideal, Hoff Apartments, LeSilve, Woodmere). Each community runs its own external leasing microsite (e.g. idealapartmentsmadison.com, hoffapartments.com) that is JS-rendered and shows no static per-unit availability or move-in dates, so no days-on-market figure could be sourced for any unit. · source: (derived, no url)
  - listing_name: The Ideal · evidence: Listed on gallinacompanies.com's own /apartments/ community directory (domain gallinacos.com redirects to gallinacompanies.com) and on the firm's own community page gallinacompanies.com/apartment/the-ideal-downtown/; the community's leasing site idealapartmentsmadison.com (901 Drake St, Madison WI) matches. Still on the firm feed today. · source: https://www.gallinacompanies.com/apartment/the-ideal-downtown/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 3a0a8d14-4341-4d37-b73f-4e7aac1be021, 70fbf108-5269-41dd-89a8-5587b2d455dc, 038430df-6138-4265-af43-0c3fcf27135b.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-0915-openers-b/responses/openers-01.json
Write that JSON file and nothing else.
