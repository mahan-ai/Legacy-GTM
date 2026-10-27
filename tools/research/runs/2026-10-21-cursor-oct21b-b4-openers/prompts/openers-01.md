Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 1 of 1 · run 2026-10-21-cursor-oct21b-b4-openers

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

### 45809fb1-d1e4-49ca-ade8-fbfcc9f2515b
- first name: Otis
- job title: Owner
- persona / level: C-suite / L4
- firm domain: smithmgt.com
- facts:
  - listing_category: no_days · evidence: listing_model mixed; The firm's units feed shows 10 residential vacancies. 328 Kedzie St #15 is the only one marked available Now; the others show future available dates (11/29/2026 or 08/16/2027). Zillow did not return a rental price history for the Madison addresses checked. · source: (derived, no url)
  - listing_name: 328 Kedzie St #15 · evidence: Smith Management Co., LLC's own units page and the Garden Court unit page list 328 Kedzie St #15 today at $1,200, 2 bed, available Now. The building page gives 324-328 Kedzie St, Madison, WI 53704. Still on the firm feed today. · source: https://www.smithmgt.com/properties/madison/apartments/garden-court-apartments/328-kedzie-st-15

### b280d06e-8802-40d9-b6f1-4d9d5e91b64b
- first name: Leigh
- job title: Co-Owner and President
- persona / level: C-suite / L4
- firm domain: thewilsonagencytn.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Zillow price history for 1429 Stratford Rd #8, Kingsport, TN 37664 has the latest Listed for rent row on 9/2/2026, then price changes only; 2026-10-21 minus 2026-09-02 is 49 days. That unit is on The Wilson Agency Buildium rentals page today at $1,100. The next-oldest dated rental still under 70 days is 116 Tipton Street #401, listed 9/4/2026 (47 days). · source: (derived, no url)
  - listing_name: 1429 Stratford Road #8 · evidence: Buildium unit 8 at 1429 Stratford Road, Kingsport, TN 37664 is $1,100, 2 bed / 1 bath / 1,000 sqft, and the description opens with the same Stratford Road welcome as the Zillow page, which resolved to #8 in Kingsport and shows the ask cut to $1,100 on 9/11/2026. Still on the firm feed today. · source: https://www.zillow.com/homes/1429-Stratford-Road-Kingsport,-TN-37664_rb/
  - listing_days: 49 · evidence: zillow_listed_for_rent; 2026-10-21 minus listed 2026-09-02 · source: https://www.zillow.com/homes/1429-Stratford-Road-Kingsport,-TN-37664_rb/

### b11a289d-3e0f-459b-b82a-dd83b659490d
- first name: Erica
- job title: Founder
- persona / level: C-suite / L4
- firm domain: elitaliving.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; Zillow price history for 19821 Whitman Pl N, Seattle, WA 98133 shows the latest Listed for rent row on 9/2/2026 (later rows are price changes only); 2026-10-21 minus 2026-09-02 is 49 days. The same address is on https://elita.appfolio.com/listings today as unit #1 at $2,495. · source: (derived, no url)
  - listing_name: 19821 Whitman Place N · evidence: The AppFolio card is 19821 Whitman Place N #1, Seattle, WA 98133, a townhome at $2,495. The Zillow page for that address is a Seattle 98133 townhouse for rent whose description names Elita Living, and the 10/12/2026 price change brings the ask to $2,495, matching the feed. Still on the firm feed today. · source: https://www.zillow.com/homes/19821-Whitman-Place-N-Seattle,-WA-98133_rb/
  - listing_days: 49 · evidence: zillow_listed_for_rent; 2026-10-21 minus listed 2026-09-02 · source: https://www.zillow.com/homes/19821-Whitman-Place-N-Seattle,-WA-98133_rb/

This batch has 3 people; your people array must have exactly 3 entries with these record_ids: 45809fb1-d1e4-49ca-ade8-fbfcc9f2515b, b280d06e-8802-40d9-b6f1-4d9d5e91b64b, b11a289d-3e0f-459b-b82a-dd83b659490d.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 1, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", "hold": ""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21b-b4-openers/responses/openers-01.json
Write that JSON file and nothing else.
