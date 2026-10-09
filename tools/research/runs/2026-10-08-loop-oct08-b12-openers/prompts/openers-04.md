Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 4 of 4 · run 2026-10-08-loop-oct08-b12-openers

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

### bb49ce93-8736-4c16-b6c8-8906fe52555f
- first name: Dave
- job title: Director of Field Operations
- persona / level: Head of operations / L3
- firm domain: chinburg.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Chinburg Properties' own rental-properties page (fetched 2026-10-08) explicitly tags Jagger Mill in Sanford, Maine as 'Now Leasing' among its ~20 managed residential mill communities in NH/Maine. The dedicated 'Residential Rental Availabilities' page exists but its per-unit availability list did not render in a static fetch (likely JS-loaded), so no per-unit days figure was available. · source: (derived, no url)
  - listing_name: Jagger Mill · evidence: Listed on chinburg.com's own Residential Properties for Rent page, tagged 'Now Leasing: Jagger Mill' among Chinburg's in-house managed mill-conversion communities. Still on the firm feed today. · source: https://chinburg.com/properties/rental-properties/

### c9c7239f-af31-4c83-9b0d-07437d967ff3
- first name: Rebecca
- job title: Director of Multifamily Property Operations
- persona / level: Head of operations / L3
- firm domain: stoltzusa.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; stoltzapartmenthomes.com (Stoltz Management, the operating platform for Stoltz Real Estate Partners / stoltzusa.com) currently lists 4 open communities: Lofts at Weston Lakeside, Weston Lakeside Apartments, Apartments at The Arboretum (all Cary, NC), and The Stahlman (Nashville, TN), each inviting tours today. This is an apartment-community operator, so no per-unit days-on-market figures exist. · source: (derived, no url)
  - listing_name: Weston Lakeside Apartments · evidence: Listed directly on Stoltz Management's own RENTCafe portfolio page (stoltzapartmenthomes.com) as one of 'Our Properties' Still on the firm feed today. · source: https://www.stoltzapartmenthomes.com/

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: bb49ce93-8736-4c16-b6c8-8906fe52555f, c9c7239f-af31-4c83-9b0d-07437d967ff3.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 4, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-b12-openers/responses/openers-04.json
Write that JSON file and nothing else.
