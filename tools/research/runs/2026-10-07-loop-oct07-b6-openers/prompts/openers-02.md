Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-07-loop-oct07-b6-openers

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

### 8fbc5870-fad7-4601-a76a-5164cee1e2e7
- first name: Daniel
- job title: Director of Operations/REALTOR®
- persona / level: Head of operations / L3
- firm domain: soniatrealty.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Checked soniatrealty.com's own 'New Orleans Homes For Rent' page (21 live per-address listings) and cross-checked several of the oldest-looking ones (price-drop/voucher listings) on Zillow via Exa fetch, ZIP included in each URL, city confirmed as New Orleans. Zillow's price history for 3216 Banks St shows the latest 'Listed for rent' row at 10/1/2026 ($1,650) -- under 30 days old as of 2026-10-07, so no days figure in the 30-69 range is reportable; it is still named as the account's oldest live, attributable, under-70-day listing per the rule that <30 days or no signal files as no_days. · source: (derived, no url)
  - listing_name: 3216 Banks St · evidence: Listing text on Zillow reads '...At Soniat Realty, we strive to provide an experience that is cost-effective and convenient...' (Resident Benefits Package paragraph), and the address/description matches the live entry on soniatrealty.com/new-orleans-homes-for-rent. Still on the firm feed today. · source: https://www.zillow.com/homes/3216-Banks-St-New-Orleans,-LA-70119_rb/

This batch has 1 people; your people array must have exactly 1 entries with these record_ids: 8fbc5870-fad7-4601-a76a-5164cee1e2e7.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/1ef31844-8bd2-4da2-a0f2-35a208c3bf01/scratchpad/wt-b2/tools/research/runs/2026-10-07-loop-oct07-b6-openers/responses/openers-02.json
Write that JSON file and nothing else.
