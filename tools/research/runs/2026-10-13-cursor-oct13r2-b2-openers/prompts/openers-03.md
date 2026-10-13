Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-13-cursor-oct13r2-b2-openers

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

### f56ecef4-c90c-46f9-99cc-83f6d05d9b99
- first name: Dylan
- job title: Director of Operations
- persona / level: Head of operations / L3
- firm domain: brinkpm.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Brink's AppFolio feed shows 36 listings, 35 residential after excluding the Redmond office at 16275 NE 85th St #101. Zillow price history for 3856 46th Ave NE, Seattle, WA 98105 has latest Listed for rent on 8/27/2026 at $4,395, which is 47 days before 2026-10-13. Older dated listings are past 70 days, including 901 Sunset Blvd NE #D213 (listed 7/27/2026, 78 days) and 30853 14th Ave S #1 and #2 (listed 7/8/2026 and 7/21/2026). · source: (derived, no url)
  - listing_name: 3856 46th Ave NE · evidence: The address is on brinkpm.appfolio.com/listings today at $4,195 as a Laurelhurst 3-bedroom. Zillow's house-for-rent page matches that rent after a 10/6/2026 price change and the Laurelhurst description. Still on the firm feed today. · source: https://www.zillow.com/homes/3856-46th-Ave-NE-Seattle,-WA-98105_rb/
  - listing_days: 47 · evidence: zillow_listed_for_rent; 2026-10-13 minus listed 2026-08-27 · source: https://www.zillow.com/homes/3856-46th-Ave-NE-Seattle,-WA-98105_rb/

### 3334ac53-4d1f-4035-827f-44fd8a7e0d6d
- first name: Marc
- job title: Principal
- persona / level: C-suite / L4
- firm domain: bnerealestate.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Fetched 2026-10-13, the Apartments.com BNE portfolio page listed 18 communities, and the Stonehill floor-plans page was a live residential leasing page. The extract did not include a unit number or a listed date. · source: (derived, no url)
  - listing_name: Stonehill at West Orange · evidence: Apartments.com's BNE Real Estate Group portfolio lists Stonehill at West Orange at 1000 Executive Dr, West Orange, NJ 07052, 1-2 beds, $2,695-$5,695. The community floor-plans page at liveatstonehill.com tells visitors to click a floor plan to apply. Still on the firm feed today. · source: https://www.liveatstonehill.com/floorplans

### 1cc36c76-8feb-4c65-9ba5-ddee41ae19a4
- first name: Josh
- job title: Chief Financial Officer
- persona / level: C-suite / L4
- firm domain: rockworthco.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; On 2026-10-13 the floor-plans page showed 12 plans with a starting rent and without a Not Available label (Studio A, B, and C, several one-bedrooms, Two Bedroom-END, and Two Bedroom-OC). GH Studio, Two Bedroom, GH Two Bedroom, and Two Bedroom-MOD were marked Not Available. No list date is printed. · source: (derived, no url)
  - listing_name: the Studio A at Layton Station · evidence: rockworthco.com describes Layton Apartments as complete and leasing residential. Layton Station's resident portal is rockworth.twa.rentmanager.com. The floor-plans page lists Studio A, 519 sq ft, studio, 1 bath, starting at $1,315, and does not mark it Not Available. Still on the firm feed today. · source: https://www.laytonstationapts.com/floorplans

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: f56ecef4-c90c-46f9-99cc-83f6d05d9b99, 3334ac53-4d1f-4035-827f-44fd8a7e0d6d, 1cc36c76-8feb-4c65-9ba5-ddee41ae19a4.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-13-cursor-oct13r2-b2-openers/responses/openers-03.json
Write that JSON file and nothing else.
