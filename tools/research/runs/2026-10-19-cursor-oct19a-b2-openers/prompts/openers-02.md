Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-19-cursor-oct19a-b2-openers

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

### 604e2933-bcdc-48ad-a5d1-4b7594f18c93
- first name: Natalie
- job title: Director of Operations
- persona / level: Head of operations / L3
- firm domain: aubenrealty.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Auben Realty's AppFolio board has 144 unique addresses. Zillow price history for 2937 Dahlia Drive shows the latest Listed for rent on 2026-08-12, which is 68 days before 2026-10-19. Other dated available-now homes were newer: 3202 Gerald Dr E listed 2026-09-15 (34 days), 1911 Battle Row listed 2026-09-25 (24 days), 8345 Douglas Ave and 1906 Lorick St listed 2026-09-30 (19 days), 1339 Blue Ridge Terrace's latest Listed for rent 2026-10-02 (17 days), 1038 Cedar Run Dr listed 2026-10-13 (6 days), and 1015 8th Street listed 2026-10-15 (4 days). · source: (derived, no url)
  - listing_name: 2937 Dahlia Drive · evidence: The Zillow rental at 2937 Dahlia Dr, Augusta, GA 30906 says all Auben Realty residents are enrolled in the Resident Benefits Package, and auben.appfolio.com lists 2937 Dahlia Drive, Augusta, GA 30906 at $1,295, matching the 10/6/2026 Zillow rent. Still on the firm feed today. · source: https://www.zillow.com/homes/2937-Dahlia-Drive-Augusta,-GA-30906_rb/
  - listing_days: 68 · evidence: zillow_listed_for_rent; 2026-10-19 minus listed 2026-08-12 · source: https://www.zillow.com/homes/2937-Dahlia-Drive-Augusta,-GA-30906_rb/

### 68505071-bf8c-4b8c-a206-e04420334e66
- first name: Matt
- job title: Partner/Principal
- persona / level: C-suite / L4
- firm domain: confluenceco.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Confluence Companies develops and manages apartment communities. The Emerson leasing page shows apartment 902, a 2-bedroom Reserve-B at 3444 S Emerson St, Englewood, CO 80113, with a date available of 11/5/2026. Apartment community, so no per-unit days were used. · source: (derived, no url)
  - listing_name: apartment 902 at The Emerson · evidence: confluenceco.com lists The Emerson as a Confluence property with role Property Management and status Now Leasing, linking theemersonliving.com, where Reserve-B apartment 902 is offered. Still on the firm feed today. · source: https://www.theemersonliving.com/floorplans/reserve---b

### f39c230e-91d7-4876-ad43-d837e5f6325d
- first name: Caitlyn
- job title: Director of Business Operations
- persona / level: Head of operations / L3
- firm domain: buckprop.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; buckprop.com is Buckingham Properties in Rochester. The Alex Park page is marked AVAILABLE with 1-bedroom residential units (574-1,084 sq ft). Tower280's page also shows residential availability. Apartment communities, so no per-unit days were used. · source: (derived, no url)
  - listing_name: the 1-bed at The Residences at Alex Park · evidence: Buckingham Properties' own page lists The Residences at Alex Park as AVAILABLE, residential, 1 bedroom, at 250 Alexander St, Rochester, NY 14607. Still on the firm feed today. · source: https://buckprop.com/property-listings/alex-park/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 604e2933-bcdc-48ad-a5d1-4b7594f18c93, 68505071-bf8c-4b8c-a206-e04420334e66, f39c230e-91d7-4876-ad43-d837e5f6325d.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-19-cursor-oct19a-b2-openers/responses/openers-02.json
Write that JSON file and nothing else.
