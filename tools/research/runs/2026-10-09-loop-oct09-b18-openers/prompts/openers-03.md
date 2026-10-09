Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-09-loop-oct09-b18-openers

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

### a70eeac6-ce25-4351-9215-1256602ad7e1
- first name: Janelle
- job title: Director of Operations
- persona / level: Head of operations / L3
- firm domain: quantumresidential.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; quantumresidential.com/property-search/ returns 90 results of communities across the Pacific Northwest; Quantum Residential is an IREM-Accredited Management Organization specializing in multifamily management, so no per-unit days-on-market data is published for any community. · source: (derived, no url)
  - listing_name: Sarang · evidence: Property page is hosted directly on quantumresidential.com and appears in Quantum Residential's own property-search listing of their managed communities. Still on the firm feed today. · source: https://www.quantumresidential.com/property/sarang/

### 3e45e4ee-671a-48e0-9b42-13d7f00c41d6
- first name: Micki
- job title: General Manager Operations
- persona / level: Head of operations / L3
- firm domain: propertyadvantage.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Property Advantage Company (propertyadvantage.com, Carlsbad CA) runs its own AppFolio listings feed with ~10 live residential units today, e.g. 7010 Casa Lane #05, Lemon Grove CA ($1,995/mo, 2bd/1.5ba townhome, 'Available Now'). Checked this address on Zillow (zillow.com/homes/7010-Casa-Lane-05-Lemon-Grove,-CA-91945_rb/); the page shows only a Zestimate/home-value view with no active for-rent listing or price history, so no days figure was sourceable. One listing (2462 Torrejon Place, Carlsbad) was explicitly excluded per the site's own note: 'LISTING IS NOT ACTIVE - Internal Purposes ONLY'. · source: (derived, no url)
  - listing_name: 7010 Casa Lane #05 · evidence: Listed directly on Property Advantage's own AppFolio listings feed (propertyadvantage.appfolio.com/listings/listings) with full description, rent $1,995/mo, and matches the identical property also shown on propertyadvantage.com/available-rentals/. Still on the firm feed today. · source: https://propertyadvantage.appfolio.com/listings/listings

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: a70eeac6-ce25-4351-9215-1256602ad7e1, 3e45e4ee-671a-48e0-9b42-13d7f00c41d6.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b18-openers/responses/openers-03.json
Write that JSON file and nothing else.
