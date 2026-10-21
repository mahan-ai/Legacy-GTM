Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-21-cursor-oct21a-b2-openers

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

### 1975c659-e51d-4c25-ae5a-b67763dc9d8c
- first name: Hannah
- job title: Leasing Manager
- persona / level: Leasing manager / L2
- firm domain: augustrealestate.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; August Real Estate Co. is a Dallas developer and manager. Lakewood Tower on its site is an office building. The only residential availability on the Expo Park RentCafe feed was unit 3809-106; that community feed has no per-unit listed date. · source: (derived, no url)
  - listing_name: unit 3809-106 at Expo Park · evidence: Expo Park is on August Real Estate Co.'s properties page and expo-park page. expopark.com links to this RentCafe feed, which on 2026-10-21 showed one apartment, unit 3809-106, a 1-bed/2-bath starting at $3,500. Still on the firm feed today. · source: https://expopark.securecafe.com/onlineleasing/expo-park-llc/floorplans/all-units

### 88f96bad-9a79-4505-8569-f6d6a0e0d56e
- first name: Evan
- job title: Co-Founder
- persona / level: C-suite / L4
- firm domain: augustrealestate.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; August Real Estate Co. is a Dallas developer and manager. Lakewood Tower on its site is an office building. The only residential availability on the Expo Park RentCafe feed was unit 3809-106; that community feed has no per-unit listed date. · source: (derived, no url)
  - listing_name: unit 3809-106 at Expo Park · evidence: Expo Park is on August Real Estate Co.'s properties page and expo-park page. expopark.com links to this RentCafe feed, which on 2026-10-21 showed one apartment, unit 3809-106, a 1-bed/2-bath starting at $3,500. Still on the firm feed today. · source: https://expopark.securecafe.com/onlineleasing/expo-park-llc/floorplans/all-units

### e187397d-b3c5-41fb-b63b-bb6260d62a0e
- first name: Molly
- job title: Leasing and Hospitality Coordinator
- persona / level: Leasing agent / L1
- firm domain: augustrealestate.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; August Real Estate Co. is a Dallas developer and manager. Lakewood Tower on its site is an office building. The only residential availability on the Expo Park RentCafe feed was unit 3809-106; that community feed has no per-unit listed date. · source: (derived, no url)
  - listing_name: unit 3809-106 at Expo Park · evidence: Expo Park is on August Real Estate Co.'s properties page and expo-park page. expopark.com links to this RentCafe feed, which on 2026-10-21 showed one apartment, unit 3809-106, a 1-bed/2-bath starting at $3,500. Still on the firm feed today. · source: https://expopark.securecafe.com/onlineleasing/expo-park-llc/floorplans/all-units

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 1975c659-e51d-4c25-ae5a-b67763dc9d8c, 88f96bad-9a79-4505-8569-f6d6a0e0d56e, e187397d-b3c5-41fb-b63b-bb6260d62a0e.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21a-b2-openers/responses/openers-01.json
Write that JSON file and nothing else.
