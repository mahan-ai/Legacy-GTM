# F1 — Account finders

Research pass 2026-08-12. Ways to get net-new PM companies into Attio.

Claims are tagged **VERIFIED** (fetched the source page / official docs) or
**CLAIMED** (vendor marketing, untested).

---

## The gate that decides everything: does the source carry company size?

The ICP is 10–250 employees. ~65% of US PM firms are under 5 people. So a finder
that emits company names with **no size signal** hands us a list that is
two-thirds junk and no way to tell which third is good — and `employee_range` is
exactly the field P1 needs to qualify.

That single question splits the field cleanly:

```
CARRY SIZE     LinkedIn-derived sources — job boards, roster APIs, bought lists
CARRY PROXIES  listing platforms (portfolio size), licence files (agent count per firm)
CARRY NOTHING  most registries, map data, review platforms
```

A finder in the third group isn't useless — it's just incomplete. It needs a
size-resolution step behind it, which is a cost per company, not per list.

---

## Family 1 · Statutory registries — free, legally cleanest

Every PM firm must name a licensed broker in most states. These are public
records published by the state itself, so there's no ToS problem, no scraping,
no vendor. The cost is plumbing: every state is a different file format.

| Source | What it emits | Size? | Refresh | Status |
|---|---|---|---|---|
| **FL DBPR — Real Estate Corporations, Partnerships and Branch Offices** | Firm entities: name, DBA, address, licence number, status | No | Weekly CSV | **VERIFIED** — direct CSV URL published |
| **FL DBPR — Community Association Managers *and Firms*** | CAM firms — the HOA/condo management layer | No | Weekly CSV | **VERIFIED** — `lic38cam.csv` |
| **TX TREC — High Value Data Sets** | `BCRP` / `BLLC` / `REB` records are corporation, LLC and branch-office brokers = firm entities. Also names the officer. | No | **Daily** | **VERIFIED** — field layout published |
| **TX hoa.texas.gov** | 16,426 HOA/condo management certificates, 9,945 carrying manager identity | Portfolio proxy | Statutory filing | **VERIFIED** via SB 1588 / SB 2150 |
| **CA DRE licensee data files** | Daily licensee ZIP, broker-associate list, corp↔broker relations | No | **Daily** | **VERIFIED** |
| **AZ DRE public database** | Company search returns employees, branch offices, **designated broker and branch manager** | Employee list | Live | **VERIFIED** |
| **CO DORA HOA registry** | Searchable by *management company*, not just association | No | Live | **VERIFIED** |
| **AL / KS commissions** | "Company / Personnel List" and monthly licensee CSV | No | Monthly | **VERIFIED** |

**The catch — TX redacts contact fields.** Phone, email and both addresses are
withheld under SB510. You get the entity and the officer's name, not a way to
reach them. That's fine for a *company* finder; it's a problem if you expected
it to double as a contact finder.

**The other catch — a broker licence is not a PM firm.** These files contain
every real-estate brokerage in the state, most of which sell houses. Qualifying
PM-vs-brokerage is a real classification step on a very large input (TX and CA
files are hundreds of thousands of rows).

## Family 2 · Software footprint — proves they're operating, and names the stack

A live `*.managebuilding.com` or `*.appfolio.com` tenant portal is proof of an
operating PM firm, not an inference. Buildium's own docs confirm every customer
gets `yoursubdomain.managebuilding.com` — **VERIFIED**.

| Approach | What it emits | Size? | Cost |
|---|---|---|---|
| **Certificate transparency logs** (crt.sh / subfinder) | Every subdomain ever issued a cert under the PMS domain → tenant slug list | No | Free |
| **HTTP probe of slugs** | Confirms which tenants are live *today* vs churned | No | Free |
| **Bloomberry** | Pre-built: **1,930 detected AppFolio customers**, plus 102 churned and 23 renewal-dated | **Yes** — employee bands | Vendor |
| **BuiltWith** | Technology datasets with company, location, employee and revenue estimates | Yes | Paid dataset |

Two things make this family unusually good:

- **Churn is visible.** Bloomberry separately lists companies that *stopped*
  using AppFolio — a switching signal you can't get anywhere else.
- **The stack is the qualifier.** Running AppFolio/Buildium/Propertyware is
  near-proof of a residential PM operation, which does the PM-vs-brokerage
  classification for free.

Caveat: Bloomberry reports 71% of AppFolio customers at 2–10 employees — mostly
**below ICP**. High precision, wrong size band. Needs the size filter to be
useful, but it *has* one.

## Family 3 · Listing platforms — the only source that carries portfolio size

Apartments.com exposes a **`/details/management` endpoint returning the
management company name, phone, email and leasing office** per listing —
**VERIFIED** across three independent API vendors (RealtyAPI, PropAPIS, Parse).
One vendor also exposes `get_management_companies(company_name, market)`, which
returns every property a named operator runs in a market.

| What you get | Why it matters |
|---|---|
| Management company per building | Company discovery from the property side |
| Properties-per-company | **A real portfolio-size measure** — better than employee count for our ICP |
| Unit counts, rents, year built | Segment signal (multifamily vs SFR) |

**This is the inverse of every other finder.** Everything else starts from a
company and asks what it manages. This starts from managed property and asks who
runs it — which is how you find the firms that have no website and no LinkedIn.

Cost/risk: Apartments.com sits behind Akamai Bot Manager (**VERIFIED** — an
open-source scraper project exists specifically to handle it, using residential
proxies). So this is a paid third-party API or a proxy bill, not a free pull.
CoStar owns Apartments.com, LoopNet and Homes.com — one integration, three
portals.

## Family 4 · Hiring signals — size, proof-of-operating, and intent in one call

A firm posting for a Property Manager is definitionally an operating PM firm,
and job-board APIs return the hiring company's **employee_count_range**.

| Vendor | Scale | Emits |
|---|---|---|
| **TheirStack** | 229M jobs since 2021, 354k source sites, 11M company profiles | Company + size + industry + tech stack; searchable by job title pattern |
| **Crustdata** | Indexed job dataset with company headcount, revenue, funding | Filters, aggregations, geo-radius |
| **LinkUp API** | Indeed + LinkedIn crawler | `employee_count`, `employee_count_range`, HQ, website |
| **Adzuna Intelligence** | Ranked hiring-employer reports by occupation/location | Company + posting count |
| **jobdataapi** | 80+ ATS providers, weekly Parquet dump | Company + geo + industry |
| **LeadMagic Jobs** | Job search + hiring signal | Company + role |

All **CLAIMED** — none tested. But the shape is the strongest of any family:
one query ("Property Manager", US) returns operating PM firms, their size band,
their location, *and* the fact they're growing. It's the only finder where
discovery and prioritisation arrive together.

Known limitation: it only finds firms that are **currently hiring**. That's a
fraction of the TAM at any moment — but it refreshes forever, which suits a
build-once/run-monthly system.

## Family 5 · Purchased lists — cheapest to try, unknown coverage

| Vendor | Claim | Price |
|---|---|---|
| **Openmart** | 40K+ US PM companies, employee count + revenue + specialization (residential/commercial/HOA), weekly refresh, "sourced from business listings and licensing records" | Free tier 200 credits/mo; from $105/mo |
| **PropertyManagerLists** | Per-state lists — e.g. 1,226 companies in NY; two CSVs (people + company) | $99/state |
| **PublicLeads** | One-time CSV, no subscription | $9/city · $19/state · **$99 nationwide** |
| **Data Axle** (AWS Marketplace) | "High-Volume Property Managers" — portfolio size, property types, PMS technology flags, IREM/NARPM certifications | **Listed free** |
| **Rentech Digital** | 77,601 US PM companies | Per-list |
| **Apollo** | Property-manager role database, exportable | Seat |

All **CLAIMED**. Openmart's own comparison table concedes state licence DBs have
"very high" coverage and their edge is speed, not reach — which is an honest
tell about what you're actually buying.

The Data Axle AWS listing is worth a look purely because it's free and carries
**PMS technology flags and professional certifications**, which no other list
vendor claims.

## Family 6 · Map/local data — legally the worst option, despite being obvious

**Google Maps is the one source with a real legal problem, and it's explicit.**

- Maps Platform ToS §3.2.3 "No Scraping": customers must not export, extract or
  scrape Google Maps Content for use outside the services — **VERIFIED**.
- Caching is prohibited except narrow exceptions: place IDs indefinitely,
  lat/lng for 30 days. Names, addresses, phones, websites must be requested live
  and **not warehoused** — **VERIFIED**, Places API policies.
- Google Maps Additional Terms specifically prohibit using Maps to create or
  augment **mailing lists** — the literal use case here.

So "call Place Details for every PM company in a city and save the rows" is
non-compliant even when every individual call is paid for. Cost isn't the
blocker (~$49/1,000 leads); the licence is.

**Overture Maps** is the open alternative — a category/taxonomy-filtered
business directory API with websites, phones, emails and socials, country-level
queries on a free key, and a `min_confidence` knob. No ToS trap. Coverage per
category is the open question.

---

## Summary

| Family | Size signal | Cost | Legal | Best for |
|---|---|---|---|---|
| Statutory registries | No | Free | **Cleanest** | Breadth, per state |
| Software footprint | Bloomberry: yes | Free–low | Clean (public certs) | Precision + churn signal |
| Listing platforms | **Portfolio size** | Proxy/API fees | Grey (Akamai) | Firms with no web presence |
| Hiring signals | **Yes** | API credits | Clean | Size + intent together |
| Purchased lists | Claimed yes | $9–$105 | Clean | Fastest test |
| Google Maps | No | ~$49/1k | **Prohibited for lists** | — |
| Overture Maps | No | Free key | Clean | Google Maps replacement |

## What practitioners actually do — research pass 2026-08-12

Ten independent practitioner accounts, all converging on the same shape. Note:
this discourse lives on LinkedIn and Substack, not X. X searches returned
signal-monitoring content, not list-building.

### The convergent pipeline

```
public registry          who legally exists          ground truth
   ↓
map / listing layer      proves it operates today    domain + phone
   ↓
the company's own site   team, stack, specialisms    enrichment
   ↓
LLM classifier           is this actually our niche  qualification
   ↓
signal scoring           who's worth contacting now  prioritisation
```

Every source ran some version of it. Nobody started from a vendor database.

### The ground-truth ladder (Jordan Crawford, "316 free datasets")

Sources rank by **how far they sit from the real-world event**:

```
1  government registry with a unique ID     someone legally registered, got a number
2  legally-mandated disclosure              SEC filings, state business registrations
3  certification / professional directories board certs, credential lists
4  platform data with real-world grounding  Google Maps, OpenStreetMap
5  association membership lists             self-selected, 10–40% of the real market
6  scraped aggregators and B2B databases    resold, stale, lineage gone
```

His second point matters more than the first: **join-key quality outranks
richness.** A file with a licence number joins to the next file with zero fuzzy
matching. A file without one produces entity-resolution work — he describes a
196,000-row over-merged mess from a keyless build.

### Measured results people report

| Who | What | Result |
|---|---|---|
| GTM engineer, healthcare | CMS NPI federal registry | **29,057 practices**, ~$30 in search credits |
| GTM engineer, healthcare | 26.8M-row federal file via Claude Code, non-coder | list ready in **90 minutes** |
| Agency operator | state licensing → Maps → site ingest → email verify | **143,000 profiles**, 58 columns, 3 weeks |
| GTM engineer | 5 parallel discovery agents over registries/associations/exchanges | **180 → 9,662** verified accounts, same day |
| Verbiflow | Census cities → Maps grid → Claude classifier → review ranking | every US security-guard firm; "seven Python scripts and a DB" |

The recurring claim, stated the same way by several: **aggregators hold ~60% of
any vertical and give you zero view of the missing 40%.**

### The failure modes — all silent, all expensive

These are the most valuable finding in the whole research pass. Every one is a
**quiet undercount**, not a crash.

1. **Registry APIs throttle without erroring.** One operator's pull went empty
   after ~12 states — pages that looked exactly like "no results here". Utah
   returned 163 practices; the real number was 889. Twenty-five states would
   have silently come back near-empty and the run would have "finished".
2. **Bulk exports truncate at round numbers.** A file came back with exactly
   10,000 rows, stopping alphabetically mid-register — everything past M
   missing, and the file looked complete.
3. **Google Maps caps ~60–120 results per query.** A naive Manhattan search
   returned 87 businesses; a grid search over the same area returned **612**.
   Same for the Places API — 250 place IDs per cell, max.
4. **Name→domain resolution is the real cost.** ~39% of small companies have no
   website in the top ten search results. Taking the first search result gives
   **50.1% accuracy**; a trained classifier gets **78.5%**. Registry files carry
   the *legal* name; the world uses the trade name.

The stated discipline, from the operator who got burned: **partition everything,
verify counts twice, make failures loud.** Reconcile your total against the count
the register displays itself.

---

## Recommendation for gtm-hub

**Lead with the sources that hand you a domain. Use registries as the
denominator, not the starting point.**

That inverts the obvious reading. Licence registries sit highest on the
ground-truth ladder — but they give you a legal name and an address and no URL,
and Attio resolves companies on domain. So the cleanest source is also the most
expensive to actually use: every row needs a name→domain resolution capped at
~78% accuracy.

Sources split on exactly that:

```
HANDS YOU A DOMAIN     job boards · Bloomberry · purchased lists ·
                       Apartments.com · Overture
NAME + ADDRESS ONLY    state licence files · HOA registries
```

**The order:**

1. **Seed from domain-carrying sources.** Job-board APIs searching PM role
   titles return operating PM firms *with* `employee_count_range` and a website
   — discovery, ICP gate and proof-of-operating in one call. Add Bloomberry's
   AppFolio list and a $99 nationwide purchased list as a coverage baseline.
2. **Sweep the registries as the denominator.** FL/TX/CA licence files and the
   TX/CO HOA registries tell you who legally exists. Join on name + address to
   what step 1 already resolved. **What doesn't join is the gap list** — and now
   you know the size of your own blind spot, which no vendor will tell you.
3. **Resolve the gap list's domains** with search-then-verify. Hold the failures
   in a review queue; never take the first search result.
4. **Use Overture, not Google Maps**, for the local-coverage layer. Same data
   shape, no ToS problem, free key.
5. **Keep the licence number as the join key.** It's the one stable ID in this
   whole market — resolve a firm once and every future file joins for free.

**The discipline that has to be built in from row one**, because every failure
mode above is silent: partition every pull, reconcile against the source's own
displayed count, treat any round-number row count as truncation until proven
otherwise, and log what was dropped.

## What's untested

1. Every purchased list — none sampled. A $99 nationwide PublicLeads pull and
   Openmart's free 200 credits would settle coverage cheaply.
2. Whether job-board APIs actually return meaningful PM firm volume in the
   10–250 band, or mostly the 500+ platforms.
3. Whether CT-log slug harvesting on `managebuilding.com` / `appfolio.com`
   yields firms Attio doesn't already hold.
4. Overture's PM-category coverage in the US.
5. How much of a state licence file is PM vs general brokerage — the
   classification cost on a 400k-row file.
