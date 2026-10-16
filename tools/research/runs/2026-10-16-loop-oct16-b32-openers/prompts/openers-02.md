Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-16-loop-oct16-b32-openers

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

### 1cc7e4dd-b383-4bcf-a596-b03b58895fba
- first name: Ryan
- job title: Senior Negotiator
- persona / level: Leasing agent / L1
- firm domain: bristolreslet.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; bristolreslet.com/property/temple-quay-the-eye-bs2-0dw-10/ shows a live 1-bedroom flat at £1,100pcm with no 'Let Agreed' tag, contact bishopston@bristolreslet.com. By contrast, two other bristolreslet.com listings checked on the same site (Filton Avenue BS34 7HD, Dean Lane BS3) are explicitly tagged 'Let Agreed' and were excluded as not live. · source: (derived, no url)
  - listing_name: The Eye, Temple Quay · evidence: Own property page at bristolreslet.com, contact listed as the firm's own bishopston@bristolreslet.com branch email, with no 'Let Agreed' tag (unlike other properties checked on the same site). Still on the firm feed today. · source: https://www.bristolreslet.com/property/temple-quay-the-eye-bs2-0dw-10/

### 2f287549-d014-4af8-a064-ce91f7c3417d
- first name: Amy
- job title: Director of Leasing, Revenue & Logistics
- persona / level: Head of leasing / L3
- firm domain: charlestonpc.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Firm's own feed (charlestonpc.com/charleston-homes-for-rent) lists 6 Active and several Pending single-family/condo units via Rentvine. Checked all 6 Active addresses on Zillow; 'Listed for rent' dates ranged 8/26/2026 (51 days, oldest under 70) to 10/8/2026 (8 days). 1833 Orangeburg St Unit B is the oldest Active listing under 70 days. · source: (derived, no url)
  - listing_name: 1833 Orangeburg St Unit B · evidence: Listed as 'Active' on charlestonpc.com's own homes-for-rent feed (property id 388, images served from cdn.rentvine.com/charlestonpc/); the address, layout and template language on Zillow match the Charleston Property Company's listing description exactly. Still on the firm feed today. · source: https://www.zillow.com/homes/1833-Orangeburg-St-Unit-B-North-Charleston,-SC-29405_rb/
  - listing_days: 51 · evidence: zillow_listed_for_rent; 2026-10-16 minus listed 2026-08-26 · source: https://www.zillow.com/homes/1833-Orangeburg-St-Unit-B-North-Charleston,-SC-29405_rb/

### 0356c397-6da2-4476-9d0d-057ef10e5d14
- first name: Michael
- job title: Director of Central Operations
- persona / level: Head of operations / L3
- firm domain: surewaypm.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; SureWay Property Management's own rentals page (surewaypropertymanagement.com/new-jersey-and-pennsylvania-homes-for-rent, ~20 live listings) lists 6 Regency Ct, Cherry Hill, NJ 08002 at $3,100/mo. The matching Zillow rental listing shows 'Listed for rent' on 8/19/2026 at $3,100, then a price cut to $2,975 on 10/5/2026 — 58 days before today (2026-10-16). · source: (derived, no url)
  - listing_name: 6 Regency Ct · evidence: Address and original asking rent ($3,100/mo) match exactly between SureWay's own rentals page and Zillow's 'Listed for rent' price-history entry for the same address. Still on the firm feed today. · source: https://www.zillow.com/homes/6-Regency-Ct-Cherry-Hill,-NJ-08002_rb/
  - listing_days: 58 · evidence: zillow_listed_for_rent; 2026-10-16 minus listed 2026-08-19 · source: https://www.zillow.com/homes/6-Regency-Ct-Cherry-Hill,-NJ-08002_rb/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 1cc7e4dd-b383-4bcf-a596-b03b58895fba, 2f287549-d014-4af8-a064-ce91f7c3417d, 0356c397-6da2-4476-9d0d-057ef10e5d14.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-16-loop-oct16-b32-openers/responses/openers-02.json
Write that JSON file and nothing else.
