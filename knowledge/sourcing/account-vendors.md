# Account-finder vendor catalog

Deep research pass, 2026-08-12. 68 vendors across 10 classes, priced where the
vendor publishes a number. Companion to `knowledge/sourcing/account-finders.md` (which covers
the *sources*); this covers the *tools that sell access to them*.

Prices are as published on vendor pages at the time of research. Treat every
coverage number as a vendor claim — **nothing in this category is independently
audited.**

---

## The one question that sorts all 68

Our ICP is 10–250 employees, and 65% of US PM firms are under 5 people. So:

```
DOES IT RETURN COMPANY SIZE?     yes → usable as a finder
DOES IT RETURN A DOMAIN?         yes → usable without a resolution step
```

A vendor that fails both sells you a list you can neither filter nor load.

---

## Class 1 · Local / POI data — finds businesses that aren't on LinkedIn

| Vendor | Price | Size? | Domain? | Note |
|---|---|---|---|---|
| **Overture Maps** | **Free** | No | Yes | ~75M places. Meta 59M + Microsoft 6.3M + Foursquare 4.7M + AllThePlaces. CDLA-Permissive 2.0 / Apache 2.0 — **no ToS trap.** S3 + Azure |
| **Foursquare OS Places** | **Free** | No | Yes | 100M+ POIs, Apache 2.0, Iceberg catalog, 900+ categories |
| **OpenPOIs** | Free | No | Yes | Conflated OSM × Overture, US only, **per-POI confidence score** from a Bayesian turnover model. Monthly |
| Serpent Maps | $0.75/1K places | No | Yes | Cheapest paid. Pre-launch |
| Apify Maps actors | $2.10–$5/1K | No | Yes | $5 free credit ≈ 1,000 places. Enrichment is extra |
| Outscraper | $3/1K base | No | Yes | **Real cost $9–14/1K** once emails + validation stack. Free 500 |
| Bright Data Maps SERP | $1.50/1K | No | Yes | $1.00/1K at $1,999/mo |
| DataForSEO | ~$5/1K pages | No | Yes | Per SERP page, not per place |
| SerpApi | $0.01–0.025/search | No | Yes | Credits expire monthly |
| **Google Places API** | ~$32–34/1K | No | Yes | **ToS prohibits list-building and warehousing.** Cost isn't the blocker |

## Class 2 · SMB-native databases — the "discovery-first" category

The one class explicitly built because LinkedIn-derived data structurally misses
local SMBs.

| Vendor | Price | Claim |
|---|---|---|
| **DataLane** | Enterprise | 17M+ US local business locations, 805K contractor licence records. $25.2M funded; DoorDash / Square / Paychex as customers. Claims **60%+ decision-maker mobile vs 10–20% for LinkedIn-derived tools**. US-only |
| **Openmart** | Free 200 credits/mo · from $105/mo | 40K US PM companies (200M+ listings overall), 300+ categories, weekly refresh. **Clay and Unify data partner.** Benchmark claim: Apollo/ZoomInfo returned no match on 36–56% of sub-10-employee businesses; Openmart matched 87–91% |
| **Origami** | Free tier | AI agents across Google Maps + state licence registries + **Apartments.com + Zillow Rentals + Indeed**. Has PM-specific product pages and portfolio-size filtering |
| Data Axle (AWS Marketplace) | **Free listing** | "High-Volume Property Managers" — portfolio size, property types, **PMS technology flags, IREM/NARPM certifications** |
| Rentech Digital | Per list | 77,601 US PM companies |
| PropertyManagerLists | $99/state | Two CSVs — people + company |
| PublicLeads | $9/city · **$99 nationwide** | One-time CSV, free refreshes |
| Nicherly / EasyMapLeads / GMapsScraper.io / Klento | $19–$0.03/lead | Agency-grade Maps tools with gap scoring |

## Class 3 · Firmographic company APIs — domain in, firmographics out

| Vendor | Entry | Per record | Free tier | Note |
|---|---|---|---|---|
| **Diffbot** | $299/mo (250K) | **$0.001** | **10,000 credits/mo forever** | Knowledge Graph built by *crawling*, not licensing — the one vendor that reaches companies no list has indexed. 5 calls/min on free |
| The Companies API | $95/mo (50K) | $0.0019 | 500 credits | 50M companies, 50–1,000 req/sec |
| CompanyEnrich | $49/mo (5K) | $0.0098 | Trial | Full API on every plan |
| Coresignal | $49 / $800 / $1,500 | $0.196 → **$0.005** | 200 credits, 7 days | 70M companies, 895M employees. 39x price drop across tiers |
| People Data Labs | $98/mo (350) | ~$0.28 | 100/mo | 71M companies. Person and company priced separately |
| Explorium | $84.99 (2,500) | $0.034 | 100 credits, 90 days | 50+ sources, MCP server. Credits expire 12mo |
| **Crustdata** | Quote only | — | — | **Company Search API with 95+ filters**, 60M companies, real-time, MCP server |
| Apollo | $49/seat/mo | — | 900 credits | 30M companies. Weak on non-tech SMB — the benchmark above |
| Ocean.io | ~$32/mo entry | — | Trial | **AI lookalike search** — feed it good accounts, get similar ones |
| Keyplay | Subscription | — | — | Account discovery + ICP scoring + lookalikes, HubSpot-native |
| Sona / Pintel / Canonical | Varies | — | — | AI account discovery incl. registries and non-indexed sources |
| ZoomInfo | **~$31,875/yr median** (procurement data) | — | — | Quote-only, blocks automated inspection |
| Cognism | Quote only | — | — | EMEA focus |
| Abstract API | $99/mo annual | $0.0017 | 100 requests | Thin field set |

## Class 4 · Hiring signals — size, proof-of-operating and intent in one call

| Vendor | Price | Scale | Note |
|---|---|---|---|
| **TheirStack** | Free 200 credits/mo · $59 (1.5K) · $169 (10K) · $400 (50K) · $1,500 (1M) | 192M jobs, 278K/day, **315K+ sources incl. 16K ATS** | **Filter jobs by company size, funding, industry and tech stack in one call.** 1 credit/job, 3/company. Credits valid 12 months |
| **PredictLeads** | Free 100 calls/mo · $0.04 → $0.002/call | 270M records since 2016, **2.7M companies**, refreshed every 36h | Sourced from company websites and ATS. MCP server. Jordan Crawford's Blueprint: *"benchmarked jobs data against TONS of providers and consistently PredictLeads has the best coverage"* |
| Coresignal jobs | $49+ | 468M postings, 6-hr refresh | Multi-source, deduped, 80+ fields |
| Fantastic Jobs | Free 250 · $45/mo (10K) | 200K+ career sites, 54 ATS | Cheapest real entry. Bandwidth fees above 10GB |
| Techmap | €0.002/job · **€4,800/yr US** | 254 countries | Via AWS Data Exchange |
| jobdataapi | $345–$1,750/mo | 80+ ATS | **Flat rate, unlimited usage, no credits.** Weekly Parquet dump at top tier |
| LinkUp | Quote only | 315M postings **since 2007**, employer career pages only | No job boards, no LinkedIn, zero reposts. Acquired by GlobalData |
| Sumble | Free 500 · $99/mo | Job posts + team/project mapping | Skews to tech employers |
| Bright Data jobs | $2.50/1K records | Dataset marketplace | 80% discount for monthly refresh commitment |
| Adzuna | **No published pricing** | Hiring-employer reports | Real API, uncomparable commercially |

## Class 5 · Technographic — find companies by the software they run

| Vendor | Price | Method | Note |
|---|---|---|---|
| **Bloomberry** | from $199/mo | **DNS records, DNS query traffic, CT logs, subprocessor-list changes** — explicitly *not* job postings | 1,500+ B2B products, near-real-time **subscribe AND churn** signals. Detected **1,930 AppFolio customers** |
| BuiltWith | $295 / $495 / $995 per month | Crawl + fingerprint | 491.9M domains, 124,009 technologies, history to 1985. **API priced separately and unpublished** |
| Wappalyzer | Free 50/mo · $250 / $450 / $850 | Crawl + fingerprint | 8,028 technologies. Credits expire in 60 days |
| PredictLeads | $0.04 → $0.002/call | Detection + change events | 54,000 technologies, point-in-time history to 2015, webhooks |
| TheirStack | $59+ | Job-posting inference | 49M tech records, 12M companies, 32,000 technologies |
| HG Insights | Quote only | Install base + IT spend | 120M+ installs, 9M+ companies. Sees behind the firewall |
| StoreLeads | $250/mo (API needs Pro) | Ecommerce crawl | 13.7M stores |
| ~~Datanyze~~ | — | — | **Repositioned by ZoomInfo to contact data.** No longer a technographic API |

## Class 6 · AI-native search — agentic list building

| Vendor | Price | Free | Note |
|---|---|---|---|
| **Exa** | Search $7/1K · contents $1/1K pages · Agent $0.012–$2/run | **20K requests/mo** | 500B+ URL neural index. **Dedicated `company` and `people` categories.** Websets for verified entity collections. Own benchmark: Company R@1 61.8% vs Parallel 36.6%, Brave 35.9% |
| **Parallel.ai** | Search $5/1K · Task $5–$2,400/1K by tier | **16,000 requests** | **FindAll API** — describe an entity type, get a verified list. Per-field citations + confidence. Search MCP free, no key |
| **Linkup** | $5/1K searchResults · $6/1K sourcedAnswer · Deep $50–55/1K | $20/mo credit | **#1 on SimpleQA (91.0% F).** Independent GTM benchmark: company answer quality **80.7% vs Exa 76.8%**; funding accuracy within 25% **83% vs Exa 72%** |
| Tavily | $30/mo (4K credits) | 1,000 credits/mo | Cheapest snippet tier. Acquired by Nebius for $275M |
| Firecrawl | $16/mo (5K) | 500 credits/mo | `/map` + `/scrape` — the team-page arm. Not a search API |
| Perplexity Sonar | $5/1K + tokens | $5 credit | Synthesized cited answers |

## Class 7 · Scraping infrastructure — when you build the finder yourself

AIMultiple benchmarked **30M+ pages across 50+ products**:

| Vendor | Unblocking | API coverage | Entry price |
|---|---|---|---|
| **Bright Data** | **98%** | **89%** | Web Unlocker $1.50/1K (free 5,000/mo); residential $4/GB PAYG |
| **Zyte API** | 97% | 32% | **$0.13/1K simple HTTP** — cheapest and fastest (~2s). Browser $1.01–$16.08/1K |
| Decodo (Smartproxy) | 96% | 53% | $0.95/1K unblocker, $0.09/1K scraping API |
| Oxylabs | 95% | 37% | $75/mo (8GB) — most expensive structure |
| Apify | n/a | 63% | $29 / $199 / $999 per month. **Most expensive in the benchmark.** Actor marketplace + MCP |
| Browserbase | — | — | Per session-minute — for multi-step authenticated flows |
| ScraperAPI / ScrapingBee | — | — | $49/mo each |

## Class 8 · Business-registry / KYB APIs — the entity spine

These are the compliance-industry route to Secretary-of-State data. Nobody in
GTM uses them; they're the cleanest legal-entity resolution available.

| Vendor | Coverage |
|---|---|
| **Cobalt Intelligence** | Live SoS API, all 50 states + DC, **22 fields**, officer info in 28 states, **search-by-person in 32 states**, timestamped screenshot as proof |
| **Enigma** | **100M+ business registrations**, 52 US jurisdictions, 200+ sources incl. licensing authorities |
| Middesk | IRS + SoS primary sources, officers, documents, licence checks, all 50 states |
| Baselayer | 120M US businesses, **30M+ actively operating**. Input is just name + address |
| OpenCorporates / GLEIF / Wikidata | Free. GLEIF ~3M legal entities with LEI; Wikidata 882,874 business items carrying website + LEI + EIN together |

## Class 9 · Property data — the PM-specific spine

| Vendor | Price | Note |
|---|---|---|
| **Regrid** | Transparent tiers | 155M+ parcels, 3,100+ counties. Parcel API + bulk + map tiles. **The geospatial join key** |
| **ATTOM** | Published plans, self-serve | 155M+ properties: assessor, deed, mortgage, foreclosure, AVM, rental AVM. JSON/XML + bulk + Snowflake |
| **HelloData** | Documented REST | Automated multifamily rent + amenity comps |
| **Dwellsy IQ** | API-first | Unit-level SFR + multifamily **direct from 30+ PMS feeds** — non-scraped |
| Reonomy (Altus) | $400–575/user/mo | 55M+ commercial properties, 30M+ owners, **LLC-piercing entity resolution** |
| CoreLogic / Cotality | Enterprise only | 99.9% coverage, deepest history |
| Yardi Matrix | Quote | 92K+ multifamily properties, 18M+ units, ownership contacts, supply pipeline |
| Cherre | **$150K–500K/yr** | Entity resolution across all your sources |
| LightBox | Partner-gated | Parcel + environmental |
| Crexi | from $299/mo | Affordable CoStar alternative |
| **CoStar** | ~$40K/yr median | **No sanctioned API. Terms prohibit programmatic access and external storage.** Owns Apartments.com, LoopNet, Homes.com |
| RealtyAPI · PropAPIS · Parse · PullAPI · Crawlzo | Per call | Unofficial Apartments.com APIs — all expose **management company per listing** |

## Class 10 · Orchestration — where the finders get wired together

| Vendor | Price | Note |
|---|---|---|
| **Clay** | $167/mo annual ($185 monthly) | 150+ providers, Claygent. **March 2026: split into Data Credits + Actions** — workflow steps burn Actions even on your own API keys |
| **Floqer** | **$49/mo, unlimited seats** | 100+ sources, 80+ signals, BYOK, **uncapped credit rollover** |
| **Cargo** | $165/mo, single pool at $0.25/credit | TypeScript SDK, CLI, **MCP**, agents as API endpoints. YC S23, SOC 2 Type II |
| Bitscale | $349/mo (15K credits) | Unlimited actions — no per-step charge |
| Databar | $99/mo (5K) | No-code grid over 120+ providers |
| AirScale / Freckle / Deepline | $49 / $99 / $0 BYOK | Lightweight |
| Unify | $1,000/mo | Signals + agents + **managed mailboxes**. Openmart is its SMB data partner |
| n8n / Make / Gumloop | $24 / $9 / $37 per month | General automation, no native data layer |
| ZoomInfo GTM Studio | ~$15K+/yr | Enterprise Clay answer |

### Dead or repositioned — still recommended by stale listicles

- **Persana AI** — acquired by Rox. Billing stopped 2026-04-01, customer data deleted 2026-05-02.
- **Koala** — acquired by Anysphere, sunsetting; users migrating to Common Room.
- **Datanyze** — repositioned by ZoomInfo to contact data, no longer technographic.
- **Proxycurl** — sued by LinkedIn, shut down July 2025.

---

## What actually applies to gtm-hub

Of 68, six are worth testing. Ranked by what they'd resolve.

| # | Vendor | Why it's on the list | Cost to test |
|---|---|---|---|
| 1 | **TheirStack** | Only tool that returns PM firms **with `employee_count_range`, a website, and proof they're operating** in one query. Directly closes the `employee_range` open question | **Free** (200 credits) |
| 2 | **Bloomberry** | 1,930 AppFolio customers already detected, with size bands — and **churn signals no other source has**. A PM firm leaving Propertyware is a buying moment | from $199/mo |
| 3 | **Openmart** | 40K US PM companies, already a Clay partner, and the only vendor publishing an SMB match-rate benchmark against Apollo/ZoomInfo | **Free** (200 credits) |
| 4 | **Overture Maps** | Free, ToS-clean replacement for the Google Maps layer. Gives phone + website + socials | **Free** |
| 5 | **Diffbot** | Crawled, not licensed — the only firmographic API structurally able to hold sub-10-person PM firms. $0.001/record at scale | **Free** (10K credits/mo) |
| 6 | **Data Axle on AWS** | A PM-specific dataset carrying **PMS technology flags and NARPM/IREM certifications**, listed free | **Free** |

Four of the six cost nothing to evaluate.

### Deliberately not on the list

- **Google Places / any Maps scraper** — the ToS prohibits building lead lists from it, whichever vendor fronts it.
- **Apollo / ZoomInfo / Cognism / PDL** — same LinkedIn substrate that produced the 36–56% no-match rate on sub-10-employee businesses.
- **CoStar / Cherre / Reonomy / Yardi** — priced for institutional CRE ($40K–$500K/yr) and aimed at properties, not management firms.
- **Clay** — an enrichment tool, not a discovery tool; its sources route back through the same LinkedIn substrate. Right for later, wrong for this problem.
- **6sense / Demandbase / Bombora** — $20K–$100K+/yr intent platforms for accounts we haven't found yet.
