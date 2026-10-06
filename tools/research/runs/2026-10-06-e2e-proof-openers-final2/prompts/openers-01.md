Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-06-e2e-proof-openers-final2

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

### 5fc663d8-9e9a-44ed-be60-99c19910b309
- first name: Neil
- job title: President and Chief Executive Officer
- persona / level: C-suite / L4
- firm domain: livetrilogy.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; livetrilogy.com resolves to trilogyreg.com ("Trilogy Real Estate Group", Chicago HQ). Its portfolio page lists Kenyon Square, 9220 Worthington Road, Westerville, OH as a current (owned/operated) property. RentCafe's page for Kenyon Square Apartments at that same address shows 22 available units today (e.g. 1 Bed/1 Bath Suite C from $1,402, availability "Now"), confirming a live apartment-community feed. No per-unit days-on-market concept exists for this community model. · source: (derived, no url)
  - listing_name: the 1-bed at Kenyon Square Apartments · evidence: trilogyreg.com/portfolio/kenyon-square (livetrilogy.com redirects to trilogyreg.com) lists Kenyon Square at 9220 Worthington Road, Westerville, OH as a current Trilogy property (218 units); RentCafe's listing for Kenyon Square Apartments matches the exact same address and shows 22 available units and multiple live 1-bed/2-bed floorplans today Still on the firm feed today. · source: https://www.rentcafe.com/apartments/oh/westerville/kenyon-square-apartments-0/default.aspx

### 1578cff2-da99-44cf-b4b7-0788eca6f82b
- first name: Ross
- job title: Vice President, Dallas Industrial
- persona / level: C-suite / L4
- firm domain: billingsleyco.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; billingsleyco.com is Billingsley Company, the Dallas master-planned developer/operator behind Cypress Waters. Its residential brand, The Billingsley Collection (billingsleycollection.com), lists 11 Dallas-area apartment communities it designs, develops and manages. Sage Hill's own site (sagehillapts.com) shows floor plan SH.A3 (1 Bed/1 Bath) 'Available to Lease Now.' · source: (derived, no url)
  - listing_name: the 1-bed at Sage Hill Apartments · evidence: Sage Hill is listed on billingsleycollection.com (The Billingsley Collection), and billingsleyco.com/news-press/ confirms 'Billingsley Company proudly introduces The Billingsley Collection'; apartmenthomeliving.com independently confirms sibling property Apartments at The Sound is 'professionally managed by Billingsley Company.' Still on the firm feed today. · source: https://www.sagehillapts.com/

### 44197ea8-82e6-457f-9797-2d6ab169e28a
- first name: Vondala
- job title: Managing Broker
- persona / level: C-suite / L4
- firm domain: apolloassociatesrealty.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Apollo Associates' AppFolio feed lists 829 Blue Hill Lane at $2,700/mo, 5bd/3ba, Available Now. Its Zillow rental page (resolved under Atlanta, GA 30349 for the same ZIP) shows 'Listed for rent' 8/26/2026 and a price change to $2,700 on 8/31/2026 with no later relist, giving 41 days as of 2026-10-06. Checked 5 other residential addresses on the feed: 306 Henry Aaron Ave SW (Units 2 & 3) found on HotPads/Zumper/PadMapper at the same $1,400 rent and matching description, but only dated 'Listed Oct 2' (4 days, too fresh); 1184 Lucile Ave SW (Units 3 & 4) found on PadMapper/Zumper with matching address, unit-availability notes and Apollo's own phone number (404-753-7374), but no explicit list date; 3695 Morning Creek Drive showed Zillow 'Listed for rent' 4/28/2026, 161 days, excluded as 70+. Commercial units on the feed (York Ave, Cascade Ave, MLK Jr Drive, McDonough Blvd, Glenwood Rd) have no Zillow/MLS rental-day equivalent and were not dated. · source: (derived, no url)
  - listing_name: 829 Blue Hill Lane · evidence: Address (829 Blue Hill Lane/Ln), bed/bath (5 bd/3 ba) and current rent ($2,700) on Apollo Associates' own AppFolio feed match the Zillow rental page exactly; ZIP 30349 is the same on both (Zillow's mailing-city label is 'Atlanta' for this ZIP, while the feed uses the newer incorporated city name 'South Fulton' for the same ZIP and address). Still on the firm feed today. · source: https://www.zillow.com/homes/829-Blue-Hill-Lane-Atlanta,-GA-30349_rb/
  - listing_days: 41 · evidence: zillow_listed_for_rent; 2026-10-06 minus listed 2026-08-26 · source: https://www.zillow.com/homes/829-Blue-Hill-Lane-Atlanta,-GA-30349_rb/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 5fc663d8-9e9a-44ed-be60-99c19910b309, 1578cff2-da99-44cf-b4b7-0788eca6f82b, 44197ea8-82e6-457f-9797-2d6ab169e28a.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-proof-openers-final2/responses/openers-01.json
Write that JSON file and nothing else.
