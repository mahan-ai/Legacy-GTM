# The account effort — complete timeline

Every step of the "fill Attio with in-ICP property-management companies"
effort, from the first question to now. Written 2026-08-31 after an 18-day gap.

**One line: the whole chain is measured and nothing is built.** Majority TAM
coverage costs 1–2 months of Instantly credits already being paid for, and the
work stopped exactly at the measurement→build boundary.

Companions: `status.md` (whole-project state, both efforts) ·
`account-mapping.md` (the working data, Rounds 1–13) ·
`session-log-2026-08-13.md` (the sprint-day narrative).

---

## 0 · How to read this

Three kinds of work happened, and they are not equal:

| Tag | Meaning |
|---|---|
| **MEASURED** | A number came back from a live system. Trustworthy |
| **RESEARCH** | Read the market. Useful for direction, not for planning |
| **BUILT** | Code exists and runs. **Nothing in this effort is BUILT** |

The effort has a track record worth stating up front: **every estimate made
before measuring turned out to be too optimistic**, until Round 9. The
revision log in §5 is kept deliberately.

---

## 1 · Where it started · 2026-08-12

Opening question: *how do we bring leads into the system?*

The outreach machine was finished eight days earlier — ingest, dispatch,
webhooks, all deployed and verified. It had nothing to work on. Reading
`system.md` and `build-log.md` surfaced the number that defined everything
after: **the CRM held ~11 sendable people.**

### Phase A · The census — MEASURED

Full read-only pull of Attio: **20,988 companies, 37,444 people.**

| Finding | Number |
|---|---|
| PM companies held | 1,805 |
| In ICP employee bands | 904 |
| People at those companies | 1,337 — **1.48 per company** vs ~29 targetable |
| Companies holding exactly one person | **662 of 904** |
| People with no job title at all | 1,019 of 1,337 |
| Classified people who are Owner/C-suite | **280 of 284** |
| Property Managers / Leasing / Maintenance held | **zero** |
| Already contacted | 1,298 — **97%** |
| Contactable (email present) | **100%** |

Two conclusions, both load-bearing:

- **The enrich backfill was nearly worthless.** The build-log called it "the
  single highest-value hour left" — 1,053 people needing role/seniority. But
  1,019 of them have **no job title at all**, so the lookup table has nothing
  to read. Real yield: ~34 people, not 1,053.
- **It's a sourcing problem, not a labelling one.** The base isn't unenriched.
  It's shallow, single-persona, and burnt.

### Phase B · The denominator was wrong — MEASURED

The 6,724 TAM figure is SUSB 2022, **NAICS 531311, residential PM only**. The
904 held companies are not all residential:

```
PM - General                402   probably in
Commercial / Retail         154   NOT in (531312)
Residential - Multifamily   132   in
HOA / Community Assoc        99   NOT in
Residential - Single Family  68   in
blank                        55   unknown
Short-Term Rental            42   NOT in (721)
Affordable / Section 8       31   in
Student Housing              13   in
```

**Comparable: 603, not 904. Coverage 9%, not 13%.** Also 238 of the 904 are
dual-niche with Real Estate Brokerage, which makes the denominator genuinely
ambiguous at the edges.

---

## 2 · The research phase · 2026-08-12 — RESEARCH

Three sweeps, no measurement. Direction only.

### The 68-vendor catalogue → `account-finder-vendors.md`

Ten classes: local/POI, SMB-native databases, firmographic APIs, hiring
signals, technographic, AI-native search, scraping infrastructure, KYB
registries, property data, orchestration.

The question that sorted all 68: **does it return company size, and does it
return a domain?** Most return neither, which means a second cost per row.

Four vendors found dead or repositioned despite still appearing in current
listicles: Persana (acquired, shut down May 2026), Koala (sunsetting),
Datanyze (repositioned to contact data), Proxycurl (sued, shut down 2025).

### The six source families → `account-finders.md`

Statutory registries · software footprint · listing platforms · hiring signals
· purchased lists · map data.

**Google Maps is legally prohibited for this**, explicitly — Maps ToS §3.2.3
bans exporting content, and the Additional Terms specifically prohibit using
Maps to build mailing lists. Cost isn't the blocker; the licence is. Overture
Maps is the clean replacement.

### How TAM agencies fulfil → `tam-agency-fulfilment.md`

Seven-step process, essentially universal across every provider. Market rate:
**$5–8K/mo retainer or $5–15K per project**. Their stack is Clay for
orchestration over Python registry scrapers and LLM parsing agents.

Two things adopted:

- **Never sweep a full TAM on the first pass.** Sample 100–500, validate,
  then run. Every provider treats the full first pass as a beginner mistake.
- **Tiered refresh** — monthly for assigned accounts, quarterly for long-tail
  — not one flat cooldown.

Also established: **we already own steps 5, 6 and 7** (standardise, enrich,
dedupe, domain-first matching, merge-safe write). That's the expensive
two-thirds of a $5–8K/mo engagement, already built in `tools/ingest/`.

---

## 3 · The measurement phase · 2026-08-12 → 08-13 — MEASURED

Where the effort turned from reading to testing. Total spend: **~$3.**

### Rounds 5–8 · First contact with real sources

- **Instantly SuperSearch** holds **58,098** leads titled "Property Manager"
  at 11–200 employee US firms, and **15,912 unused credits** sat on a plan
  already being paid for. First defect found: the `employee_count` filter
  returned Bozzuto, Vornado and Lincoln Property inside an 11–200 filter.
- **Florida DBPR is Cloudflare-blocked.** Direct and browser-UA fetches both
  hit a managed challenge. The weekly CSVs are not machine-accessible.
- **Texas TREC is on Socrata**, 322,922 records, full SoQL, no challenge.
  **404 active broker companies** with "PROPERTY MANAGEMENT" in the legal name.
- Coverage test against that statutory ground truth: **4 of 404 already in
  Attio — 1.0%.** Of a 20-firm sample, 7 found in Instantly — 35%.
- Widening: only **3 states** have usable APIs (TX/NY/CT), not the 44 assumed.
  Combined: **610 net-new verified PM firms**, each carrying the designated
  broker's name — an account *and* the L4 persona in one row.

### Round 9 · The domain gate — the first estimate that held

Registries give a name and no domain. The gate: **≥70% resolvable = viable,
<40% = dead lane.**

Stratified 120-firm sample, four parallel Sonnet agents, search-then-verify
(name + state + address, never the first result), 11 minutes:

| Verdict | n | % |
|---|---|---|
| Resolved to verified own domain | **82** | **68%** |
| Directory/portal only — real, but no own site | 17 | 14% |
| Nothing usable | 21 | 18% |

**68% (95% CI 60–77). Lane viable.** First projection in the whole effort to
survive measurement.

Also: a resolved domain is not yet an ICP account. Among the 82 were Boxer
(commercial), Fairfield Residential (national), LeFrak (owner-operator).

### Round 10 · Three free probes

- **CT-log slug harvesting is dead.** Buildium uses a wildcard cert; tenant
  slugs never reach transparency logs. Idea permanently closed.
- **NARPM's directory is off-limits** — public, but the Use Policy prohibits
  copying for solicitation, with legal action threatened. Same class as Google
  Maps: visible data, a licence that says no.
- **Data Axle's AWS dataset is real and $0** — employee count, property types,
  portfolio size, PMS flags, IREM/NARPM certifications. Needs a 5-minute
  console subscribe. **Still not done.**

### The strategy reframe — the most important thinking of the effort

Two corrections that changed the plan:

1. **Nobody sells the 6,724.** It's a Census *count*, not a roster. So the job
   isn't "find the list" — it's assembling candidates from any source,
   verifying each firm, and tracking coverage against 6,724 as a denominator.
2. **Sources are commodity candidate mass. The verification layer is the
   moat.** Vendor size fields can't be trusted (later proven absent entirely),
   so the only trustworthy ICP gate is reading each firm's own website. Any
   source then plugs into the same verify pipe.

Two standing rules set here, both saved to memory: **account-first
sequencing** (companies until squared away, people later), and **delegate
execution to Sonnet/Opus agents** (main model does strategy and verdicts only).

### Round 11 · Is the gap invisible, or just un-pulled?

The question that decides where money goes. Instrument: the SuperSearch
**count** endpoint — counts and previews consume **zero credits**. 77
ground-truth firms in three tiers:

| Tier | n | Found | Depth |
|---|---|---|---|
| Attio in-band residential (Apollo lineage) | 35 | **35 — 100%** | median ~25 leads |
| Registry firms **with** own website | 27 | 14 — 52% | median ~4 leads |
| Registry firms with **no** own site | 15 | 2 — 13% | 1–2 leads |

**Verdict: it's a pulling problem.** Web-dark ≈ LinkedIn-dark, and the ICP
band is the professionalized segment by definition. Best-read in-band coverage
70–90%. Round 7's scary 35% was a tier-blend artifact, now explained.

Bonus: known in-band firms carry ~25 leads each in SuperSearch against ~11
sendable people in the entire held base — the credits can refill burnt
accounts too, not just find new ones.

Data-quality find: **166 of 201 explicit-residential in-band Attio companies
carry their domain as their display name.** An import artifact that will bite
name-keyed matching and personalization. Cleanup owed.

### Round 12 · Export mechanics · 100 credits

100 leads imported into Instantly list `7ab8e799…722d` with email enrichment:

| Question, open since Round 5 | Measured |
|---|---|
| Credits per exported lead | **1.0 exact**, verification included |
| Domain in export | **100/100 rows** — two fields |
| Verified emails | 100/100 |
| Leads → distinct companies | 100 → **~90** — the feared big-firm skew is absent |

Two build-shaping details: **join on `sourceCompanyDomain`** (the LinkedIn
company site — the email-derived `companyDomain` disagrees ~10% of the time),
and the `employeeCount` filter is **silently ignored by the API**, echoed back
empty. Size gating is entirely ours, which was already the plan.

### Round 13 · What fraction of the pool is actually ICP · ~$1

The 90 companies classified on their own websites by three Sonnet agents
applying Rule 0 (company gate), Rule 3 (third-party vs owner-operator) and
multi-signal size:

| Verdict | n | % |
|---|---|---|
| **Clean ICP** | **16** | **17.8%** |
| Borderline — residential, mixed lines | 11 | 12.2% |
| Owner-operator — Rule 3 kill | 21 | 23.3% |
| Commercial / CRE — Rule 0 kill | 21 | 23.3% |
| Third-party but >250 staff | 9 | 10.0% |
| HOA / STR / not-PM / solo | 12 | 13.3% |

**Rule 3 is the highest-value filter in the system.** Owner-operators plus
commercial firms are **47% of the pool** — and only the firm's own website can
see it. A title filter alone would have written Vornado and 20 Greystar-class
operators into Attio labelled "ICP."

**Exchange rate: ~6.3 credits per verified ICP account.**

---

## 4 · The measured chain

Every link, end to end:

| Link | Number | Round |
|---|---|---|
| Registry firm → own domain | 68% (CI 60–77) | 9 |
| ICP firm present in SuperSearch | 100% of known in-band; 70–90% best read | 11 |
| Credit → lead | 1.0, domain + verified email | 12 |
| Lead → distinct company | ~0.9 | 12 |
| Company → clean ICP | 17.8% (+12.2% borderline) | 13 |
| **Credits → verified ICP account** | **~6.3** | 12+13 |
| Net-new rate vs held base | ≥85% | 11 |
| Unreachable web-dark tail | ~13–18% — written off | 9+11 |

**Majority coverage of the 6,724 (~2,760 net-new) ≈ 1–2 months of credits
already being paid for**, plus ~$30–130/month of classifier LLM calls. Against
a $400 budget with ~$3 spent.

---

## 5 · The estimate-revision log

Kept because the pattern is the finding.

| Claim | Original | Measured | Cause |
|---|---|---|---|
| ICP coverage | 13% | **9%** | 301 of the 904 aren't residential PM |
| Instantly sweep yield | 1,800–2,700 | **800–1,500** | 35% coverage, itself confounded |
| Registry lane | "44 states, thousands" | **3 states, 640 firms** | conflated *licence required* with *API published* |
| Target feasibility | 3,000–4,500 | **1,000–2,000 defensible** | cumulative |
| Registry domain resolution | ≥70% hoped, <40% feared | **68%** | first to survive measurement |
| Substrate coverage | 35% pooled | **100 / 52 / 13 by tier** | stratifying dissolved the confound |
| Lead→company skew | "top-heavy, 10–12k companies" | **100 → ~90** | fat small-firm tail |
| Credits per lead | assumed 1, feared more | **1.0 exact** | measured on a real import |
| Pool in-ICP rate | eyeballed ~⅓ | **17.8%** | the eyeball missed Rule 3 |

**Two structural mistakes, both mid-effort:**

- Four "independent" approaches were proposed when **three shared the LinkedIn
  substrate**. The existing 904 came from Apollo via Ample Leads; Instantly,
  Apollo, Bloomberry sizes and most purchased lists resolve to the same graph.
  Only **property-side** and **registries** are genuinely orthogonal.
- Vendors were researched before checking assets already owned — the Instantly
  credits, the Ample Leads `sources.py` mapping, Apify.

---

## 6 · Where we are now · verified 2026-08-31

### What exists

| Asset | Rows | State |
|---|---|---|
| `registry_pm_firms.csv` | **640** (TX 403 / NY 215 / CT 22), 82 with domains | in repo, **uncommitted** |
| `supersearch_sample_classified.csv` | 90 classified, **16 ICP ready to import** | in repo, uncommitted |
| `registry_domain_test.csv` | 120 firms, Round 9 evidence | in repo, uncommitted |
| `instantly_coverage_test.csv` | 77 firms, Round 11 evidence | in repo, uncommitted |
| Instantly list `7ab8e799…722d` | 100 leads | alive |

### The deploy gap — nothing from this effort is built

| Item | State |
|---|---|
| Classify station as repo code | **Not built** — agents proved the logic, production needs code |
| `supersearch` Mapping in `sources.py` | **Not built** |
| First Attio import (16 accounts ready) | **Not done** — zero accounts written |
| Data Axle AWS subscribe | **Not done** — 5-minute console click |
| Registry lane finish (~520 firms) | Not done — ~$3, under an hour |
| Rate-multiplier tests | Not done — $0, count calls only |
| Production monthly loop | Not started |

**Coverage is still 9%.** It has not moved.

### The risk above all of it

**Everything since 2026-08-11 is uncommitted** — `tools/ingest/dispatch.py`,
`events.py`, `segment.py`, four Vercel routes, 14 docs, 4 evidence CSVs, and
modifications to six existing modules. The deployed Lambda is running code that
exists **only on this laptop**. A disk failure loses three weeks of work and a
live production service simultaneously.

---

## 7 · Resume — in order

**Me · 2 minutes**
1. **Commit everything.** Before any other work.

**You · ~10 minutes**
2. **Check Instantly billing.** On 08-31 the API showed 15,086 credits but
   null plan metadata and `total_credits: 100`. The whole economics assume the
   $300/mo 20k-credit plan renews. *(The Instantly MCP is disconnected as of
   today, so this can't be checked from here.)*
3. **Subscribe to the free Data Axle PM dataset** — AWS console → Data
   Exchange. Outstanding since 08-13.

**Then · say "build it"**
4. Sonnet agents build the classify station + source mapping (~1–2 h), then
   the 16 verified accounts stage as an Attio dry-run for your approval — the
   first coverage movement since 9%.
5. Then registry stragglers, the two free rate-multiplier tests, and the first
   production slice.

One thing worth knowing before choosing a lane: **sending capacity is not the
constraint.** ~1,840 emails/day against ~11 sendable people. Verified in-ICP
accounts are the constraint, which is why account-first is the right standing
rule.
