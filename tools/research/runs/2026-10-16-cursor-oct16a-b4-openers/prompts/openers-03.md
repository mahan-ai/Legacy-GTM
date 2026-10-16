Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-16-cursor-oct16a-b4-openers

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

### 82b7e3e0-6594-4a4e-a95b-6d1e073091bc
- first name: Julie
- job title: Director of Operations - Property Management & Leasing
- persona / level: Head of leasing / L3
- firm domain: bluefrogpm.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Zillow's latest Listed for rent row for 130 Madison Ave, Omro is 8/19/2026, which is 58 days before 2026-10-16. The same address is on the Buildium feed. 128 E Johnson St, Fond du Lac was listed 7/29/2026 (79 days) and was not used. · source: (derived, no url)
  - listing_name: 130 Madison Ave · evidence: The address is on Blue Frog's Buildium rentals page as 130 Madison Avenue, Omro, WI 54963. The Zillow rental uses Blue Frog's Foxen liability-waiver and showing instructions. Still on the firm feed today. · source: https://www.zillow.com/homes/130-Madison-Avenue-Omro,-WI-54963_rb/
  - listing_days: 58 · evidence: zillow_listed_for_rent; 2026-10-16 minus listed 2026-08-19 · source: https://www.zillow.com/homes/130-Madison-Avenue-Omro,-WI-54963_rb/

This batch has 1 people; your people array must have exactly 1 entries with these record_ids: 82b7e3e0-6594-4a4e-a95b-6d1e073091bc.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-16-cursor-oct16a-b4-openers/responses/openers-03.json
Write that JSON file and nothing else.
