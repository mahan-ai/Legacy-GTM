Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-08-loop-oct07-b8-openers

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

### 1e18b64c-2877-4d96-b36e-650db19b3cfa
- first name: Sally
- job title: Owner
- persona / level: C-suite / L4
- firm domain: traditionsjax.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Fetched traditionsjax.com/search-rentals/ on 2026-10-08: ~20 active rental listings, all attributed to Traditions Realty LLC agents. The oldest on-site tag among them is "New Listing - 3 weeks on site" (this unit and 3469 Lone Tree Ln), i.e. under 30 days, so no listing qualifies for with_days. Checked Zillow for this address (https://www.zillow.com/homes/2909-St-Johns-Ave-A14-Jacksonville,-FL-32205_rb/) but it returned a for-sale/Zestimate page, not a for-rent price history. Two REMAX mirror pages found for other Traditions listings (2745 Downing St #A, 2842 Sydney St #4) showed stale cached "days on website" counters from pages last updated April and June 2026, not usable for today's date. · source: (derived, no url)
  - listing_name: 2909 St Johns Ave A14 · evidence: Shown live on Traditions Realty's own search-rentals page as "Listing courtesy of Sacha Higham of TRADITIONS REALTY LLC" Still on the firm feed today. · source: https://traditionsjax.com/search-rentals/

### e3e25795-8988-46bf-8123-18e9969cefa5
- first name: Lawrence
- job title: President and Owner
- persona / level: C-suite / L4
- firm domain: ipm-tahoe.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; incline.appfolio.com/listings (IPM's own feed) shows exactly 2 live listings: 171 Village Blvd #10 ($4,999, 3bd/3ba) and 949 Harold Dr #23 ($3,500, 3bd/2ba). Zillow's price history for 171 Village Blvd #10 shows 'Listed for rent' on 8/21/2026 (today 2026-10-08 minus 8/21/2026 = 48 days), within the 30-69 day with_days range; Zillow for 949 Harold Dr #23 shows 'Listed for rent' on 10/1/2026 (7 days), too recent to qualify, so 171 Village Blvd is the oldest qualifying listing. · source: (derived, no url)
  - listing_name: 171 Village Blvd · evidence: Zillow listing text ('Welcome to 171 Village Blvd, Unit 10 a spacious 3-bedroom, 3-bathroom residence in the desirable Skylake Association...') matches IPM's own AppFolio feed listing for the same address, bed/bath count, square footage (2,118 sqft) and rent ($4,999) verbatim. Still on the firm feed today. · source: https://www.zillow.com/homes/171-Village-Blvd-Incline-Village,-NV-89451_rb/
  - listing_days: 48 · evidence: zillow_listed_for_rent; 2026-10-08 minus listed 2026-08-21 · source: https://www.zillow.com/homes/171-Village-Blvd-Incline-Village,-NV-89451_rb/

### e9b8f413-9b02-49dc-863a-336a72c2d5ca
- first name: Clayton
- job title: Owner, CEO
- persona / level: C-suite / L4
- firm domain: kencoapartments.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Kenco Residential (kencoapartments.com) is an Atlanta apartment-community operator; its AppFolio feed at kencoapartments.appfolio.com/listings shows units across named communities (Spoke at Peachtree Corners, Manchester Ridge, Kenco Briarcliff) with no per-unit days-on-market figures given, consistent with apartment-community listings. · source: (derived, no url)
  - listing_name: the 1-bed at Kenco Briarcliff · evidence: Listed on Kenco Residential's own AppFolio feed (kencoapartments.appfolio.com/listings) with the 'Kenco Briarcliff' community name and matching address at 2194 Briarcliff Road, which is also Kenco's own community page (kencoapartments.com/kenco-briarcliff). Still on the firm feed today. · source: https://kencoapartments.appfolio.com/listings

### 5b8ba852-5b2e-4509-8a89-bc093032afe0
- first name: Annalise
- job title: Leasing Consultant
- persona / level: Leasing agent / L1
- firm domain: blockmultifamily.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; blockmultifamily.com/searchlisting (RentCafe) lists ~20 apartment communities Block Multifamily Group manages across KS/MO/AR/TX; the firm is an apartment-community operator, so no per-unit days-on-market exist, and blockmultifamily.com/the-villas-at-44-washington/default shows 'Villas -Penthouse A' as the specific open unit/floor plan. · source: (derived, no url)
  - listing_name: Penthouse A at The Villas at 44 Washington · evidence: Floor plan 'Villas -Penthouse A' listed as available on blockmultifamily.com's own RentCafe-powered page for The Villas at 44 Washington, a community in Block Multifamily Group's portfolio (listed on blockmultifamily.com/searchlisting and /ourcommunities). Still on the firm feed today. · source: https://www.blockmultifamily.com/the-villas-at-44-washington/default

### 81bb6c41-b956-4513-b1d7-8defbdf77dea
- first name: Patty
- job title: Broker / Owner
- persona / level: C-suite / L4
- firm domain: century21elite.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; c21eliterental.com/listings/detail/4d4d4212-eec6-4642-b515-32613bc7edf7 shows this unit live on the firm's own feed today; Trulia's building page for 111 S Newport Ave lists Unit 6 as 'Listed 12 days ago' (checked 2026-10-08), which is under the 30-day with_days threshold, so it falls in no_days. A second unit at this address (#15) was found via MFRMLS mirror (Compass) at 344 days on market and was excluded for being 70+ days; a third (#11) is attributed to the firm on third-party aggregators (homes.com, apartments.com) but no dated source or presence on the firm's own feed was found. · source: (derived, no url)
  - listing_name: 111 S Newport Ave Unit 6 · evidence: Listed directly on the firm's own rental feed at c21eliterental.com/listings/detail/4d4d4212-eec6-4642-b515-32613bc7edf7 under the address 111 S Newport Ave, 6, Tampa, FL 33606, with the firm's own phone number (813) 960-0999. Still on the firm feed today. · source: https://www.trulia.com/building/111-s-newport-ave-111-s-newport-ave-tampa-fl-33606-1001827033

This batch has 5 people; your people array must have exactly 5 entries with these record_ids: 1e18b64c-2877-4d96-b36e-650db19b3cfa, e3e25795-8988-46bf-8123-18e9969cefa5, e9b8f413-9b02-49dc-863a-336a72c2d5ca, 5b8ba852-5b2e-4509-8a89-bc093032afe0, 81bb6c41-b956-4513-b1d7-8defbdf77dea.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/1ef31844-8bd2-4da2-a0f2-35a208c3bf01/scratchpad/wt-b2/tools/research/runs/2026-10-08-loop-oct07-b8-openers/responses/openers-01.json
Write that JSON file and nothing else.
