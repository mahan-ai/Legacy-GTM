Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-14-cursor-oct14a-b4-openers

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

### 062d372a-b6dc-4506-b404-7d3dcc83f08b
- first name: Jonathan
- job title: Chief Operating Officer
- persona / level: C-suite / L4
- firm domain: landmarknational.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; Willow Creek's floor-plans page lists Gardens A4, a 1-bed/1-bath of 886 sq ft starting at $1,119, plus Gardens A5, A6, A7, A8, B4, and B6 with starting rents. No list date. · source: (derived, no url)
  - listing_name: the Gardens A4 1-bed at Willow Creek · evidence: landmarknational.com/regions links Willow Creek to willowcreekaptskc.com, whose floor-plans page prices Gardens A4. Still on the firm feed today. · source: https://www.willowcreekaptskc.com/floorplans

### ab35a34c-fe48-4412-93e9-005f1a8df379
- first name: Jeremiah
- job title: Chief Operating Officer
- persona / level: C-suite / L4
- firm domain: crawfordhoying.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; French Run inventory showed Baton Rouge 222 (2 bed, 5 units from $1,450), plus Baton Rouge 221 (5) and New Orleans 220 (3). Atlas, The Lane, and Current at The Banks added 8, 6, and 38 available units. Green|House and LVQ are labeled Kaufman communities and were not counted. · source: (derived, no url)
  - listing_name: the Baton Rouge 222 2-bed at French Run · evidence: French Run is linked from Crawford Hoying's rent menu, and its floor-plan widget is the Crawford Communities Reynoldsburg location. Still on the firm feed today. · source: https://www.frenchrunapartments.com/apartments/oh/reynoldsburg/floor-plans

### d0a67803-eb15-4e07-aef1-6e1bd76a958e
- first name: Patty
- job title: Director of Leasing
- persona / level: Head of leasing / L3
- firm domain: ogdencapproperties.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; The Windsor Court page at 155 East 31st Street, New York, NY 10016 shows one-bedroom apartments and 12 floor-plan codes with Check Availability. Days on market were not published. · source: (derived, no url)
  - listing_name: the 1-bedroom at Windsor Court · evidence: Windsor Court is on Ogden CAP Properties' property-listing page, and that building page offers studio, one-, and two-bedroom apartments with Check Availability. Still on the firm feed today. · source: https://www.ogdencapproperties.com/windsor-court-new-york-ny

### 73589419-7cfa-41b6-82b4-1972bf9b0f0a
- first name: Anne
- job title: Principal
- persona / level: C-suite / L4
- firm domain: wilburproperties.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Wilbur's rentals feed shows 50 Horgan Ave #47, Redwood City, a 3-bed condo at $5,800, not marked rented. Zillow's price history latest Listed for rent row is 8/21/2026 ($6,900), with later cuts to $5,800 on 9/28/2026; 2026-10-14 minus 2026-08-21 is 54 days. Newer dated listings (724 Rand St listed 9/28/2026, 325 Channing Ave #313 listed 10/9/2026, 1966 Menalto Ave listed 10/7/2026) are younger. · source: (derived, no url)
  - listing_name: 50 Horgan Ave #47 · evidence: On Wilbur Properties' rentals page today at $5,800, and the Zillow rental says it is professionally managed by Wilbur Properties, DRE#00823559. Still on the firm feed today. · source: https://www.zillow.com/homes/50-Horgan-Ave-APT-47-Redwood-City,-CA-94061_rb/
  - listing_days: 54 · evidence: zillow_listed_for_rent; 2026-10-14 minus listed 2026-08-21 · source: https://www.zillow.com/homes/50-Horgan-Ave-APT-47-Redwood-City,-CA-94061_rb/

This batch has 4 people; your people array must have exactly 4 entries with these record_ids: 062d372a-b6dc-4506-b404-7d3dcc83f08b, ab35a34c-fe48-4412-93e9-005f1a8df379, d0a67803-eb15-4e07-aef1-6e1bd76a958e, 73589419-7cfa-41b6-82b4-1972bf9b0f0a.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b4-openers/responses/openers-02.json
Write that JSON file and nothing else.
