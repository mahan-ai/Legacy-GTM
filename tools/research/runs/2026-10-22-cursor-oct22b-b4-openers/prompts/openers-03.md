Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-22-cursor-oct22b-b4-openers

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

### 5aaf5972-0946-427d-963b-daab880e9ead
- first name: David
- job title: Managing Member
- persona / level: C-suite / L4
- firm domain: lvpmllc.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Apartments.com (fetched 2026-10-22) shows unit 1057-102 available now, plus other Hawthorn units. Legacy Varin's property page describes the same community at 12th Street and Highway 31 in Somers. hawthornapartments.com returned 403. · source: (derived, no url)
  - listing_name: unit 1057-102 at Hawthorn Apartments · evidence: Legacy Varin's communities page lists Hawthorn Luxury Apartments and says LV owns and manages the apartments. Apartments.com shows Hallberry unit 1057-102, a 1-bed, available now at $1,620 at that community. · source: https://www.apartments.com/hawthorn-apartments-kenosha-wi/xtdrj6q/

### 46042863-10fc-47a8-80c1-376db0bf79e4
- first name: Gus
- job title: Leasing Director
- persona / level: Head of leasing / L3
- firm domain: golubandcompany.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; liveprairieshores.com/floorplans/ (fetched 2026-10-22) lists renovated and classic studio, 1-bed, 2-bed, and 3-bed plans with starting rents and an apply link, none marked sold out. Twelve plans were priced on that page. Apartment-community floor plan, so no days figure. · source: (derived, no url)
  - listing_name: the renovated studio at Prairie Shores · evidence: Golub's portfolio marks Prairie Shores current, multifamily, leasing, and management. The community site footer links to golubandcompany.com, and the floor-plans page lists a renovated studio starting at $1,228. Still on the firm feed today. · source: https://liveprairieshores.com/floorplans/

### e7492ad8-847b-4a34-a409-8cc7377516a5
- first name: Lilia
- job title: Director of Residential Operations
- persona / level: Head of operations / L3
- firm domain: spprop.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; The portfolio JSON on spprop.com (2026-10-22) has six active multi-family lease properties. San Marco's floor-plans page is live with apply and tour links at 2000 Villa Drive. Individual unit rows did not render in the HTML, so the open thing named is the community. · source: (derived, no url)
  - listing_name: San Marco Villas · evidence: Sierra Pacific's property feed lists San Marco Villas Apartments as multi-family for lease, and the property page links smv-apts.com. That leasing site says professionally managed by Sierra Pacific Properties. Still on the firm feed today. · source: https://www.smv-apts.com/floorplans/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 5aaf5972-0946-427d-963b-daab880e9ead, 46042863-10fc-47a8-80c1-376db0bf79e4, e7492ad8-847b-4a34-a409-8cc7377516a5.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-22-cursor-oct22b-b4-openers/responses/openers-03.json
Write that JSON file and nothing else.
