# Closing the account gap — cost, trade-offs, and the roadblocks

2026-08-12. What it actually takes to find the missing in-ICP PM firms, priced
per *usable* account, with the failure modes named up front.

---

## Correction 1 — the gap is bigger than 5,820

The 6,724 denominator is **SUSB firms in NAICS 531311, residential PM only.**
Our 904 held companies are not all 531311:

| Sub-niche of the 904 | Count | In 531311? |
|---|---|---|
| PM - General | 402 | probably |
| Commercial / Retail | 154 | **no** — 531312 |
| Residential - Multifamily | 132 | yes |
| HOA / Community Association | 99 | **no** — separate |
| Residential - Single Family | 68 | yes |
| blank | 55 | unknown |
| Short-Term Rental | 42 | **no** — 721 |
| Affordable / Section 8 | 31 | yes |
| Student Housing | 13 | yes |

**Plausibly residential: 603. Not residential: 301.**

So against the 6,724 denominator we hold **603, not 904** — coverage is **9%,
not 13%**, and the gap is **~6,121, not 5,820**.

Two further complications:
- **238 of the 904 are dual-niche with Real Estate Brokerage.** Whether a
  brokerage that also manages counts as a 531311 firm is genuinely ambiguous,
  and it changes the denominator either way.
- **14% of all held PM companies (254) have a blank `employee_range`** — so even
  our own records can't all be gated.

## Correction 2 — the failure modes are not uncorrelated

This is the naive part of what I said earlier.

**Our existing 904 came from Apollo, via Ample Leads.** Instantly SuperSearch,
Apollo, Bloomberry's size bands, and essentially every purchased list resolve
back to the same LinkedIn company graph.

So running Instantly is not a new source — **it's a second pass over the well we
already drank from.** Expected overlap with the 904 is high; expected net-new is
unknown and possibly small. I presented four "independent" approaches when three
of them share a substrate.

Only two things in the whole field are genuinely orthogonal to LinkedIn:

```
property-side (listings → who manages this building)
registries    (who is legally licensed to do this)
```

## Correction 3 — Instantly's size filter is provably broken

Inside an `employee_count: [11-50, 51-200]` filter, SuperSearch returned
**Bozzuto, Vornado Realty Trust, Lincoln Property Company, RPM Living, Southern
Management and Douglas Elliman** — all 1,000+ employee firms.

Consequence: **we cannot trust the ICP gate from this source.** Every row needs
size re-derived on our side, which is a second cost per account, not a free
field.

---

## The question that decides where $400 goes

> Is the missing 6,121 **invisible to LinkedIn**, or merely **not yet pulled
> from LinkedIn**?

Those have completely different price tags.

- **Not-yet-pulled** → the fix is credits we already own. Near-zero marginal cost.
- **Invisible** → the fix is property-side and registry work. Real engineering,
  and the LinkedIn-derived vendors are all dead ends.

**The test, and it's nearly free:** take 200 PM firms from the Florida DBPR
registry (free weekly CSV, statutory, complete). Check how many appear in
Instantly SuperSearch.

```
80%+ found  →  pulling problem. Spend $0, use existing credits.
~50% found  →  split. Run both lanes.
<30% found  →  coverage problem. LinkedIn-derived spend is wasted.
```

Cost: a few hundred SuperSearch credits out of 15,912 available, plus an
afternoon. **Nothing else should be bought before this number exists.**

---

## The four strategies, priced per usable account

"Usable" = has a domain, a size band, and evidence it's a PM firm. Anything
short of that needs another step, and the step is the real cost.

### A · Instantly SuperSearch — $0 incremental

| | |
|---|---|
| Mechanism | People → their companies |
| Raw pool | 58,098 PM-titled leads, 11–200 employees, US |
| Cost | 15,912 credits already paid for; $425 per additional 50K |
| Gives domain | **Unverified** — `companyDomain` is a list column, but export contents not confirmed |
| Gives size | **Yes but wrong** — see Correction 3 |

**Roadblocks, in order of severity:**
1. **Substrate overlap with our existing 904.** The single biggest unknown.
2. **Lead-to-company ratio is unknown and adversely skewed.** A 200-person firm
   has ~25 people titled "Property Manager"; a 15-person firm has 2–3. So credits
   are consumed disproportionately on the large accounts we need least. 58,098
   leads is likely ~10–12K companies, heavily weighted to the top.
3. Credit consumption per exported lead unverified — could be 1, could be more
   with verification.
4. Size band untrustworthy; needs a second source per row.

### B · Property-side (Apify → Apartments.com) — ~$50–150 to test

| | |
|---|---|
| Mechanism | Listing → management company |
| Gives domain | No |
| Gives size | No — but gives **properties-per-company**, a better proxy |

**Roadblocks:**
1. **CoStar owns Apartments.com** and has an active enforcement posture. Akamai
   Bot Manager on top. This is the legally weakest option after Google Maps.
2. **The "management company" field is frequently not the PM firm** — on
   multifamily it's often the owner, an asset manager, or a marketing brand.
   Needs a classification pass with a real error rate.
3. **Listings ≫ companies.** You may scrape 50,000+ listings to isolate ~3,000
   distinct managers. Billing is per listing.
4. Multifamily skew — misses the SFR firms, which is 68 + much of the 402
   "PM - General" in our own data.
5. **Two enrichment steps per row afterwards** (domain, then size), because it
   supplies neither.

Genuinely orthogonal to LinkedIn. That's its whole value.

### C · PMS footprint (Bloomberry) — $199/mo, half the budget

| | |
|---|---|
| Mechanism | Which firms run AppFolio / Buildium / Propertyware / Entrata |
| Gives domain | **Yes** — detection is domain-based |
| Gives size | Yes, but LinkedIn-derived |

**Roadblocks:**
1. **71% of their AppFolio detections are 2–10 employees** — below ICP. Of ~1,930
   detected, maybe ~550 are usable. Across all PMS vendors, plausibly 2,000–4,000.
2. Size data inherits the same LinkedIn trust problem.
3. $199 is half the budget for one month of one source.
4. Coverage bounded by which PMS vendors they track.

The churn signal (firms leaving Propertyware) is real and available nowhere else.

### D · Registries + resolution — ~$40 in API spend, expensive in time

| | |
|---|---|
| Mechanism | Statutory licence and HOA filings |
| Gives domain | **No** |
| Gives size | **No** |

**Roadblocks:**
1. **Name → domain resolution caps at ~78% accuracy**, and ~39% of small firms
   have no website in the top ten search results at all.
2. **PM-vs-brokerage classification over ~400K rows per large state.**
3. Texas redacts contact fields under SB510.
4. Silent truncation — registry APIs throttle without erroring; bulk exports stop
   at round numbers mid-alphabet.

**But:** the file is free, complete, and it is the **only source that can tell
you your true coverage.** In dollars it's the cheapest option here. In
engineering time it's the most expensive — and with $400 and a working ingest
pipe, time is the binding constraint, not money.

---

## The trade-off nobody has priced yet

6,121 net-new accounts × ~29 targetable people ≈ **177,000 people.**

Sending capacity is ~613 new contacts/day. That's **~9 months of full-tilt
sending** from accounts we don't have yet — on top of the ~24,000 targetable
people already sitting at the 904 accounts we do have.

So "find all 6,121" may be the wrong objective. **Find the best 1,500** — the
51-250 firms, where a single account is worth ~50 leads — gets you the same
sending volume for a quarter of the discovery cost.

---

## Recommendation

1. **Run the Florida overlap test first.** Nearly free, and it's the only thing
   that tells you whether the LinkedIn-derived lane is worth any money at all.
2. **Fix `employee_range` on the 254 blanks we already hold** before buying
   anything. Free, and it's 254 accounts recovered from records we own.
3. **Spend nothing until (1) returns a number.** Every vendor above is still
   purchasable next week; the $400 is worth more after the test than before it.
