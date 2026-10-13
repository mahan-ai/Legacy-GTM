Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 4 of 4 · run 2026-10-12-loop-oct12-b26-openers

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

### 1bc45732-fa05-420b-90cf-2c668b53a937
- first name: Brett
- job title: Partner
- persona / level: C-suite / L4
- firm domain: lakestoneproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; Fizbo's Lakestone feed (37 listings, 35 available now) shows multiple available 2-bed/2-bath units at 4608 Siggelkow Rd, which is Lakestone's own Waubesa Villages community per lakestoneproperties.com/waubesa-villages. Zillow resolves 4608 Siggelkow Rd #103 to 'Off market' with no active rental price history, so no days figure could be sourced. · source: (derived, no url)
  - listing_name: the 2-bed at Waubesa Villages · evidence: The Fizbo aggregator lists 4608 Siggelkow Rd units as 'via Lakestone', and Lakestone's own site (lakestoneproperties.com/waubesa-villages) lists 4604/4606/4608 Siggelkow Rd, McFarland WI as its Waubesa Villages community. Still on the firm feed today. · source: https://www.lakestoneproperties.com/waubesa-villages

This batch has 1 people; your people array must have exactly 1 entries with these record_ids: 1bc45732-fa05-420b-90cf-2c668b53a937.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 4, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /home/box/src/gtm-hub/tools/research/runs/2026-10-12-loop-oct12-b26-openers/responses/openers-04.json
Write that JSON file and nothing else.
