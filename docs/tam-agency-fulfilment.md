# How TAM-mapping agencies actually fulfil

Research 2026-08-12. The companies that sell "we'll map your entire TAM" as a
service — what they charge, what they run, and the process underneath.

Focus is **companies/accounts**, not contacts.

---

## The four business models

| Model | Who | Price | What you get |
|---|---|---|---|
| **Clay agency** | Astra GTM, SDR Labs, atomGTM, Real Good GTM | **$2–5K/mo retainer** or **$5–15K/project**, Clay platform separate ($167–446/mo) | They build tables in *your* Clay workspace and hand over the workbooks |
| **Productized TAM build** | TAM Builders, LeadHaste, Revenanas | Fixed scope, **~€1K+ for ~1,200 enriched contacts** | Fixed 5-day to 3-week turnaround, defined inputs and outputs |
| **Managed extraction (DaaS)** | Forage AI, PromptCloud, Grepsr, Datahut, ScrapeHero | **$40–$350/mo entry**, Forage custom/quote-only | They own the pipeline end to end. You never touch a scraper |
| **Vertical data company** | DataLane, Openmart, Origami | Subscription | The whole thing productized for one segment |

**Benchmark rates**, from the State of GTM Engineering 2026 survey:

```
median GTM engineering agency     $5–8K/mo
full range                        $1K – $33K/mo
~70% use a monthly retainer
project-based system build        $5K – $25K
Clay platform (client pays)       $167/mo Launch · $446/mo Growth
```

Cold-email agencies at the **$5–8K/mo full-stack tier** explicitly include
"Clay tables that monitor your TAM" — TAM mapping is bundled into outbound at
that price, not sold separately.

---

## The fulfilment process — 7 steps, essentially universal

Reconstructed from the most detailed published methodology (Cashmyrr) and
cross-checked against SDR Labs, atomGTM, LeadHaste, TAM Builders and Real Good
GTM. They differ in wording, not in shape.

### 1 · Audit the existing CRM

Before sourcing anything, measure what's already there:

- **Coverage** — what % of the target market is already in the CRM?
- **Quality** — of what's there, how much is actually usable?
- **Gaps** — which segments or geographies are missing entirely?

### 2 · Define the scope — as a document, signed off before any scraping

The output is a **TAM Scope Document** the client validates. It fixes:

- ICP as *measurable* criteria, not a persona — industry, sub-industry, size
  indicators, geography, and **exclusion rules**
- The segments inside the TAM, because not every account gets the same treatment
- **The data points beyond firmographics** — this is where the differentiation
  lives: licence types, regulatory registrations, tech stack, number of physical
  locations, certifications, hiring patterns

### 3 · Identify data sources — "this is where it gets hard"

The stated principle across every provider: **no single source covers a niche
market.** LeadHaste says it plainly — *"We layer 10+ sources and custom scraping
to build a TAM that off-the-shelf tools miss entirely."*

Apollo / ZoomInfo / Clearbit are described as *"still useful, but as one input"*
— never the spine.

### 4 · Sample first — the step that separates good shops from bad

> **"Never scrape the full TAM in one shot."**

1. Pull **100–500 records** from the identified sources
2. Enrich the sample with the scoped data points
3. Put it in front of the client: *are these the right companies? Are these
   fields actually actionable?*
4. Iterate — edge cases always surface here: companies that look like they match
   the ICP but don't, fields that look complete but aren't usable, segments that
   need finer granularity

### 5 · Full scrape and enrichment

Run the validated pipeline at scale, then:

- **Standardise** names, industry codes, identifiers — critical across
  jurisdictions, where the same concept is categorised differently in each
  registry
- **Enrich** with the scoped fields
- **Deduplicate** against the CRM *and* within the scraped set

### 6 · CRM import — "the technical part everyone underestimates"

```
field mapping      new vs existing fields; overwrite vs fill-blank-only rules
dedupe logic       companies: domain → registry ID → name + location
                   contacts:  email → LinkedIn URL → name + company
routing            territory / round-robin / inherit existing ownership
tagging            import tag (date + source), tier, ICP score
```

### 7 · Sanity check and feedback loop

- Verify the numbers: records imported vs expected, duplicate rate, **fill rate
  on critical fields**, assignment distribution
- Validate with the people who use it daily
- Build dashboards for **TAM health**: coverage by segment, fill rate, account
  activation rate, data freshness

> *"A perfectly built TAM that sales never uses is wasted effort. A TAM is not a
> deliverable, it's infrastructure."*

---

## The refresh cadence — tiered, not uniform

This is the part nobody advertises and everybody runs:

| Tier | What it is | Refresh |
|---|---|---|
| **1** | Assigned accounts | **Monthly** — re-validate key fields, check for company changes |
| **2** | Pipeline accounts | Every **2–3 months** |
| **3** | Long-tail TAM | **Quarterly**, or after a major market event |

What each refresh checks:

- **Registration validity** — is the company still active in the registry?
  (flagged as critical for regulated industries)
- Contact freshness — have key people changed roles?
- Firmographic change — acquired, merged, grown, shrunk?
- **New entrants** — companies that should now be in the TAM

---

## The stack they actually run

Composite from LeadHaste, Cashmyrr, SDR Labs, Real Good GTM and atomGTM.

| Layer | Tools named |
|---|---|
| **Databases** | LinkedIn Sales Navigator, ZoomInfo, Apollo, Crunchbase, Clearbit — *as one input, not the spine* |
| **Orchestration** | **Clay, universally.** FullEnrich as the alternative for enrichment-only |
| **Custom code** | **Python scripts for registry scraping** · SERP research (HasData or custom APIs) for company validation · **LLM agents on n8n for parsing unstructured data** |
| **Enrichment** | FullEnrich, Apollo, email-verification APIs, phone append |
| **Signals** | Job boards (Indeed, LinkedIn Jobs), funding and news feeds, tech-stack detection |
| **Custom research** | Website keyword matching · **feature-specific crawling** (e.g. "companies with an Import-as-CSV button") · hiring-signal analysis · **competitor customer lists** |

Managed-extraction shops sit a layer lower — they build the crawlers themselves.
Forage AI: 500M+ websites crawled, 8M+ company firmographic API (US only), a QA
team "3x industry average relative to delivery", multi-method extraction
(XPath / NLP / ML), and no published pricing at all.

---

## What this means for gtm-hub

**You already own steps 5, 6 and 7.** That is most of what a $5–8K/mo agency
delivers:

| Agency step | gtm-hub |
|---|---|
| Standardise, enrich, dedupe | `normalize.py`, `llm.py`, `resolve.py` — **BUILT** |
| Domain → registry ID → name+location matching | The resolve cascade — **BUILT**, including the second company tier |
| Field mapping, fill-blank-only rules | `write.py` merge-safe — **BUILT** |
| Import tagging + tier + score | `source_list` exists; tier and score don't |
| Fill rate, duplicate rate, coverage dashboards | **Missing** — this is C5 |

**Three things they do that you don't, and should:**

1. **The scope document before any sourcing.** Every provider makes the client
   sign off on measurable criteria *and the non-firmographic data points* before
   a single row is pulled. You've been deciding this implicitly.

2. **Sample 100–500, validate, then run.** This directly answers the "should we
   find all 5,800 companies first?" question — **no.** Pull 300, look at them,
   fix the criteria, then run. Every agency treats a full-TAM first pass as a
   beginner mistake.

3. **Tiered refresh, not one cooldown.** Your C1 design has a single 180-day
   re-prospect rule. The industry runs monthly / quarterly / quarterly-plus by
   tier, and re-checks **registry validity** as a first-class field for
   regulated markets — which property management is.

**And the pricing read:** the whole service, done by a competent shop, is
$5–8K/mo or a $5–15K one-off build. That's the number to beat by building it —
and you've already built the expensive two-thirds.
