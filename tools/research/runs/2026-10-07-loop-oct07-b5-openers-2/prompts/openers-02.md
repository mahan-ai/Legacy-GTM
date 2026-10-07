Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-07-loop-oct07-b5-openers-2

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

### 086985ef-adcd-48f8-9456-9610c6b1cd3a
- first name: Angel
- job title: DIRECTOR OF OPERATIONS
- persona / level: Head of operations / L3
- firm domain: rentsolutions.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Rent Solutions' own feed (rentsolutions.com/listings) shows 76 live rentals in Hillsborough/Pinellas/Pasco; 7605 N Dixon Ave, Tampa FL 33604 appears on that feed and on Zillow, where Price history's latest 'Listed for rent' row is 8/14/2026 -- 54 days before today (2026-10-07), matching Zillow's own 'on Zillow' counter in this case. · source: (derived, no url)
  - listing_name: 7605 N Dixon Avenue · evidence: Address, beds (4), baths (2) and sqft (1,408) match exactly between Rent Solutions' own listings feed (rentsolutions.com/listings) and the Zillow rental page. Still on the firm feed today. · source: https://www.zillow.com/homes/7605-N-Dixon-Ave-Tampa,-FL-33604_rb/
  - listing_days: 54 · evidence: zillow_listed_for_rent; 2026-10-07 minus listed 2026-08-14 · source: https://www.zillow.com/homes/7605-N-Dixon-Ave-Tampa,-FL-33604_rb/

### 5a5dfb12-0682-4787-89ba-b5fbf025aaf2
- first name: Suzanne
- job title: Director of Operations
- persona / level: Head of operations / L3
- firm domain: nestfinders.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Nest Finders' AppFolio feed lists 46 live rental listings today. Among a sampled subset checked on Zillow, 9091 India Ave shows price history '9/2/2026 | Listed for rent | $2,000', giving 35 days as of 2026-10-07; this was the oldest confirmed under-70-day listing found (others sampled: 2615 Tunbridge Ln at 32 days, 164-178/2803 Green St at 27 days, 3562 Hedrick St at 28 days, 1230 Lechlade St at 109 days/disqualified as 70+). · source: (derived, no url)
  - listing_name: 9091 India Ave · evidence: Zillow listing description explicitly reads 'Nest Finders Property Management 9889 Gate Pkwy N, #402 Jacksonville, FL 32246' and the exact address appears live on Nest Finders' own AppFolio feed (jaxrentalfinders.appfolio.com/listings) today. Still on the firm feed today. · source: https://www.zillow.com/homes/9091-India-Ave-Jacksonville,-FL-32211_rb/
  - listing_days: 35 · evidence: zillow_listed_for_rent; 2026-10-07 minus listed 2026-09-02 · source: https://www.zillow.com/homes/9091-India-Ave-Jacksonville,-FL-32211_rb/

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: 086985ef-adcd-48f8-9456-9610c6b1cd3a, 5a5dfb12-0682-4787-89ba-b5fbf025aaf2.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-07-loop-oct07-b5-openers-2/responses/openers-02.json
Write that JSON file and nothing else.
