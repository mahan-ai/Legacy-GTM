Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.
Then follow the outreach-hooks section "The opener variable: one personalized line per email", Sales (listing campaigns).

# Sales openers · batch 2 of 2 · run 2026-10-08-loop-oct08-rc1-openers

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

### b9e86e85-65d2-455f-bd25-219a73beaae1
- first name: Rafael
- job title: Vice President Operations
- persona / level: Head of operations / L3
- firm domain: reeapartments.com
- facts:
  - listing_category: no_days · evidence: listing_model apartment-community; reeapartments.com is a multi-state apartment-community portfolio (RentCafe-powered) spanning affordable and market-rate housing in AZ, MN, NH, VT, RI, NJ, DE, MD. Agave House (one of its featured properties) shows live units on RentCafe with explicit per-unit 'Availability: Now' and Apply Now buttons for Sage (2bd, units #202/#366) and Juniper (4bd, units #368/#224), updated 'today' per the page; it is an income-restricted (LIHTC) community with real open units to apply for today, not a pure waitlist, so it qualifies as a live listing of the firm's own, but apartment communities carry no per-unit days-on-market figure. · source: (derived, no url)
  - listing_name: the Sage 2-bed at Agave House · evidence: RentCafe's Agave House listing page states 'Property managed by: Real Estate Equities, Inc.' and reeapartments.com (Exa fetch) lists Agave House, 1936 N Trekell Road Casa Grande, AZ 85122 as one of its Featured Properties, matching address exactly. Still on the firm feed today. · source: https://www.rentcafe.com/housing/az/casa-grande/agave-house/default.aspx

### ff8a0c9d-9eba-433c-933a-88a5b13979c6
- first name: Craig
- job title: COO
- persona / level: C-suite / L4
- firm domain: rstrents.com
- facts:
  - listing_category: with_days · evidence: listing_model per-address; rstrents.com's homepage links to 3 live detail pages: 11946 Montana Ave #103 ($4,295), 175-181 N Sycamore Ave #177 ($5,150), and 4262 Lindblade Dr (#240 $2,295, #210 $3,495). The matching Zillow Price History shows the latest 'Listed for rent' row for #103 on 8/10/2026 = 59 days before 2026-10-08 (in the 30-69 window). Sycamore #177 (listed 9/10/2026 = 28 days) and Lindblade #210 (listed 9/23/2026 = 15 days) are under 30 days. Lindblade #240's latest 'Listed for rent' row is 6/24/2026 = 106 days, over the 70-day cutoff, so it was excluded even by name. · source: (derived, no url)
  - listing_name: 11946 Montana Ave #103 · evidence: Listed on rstrents.com's own detail page for this exact unit ($4,295/mo, 3bd/2ba, Apartments #103), matching the Zillow listing at the same address/unit and price. Still on the firm feed today. · source: https://www.zillow.com/homes/11946-Montana-Ave-APT-103,-Los-Angeles,-CA-90049_rb/
  - listing_days: 59 · evidence: zillow_listed_for_rent; 2026-10-08 minus listed 2026-08-10 · source: https://www.zillow.com/homes/11946-Montana-Ave-APT-103,-Los-Angeles,-CA-90049_rb/

This batch has 2 people; your people array must have exactly 2 entries with these record_ids: b9e86e85-65d2-455f-bd25-219a73beaae1, ff8a0c9d-9eba-433c-933a-88a5b13979c6.

Respond with JSON matching this schema exactly (facts_used names the facts the opener uses; evidence is the fact and its source url):
```json
{"batch": 2, "people": [{"record_id": "", "opener": "", "facts_used": ["listing_name", "listing_days"], "evidence": "fact · url"}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-rc1-openers/responses/openers-02.json
Write that JSON file and nothing else.
