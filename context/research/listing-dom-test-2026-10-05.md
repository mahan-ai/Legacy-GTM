# Slow-listing research test, 2026-10-05

Can a Claude research agent find one long-listed rental per firm, with a
days-on-market number we can put in a cold email? Hand test before any
listing agent gets built (campaign 1, C-suite sales, needs
`{{listing_name}}` + `{{listing_days}}`).

## Method used

5 real C-suite sales picks from the proof run
(`tools/planner/runs/2026-10-05-whatif-proof-split2-plan.json`), one Sonnet
agent each, Exa search + fetch, read-only. Agents chose their own
days-on-market signal.

## Results

| Firm | Type | Verdict | Best listing | Days signal |
|---|---|---|---|---|
| Apollo Associates Realty (Atlanta) | third-party, single-family | FOUND 30+ | 3695 Morning Creek Dr | Zillow counter 88 d; RentalSource "advertised Apr 29" ≈ 159 d |
| Advantage PMS (Pleasanton, CA) | third-party, single-family | FOUND 30+ | 1103 Cedarwood Loop, San Ramon | RentalSource "advertised Aug 1" ≈ 65 d; Rentler badge 48 d (earlier) |
| Gran Inc. (Seattle) | apartment communities | PARTIAL | Village Green Apts, Kent | RentalSource "6+ months" bucket only; one exact count = 14 d (Rentler) |
| JK Residential (Los Angeles) | apartment buildings (RentCafe) | UNDER 30 only | 5426 Harold Way #202B | HotPads "Listed Sep 23" ≈ 12 d |
| Atlantic Housing Foundation (Dallas) | owner-operator, large affordable communities | NO DAYS | Hillcrest Apts, Euless | none: building pages show move-in dates and sync times only |

**VERIFIED (n=5, small):** single-family / scattered-site managers 2 of 2
found a 30+ day listing with attribution. Apartment-community operators 0 of
3 gave a trustworthy per-unit days number. Large communities list on Zillow
`/apartments/` building pages, which have no per-unit history.

## The better method already exists (website-v2, prospect-demo skill)

The Rentwell audit (2026-09-25, `~/Documents/Work/Clients-OneOffs/Rentwell/RENTWELL-RESEARCH-2026-09-25.md`,
skill `website-v2/.claude/skills/prospect-demo/SKILL.md` step B) measured
days on market like this:

1. Start from the firm's own live listing feed (AppFolio listings: 61 live).
2. For each address, fetch `zillow.com/homes/<address>_rb/` **via Exa**
   (Zillow blocks curl). Try address variants when the first URL misses
   (APT/Unit forms, spelling: "Chesnut" → "Chestnut").
3. **Count from the latest "Listed for rent" row in the price history, not
   the "days on Zillow" counter**, which resets on relists and price events.
4. Confirm the listing is theirs by matching the description to the firm's
   template ("Rentwell text confirmed"); flag mismatches.
5. Record price cuts, relists and move-in discounts.

Why the counter misleads (VERIFIED, Rentwell): counter median 30 d vs
listed-date median 42 d; 515 Cherry St page said 13 d, last listed row was
150 d; 3202 Joe Hammer Sq said 22 d, last listed row 641 d. 58 of 61 listings
matched a Zillow page.

## Full run: all 50 proof accounts, Rentwell method (same day)

10 Sonnet agents, 5 firms each, 3 at a time, brief:
`listing-agent-brief.md` (website-v2 recipe: own feed → Zillow `_rb` via Exa →
latest "Listed for rent" date → attribution check; max 12 listings checked per
firm). Results: `data/listing-dom-50-accounts-2026-10-05.csv`, raw per-firm
JSON in `data/listing-dom-50-raw/`.

| Bucket | Firms | What it means |
|---|---|---|
| Rentwell-like, slow listing found (30+) | **15** | 14 Zillow-verified + Apex (vacancy date from own feed, weaker) |
| Rentwell-like, no Zillow days | 7 | list per address but not syndicated to Zillow rentals (Pioneer, Middleton St, Blair, CB Hyde Park, 619rental, Oak Ranch, C21 NW Commercial whose feed is other brokers' MLS) |
| Apartment-community operators | **22** | no per-unit listed date anywhere (structural) |
| No public listings | 6 | subsidized / waitlist housing, a home builder, nothing live |

**VERIFIED:** the slow-listing hook works today at 15 of 50 accounts (30%).
At most 22 of 50 (44%) list per address at all. 28 of 50 are apartment
communities or have no listings, and need a different hook.

Oldest listings found (days from latest listed-for-rent date): CCL 172 ·
LRS 150 · Chesapeake 146 · Apex 126 (own-feed vacancy date) · KRS 102 ·
Vision 80 · Pointe 75 · Bay PMG Austin 75 · Advantage 66 · Progressive
Urban 64 · Atrium 51 · Adaptive 51 · Advent 46 · Apollo 40 · Statewide 32.

**CRM labels:** 21 of 22 Rentwell-like firms are tagged Third-party PM, but
8 firms tagged Third-party PM are apartment-community managers, so the tag is
a rough filter, not a router. Mislabels found: IRT Living (public REIT,
~33k units), Traditions of America (home builder), C21 NW (commercial),
First Choice (attached to the wrong company's AppFolio).

**Tool quirk:** Zillow often resolves a full address slug to the wrong city;
put the ZIP in the slug and check the page's city before using it.

## Second-source test on the 6 off-Zillow per-address firms (same day)

| Firm | Result | Source that worked |
|---|---|---|
| Blair Realty (Orlando) | 8014 Cote Ct, 74 d | MLS mirrors: "List Date Jul 23, 2026" (Windermere, Coldwell Banker, eXp, cross-confirmed) |
| Oak Ranch (Del Valle TX) | 5427 Paseo Nuevo Cir, ~158 d | HotPads "Listed Apr 30" (no year printed: lower confidence) |
| Pioneer PM (Rockford IL) | 2315 Green St, 125 d; 914 N Chicago Ave, 96 d | Zumper address page "Days on market: N" (2 of 13 listings) |
| Property Mgmt Executives (San Diego) | none | no list date anywhere |
| Middleton Street (Beaufort SC) | none per listing | only firm-level blog averages (51 / 67 d) |
| CB Hyde Park (Chicago) | none | own-site dates are an import timestamp |

Fallback order for the listing agent when Zillow has nothing: MLS mirrors
("List Date") → Zumper ("Days on market") → HotPads ("Listed <date>").
C21 NW Commercial is not tested: its feed is other brokers' MLS listings, so
it belongs in "no own listing".

**Final 50-account split (Luka's 3 categories):** listing with days **18**
(15 + Blair, Oak Ranch, Pioneer) · listing, no days **25** (22 apartment
communities + PME, Middleton, CB Hyde Park) · no own listing **7** (6 + C21 NW).

## Implications for the listing agent

- Use the website-v2 method as the contract: feed → Zillow `_rb` via Exa →
  latest listed-for-rent date → oldest attributable listing → template check.
- Apartment-community operators (owner-operators of large complexes, and
  managers listing through RentCafe/RealPage building pages) will mostly
  have no per-unit days. They need a different hook or a different campaign:
  Luka's call.
- Quote the listed-date number (longer, defensible from Zillow's own price
  history), not the counter.
