# Account mapping — objective, evidence, and test log

Working document. Started 2026-08-12. Records the objective, every measurement
taken, and every estimate that turned out to be wrong.

**Rule for this document: separate what was measured from what was estimated.**
Every estimate in this effort so far has shrunk when it was measured. That
pattern is itself a finding and is tracked in §6.

---

## 1 · The objective

Fill the top of the funnel with property-management companies that match the
ICP, so the ingest pipeline has something to process and the campaign queue has
something to send to.

```
TAM (SUSB 2022, NAICS 531311 residential PM)
  all US firms            40,091
  ICP: 10–249 employees    6,724

Held in Attio (measured 2026-08-12)
  PM companies             1,805
  in ICP employee bands       904
  of those, residential       603     ← the real comparable
```

**Coverage: 603 / 6,724 = 9%.**

An account is only *usable* when it has three things. Any source missing one
imposes a second cost per row:

```
domain          Attio resolves companies on domain
employee band   the ICP gate (P1) cannot run without it
PM evidence     the niche classifier needs a description
```

### Why this is the bottleneck

Measured on the 904 in-ICP companies we hold:

| | |
|---|---|
| People at those companies | 1,337 — **1.48 per company** vs ~29 targetable |
| Companies holding exactly one person | **662 of 904** |
| People with no job title at all | **1,019 of 1,337** |
| Classified people who are Owner or C-suite | **280 of 284** |
| Property Managers, Leasing or Maintenance staff held | **zero** |
| People already contacted | **1,298 of 1,337 — 97%** |

The sendable population is roughly 11 people. The base is not unenriched — it is
**shallow, single-persona, and burnt.**

---

## 2 · Constraints

- **Budget: $400.** Stated 2026-08-13.
- **No agency.** Build it in-house.
- **Target: 3,000–4,500 net-new in-ICP accounts.** See §6 — current evidence does
  not support this figure.
- Ingest already exists: resolve → enrich → screen → write → queue. The front
  door is a CSV plus a `sources.py` mapping.

---

## 3 · What was measured

### Round 1 · Attio census · 2026-08-12 · free

Full read-only pull of 20,988 companies and 37,444 people.

- 1,805 PM companies; 904 in ICP bands; 1,337 people at those
- 100% of held people have an email, 69% also LinkedIn — **contactability is not
  the problem**
- 254 of 1,805 PM companies (14%) have a **blank `employee_range`**

### Round 2 · The denominator was wrong

Sub-niche breakdown of the 904:

| Sub-niche | Count | In NAICS 531311? |
|---|---|---|
| PM - General | 402 | probably |
| Commercial / Retail | 154 | no |
| Residential - Multifamily | 132 | yes |
| HOA / Community Association | 99 | no |
| Residential - Single Family | 68 | yes |
| blank | 55 | unknown |
| Short-Term Rental | 42 | no |
| Affordable / Section 8 | 31 | yes |
| Student Housing | 13 | yes |

**Only 603 are comparable to the 6,724 denominator.** Coverage revised 13% → 9%.
Also: 238 of the 904 are dual-niche with Real Estate Brokerage, which makes the
denominator genuinely ambiguous at the edges.

### Round 3 · Vendor landscape · research only

68 vendors across 10 classes. Full catalogue in
`context/research/account-finder-vendors.md`. The sorting question that mattered: **does the
source return company size, and does it return a domain?**

### Round 4 · How agencies do it · research only

Seven-step process, essentially universal. Full write-up in
`context/research/tam-agency-fulfilment.md`. Two things adopted from it:

- **Sample 100–500 records and validate before any full run.** Treated as a
  beginner mistake to sweep a full TAM first pass.
- **Tiered refresh** — monthly for assigned accounts, quarterly for long-tail —
  rather than one flat cooldown.

Market rate for this work: $5–8K/mo retainer, or $5–15K per project build.

### Round 5 · Instantly SuperSearch · free

| | |
|---|---|
| Plan | Hyper Credits, $300/mo, 20,000 credits/mo |
| **Unused credits this month** | **15,912** |
| Leads titled "Property Manager", 11–200 employees, US | **58,098** |
| Leads matching keyword "property management", same filters | 925,930 |

Record shape: name, title, location, LinkedIn URL, company name, company ID.
**No domain in the preview payload.**

**Defect found:** the `employee_count` filter is unreliable. Bozzuto, Vornado
Realty Trust, Lincoln Property Company and RPM Living — all 1,000+ employees —
returned inside an `11–50 / 51–200` filter. The ICP gate cannot be trusted from
this source.

### Round 6 · Registry access · free

- **Florida DBPR is Cloudflare-protected.** Direct fetch and browser-UA fetch
  both returned a managed challenge. The weekly CSVs are not machine-accessible.
- **Texas TREC is on Socrata** (`data.texas.gov`, `s7ft-44qi`), 322,922 records,
  full SoQL filtering, no challenge.

Texas, active `Broker Company` records only — **13,831 total**:

| Name pattern | Count |
|---|---|
| PROPERTY MANAGEMENT | **404** |
| MANAGEMENT | 885 |
| PROPERTIES | 900 |
| REAL ESTATE | 2,288 |
| REALTY | 3,983 |

Only the first is high-precision. "REALTY" and "REAL ESTATE" are sales
brokerages.

### Round 7 · The coverage test

Purpose: decide whether the missing accounts are **invisible to LinkedIn** or
merely **not yet pulled from LinkedIn**. Those have different price tags.

Ground truth: the 404 Texas firms — statutory, non-circular, not derived from
any vendor.

| Measurement | Result |
|---|---|
| Of 404, already in Attio | **4 — 1.0%** |
| Of a 20-firm sample, found in Instantly | **7 — 35%** |

Hits ranged 2–36 leads. Thirteen returned zero.

**Two confounds, both unresolved:**
1. Most of the 404 are 1–5 person shops, below ICP — the band where LinkedIn
   coverage is worst. So 35% understates coverage for 10–250 specifically.
2. Several hits (Fortis 36 leads, Heart, Southeast Texas, Real Star) are
   probably name collisions with same-named firms in other states, which
   inflates the number.

**The unambiguous finding: we hold 1% of Texas's licensed PM firms.** Whatever
the substrate ceiling is, we are nowhere near it.

### Round 8 · Widening the registry lane

Socrata federated catalogue search for real-estate licence datasets returned
usable endpoints in **five states only**: TX, NY, CO, CT, DE. Colorado's file is
individual-level with no business names. Delaware is tiny. Realistically **three
usable states.**

New York (`data.ny.gov`, `9twf-9yig`), 42,890 active brokers:

| Name pattern | Count |
|---|---|
| PROPERTY MANAGEMENT | **254** |
| MANAGEMENT | 1,110 |

**Combined output — in hand:**

```
TX 404 + NY 254            658 rows
after name normalisation   618 unique firms
already in Attio             8  (1.3%)
NET-NEW verified PM firms  610
```

Saved to `registry_pm_firms.csv`. **Every row carries the designated broker's
name** — at a small PM firm that person is the owner, so each row is an account
*and* the L4 persona.

### Round 9 · The §7 domain test — RUN · 2026-08-13 · ~$1

First, the asset itself: `registry_pm_firms.csv` was never in the repo — it
lived in an ephemeral session scratchpad (`/private/tmp`, gone on reboot).
Recovered to repo root. Also pulled Connecticut (`data.ct.gov`, `fwpc-pgqj`):
23 active PM-named broker firms, **22 net-new — the Socrata registry frontier
is effectively tapped at 640 firms** (403 TX / 215 NY / 22 CT). NY rows now
carry cities re-joined from the source registry.

Domain resolution, search-then-verify (Exa, 1–2 searches per firm, verify
name + state + address, never take the first result), stratified sample
**n=120** (78 TX / 42 NY), four parallel agents, 11 minutes wall-clock:

| Verdict | n | % |
|---|---|---|
| resolved — own domain, verified | **82** | **68%** |
| — of which high-confidence | 73 | 61% |
| directory/portal only — operating, but no own site | 17 | 14% |
| nothing usable found | 21 | 18% |

**68.3% ± 8 (95% CI 60–77). TX 68%, NY 69%.** Against the §7 gate: clears
~50% decisively, brushes 70% → **the registry lane is viable.** Consistent
with the practitioner ceiling (78.5% trained classifier; first-result-only
scores 50.1%), so there is headroom, not a wall. The 82 domains are merged
into `registry_pm_firms.csv`; per-firm evidence in `registry_domain_test.csv`.

Also observed, all three previously suspected:

- **A resolved domain is not yet an ICP account.** Among the 82: Boxer
  (commercial, 1,000+), Fairfield Residential (national multifamily), LeFrak
  (owner-operator), OConnor (capital-partners division), OES and Diamond
  (commercial). Rule 0 / Rule 3 classification still stands between a domain
  and a written account.
- **Same firm, two states, one domain.** Boxer appears in both the TX and NY
  files and resolves to boxerproperty.com twice. Dedup on domain, never name.
- **Collisions get caught.** Two firms were correctly rejected as
  "collisions only" (same name, wrong state) — the Round 7 confound is
  controllable with address-level verification.

### Round 10 · Three lane probes · 2026-08-13 · free

- **CT-log slug harvesting is dead.** `crt.sh` on `%.managebuilding.com`:
  120 cert entries, wildcard certificate, one non-tenant subdomain. Tenant
  slugs never reach the transparency logs. Closes `account-finders.md`
  untested item 3; Bloomberry's DNS-traffic method is the only route into
  the PMS footprint.
- **NARPM's directory is off-limits, explicitly.** Public, 5,529–5,896
  member results with firm names — and a Use Policy prohibiting copying and
  "commercial or solicitation purposes," legal action threatened. Same class
  as Google Maps: visible data, a licence that says no. Not a scrape target.
- **Data Axle's AWS listing is real and $0.** "High-Volume Property
  Managers" (AWS Data Exchange `prodview-4arts6hxo26j6`, dataset
  `MKT_PROPERTY_MANAGERS_BUSINESS`, S3 delivery, free subscription, no end
  date). Claimed fields: property types incl. residential, portfolio size
  100–5,000+ units, employee count, revenue bands, PMS technology flags, and
  **IREM/NARPM certifications** — the compliant route to the association
  signal. Skew warning: "high-volume / 100+ units" may sit above parts of
  the ICP. Row count unknowable until subscribed (AWS console, ~5 min).

### Round 11 · The in-band coverage test — RUN · 2026-08-13 · $0, zero credits

Instrument: the SuperSearch **count** endpoint — counts and previews consume
no credits. `company_name` matching is contains-style (probe: "Boxer" 4,710 vs
"Boxer Property" 232), so generic names were disambiguated with a state
filter, HQ states pulled from Attio `primary_location`. That pairing is a
reusable $0 company-presence oracle with collisions controlled.

Three tiers of ground truth, 77 firms total:

| Tier | n | Found | Depth |
|---|---|---|---|
| Attio in-band residential (Apollo lineage) | 35 | **35 — 100%** | median ~25 leads/firm |
| Registry firms **with** own website (Round 9) | 27 | **14 — 52%** | median ~4 leads |
| Registry firms with **no** own site | 15 | **2 — 13%** | 1–2 leads |

What it means:

- **The substrate sees the professionalized segment and misses the dark
  tail.** Web-dark ≈ LinkedIn-dark. The ICP band (10–249) is the
  professionalized segment by definition — so the missing 6,121 are mostly
  *never-pulled*, not *invisible*. The §"question that decides where $400
  goes" is answered: it's a pulling problem.
- The 35's Apollo lineage biases their 100% upward. Honest in-band coverage
  for firms we never bought: **bounded 52–100%, best read 70–90%.**
- Pool at title "Property Manager", US, 11-50 + 51-200: **127,237 leads**
  (contains-matching; Round 5's 58k was the stricter title form).
- **Net-new bound requiring no spend:** Attio holds 1,805 PM companies; the
  pool is roughly 15–25k distinct companies → **net-new ≥ 85%** even if every
  held company sits in the pool.
- Round 7's 35% is explained, not contradicted: it blended the tiers
  (52% webbed / 13% dark) on a mostly-sub-ICP, mostly-tiny sample.
- Depth at held accounts: known in-band firms carry a **median ~25 leads** in
  SuperSearch while our sendable population is ~11 people — the credits can
  refill people at burnt accounts, not just find new ones.
- Data-quality find en route: **166 of 201 explicit-residential in-band Attio
  companies carry their domain as the display name** (35 real names) — an
  import artifact that will bite name-keyed matching and personalization.

Per-firm evidence: `instantly_coverage_test.csv` (repo root).

**Strategy verdict:** the backbone gate (≥60/40–60/<40) clears on the best
read. Mass-pull SuperSearch → verify on the firm's own site → ingest is the
majority engine; compiled data (Data Axle free, Openmart free credits) is the
audit and gap-filler; registries are the honesty meter. The dark ~13–18% is
unreachable for email-first GTM and is written off the 6,724 for planning.

### Round 12 · The export sample — RUN · 2026-08-13 · 100 credits

100 leads imported from the PM pool into list "SuperSearch sample 2026-08-13"
(`7ab8e799-e7d6-470b-84fe-f3c84c5e722d`) with work-email enrichment on.
Balance 15,186 → 15,086.

| Question (open since Round 5) | Answer, measured |
|---|---|
| Credits per exported lead | **exactly 1.0** — 100 leads, 100 credits, email verification included |
| Does the export carry a domain | **yes, two fields** — `companyDomain` + `sourceCompanyDomain`, 100/100 rows |
| Email delivery | **100/100 verified** (`verification_status: 1`) |
| Lead → distinct company ratio | **100 → ~90** — the feared large-firm skew is absent in the unsorted pool |

Fine print that matters:

- **`companyDomain` is email-derived; `sourceCompanyDomain` is the LinkedIn
  company site.** They disagree on ~10% of rows (Greystar lead carrying
  edrtrust.com, Southern Management carrying smcmail.com). **Join companies on
  `sourceCompanyDomain`, fall back to `companyDomain`** — maps directly onto
  the resolver's domain cascade.
- **The `employee_count` filter is silently ignored** by both the count and
  the import endpoints on this API path — echoed back as `employeeCount: []`.
  Correction 3 upgrades from "size filter untrustworthy" to "size filter
  absent." All size gating is ours, which was the plan anyway.
- Eyeball composition of the ~90 companies: roughly a third SMB third-party
  residential PM-shaped (PMI franchises, Keyrenter, Born, Barsky, Toad…),
  roughly half enterprise/commercial/REIT (Greystar ×4, CBRE, Colliers,
  Vornado, RXR…), the rest owner-operators and single buildings. The
  classifier pass turns this eyeball into the measured in-ICP rate.
- Economics at these ratios: ~1.1 credits per distinct company before
  screening → **this month's remaining 15,086 credits ≈ ~13,500 distinct
  companies of raw candidate mass**, refreshing 20,000 credits monthly.

### Round 13 · In-ICP rate of the pool — RUN · 2026-08-13 · ~$1

Round 12's 90 distinct companies classified on their own websites (three
Sonnet agents applying Rule 0, Rule 3, and multi-signal size):

| Verdict | n | % |
|---|---|---|
| **ICP — third-party residential, size plausible** | **16** | **17.8%** |
| — of which flagged possibly <10 staff | 2 | — |
| Borderline — residential third-party, mixed lines | 11 | 12.2% |
| Owner-operator (Rule 3 kill) | 21 | 23.3% |
| Commercial / CRE (Rule 0 kill) | 21 | 23.3% |
| Third-party PM but >250 employees | 9 | 10.0% |
| HOA 4 · STR 1 · not-PM 5 · solo shops 2 | 12 | 13.3% |

What the number means:

- **Rule 3 earns its keep.** Owner-operators plus commercial firms are 47% of
  the pool — kills nothing upstream of the firm's own website can see. The
  title filter alone would have written Vornado and 20 Greystar-class
  operators into Attio as "ICP."
- **The exchange rate: ~6.3 credits per clean ICP account** (100 credits →
  16). Strict floor 7.1 (excluding the two size-flagged); borderline
  resolution pushes toward ~5.
- The rate is improvable before spending anything. Seven large companies
  consumed 17 of the 100 credits (Greystar alone took 4) — a rolling
  `company_name` **exclude list** of seen non-ICP companies raises both
  companies-per-credit and the ICP rate on every subsequent slice. A
  `company_name` **include** on "Property Management" is the other free
  multiplier, testable with $0 count calls first.
- At the measured floor: the remaining **15,086 credits ≈ ~2,400 clean ICP
  accounts this month**, and the ~2,760 net-new needed for majority coverage
  of the 6,724 is **one-to-two months of already-paid credits**, plus
  classifier passes (~$30–130/month of LLM+fetch at production volume).
- Sample honesty: n=90 → the 17.8% carries ±8 at 95% CI.
- Immediately actionable: the 16 ICP companies (and 11 borderlines for
  review) are sitting in `supersearch_sample_classified.csv`, ready to be the
  first dry-run company import through ingest.

---

## 4 · ICP criteria loaded

From the "Roles & Synonyms" and "Classifier Rules" tabs of the PM TAM sheet.
Three rules change how accounts get qualified:

- **Rule 0 · Company gate first.** Industry = real estate / property management,
  10–250 employees, *and* the third-party test — before any title match. Only
  seven title strings may classify on their own: Regional Property Manager,
  Director of Property Management, Leasing Agent, Maintenance Technician,
  Designated Broker, Property Accountant, Assistant Property Manager.
- **Rule 3 · Third-party vs owner-operator.** "Serving property owners /
  investors" = third-party PM, in ICP. "Our communities / our residents / our
  portfolio" = owner-operator, **different buyer, no owner clients**. Nothing in
  the pipeline currently applies this test. It is why Bozzuto and Lincoln
  Property should be excluded on grounds other than size.
- **Rule 10 · Headcount data is ~3x wrong for PM firms.** Vendor employee counts
  undercount because on-site and offshore staff are invisible. Never size-gate
  on a single headcount source.

---

## 5 · Current position

**In hand (2026-08-13):** 640 registry PM firms (403 TX / 215 NY / 22 CT) with
broker names, **82 with verified domains merged in.** Domain resolution
**measured at 68%.** ~$1 spent of $400.

**Not yet known:**

| Unknown | Why it matters |
|---|---|
| ~~Domain resolution rate~~ | **Answered: 68% (60–77 CI), Round 9** |
| ~~Instantly coverage for the 10–250 band~~ | **Answered: tiered — 100% Apollo-lineage / 52% webbed registry / 13% dark; best read 70–90% in-band. Round 11** |
| ~~Credits per lead / domain in export~~ | **Answered: 1.0 exact, domain on 100/100 rows (Round 12)** |
| ~~In-ICP rate among SuperSearch pool companies~~ | **Answered: 17.8% clean + 12.2% borderline → ~6.3 credits per ICP account (Round 13)** |
| Rate uplift from exclude-list + "Property Management" name filter | Both free to test with counts; decides whether the exchange rate improves toward ~3–4 credits/account |
| In-ICP rate among resolved registry firms | Registry rows skew small and include commercial/owner-operators; decides how hard to widen the lane (CA DRE next) |
| Data Axle AWS dataset row count + band skew | The one free source claiming employee count + property type + certification flags in one file |

---

## 6 · The estimate-revision log

Kept deliberately. Every projection made in this effort has shrunk when
measured.

| Claim | Original | After measurement | Cause |
|---|---|---|---|
| ICP coverage | 13% | **9%** | 301 of the 904 are not residential PM |
| Gap to close | 5,820 | **6,121** | same |
| Instantly sweep yield | 1,800–2,700 | **800–1,500** | 35% substrate coverage, itself confounded |
| Registry lane | "44 states, thousands of firms" | **3 states, 610 firms** | conflated *licence required* with *API published* |
| Target feasibility | 3,000–4,500 achievable | **1,000–2,000 defensible** | cumulative effect of the above |
| Registry domain resolution | ≥70% hoped, <40% feared | **68% measured (60–77 CI)** | first projection in this effort to hold under measurement |
| Instantly substrate coverage | 35% (Round 7, all firms pooled) | **100% / 52% / 13% by tier** | Round 7 blended professionalized and dark firms; stratifying by web presence dissolves the confound |
| Lead→company skew | "58k leads ≈ 10–12k companies, top-heavy" | **100 leads → ~90 companies** | the unsorted pool has a fat small-firm tail; the skew fear came from imagining per-company credit drain |
| Credits per exported lead | assumed 1, feared more | **1.0 exact, verification included** | measured on a real import |
| Pool in-ICP rate | eyeballed ~1/3 (Round 12) | **17.8% clean (+12.2% borderline)** | the eyeball missed how many Property Manager titles sit at owner-operators and commercial firms — Rule 3's whole point |

**Also corrected mid-effort:**

- Four "independent" approaches were proposed when three shared the LinkedIn
  substrate. Our existing 904 came from Apollo via Ample Leads; Instantly,
  Apollo, Bloomberry sizes and most purchased lists resolve back to the same
  graph. Only **property-side** and **registries** are genuinely orthogonal.
- Assets already owned were overlooked in favour of new vendors — Instantly
  credits, the Ample Leads `sources.py` mapping, Apify.

---

## 7 · Next test

~~Resolve domains for the 610~~ — **run 2026-08-13, 68%, lane viable (Round 9).**
~~In-band substrate coverage~~ — **run 2026-08-13, tiered 100/52/13 (Round 11).**
~~Export mechanics~~ — **run 2026-08-13, 1 credit/lead, domain in export (Round 12).**
~~Pool in-ICP rate~~ — **run 2026-08-13, 17.8% clean, ~6.3 credits/account (Round 13).**

The backbone lane is fully measured. What remains is build + scale:

1. **Build the classify station as repo code** — homepage fetch + OpenRouter
   classifier applying Rule 0 / Rule 3 / size signals (the agent-run proved
   the logic; production runs on the `llm.py` pattern, ~$0.002–0.01/company).
   Plus a `supersearch` `Mapping` in `sources.py` keyed on
   `sourceCompanyDomain`. First dry-run: Round 13's 16 ICP companies into
   Attio via ingest.
2. **Test the two free rate multipliers** with $0 counts: rolling
   `company_name` exclude list of seen non-ICP majors; `company_name` include
   "Property Management". Decides if the exchange rate drops toward 3–4
   credits/account.
3. **Pull the Data Axle AWS dataset** ($0; Luka's AWS console, ~5 min): the
   sized-core audit lane.
4. **Finish the registry lane** (~520 firms to resolve, ~$3): audit set +
   small-firm tail.
5. **Production pull loop, monthly:** import slice → dedupe on
   `sourceCompanyDomain` → classify → ingest `--apply` → grow the exclude
   list → repeat while credits last. At the measured floor this reaches
   majority coverage of the 6,724 in one-to-two credit months.

---

## 8 · Related documents

| File | What |
|---|---|
| `prospecting-systems.md` | The 11-system ledger — finders, pipe, control |
| `account-finders.md` | Six families of account source, with legal posture |
| `account-finder-vendors.md` | 68 vendors, 10 classes, priced |
| `tam-agency-fulfilment.md` | How TAM agencies deliver, and what they charge |
| `account-gap-strategy.md` | Cost per usable account, and the roadblocks per approach |
| `../registry_pm_firms.csv` | The asset: 640 registry firms (TX/NY/CT), broker names, 82 verified domains |
| `../registry_domain_test.csv` | Round 9 evidence: all 120 sampled firms, verdict + domain + source URL each |
| `../instantly_coverage_test.csv` | Round 11 evidence: 77 firms across three tiers, SuperSearch lead counts |
| `../supersearch_sample_classified.csv` | Round 13 evidence: 90 pool companies, verdict + size + reason each — the 16 ICP rows are the first import batch |
