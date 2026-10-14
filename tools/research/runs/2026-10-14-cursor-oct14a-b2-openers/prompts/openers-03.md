Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 3 of 3 · run 2026-10-14-cursor-oct14a-b2-openers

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

### b20e8b60-5756-48d9-beba-f5900b69c891
- first name: Stephanie
- job title: Activities Director/Leasing Consultant
- persona / level: Head of leasing / L3
- firm domain: zarembamanagement.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Nob Hill's page, linked from Zaremba's Pennsylvania communities, advertises apartments for rent and prices Suite A, a 1-bed/1-bath of 648-854 sq ft, starting at $1,119–$1,319, plus eight other priced plans. · source: (derived, no url)
  - listing_name: the Suite A 1-bed at Nob Hill · evidence: Zaremba Management's Pennsylvania page lists Nob Hill at 3000 Swallow Hill Road and links nobhillpittsburgh.com as the property site. Still on the firm feed today. · source: https://www.nobhillpittsburgh.com/nob-hill-pittsburgh-pa/

This batch has 1 people; your people array must have exactly 1 entries with these record_ids: b20e8b60-5756-48d9-beba-f5900b69c891.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 3, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b2-openers/responses/openers-03.json
Write that JSON file and nothing else.
