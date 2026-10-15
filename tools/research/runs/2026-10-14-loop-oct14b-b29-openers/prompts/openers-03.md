Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-14-loop-oct14b-b29-openers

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

### 89d84b09-b25f-4239-9d55-27bd1c80b08d
- first name: Ethan
- job title: Director of Business Operations
- persona / level: Head of operations / L3
- firm domain: powerpropertymanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model per-address; Checked several of Power Property Management's own /unit/ listing pages: 1036 N. Genesee Ave #9, 1703 Armacost Ave #14 and 2905 W Bellevue Ave are all marked 'RENTED!' and 3408 W Sunset Blvd states 'All of our apartments are currently rented'. 5805 W 8th St #217 is the one still marked 'Available Now' on their own site today. A same-address MLS listing (Compass/eXp, 42-63 days on market) exists for this building but is listed by Keller Williams Realty Los Feliz at a different price/terms, not Power -- a separate unit in the same 57-unit building, so that days figure is not attributable to Power's listing. An avail.co listing for 3524 Chesapeake Ave names 'Power Property Mgmt.' but directs viewers to bfpminc.com, a different, likely name-colliding company, and was excluded. · source: (derived, no url)
  - listing_name: 5805 W 8th St #217 · evidence: Listed directly on Power Property Management's own site (powerpropertymanagement.com/unit/...) under its 'Power Property Management Gallery', with its own leasing phone number and 'net effective of the current lease special' boilerplate. Still on the firm feed today. · source: https://powerpropertymanagement.com/unit/5805-w-8th-st/65bd460157259c11b29ff984

This batch has 1 people; your people array must have exactly 1 entries with these record_ids: 89d84b09-b25f-4239-9d55-27bd1c80b08d.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-14-loop-oct14b-b29-openers/responses/openers-03.json
Write that JSON file and nothing else.
