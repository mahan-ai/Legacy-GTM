Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-06-e2e-0915-openers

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

### 08114aca-c489-4978-9b62-057d1d1a96a5
- first name: Erin
- job title: Director of Internal Operations
- persona / level: Head of operations / L3
- firm domain: renewinginc.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Renewing Management (renewinginc.com) lists 20 East Apartments, 2125 Toledo Rd, Elkhart IN 46516, among roughly 30 managed communities; ApartmentHomeLiving shows a live 1-bed (Airstream) floorplan at this address today, consistent with the apartment-community model where no per-unit days-on-market exist. · source: (derived, no url)
  - listing_name: the 1-bed at 20 East Apartments · evidence: 20 East Apartments is listed on renewinginc.com's homepage and on whereumatter.com/properties/20-east-apartments (Renewing Management's own property page), same address and phone (574) 295-6395 as 20eastapartments.com and the ApartmentHomeLiving listing. Still on the firm feed today. · source: https://www.apartmenthomeliving.com/apartment-finder/20-East-Apartments-Elkhart-IN-46516-1984447

### c3bf9cee-5ecd-43ac-94d4-3e57331600f1
- first name: Joe
- job title: General Manager Operations
- persona / level: Head of operations / L3
- firm domain: pmcpropertygroup.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; PMC Property Group's own property page for 1420 Chestnut shows 'Now Available: 1-BR from $1845, 2-BR/2-BA from $2365' as of today; PMC is an apartment-community operator across Philadelphia, Baltimore and other East Coast cities, so no per-unit days-on-market figure exists. · source: (derived, no url)
  - listing_name: the 1-bed at 1420 Chestnut · evidence: Listed directly on PMC Property Group's own site under /properties/1420-chestnut, with PMC's own leasing email/phone (1420Chestnut@PMCPropertyGroup.com). Still on the firm feed today. · source: https://www.pmcpropertygroup.com/properties/1420-chestnut

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: 08114aca-c489-4978-9b62-057d1d1a96a5, c3bf9cee-5ecd-43ac-94d4-3e57331600f1.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-0915-openers/responses/openers-03.json
Write that JSON file and nothing else.
