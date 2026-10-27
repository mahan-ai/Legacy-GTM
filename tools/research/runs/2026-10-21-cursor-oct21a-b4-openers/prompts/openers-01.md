Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-21-cursor-oct21a-b4-openers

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

### 08c5c941-870c-4b95-9f14-c0bcf8f47174
- first name: Dominic
- job title: Owner
- persona / level: C-suite / L4
- firm domain: alfanopropertymanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Zillow price history for 145 N Pearl Lake Cswy Unit 204, Altamonte Springs, FL 32714 shows the latest Listed for rent on 2026-09-08 ($1,595), which is 43 days before 2026-10-21. The same unit is on https://alfanopm.appfolio.com/listings. 2031 Dixie Belle Dr APT I has price changes back through 2026-07-27 with the Listed for rent row older than that, so it is over 70 days and was not used. · source: (derived, no url)
  - listing_name: 145 N Pearl Causeway #204 · evidence: On Alfano's AppFolio feed today at $1,525, matching the Zillow rent after the 2026-10-16 price change, and the listing copy matches the AppFolio description. Still on the firm feed today. · source: https://www.zillow.com/homes/145-N-Pearl-Causeway-204-Altamonte-Springs,-FL-32714_rb/
  - listing_days: 43 · evidence: zillow_listed_for_rent; 2026-10-21 minus listed 2026-09-08 · source: https://www.zillow.com/homes/145-N-Pearl-Causeway-204-Altamonte-Springs,-FL-32714_rb/

### 7c187340-ea4d-42a3-b86c-9e0c6111de66
- first name: Ryan
- job title: Owner/Broker
- persona / level: C-suite / L4
- firm domain: emeralddoor.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; AppFolio shows one residential listing, 1560 28th Ave West, Seattle, WA 98199, 4 bed / 3 bath at $5,800, available 10/24/26. The Zillow homes URL for that address is a for-sale listing by Real Broker LLC, and the Zumper rental page has no Days on market count. · source: (derived, no url)
  - listing_name: 1560 28th Ave West · evidence: The only listing on Emerald Door's AppFolio, which is embedded on emeralddoor.com/rental-search/. Zumper lists the same house at $5,800 and names Emerald Door Property Management LLC at the site phone 206-457-2475. Still on the firm feed today. · source: https://emeralddoor.appfolio.com/listings/detail/b2098b4f-0b76-4181-98fe-76c36536e935

### 2ee5832f-09cd-4b32-84a8-0a3fe3511128
- first name: Bella
- job title: Leasing Agent
- persona / level: Leasing agent / L1
- firm domain: cupropertymanagement.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Zillow's latest Listed for rent row for 618 Dogwood Dr, Champaign, IL 61821 is 2026-08-18 at $1,650, which is 64 days before 2026-10-21, and the page is still a house for rent. Older Buildium homes were past 70 days and were not used: 415 N Neil St #2 listed 2026-06-24 and 610 English Creek Ct APT A listed 2026-02-27. · source: (derived, no url)
  - listing_name: 618 Dogwood Drive · evidence: Buildium listing at cupm.managebuilding.com shows 618 Dogwood Drive, Champaign, IL 61821 at $1,650, and the Zillow rental description repeats the same Obligo and furnished-home copy. Still on the firm feed today. · source: https://www.zillow.com/homes/618-Dogwood-Dr-Champaign,-IL-61821_rb/
  - listing_days: 64 · evidence: zillow_listed_for_rent; 2026-10-21 minus listed 2026-08-18 · source: https://www.zillow.com/homes/618-Dogwood-Dr-Champaign,-IL-61821_rb/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 08c5c941-870c-4b95-9f14-c0bcf8f47174, 7c187340-ea4d-42a3-b86c-9e0c6111de66, 2ee5832f-09cd-4b32-84a8-0a3fe3511128.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21a-b4-openers/responses/openers-01.json
Write that JSON file and nothing else.
