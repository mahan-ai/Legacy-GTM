# People sourcing — how the TAM shops do it, and every vendor worth knowing

Deep research pass, 2026-08-12. Two questions:

1. How do the agencies that map an entire TAM actually fulfil it?
2. What is the full vendor landscape for **people** — name, job title, company,
   LinkedIn URL. **Emails are out of scope** (Luka runs a separate waterfall).

Claims tagged **VERIFIED** (official docs / published pricing) or **CLAIMED**
(vendor marketing). Companion: `knowledge/sourcing/contact-finders.md`, `knowledge/sourcing/account-finders.md`.

---

# Part 1 — The finding that reframes the whole cost model

**The industry prices contact data, not identity.** Emails and phone numbers are
metered. Knowing *who works somewhere* is often free or near-free, because on its
own it can't be used to reach anyone.

Since Luka's contract stops at name + title + LinkedIn, we sit on the free side
of that line:

| Vendor | People search cost | Why |
|---|---|---|
| **Apollo** `/mixed_people/api_search` | **0 credits** | "This endpoint doesn't return email addresses or phone numbers" — **VERIFIED** |
| **SignalHire** Search API | **Daily quota, not credits** | "Returns brief profiles **without contact details**" — **VERIFIED** |
| **Coresignal** search endpoints | **Free** | Only `collect` costs credits (10–20/record) — **VERIFIED** |
| **LeadMagic** employee-finder | 0.05 cr/employee, **free on miss** | 20 people per credit — **VERIFIED** |
| **Exa** `category:people` | $7 / 1k requests, 10 results included | Flat, no per-person charge |

Apollo is the sharpest case: **0 credits, 100 results per page, up to 50,000
records per search, 600 calls/hour on a $59/mo seat.** The thing that costs money
at Apollo is enrichment — which we don't need.

Every "people data is expensive" assumption in this project came from pricing
tables that were quoting **email** discovery.

---

# Part 2 — How the TAM shops actually fulfil

Synthesised from Clay's own guides, theGTMOS, atomGTM, LeadHaste, LeadForger,
Leadium, LeadGenius, DemandNexus, and Jordan Crawford's Blueprint. The pattern is
remarkably consistent.

## The eight-step pipeline

### 1 · ICP becomes queryable criteria, not a description
Every shop leads with this. "We turn your ICP into concrete, queryable criteria
instead of a vague description" (atomGTM). The output is filters, not prose.

### 2 · Universe build — cast wide, filter later
The universal line, repeated near-verbatim by everyone: **no single provider
covers your whole market.** LeadHaste layers 10+ sources; LeadForger claims 20+;
Leadium claims 100+.

> "The most common TAM sourcing mistake is pulling every company from one source
> and calling it coverage." — Clay

### 3 · Dedupe by domain *before* any enrichment
Domain is the join key. Company names are messy — "Acme Inc", "Acme, Inc.",
"ACME". **Enriching before deduplication is the single most common way to waste
credits.**

### 4 · The write-to-table pattern
The most useful architectural idea found (theGTMOS):

> **You source contacts, but you build accounts.** Contacts are the input.
> Accounts are the unit of analysis.

Source people → write to a new table → dedupe to one row per company → *that*
becomes the research table → enrich and score at account level → then source
contacts back out of qualified accounts into a separate table.

### 5 · A primary gate that kills 60–80% of the universe
One hard qualification test, run before any expensive enrichment. For an IT
services firm it might be "100+ physical locations"; for an Atlassian partner,
"confirmed Atlassian footprint". **For us it is `employee_range` in 10–249.**

### 6 · Contact discovery as a layered cascade
The best-documented example is Lightspeed finding restaurant decision-makers —
a near-perfect analogue for property management, because the same problems apply
(owner not in databases, GM holds actual purchasing authority):

```
Layer 1   owners/founders via business registration data + professional databases
Layer 2   if that fails → general managers and operations directors
          (who typically hold purchasing authority for operational tech)
Layer 3   if both fail → agent scrapes website, social profiles, review replies
```

### 7 · Rank and select *per company* — do not take everyone
The sharpest operational detail, from a practitioner writeup:

> "Company A has 25 people working in HR, so you don't want to contact all of
> them, only those with 'Director' in their title. Company B has only 1 person
> in HR, so you want to contact them, even if they only have 'Manager'."

Score every candidate by title quality, rank within the company, take the top N.
And a warning worth heeding:

> "**Don't rely on Clay seniority filters or team categories** — I've found them
> pretty unreliable."

Build your own title→score map. We already have one: 37 canonical roles, 6
departments, 5 bands, in the PM TAM sheet.

### 8 · Orchestration ≠ storage, and everything refreshes
Clay tables are not a database. Above ~50k accounts the pattern is: batch
1,000–5,000 through the orchestrator, write enriched rows to Postgres/Supabase,
clear, next batch. Then scheduled re-runs compare current vs previous values and
fire on change. **B2B data decays 2–3% per month.**

## Waterfall mechanics — the part everyone gets wrong

Waterfalls are usually explained for emails, but the logic is field-agnostic.

**It is sequential, not parallel.** Send the record to provider 1; if it returns
a confident answer, stop. Only misses fall through. "The second provider only
sees the records the first one missed."

**Order is a budget decision, not a coverage one.** Final coverage is set by the
*set* of providers — every record still falls through every level. Reordering
only moves the bill. So: cheapest-confident-first, broadest/priciest last, where
it runs on the fewest records.

**Field-level cascades, not record-level.** Separate chain per field. A
record-level chain re-queries providers for fields they already filled — one
practitioner reported it cost "about a third of my calls."

**Published lift, single provider → waterfall:**

| Source | Single | Waterfall |
|---|---|---|
| Landbase | 35–50% | 80%+ |
| cufinder | 50–70% | 85–95% |
| Clay | 60–75% | 85–95% |
| DataStackGuide | 60–75% | 85–95% (3 providers) |

**Two to three providers is the sweet spot.** Beyond four, incremental coverage
drops below 5% and complexity outweighs it.

## Blueprint — the one genuinely different methodology

Jordan Crawford's shop is the outlier: not "more sources", but *different*
sources. Worth understanding because it maps directly onto property management.

**The claim:** "The message isn't the problem, the list is." Most outbound
failures are list problems.

**PQS — Pain-Qualified Segments:**
1. Identify a *specific* operational pain, not a generic one
2. Find the **detectable external signal** that pain produces
3. Build the list against the signal, not the firmographic
4. Ship copy that names the signal back

> "If the pain doesn't produce a detectable signal, it isn't a PQS — it's a
> hypothesis."

**The substitution test:** a firmographically-matching company that doesn't carry
the signal is *not on the list*.

**His actual sources** are government and regulatory records, not databases —
CMS quality reporting, SEC Form ADV, FINRA BrokerCheck, FinCEN registrations, NY
DFS licensees, state Secretary of State filings, plus 25M job posts. The PM
analogues are obvious: state licence rosters, HOA management certificates, rental
registration datasets, eviction filings.

**ICP inversion** — start from outcomes, not filters. Label customers won / lost
/ healthy / churned, then ask what was different about the wins **6–18 months
before close** in public data. Hold out 20% and re-test every hypothesis; the
coincidences collapse to lift ≈ 1.0 and die.

**Phase 0: distrust your own CRM first.** Cross-reference CRM labels against
external reality before training anything on them.

### His four hard-won warnings — all of which apply to us

1. Most data bought from vendors is bad.
2. Clients judge a list by its worst rows — 2 bad out of 100 reads as "all bad".
3. **A bad starter list can almost never be saved.** You cannot filter your way
   to good. Start over with a smaller refined list.
4. **Clients want the biggest possible starter list. This is a bad idea.**

Point 4 is a direct challenge to the 40,000-company sweep.

## What done-for-you costs

| Shop | Model | Price |
|---|---|---|
| **LeadForger** | One-time TAM build, up to 20,000 verified contacts | **$2,500** (≈$0.125/contact) |
| **LeadForger** | Ongoing retainer + full outbound infra | $4,000/mo |
| **LeadHaste** | 1–3 weeks delivery, 5–15 sources layered | Quoted |
| **Leadium** | Trained human researchers, 100% accuracy guarantee | Quoted |
| **LeadGenius** | Dedicated pod: researchers, QA, engineers, PM; 30+ countries | Enterprise |
| **DemandNexus** | AI builds, humans verify, **buying-committee mapping included** | Quoted |

**Benchmark: our 9,040 people fully outsourced ≈ $1,130.** That's the number any
build has to beat on total cost including our time.

---

# Part 3 — The vendor matrix

Ranked by fit to the contract: **name + job title + company + LinkedIn URL,
queried by domain.**

## A · Roster APIs — domain in, employees out

The core of the stack. These answer "who works here" directly.

| # | Vendor | Price | Server-side role filters | Notes |
|---|---|---|---|---|
| 1 | **Apollo** `/mixed_people/api_search` | **0 credits** | `person_titles`, seniority, location | 100/page, 50k display cap, 600 calls/hr. **VERIFIED** |
| 2 | **Surfe** `/v2/people/search` | ⌈results/10⌉ credits | `departments`, `seniorities`, `exactJobTitles`, `departmentSizes` | **`peoplePerCompany` (1–40)** — the F2 primitive, by name |
| 3 | **LeadMagic** employee-finder | 0.05 cr/employee | limit only | 20 per credit, **free on miss** |
| 4 | **SignalHire** Search API | **Daily quota** | `department` (15 values), `seniority` (11 values) | Includes Operations & Admin, Finance & Accounting, Facility Services |
| 5 | **LinkFinder AI** | 1 cr/employee | `department`, `seniority` | 5k–250k credits/mo tiers |
| 6 | **Enrich Layer** (ex-Proxycurl) | 3 cr/employee | boolean role search, current/past, recently-joined | Proxycurl's successor after the 2025 shutdown |
| 7 | **Coresignal** Employee API | **Search free**, collect 10–20 cr | `experience_title`, `experience_company_website_url`, headcount bands | 895M profiles; $49–$5,000/mo |
| 8 | **ContactOut** People Search | 1 search credit | `company_domain` (max 10), `job_function`, `seniority`, `company_size` | Email/phone billed separately |
| 9 | **PDL** Person Search | **$0.28/record** | ES DSL or SQL over `job_company_name` | 3B records. Priciest here |
| 10 | **RocketReach** | Credits | Company + person search, **growth by department**, job-posting signal | |
| 11 | **Explorium** `fetch_prospects` | ~$0.03–0.04 | `job_level`, `job_department` | MCP-native |
| 12 | **Clado** `/api/search` | 1 cr/result ($0.01) w/ AI filter | Natural language + `companies` filter | Pay only for AI-passing results |
| 13 | **Prospeo** `/search-person` | ~$0.001–0.02 | 500 domains per request | Batch-shaped |
| 14 | **CompanyEnrich** `/people/search` | ~$0.002–0.02 | Free Preview API | Newer, unproven |
| 15 | **Forager.ai** `person_role_search` | ~$0.015–0.022 | Role search | ~3-week full recrawl claim |
| 16 | **The Org** | 10 cr/org chart | — | **400k org charts, 10M positions with manager ↔ direct-report IDs.** Position API returns `linkedinUrl` |
| 17 | **Seamless.AI** Org Charts | Seat | Department + seniority | Buying-committee builder |

## B · LinkedIn scrapers — per-profile, no seat required

| # | Vendor | Price | Notes |
|---|---|---|---|
| 18 | **Apify** `build_matrix/company-employees-scraper` | **$1.20 / 1,000** | Input is the **website domain**. Cheapest found |
| 19 | **Apify** `harvestapi/linkedin-company-employees` | $1.50/1k basic · $4/1k short · $8/1k full | No cookies. Short = name, URL, location, current positions |
| 20 | **Apify** `automation-lab/...` | $0.005/employee | Cookie-free (Google SERP, ~50–100/co) or `li_at` for full pagination |
| 21 | **Apify** `apimaestro/...no-cookies` | $10 / 1,000 | **Boolean `job_title` filter** — `(CEO OR CTO) -intern` |
| 22 | **Apify** `scraper-engine/...` | $19.99/mo + usage | Rule-based `isDecisionMaker` / `seniorityTier` tags, `includeOnlyDecisionMakers` |
| 23 | **Bright Data** LinkedIn Scraper | **$1.50/1K**, Scale $499/mo | **5,000 records/month free**, no card |
| 24 | **ScrapingDog** | $2.9–$10/1K by tier | 200 free credits, no charge on failure |
| 25 | **Piloterr** | 1 cr/request ≈ $2.3–2.7/1K | 500 free credits, billed on success |
| 26 | **ScrapIn** (Reverse Contact) | 1 cr/lookup | No free tier; $30 7-day trial |
| 27 | **Serpent API** | $0.50/1K profile calls | Flat per-call, no subscription |

## C · Own-seat LinkedIn — needs your Sales Navigator

Highest fidelity, real account risk. Only viable at low volume.

| # | Vendor | Price | Notes |
|---|---|---|---|
| 28 | **Unipile** | €49/$55 min (up to 10 accounts) | **No per-request cost.** Classic / Sales Nav / Recruiter people search by filters or URL. Reverse-engineered; you own pacing on v1 |
| 29 | **Linked API** | $49/mo per seat | Cloud browser per account, **platform-enforced pacing**, MCP server + agent skills |
| 30 | **lobstr.io** | $2 → $0.5 per 1K | 78 data fields, 100 leads/min, multi-account |
| 31 | **PhantomBuster** | $3 → $1.2 per 1K | 34 fields |
| 32 | **Evaboot** | $25 → $8.5 per 1K | 54 fields, **company growth + department headcount intel** |
| 33 | **TexAu / Captain Data** | Subscription | Orchestration over many providers, waterfall config |

## D · AI / agentic

| # | Vendor | Price | Notes |
|---|---|---|---|
| 34 | **Exa** `/search` `category:people` | $7/1K requests | Structured `workHistory`; result URL is the LinkedIn profile |
| 35 | **Exa Websets** | $49–$449/mo | **`maxPeoplePerCompany`**, CSV import + scoped search, Monitors |
| 36 | **Parallel** FindAll / Entity Search | $60–$1,430 CPM | Recall-optimised; explicit match conditions + citations |
| 37 | **Happenstance** | **Free forever tier** | People search engine, API + MCP, CSV export on $24/mo Pro |
| 38 | **Trigify** | $40/mo Starter | Person-level signals across 11+ platforms, MCP + REST + CLI |

## E · Already paid for

| # | Vendor | Notes |
|---|---|---|
| 39 | **Instantly SuperSearch** | **Luka already pays for Instantly.** 450M+ contacts claimed (their own pages also say 160M and 185M — inconsistent). 13 filters incl. title, seniority, company size, headcount, revenue, tech stack. Separate $47+/mo module. **Free to check coverage before buying anything else.** |
| 40 | **Smartlead SmartProspect** | 300M+ verified, flat-fee not per-credit |
| 41 | **Lemlist** | 600M+ |

## F · Orchestration and done-for-you

| # | Vendor | Notes |
|---|---|---|
| 42 | **Clay** | The reference implementation. HTTP API needs Growth ($446+/mo) |
| 43 | **ContactCTL** | CLI built for AI agents; waterfall across 20+ sources; `search people --domain --titles --departments` returns **profiles, not emails**, 0.25 cr/search |
| 44 | **Landbase** | 20+ providers, 4-layer verification, 92% coverage claimed |
| 45 | **Persana AI** | ⚠️ **Announced May 2026 it is sunsetting into Rox.** Do not build on it |
| 46 | **LeadGenius / Leadium / DemandNexus / LeadHaste / atomGTM / LeadForger** | Done-for-you; see Part 2 pricing |

---

# Part 4 — What this means for gtm-hub

## The cascade this research implies

```
0  PRIMARY GATE     employee_range 10–249 · is a PM firm        (kill 60–80%)
1  FREE TIER        Apollo people-search (0 credits)
                    + Instantly SuperSearch (already paid)      measure coverage
2  PER-COMPANY CAP  Surfe peoplePerCompany, ranked by title score
3  DEPT SWEEP       SignalHire (quota) / LinkFinder — Maintenance,
                    Finance, Operations specifically
4  SCRAPER FILL     Apify build_matrix ($1.20/1k) for what the APIs missed
5  TAIL             Exa category:people, three queries per company by department
6  RANK + SELECT    score every candidate, take top N per company — never all
```

**Steps 1 and 2 may cost nothing.** That is the actual headline.

## Three things to steal directly

- **The write-to-table pattern.** Source people, build accounts, dedupe by
  domain, make the account table the research table. We half-do this already.
- **Rank-and-select per company.** Never take everyone. Our 37-role × 5-band
  dictionary already exists in the PM TAM sheet — it *is* the scoring function.
- **Field-level cascades.** Separate chain per field, stop on first confident
  answer. One chain for title, one for LinkedIn URL — not one chain per person.

## Two warnings aimed straight at us

- **"A bad starter list can almost never be saved."** Start smaller and refined,
  not bigger. This argues against the 40,000-company sweep as a first move.
- **"Don't rely on vendor seniority filters or team categories — unreliable."**
  Every vendor's `seniority` field is their taxonomy, not ours. Take the raw
  `job_title` string and run it through our own classifier, which already
  resolves 1,992 of 1,995 titles with no model call.

## Open questions

1. What does Instantly SuperSearch actually return for a PM firm at 11-50? Free
   to check, and we're already paying.
2. Apollo at 0 credits sounds too good — is coverage at 10–249-employee local PM
   firms real, or is the free endpoint free because it's thin?
3. Does Surfe's `peoplePerCompany` degrade below 40 people, or does it cap at
   whatever exists?
4. Which single vendor covers **maintenance and bookkeeping** roles best? Nothing
   in this document is aimed at that layer, and it's ~31,700 of the 65,000.
