Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 4 of 4 · run 2026-10-09-loop-oct09-b20-openers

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

### c3790a73-b498-4220-ac75-e8872da97388
- first name: Asia
- job title: Director of Multifamily Operations
- persona / level: Head of operations / L3
- firm domain: cpmanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; cpmanagement.com homepage (fetched today) lists 'Goffstown, NH Hadley Falls Residences' with a 'Take A Look' link; cpmanagement.com/news confirms 'CP Management is proud to announce... the grand opening of Hadley Falls... a new standard of luxury living is being unveiled.' · source: (derived, no url)
  - listing_name: Hadley Falls Residences · evidence: Hadley Falls Residences appears on cpmanagement.com's own homepage property carousel and in its news section ('Goffstown's Newest Luxury Apartment Community is Now Leasing!') under the CPManagement brand. Still on the firm feed today. · source: https://www.cpmanagement.com/

### cdf3125c-e1fe-48a3-8b69-a270c94cfb11
- first name: Teguest
- job title: Director of Property Operations
- persona / level: Head of operations / L3
- firm domain: jeffersonapartmentgroup.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; jeffersonapartmentgroup.com/communities/ lists Fountains at Mooresville Town Square under JAG's own community roster, tagged 'Property Management, Now Leasing'; JAG's LinkedIn post (linkedin.com/company/jefferson-apartment-group, 2026-07-30) quotes JAG Management Company's president confirming the start of management services there. · source: (derived, no url)
  - listing_name: Fountains at Mooresville Town Square · evidence: jeffersonapartmentgroup.com/communities/ tags Fountains at Mooresville Town Square 'Property Management, Now Leasing'; Jefferson Apartment Group's own LinkedIn page (posted 2026-07-30) announced JAG Management Company had just begun managing this 227-unit community. Still on the firm feed today. · source: https://jeffersonapartmentgroup.com/communities/

### 57c6948a-a92f-4ba1-9a5d-5a105121cd12
- first name: Tracy
- job title: CFO
- persona / level: C-suite / L4
- firm domain: cpmanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; cpmanagement.com homepage (fetched today) lists 'Goffstown, NH Hadley Falls Residences' with a 'Take A Look' link; cpmanagement.com/news confirms 'CP Management is proud to announce... the grand opening of Hadley Falls... a new standard of luxury living is being unveiled.' · source: (derived, no url)
  - listing_name: Hadley Falls Residences · evidence: Hadley Falls Residences appears on cpmanagement.com's own homepage property carousel and in its news section ('Goffstown's Newest Luxury Apartment Community is Now Leasing!') under the CPManagement brand. Still on the firm feed today. · source: https://www.cpmanagement.com/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: c3790a73-b498-4220-ac75-e8872da97388, cdf3125c-e1fe-48a3-8b69-a270c94cfb11, 57c6948a-a92f-4ba1-9a5d-5a105121cd12.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 4, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b20-openers/responses/openers-04.json
Write that JSON file and nothing else.
