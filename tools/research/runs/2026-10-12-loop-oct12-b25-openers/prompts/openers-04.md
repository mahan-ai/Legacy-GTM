Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 4 of 4 · run 2026-10-12-loop-oct12-b25-openers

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

### 2dbff642-f335-4359-9446-2e24dca29b8f
- first name: Brett
- job title: Director, Residential Operations
- persona / level: Head of operations / L3
- firm domain: alterraproperty.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; pamatalterra.com, fetched today, is a RentCafe site titled 'Apartments in Philadelphia, PA | Alterra Property Group LLC' with a live 'Find Your Community' search (East Passyunk shown) and Alterra Property Group LLC's address (414 S. 16th Street, Philadelphia, PA 19146); apgliving.com's 2026-07-07 LinkedIn post names this as the newly expanded 'Philly Asset Management Collection' with real-time availability. · source: (derived, no url)
  - listing_name: APG Living's Philadelphia community collection · evidence: alterraproperty.com/contact-us/ directs residential inquiries to apgliving.com, Alterra's own residential management division (alterraproperty.com homepage: 'Alterra currently manages 4,000+ upscale residential apartments under our residential management division APG Living'). APG Living's LinkedIn (2026-07-07) announced pamatalterra.com as the live, real-time-availability site for its Philadelphia community collection, titled 'Apartments in Philadelphia, PA | Alterra Property Group LLC | RENTCafe' and listing Alterra Property Group LLC's own address. Still on the firm feed today. · source: https://pamatalterra.com

### 52897fa5-1e7e-4479-8add-119142c06fe8
- first name: Payton
- job title: Director of Management and Operations
- persona / level: Head of operations / L3
- firm domain: kassmanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; Kass Management's ShowMojo feed (showmojo.com/9e36e7d0d1/listings/mapsearch) shows live Chicago apartments including 1714 W Roscoe St - 507, a 1-bed in Lakeview marked 'Available now'; no listed date or days-on-market figure is shown on any ShowMojo unit page for Kass. · source: (derived, no url)
  - listing_name: 1714 W Roscoe St - 507 · evidence: ShowMojo listing feed is branded 'Kass Management Services Inc.'; individual Kass unit pages on ShowMojo (e.g. 1714 W Roscoe St - 302) explicitly state 'This apartment is listed with Kass Management Services, Inc.' Still on the firm feed today. · source: https://www.showmojo.com/9e36e7d0d1/listings/mapsearch

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: 2dbff642-f335-4359-9446-2e24dca29b8f, 52897fa5-1e7e-4479-8add-119142c06fe8.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 4, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /home/box/src/gtm-hub/tools/research/runs/2026-10-12-loop-oct12-b25-openers/responses/openers-04.json
Write that JSON file and nothing else.
