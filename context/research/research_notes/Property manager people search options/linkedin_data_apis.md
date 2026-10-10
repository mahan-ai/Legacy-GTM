# LinkedIn people-data APIs and LinkedIn search options for "employees of company X by title" (small US residential PM firms), October 2026

Scope note: researched 2026-10-08 with Exa. Vendor prices quoted from vendor pages unless marked "secondary". Nothing was signed up for or called. Internal facts (our own runs and code) are cited to repo files. "Inference" bullets are arithmetic or reasoning on the cited facts, not vendor claims.

## Q1. Which data-as-a-service providers return current employees of company X filtered by title/seniority in one call, and what does it cost per company (at ~5,000 companies) and per person?

### Takeaway
Almost every LinkedIn-derived vendor now supports "company + title" in one call, but the price spread is roughly 50x: batched HarvestAPI lead search, Clado, a few Apify actors, Bright Data's bulk dataset and Coresignal at Premium volume all land at about $0.02–0.12 per company for 4 people, while Enrich Layer (about $0.35–0.57) and PDL (about $0.90–1.12) cost far more. None of them has a different underlying source. They all mirror LinkedIn member profiles, so none fixes small-company coverage. They differ on price, freshness and legal exposure, not on who is findable.

### Cited Findings

**Coresignal (Employee API, base and multi-source)**
- Search endpoints (`/search/es_dsl`, `/semantic_search/es_dsl`, `/search/filter`) are free; credits are charged only on `/collect` or `/enrich`. A Base/Clean employee record costs 10 credits; a Multi-source employee record costs 20 credits. — [Coresignal docs, Pricing](https://docs.coresignal.com/pricing); [Multi-source Employee API](https://docs.coresignal.com/employee-api/multi-source-employee-api)
- Search Preview (`/search/es_dsl/preview`) costs 20 credits per query and returns "a small set of partial data", up to 20 results. It is not on the Mini or Starter plans. — [Coresignal Credits](https://docs.coresignal.com/api-introduction/credits); [coresignal.com/pricing](https://coresignal.com/pricing/)
- Monthly plans: Mini $49 / 2,500 credits; Starter $199 / 12,000; Pro $499 / 35,000; Growth $1,000 / 150,000; Premium $1,500 / 1,000,000; Scale $3,000 / 4,000,000. Rate limit is 5 req/s on Mini/Starter. The free trial is 7 days with 2,000 credits. — [coresignal.com/pricing](https://coresignal.com/pricing/)
- The API can be queried "by role, skills, seniority, location, and company". — [Coresignal Employee Data API](https://coresignal.com/solutions/employee-data-api/)
- Prior Nairon research rated Coresignal "free ES search + paid collect (agent-friendly: look before you pay)", with SMB records 3–4 months old (REPORTED). — [prospecting-research.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/prospecting-research.md)

**Crustdata (`/person/search`)**
- `/person/search` costs 0.03 credits per result. Each premium group you filter on or receive adds a per-result charge: experience, education and skills cost 0.1 each. A request with no `fields` returns experience and education, which costs 0.23 per result. Zero-result requests cost nothing. — [Crustdata Search People](https://docs.crustdata.com/api-reference/person-apis/search-people-using-filters-and-sorting); [Crustdata Pricing](https://docs.crustdata.com/general/pricing)
- Live search (`/person/professional_network/search/live`) costs 2 credits per profile and live enrich costs 7. Both are "plan-gated" (enterprise). — [Crustdata Pricing](https://docs.crustdata.com/general/pricing)
- The dollar price per credit is not public. The lowest tier is "from $95 a month" per a Crustdata blog post (secondary). — [LeadOcean, Crustdata pricing (Sept 2026)](https://leadocean.io/blog/crustdata-pricing); [Crustdata blog, data enrichment cost](https://crustdata.com/blog/data-enrichment-cost)
- Credit expiry conflicts: the docs say purchased credits expire after 12 months; a Crustdata blog says 6 months. — [Crustdata Credits](https://docs.crustdata.com/general/credits); contradicted by [Crustdata blog](https://crustdata.com/blog/data-enrichment-cost)

**People Data Labs (Person Search API)**
- Person Search bills one credit per record returned. One request can consume 1–100 credits, controlled by `size`. — [PDL Help Center, Pricing & credits](https://support.peopledatalabs.com/hc/en-us/articles/25794271805211-Pricing-credits); [PDL Person Search reference](https://docs.peopledatalabs.com/docs/reference-person-search-api)
- Monthly tiers: $0.28 per credit (350–2,500 credits), $0.265 (2,501–5,000) and $0.25 (5,001–8,333). Annual tiers: $0.224, $0.212 and $0.20. — [PDL Help Center](https://support.peopledatalabs.com/hc/en-us/articles/25794271805211-Pricing-credits)
- Self-serve starts at $98/mo for 350 records. A free tier gives 100 records/mo with contact data obfuscated (checked Oct 1, 2026, secondary). — [Cleanlist, PDL pricing 2026](https://www.cleanlist.ai/blog/2026-09-01-people-data-labs-pricing-guide)
- Prior Nairon research: PDL rebuilds its index monthly (VERIFIED in August). — [prospecting-research.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/prospecting-research.md)

**Bright Data**
- Bright Data offers three LinkedIn products. (1) The Scraper API takes LinkedIn URLs, scrapes in real time and has no email. (2) The Dataset Marketplace sells pre-collected people profiles, filterable by "job title, location, industry, company size" and "refreshed periodically". (3) Deep Lookup takes natural-language queries. — [Bright Data docs, LinkedIn collection options](https://docs.brightdata.com/datasets/scrapers/linkedin/collection-options)
- LinkedIn dataset pricing "starts at $250 for 100K records (approximately $0.0025 per record) for a one-time purchase". Monthly refresh plans save up to 80%. Datasets are "fully refreshed monthly". — [Bright Data LinkedIn datasets](https://brightdata.com/products/datasets/linkedin); [Bright Data LinkedIn profile extractor](https://brightdata.com/solutions/data-extraction/linkedin/profile)
- The Profiles Scraper API costs $1.5 per 1K records pay-as-you-go, or $499/mo for 384K records, plus 5K free records/month. — [Bright Data Profiles Scraper API](https://brightdata.com/products/web-scraper/linkedin/profiles)
- The company scraper returns `employees_in_linkedin` (a count), not an employee list. The "LinkedIn Employees" product page describes scraping "company employee counts". — [Bright Data docs, send first request](https://docs.brightdata.com/datasets/scrapers/linkedin/send-first-request); [Bright Data LinkedIn Employee page](https://brightdata.com/products/web-scraper/linkedin/company/employees)
- Deep Lookup costs $1.00 per matched record (10 columns) plus $0.05 per extra column, such as "Executive names & titles". — [Bright Data Deep Lookup pricing](https://docs.brightdata.com/datasets/deep-lookup/pricing)

**Proxycurl → Enrich Layer / NinjaPear**
- Proxycurl shut down on July 4, 2025. LinkedIn had sued it in January 2025. The team "is now focused on NinjaPear". — [Nubela, "Proxycurl Shuts Down"](https://nubela.co/blog/goodbye-proxycurl/)
- The founder (Apr 2026): NinjaPear "does not scrape LinkedIn" and has "No LinkedIn roster mirror" for Employee Listing/Search. — [Nubela, "What is Proxycurl API now in 2026"](https://nubela.co/blog/what-is-proxycurl-api-now-in-2026-im-the-founder/)
- NinjaPear plans run $49 / $299 / $899 / $1,899 with a 12-month commitment on every plan. Paid endpoints are throttled to 50 req/min. proxycurl.com now redirects to Enrich Layer, but no relationship is stated by either side (secondary). — [gtm-api.com, Proxycurl shut down](https://gtm-api.com/proxycurl-alternative/)
- Ownership is contested. Unipile's page says Nubela "relaunched under a new name, Enrich Layer". DataMagnet says common ownership is "unconfirmed" and that Nubela's own site never mentions Enrich Layer. — [Unipile Proxycurl alternative](https://www.unipile.com/proxycurl-alternative/); contradicted by [DataMagnet](https://www.datamagnet.co/post/proxycurl-alternatives-enrichlayer-2026/)
- Enrich Layer publishes a Proxycurl→Enrich Layer endpoint transition guide (Employee Listing → `/company/employees`, Employee Search → `/company/employee/search`). — [Enrich Layer Transition Guide](https://enrichlayer.com/docs/guides/transition-guide)
- Enrich Layer Employee Listing costs 3 credits per employee returned. With `boolean_role_search`, each call has a 10-credit base and each matched employee costs 3 extra credits. `enrich_profiles` adds 1 credit per employee. The `country` filter adds 3 per result. — [Enrich Layer Employee Listing](https://enrichlayer.com/docs/api/v2/company-api/employee-listing); [Enrich Layer Employee Search](https://enrichlayer.com/docs/api/v2/company-api/employee-search); [Enrich Layer Credits](https://enrichlayer.com/docs/guides/credits)
- Enrich Layer pricing: PAYG $10/100 credits ($0.10) or $50/834 ($0.06). Annual subscriptions: Starter $588/yr for 35,000 credits ($0.0168), Growth $3,588 for 350,000 ($0.0103), Pro $10,788 ($0.0086). Plans are a 12-month commitment with an early-cancel fee. — [Enrich Layer Pricing](https://enrichlayer.com/pricing)

**ScrapIn**
- The documented v1 endpoints are company match by domain, company extract, person profile and person match. Each costs 2 credits live or 1 credit from cache, and 404s still cost 2. No company-employee-listing endpoint appeared in the docs found. The docs now say the up-to-date API lives on the Reverse Contact developer portal. — [ScrapIn company search](https://docs.scrapin.io/endpoint/v1/company/search); [ScrapIn person match](https://docs.scrapin.io/endpoint/v1/person/match); [ScrapIn intro](https://docs.scrapin.io/introduction)
- Pricing: a paid 7-day trial for $30, otherwise "From $500" or custom annual. — [ScrapIn pricing](https://www.scrapin.io/pricing)

**HarvestAPI direct (the vendor behind the `harvestapi/*` Apify actors)**
- `GET /linkedin/lead-search` is "the same search as used in the Profile Search Apify Actor and in the Company Employees Search". It takes `currentCompanies` (comma-separated, max 50), `currentJobTitles` (max 70), `seniorityLevelIds`, `functionIds`, `companyHeadcount` and `salesNavUrl`. Pages are clamped at 100. — [HarvestAPI Search Leads](https://docs.harvestapi.io/linkedin-api-reference/leads/search-leads.md)
- The lead-search scraper avoids the "LinkedIn Member" anonymisation that cripples basic profile search. HarvestAPI also offers "custom accounts" (your own LinkedIn account) and private account pools. — [HarvestAPI profile-search guide](https://docs.harvestapi.io/guides/profile-search.md); [HarvestAPI llms.txt](https://docs.harvestapi.io/llms.txt)
- `company-people-stats` returns the People-tab breakdown ("what they do", where they are located, up to 15 values per group). It could serve as a cheap pre-check of how many staff a page has per function. — [HarvestAPI Company People Stats](https://docs.harvestapi.io/linkedin-api-reference/company/people-stats)
- HarvestAPI's own site says only "Pay-As-You-Go pricing. No Subscriptions". No public price table was found. A reseller (treg.to) observed $0.10 per lead-search call and $0.004 per basic profile-search call "on treg's prepaid Harvest account" (secondary). — [harvest-api.com](https://harvest-api.com/); [treg.to HarvestAPI](https://treg.to/tools/harvestapi)

**Fresh LinkedIn Profile Data (RapidAPI)**
- `/search-employees`, `/big-search-employee` and `/search-employees-by-sales-nav-url` take Sales Navigator-style filters: `current_company_ids` (max 10), `title_keywords` (max 20), `seniority_levels` (Owner/Partner … Entry Level), `functions` (includes "Real Estate") and `company_headcounts`. — [Freshdata docs, Lead Search at Scale](https://freshdata-9c77cfef.mintlify.app/api-reference/endpoint/big-employee-search); [RapidAPI playground](https://rapidapi.com/freshdata-freshdata-default/api/fresh-linkedin-profile-data/playground/apiendpoint_f015adcb-0126-4ca6-8260-9912c1b9da5a)
- "Lead Search at Scale" costs 50 credits to start a search, even with 0 results, then 1 credit per result, charged in advance. — [Freshdata docs](https://freshdata-9c77cfef.mintlify.app/api-reference/endpoint/big-employee-search)
- Plans: BASIC $10 / 500 credits; PRO $45 / 4,500 credits ($0.012 overage); ULTRA $250 / 32,000 ($0.008); MEGA $1,000 / 200,000 ($0.006). Credits do not roll over. 23,000+ subscribers (secondary, June 2026). — [APIMemo review](https://apimemo.com/api/fresh-linkedin-profile-data)

**Clado**
- One credit = $0.01. Search People with AI filtering (the default) costs 1 credit per result returned. With `advanced_filtering=false` it costs a fixed 5 credits per request. Filters are `companies` (company names) and a natural-language `query`, with a max `limit` of 100. "Get LinkedIn Profile" reads from their database ("may be older than real-time") for 1 credit; live scrape costs 2. — [Clado pricing](https://docs.clado.ai/api-reference/pricing); [Clado Search People](https://docs.clado.ai/api-reference/endpoint/search-people); [Clado Get LinkedIn Profile](https://docs.clado.ai/api-reference/endpoint/get-linkedin-profile)
- STALE FLAG: the Clado docs still carry a "legacy format will be deprecated on November 1st, 2025" notice, so the page may not have been maintained. — [Clado Get LinkedIn Profile](https://docs.clado.ai/api-reference/endpoint/get-linkedin-profile)

**LinkdAPI (now Renidly), Lix**
- LinkdAPI's site says "LinkdAPI is now Renidly". It lists "Employee Listings" and `/api/v1/search/people` endpoints, 100 free credits and non-expiring credits. The pricing table did not render ("Loading pricing information..."). — [linkdapi.com/pricing](https://linkdapi.com/pricing)
- Lix claims to "Export up to 10k People Search results ... daily with no risk to your account". That is marketing; no price was retrieved. — [Lix LinkedIn API page](https://lix-it.com/pages/linkedin-api)

### Inferences
- **Per-company cost at ~5,000 accounts, 4 target people each (20,000 records)**, from the cited prices:
  - **HarvestAPI lead-search, batched**: up to 50 company URLs per query with title/seniority filters. At about 6 matches per company that is about 12 pages of 25 per 50-company batch, or about $1.20 per batch at the treg-observed $0.10 per page. That is about **$0.02–0.03 per company, roughly $120 total**. The rate is unverified on HarvestAPI's own site. The same batching should work on the Apify `harvestapi/linkedin-profile-search` actor at $0.10 per page (Q3).
  - **Coresignal**: free filtered search, then collect only the matches. 20,000 multi-source collects × 20 credits = 400,000 credits, which fits one Premium month ($1,500 / 1M credits, $0.0015 per credit). That is **$0.03 per person, about $0.12 per company in credits**, but the plan floor makes it about $0.30 per company for one month. Base records (10 credits) on Pro would cost about $0.14 per person.
  - **Enrich Layer** with `boolean_role_search`: 10 + 6×4 = 34 credits per company, which is **$0.57 on Starter or $0.35 on Growth**. This needs a 12-month commitment ($588–$3,588).
  - **PDL**: 20,000 records × $0.224–0.28 = **$4,480–5,600, or $0.90–1.12 per company**. This is the most expensive DaaS option.
  - **Fresh LinkedIn (MEGA)**: 10 company IDs per scale search, 50 + ~40 results = ~90 credits × $0.005 = **about $0.045 per company**. The cost of the regular `/search-employees` call is unknown.
  - **Clado**: 4 results × $0.01 = **$0.04 per company**. But it filters companies by name, which risks the same name-collision problem Exa showed (13% email verify rate in our September bake-off, see [people-finder-bakeoff-2026-09-10.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/people-finder-bakeoff-2026-09-10.md)).
  - **Bright Data dataset**: if the marketplace can filter to our company list, roughly 5,350 × ~20 profiles ≈ 100K records ≈ **$250 one-off, about $0.05 per company**. Filtering by a company-URL list is unverified (see Gaps).
- **Single-call "company + title" support**:
  - Yes: HarvestAPI lead-search, Apify harvestapi company-employees, Enrich Layer, Coresignal (search, then collect), Crustdata, PDL, Fresh LinkedIn and Clado (by company name).
  - No: Bright Data's Scraper API (needs profile URLs) and ScrapIn (no listing endpoint found). NinjaPear deliberately offers no roster.
- **Why every vendor finds the same people**: all of these vendors mirror LinkedIn member profiles, so their coverage of an 11–50-person PM firm is bounded by who on staff has a LinkedIn profile linked to that company page (Q4). Expect price and freshness differences, not 2x more people. This matches the August finding that vendors "all drink from the same well".

### Gaps
- HarvestAPI's own per-call price list is not public. The $0.10 per lead-search page is a reseller's observation.
- Crustdata's dollar price per credit, and whether filtering on current company/title counts as the "experience" premium group (+0.1 per result), could not be confirmed without an account.
- Coresignal: not confirmed whether the free ES DSL search returns names/titles or only IDs. It is probably IDs, which would force a collect to see titles.
- Bright Data: not confirmed whether the dataset marketplace accepts a list of 5,350 company LinkedIn URLs as a filter, or its minimum order size.
- Fresh LinkedIn: credit cost of a regular `/search-employees` call. Lix and LinkdAPI/Renidly: pricing. Clado: the current data source and refresh cadence.

## Q2. Can Sales Navigator–based options (Unipile on our connected seats, Evaboot, PhantomBuster) run "people at company X with title Y", at what limits per seat, and with what ban risk?

### Takeaway
Yes. Unipile's search endpoint accepts Sales Navigator filters for current company (IDs or plain text), current job title, seniority and function on any connected account that holds a Sales Navigator seat. LinkedIn caps each query at 2,500 results, and Unipile recommends at most 2,500 result lines per Sales Navigator seat per day. The marginal cost per call is zero. But it runs on the same seats we send from, it breaches LinkedIn's User Agreement just as any scraping does, and it searches the same "current company" index the Apify actor already reads. So it would likely lower cost without raising coverage.

### Cited Findings
- Unipile can search Classic, Sales Navigator or Recruiter "with same criteria of LinkedIn interface on behalf of each account depending LinkedIn subscription". You can pass a pasted Sales Navigator URL or structured parameters. — [Unipile docs, LinkedIn search](https://developer.unipile.com/docs/linkedin-search)
- v1 Sales Navigator people parameters include:
  - `company` {include/exclude}: "Linkedin native filter: CURRENT COMPANY", IDs or "plain text company name"
  - `role` {include/exclude}: "Linkedin native filter: CURRENT JOB TITLE", IDs or plain text
  - `seniority`, `function` (DEPARTMENT IDs), `company_headcount`, `tenure_at_company`
  — [Unipile API reference, Perform LinkedIn search](https://developer.unipile.com/reference/linkedincontroller_search); [withone.ai mirror of Unipile parameter table](https://www.withone.ai/knowledge/unipile/conn_mod_def%3A%3AGJ8SSuIWW4Q%3A%3AMCgavyBFRhqe_plOBudBcg)
- v2 (still beta) has a dedicated Sales Navigator people search with `current_company`, `current_job_title` and `seniority`. `limit` runs 1–100 (default 10) and is "a ceiling, not a guarantee". — [Unipile v2 Perform People Search](https://developer.unipile.com/v2.0/reference/performsalespeoplesearch); [Unipile v2 search parameters](https://developer.unipile.com/v2.0/reference/getsalessearchparameters); v2 beta status from [unipile-reliability-2026-09-17.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/unipile-reliability-2026-09-17.md)
- Sales Navigator results include `public_profile_url` (a public slug) and `current_positions[].role` / `company`. Per the example response, no URN-to-slug resolve is needed. — [Unipile docs, LinkedIn search](https://developer.unipile.com/docs/linkedin-search)
- Limits:
  - Per query: max 1,000 profiles on standard LinkedIn and 2,500 on Sales Navigator or Recruiter (1,000 for company search).
  - Per day: Unipile recommends at most 1,000 result lines (standard) or 2,500 (Sales Navigator), counted as "sum of result line actually fetched in a day". This is "a recommendation, not limited".
  - Profile retrieval: ~100 per account per day.
  - "We don't enforce any limits on our side." Excess returns HTTP 429/500.
  — [Unipile Provider Limits](https://developer.unipile.com/docs/provider-limits-and-restrictions); [Unipile rate-limits page (Sept 2026)](https://www.unipile.com/linkedin-api-rate-limits/)
- Classic search on Unipile broke for 8 days (Aug 9–17, 2026) after a LinkedIn change. It came back with permanent regressions: "`limit` ... automatically limited to a maximum of 10 results per page. The total count is no longer available." — [unipile-reliability-2026-09-17.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/unipile-reliability-2026-09-17.md)
- Unipile pricing: €49/mo total for up to 10 accounts, then €5 per account per month for 11–50 accounts. — [unipile-reliability-2026-09-17.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/unipile-reliability-2026-09-17.md)
- Unipile's Sales Navigator routes "answer only on an account that holds a Sales Navigator seat ... Unipile does not provide one". — [Unipile Sales Navigator MCP page](https://www.unipile.com/mcp/sales-navigator/)
- Sales Navigator Core price conflicts: "LinkedIn now lists Core at $119.99 a month" vs "~$99/month". Both are secondary. — [Nebor, Evaboot listing](https://www.nebor.ai/tools/evaboot); contradicted by [ZoomInfo Evaboot review](https://pipeline.zoominfo.com/sales/evaboot-review)
- **Evaboot** (current pricing page):
  - $29/mo for 400 credits, $49 for 1,000, $99 for 3,000. "1 lead exported = 1 credit, and its verified email is included." Unlimited seats and Sales Navigator accounts; API and MCP. It requires your own Sales Navigator seat.
  - Caps: 2,500 leads or 1,000 accounts per 24 hours per Sales Navigator account; a single search over 2,500 is truncated.
  - Conflicts with older listings ($9/100 … $99/4,000; 2 credits per lead with email) on third-party pages and an April 2026 help article. Treat evaboot.com as current.
  — [Evaboot pricing](https://evaboot.com/pricing); [Evaboot help, how export works](https://help.evaboot.com/markdown/data-export/how-does-the-sales-navigator-export-work.md); older: [Evaboot Intercom article (Apr 2026)](https://intercom.help/evaboot/en/articles/9887591-how-does-the-evaboot-credits-system-work), [SaaSTracker](https://saastracker.org/compare/evaboot-vs-phantombuster)
- Evaboot "visits individual LinkedIn profiles during export" and warns that running other scraping tools on the same account could trigger restrictions. — [ZoomInfo Evaboot review](https://pipeline.zoominfo.com/sales/evaboot-review); [Nebor](https://www.nebor.ai/tools/evaboot)
- **PhantomBuster**: Start $69/mo, or $56/mo billed annually. Metered on execution hours and slots, which do not roll over (secondary, 2026). — [SaaSTracker Evaboot vs PhantomBuster](https://saastracker.org/compare/evaboot-vs-phantombuster)
- **Ban-risk framing**:
  - LinkedIn's User Agreement §8.2 (effective Nov 3, 2025) prohibits "software, devices, scripts, robots ... browser plugins and add-ons ... to scrape or copy the Services". Sales Navigator data sits behind login, so the public-data reasoning of the hiQ case does not apply (secondary).
  - Another source says 2026 restrictions are "driven by automation fingerprints and velocity". That source sells a competing product.
  — [Cleanlist, Sales Navigator scrapers 2026](https://www.cleanlist.ai/blog/2026-05-18-sales-navigator-scraper-guide); [LinkedInsider, Sales Navigator export ban risk](https://linkedinsider.blog/sales-navigator-export-ban-risk)
- In March 2026 LinkedIn deleted HeyReach's company page and banned its founder (REPORTED, two sources in August research). — [prospecting-research.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/prospecting-research.md)

### Inferences
- **Throughput**: 5,000 accounts × ~6 title-filtered matches ≈ 30,000 result lines. At Unipile's 2,500 lines per seat per day that is about 12 seat-days. Spread across our connected seats it is a few days of work at $0 per call, before the cost of Sales Navigator seats.
- **Fewer calls**: Sales Navigator's company filter takes several company IDs at once, and each query returns up to 2,500 results. Batching tens of companies per query should keep request counts small. (The HarvestAPI lead search caps the list at 50.)
- **No coverage gain expected**: Unipile on Sales Navigator, HarvestAPI lead-search, Evaboot and the Apify company-employees actor all filter on LinkedIn's "current company" association. They should return largely the same people. The gain is cost, plus public slugs in the response; recall should not rise. This is reasoning, not a measured comparison.
- **Main risk is to sending seats**: these seats are our outbound sending capacity. Mixing bulk search pulls with invitations on the same seat concentrates restriction risk where it hurts most. A separate, dedicated Sales Navigator seat for search would isolate it, but adds about $100–120/mo plus Unipile fees.
- **Evaboot is the only option that bundles a verified email**: at about $0.033 per lead (the $99 / 3,000 tier), 20,000 leads would cost about $660 plus a Sales Navigator seat. It is the only Sales Navigator option that includes an email. Volume is gated to 2,500 per seat per day, and the exporting seat carries the risk.

### Gaps
- LinkedIn's actual daily search ceilings for Sales Navigator seats are not published. Unipile's 2,500 is a recommendation.
- No public data found on restriction rates specifically from API-driven Sales Navigator search (as opposed to invitations or messaging).
- Whether the v1 Sales Navigator search was affected by the August 2026 Classic search regression is unknown.
- The current Sales Navigator list price could not be confirmed on linkedin.com.

## Q3. Are there cheaper or better Apify actors for "company employees by title", and why do our current persona searches return so few people?

### Takeaway
Our persona pulls are mostly a filter-design problem, not a source problem:
- **Missing titles**: no pull covers "Property Manager"/"Community Manager" (L2), and "head of operations" requires VP/Director seniority AND the word "Operations".
- **Per-company fees**: four separate runs per company each pay a per-company start fee.

One unfiltered roster run per company, with local title classification, was already measured at about $0.07 per account and about 30 people. A batched multi-company lead search with broad title lists should be cheaper still.

Alternative actors either use the same LinkedIn search (with similar recall), use Google's public index (cheaper but thinner), or need our own cookies (ban risk).

### Cited Findings
- **Our current configuration** (`tools/finder/config.py`): four pulls on `harvestapi~linkedin-company-employees`, Short mode, `companyBatchMode: one_by_one`, `maxItemsPerCompany: 50`:
  - E = `seniorityLevelIds` 310/320 (CXO, Owner/Partner)
  - L = `jobTitles: ['Leasing']`
  - O = `seniorityLevelIds` 300/220 AND `jobTitles: ['Operations']`
  - X = owner/president/broker titles, excluding 310/320
  - Expected profiles: E 6, L 11, O 2, X 7. The four pulls "together cost about $0.14 an account".
  — [tools/finder/config.py](/Users/lukaeric/.superset/projects/gtm-hub/tools/finder/config.py); [tools/finder/pulls.py](/Users/lukaeric/.superset/projects/gtm-hub/tools/finder/pulls.py)
- In `one_by_one` mode "the Actor start fee ($0.02) will apply for each company". Short mode costs $4 per 1,000, Full $8, Full + email $12, and pricing runs "from $1.50 / 1,000 basic profiles" with Store discounts. The `jobTitles` filter is a "strict search", and "LinkedIn does not always understand your text queries". The actor claims it "can find and scrape nearly every company employee on LinkedIn" (not anonymous "LinkedIn Member"s). — [Apify harvestapi/linkedin-company-employees](https://apify.com/harvestapi/linkedin-company-employees)
- The `harvestapi/linkedin-profile-search` actor in Short mode charges $0.10 per search page (up to 25 results), "regardless of how many profiles were found on the page". Full mode adds $0.004 per profile. Max 100 pages and 2,500 items per query. — [Apify harvestapi/linkedin-profile-search pricing](https://apify.com/harvestapi/linkedin-profile-search/pricing)
- The underlying HarvestAPI lead search accepts up to 50 `currentCompanies` and 70 `currentJobTitles` per query. — [HarvestAPI Search Leads](https://docs.harvestapi.io/linkedin-api-reference/leads/search-leads.md)
- **Our measurements**:
  - The September unfiltered roster (Short, cap 50, one run per company LinkedIn URL) cost about $0.07 per account: 1,449 people at 48 companies, 43 covered. By level: L4 114, L3 238, L2 154, L1 499, unmapped 444.
  - Short mode returns URN URLs; resolving one to a public slug costs about $0.004 per person.
  — [people-finder-bakeoff-2026-09-10.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/people-finder-bakeoff-2026-09-10.md)
- **Alternative Apify actors** (prices from each actor page; none tested by us):

| Actor | Price | Filters | How it finds people |
|---|---|---|---|
| `atomus/linkedin-company-employees` | $6/1K employees returned; `findEmail` +$0.006 per email found | company URL or domain; title (SMART/WORD/STRICT); seniority incl. owner/founder; 35 departments / 557 job functions; `countOnly` (free count, 50/month) | Data source not disclosed |
| `t0b0t/linkedin-company-employees-scraper` | $0.006 per verified current-employee lead; ex-employees and unmatched free | title and seniority | No cookies; "public index routing" with a verification score |
| `apimaestro/linkedin-company-employees-scraper-no-cookies` | $10/1K results | boolean `job_title` | No cookies |
| `generous_fog/linkedin-company-employees-scraper` | $2/1K quality-approved results | roles | Public-index mode is "not a complete employee roster"; optional cookie mode |
| `automation-lab/linkedin-company-employees-scraper` | $0.0014–0.00575 per employee by Apify plan | none listed | Cookie-free mode uses Google `site:linkedin.com/in`, about 100 per company, "includes current and ... employees"; full list only with your `li_at` cookie |
| `memo23/linkedin-company-employees-scraper` | $4/1K profiles | title and seniority buckets; high/medium/low employer grading | Public web index |
| `viralanalyzer/...-pro` | about $3/1K | none | Only the public "Employees at X" sample, "typically 1-7 people per company, regardless of company size" (measured 2026-08-26) |

  Sources: [atomus](https://apify.com/atomus/linkedin-company-employees); [t0b0t](https://apify.com/t0b0t/linkedin-company-employees-scraper/api); [apimaestro](https://apify.com/apimaestro/linkedin-company-employees-scraper-no-cookies/api); [generous_fog](https://apify.com/generous_fog/linkedin-company-employees-scraper); [automation-lab](https://apify.com/automation-lab/linkedin-company-employees-scraper/api/openapi); [memo23](https://apify.com/memo23/linkedin-company-employees-scraper/api); [viralanalyzer](https://apify.com/viralanalyzer/linkedin-company-employees-scraper-pro)
- **Why people go missing — employer association**: a member appears as an employee of a Page only if they "select a company ... from the list of organizations" when adding a position. Typed text "does not create the link". Association counts take up to 30 days to update. A member can also pick a wrong or lookalike Page, and rebrands or duplicate Pages fragment a workforce across Pages. — [LinkedIn Help, Members associated with a LinkedIn Page](https://www.linkedin.com/help/linkedin/answer/a542848); [LinkedIn Help, Company name and logo in Experience](https://www.linkedin.com/help/linkedin/answer/a545605); [Marketing Jumpstart (Sept 2026)](https://marketingjumpstart.com.au/manual/link-linkedin-page-to-experience/); [Leaders Social (Sept 2026)](https://learn.leaders.social/free-linkedin-course/connect-employees-linkedin-company-page/)
- **Why people go missing — company-page mismatch**: our finder's LinkedIn-page repair notes show lookalike-page collisions, e.g. a search for artisanproperties.com also returning another company's page. — [tools/finder/docs/find-path.md](/Users/lukaeric/.superset/projects/gtm-hub/tools/finder/docs/find-path.md)

### Inferences
- **Our filters, not LinkedIn, drive the low L2/L3 rates (11% / 17%)**:
  - **L2 is mostly untargeted**: titles like Property Manager, Community Manager, Portfolio Manager and Regional Manager are found only if they contain "Leasing", or if they happen to sit in E/X.
  - **L3 is narrow**: O requires both VP/Director seniority and "Operations". It misses "Director of Property Management", "VP of Property Management", "Operations Manager" and "Director of Leasing" unless L catches them.
  - **Strict matching drops more**: the `jobTitles` filter is strict, so small-firm title variants fall out.
  - **The source has the people**: the unfiltered September roster found L2 at 154 and L1 at 499 across 48 accounts.
- **Start fees dominate at small firms**: four `one_by_one` runs pay four start fees per company. At 11–50 employees the whole LinkedIn roster is typically under the 50 cap. One unfiltered Short run plus local classification (about $0.07 per account, measured) should beat four filtered runs (about $0.14) on both cost and recall.
- **Batching is the cheapest LinkedIn path**: put 50 companies per query into `harvestapi/linkedin-profile-search` (or the HarvestAPI `lead-search` endpoint), using broad title lists or no title filter. With pages full at 25 that is about $0.004 per person and about $0.02–0.10 per company, with no per-company start fee. This needs a test. Pages fill only if the batch has enough matches, and each person must be mapped back to the account via `currentPositions`.
- **Public-index actors are cheap but thin**: actors on the Google or public-page index (t0b0t, generous_fog, memo23, automation-lab cookie-free, viralanalyzer) are cheaper per row but should under-cover small firms. Public surfaces show only a handful of people per company (Q4).
- **Cookie-mode actors are off the table**: they would put our own LinkedIn accounts at risk.
- **atomus is worth one A/B test**: its domain input and free `countOnly` could serve as a pre-check. Its data source is undisclosed, so it may be a database rather than live LinkedIn.

### Gaps
- None of the alternative actors have been tested on our accounts. Their recall at 11–50-employee PM firms is unknown.
- Whether the profile-search actor's `currentCompanies` input accepts 50 companies per query the way the API does is unconfirmed.
- Our exact Apify Scale-plan discounted prices per event were not re-read from the account (read-only constraint).

## Q4. For each option, how fresh is the data, what share of small-company staff list their employer on LinkedIn, and does it surface non-executive roles (property managers, leasing managers, leasing agents)?

### Takeaway
- **Freshness ranking**: live-scrape options (Apify/HarvestAPI, Unipile, Evaboot, Fresh LinkedIn, ScrapIn) read LinkedIn's current state. Coresignal claims real-time refresh plus a daily delivered dataset. Crustdata's self-serve tier is a cache. PDL and Bright Data datasets are monthly.
- **Freshness ceiling**: all of them inherit the lag of members updating their own profiles.
- **Coverage ceiling**: about 30% of US adults use LinkedIn, but only 10% of those with a high-school education or less, and only staff who linked the company page are findable. That is the binding constraint for leasing agents at small firms.
- **Non-executive roles**: these rosters do return them when they exist. Our own roster found more L1 than L4.

### Cited Findings
- **Freshness by vendor**:
  - **Apify harvestapi**: "Real-time scraping - fresh data". — [Apify harvestapi/linkedin-profile-scraper](https://apify.com/harvestapi/linkedin-profile-scraper/api/mcp)
  - **HarvestAPI**: claims "Real-Time People and Company Data API". — [harvest-api.com](https://harvest-api.com/)
  - **Coresignal**: the API database "is updated in real time. Updates include adding new data and refreshing a significant portion of existing profiles". The Multi-Source Employee Dataset has been delivered daily since July 2026. — [Coresignal Employee Data API](https://coresignal.com/solutions/employee-data-api/); [Coresignal blog, daily deliveries (2026-07-09)](https://coresignal.com/blog/employee-data-daily-deliveries/)
  - **Coresignal, independent view**: "Employee profile freshness depends on people updating their own public profiles ... a job change typically becomes visible somewhere between a few days and a few months after it happened". — [SaaSTracker Coresignal review](https://saastracker.org/products/coresignal)
  - **Coresignal, data fix**: the May 2026 release notes say a previous mapping marked some experiences as active "even after the record stopped being updated". The correction reduced active-experience counts. — [Coresignal release notes May 2026](https://docs.coresignal.com/release-notes/may-2026)
  - **Crustdata**: self-serve reads the cached dataset and live endpoints are plan-gated. A third-party test reportedly found a cached record still showing an old employer two weeks after a public job change (secondary, citing 42agency). — [DataForB2B, Crustdata alternative](https://dataforb2b.ai/blog/crustdata-alternative)
  - **Bright Data**: datasets are "fully refreshed monthly"; the Scraper API is real-time. — [Bright Data LinkedIn profile extractor](https://brightdata.com/solutions/data-extraction/linkedin/profile); [Bright Data collection options](https://docs.brightdata.com/datasets/scrapers/linkedin/collection-options)
  - **PDL**: monthly index rebuild (VERIFIED in August). — [prospecting-research.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/prospecting-research.md)
  - **ScrapIn**: live scrape at 2 credits, cache at 1 credit with a caller-set `cacheDuration`. — [ScrapIn person profile](https://docs.scrapin.io/endpoint/v1/person/profile)
  - **Clado**: database profiles "may be older than real-time". — [Clado Get LinkedIn Profile](https://docs.clado.ai/api-reference/endpoint/get-linkedin-profile)
- **LinkedIn penetration**:
  - Pew (survey May–Sept 2023, published Jan 2024): 30% of US adults use LinkedIn. That is 53% with a bachelor's degree or more, 28% with some college and 10% with high school or less, "the largest educational difference measured across any of the platforms". — [Pew, Americans' Social Media Use (Jan 2024)](https://www.pewresearch.org/internet/2024/01/31/americans-social-media-use/)
  - A separate Pew topline from Jul–Aug 2024 shows 32%. — [Pew topline Sept 2024](https://www.pewresearch.org/wp-content/uploads/sites/20/2024/09/PJ_2024.09.17_social-media-and-platform_topline.pdf)
  - STALE FLAG: Pew's Nov 2025 fact sheet tables shown did not include LinkedIn. — [Pew social media fact sheet](https://www.pewresearch.org/internet/fact-sheet/social-media/)
- **Small-firm skew**: LinkedIn says that among the 94M+ global SMB members (companies of 1–200), "one of three SMB employees on LinkedIn are Senior Decision-Makers (Director-level or above)", 3x the enterprise rate (May 2021 survey). — [LinkedIn Marketing blog, SMBs](https://www.linkedin.com/business/marketing/blog/smb/every-business-starts-small--how-to-engage-smbs-on-linkedin)
- **LinkedIn employee counts are unreliable at small firms**:
  - The count tallies members who list the organisation, unverified. Former employees linger.
  - Small or similarly named firms attract wrong associations, e.g. "a firm with only 30 real employees had 350 people listed" (anecdote).
  — [Aura, LinkedIn employee count vs real headcount](https://blog.getaura.ai/headcount-data)
  - A vendor blog claims 70–90% accuracy by industry, without a stated method (weak). — [Derrick](https://derrick-app.com/linkedin/company-information/find-employees)
- **Public samples are thin**: a 29,742-page benchmark (Aug 2026) found publicly surfaced people per company barely move with size. "A company with seven associated members surfaces a median of four people publicly." This applies to logged-out and public-index tools. — [PlayerSells benchmark](https://playersells.com/learn/linkedin-company-page-benchmarks-what-29742-pages-reveal)
- **Prior evidence on small firms** (REPORTED in August):
  - About 50% of local-SMB decision-makers have no LinkedIn profile.
  - Apollo matched 61% of 1–9-employee and 81% of 10–49-employee businesses.
  - Titles run 4–9 months stale.
  — [prospecting-research.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/prospecting-research.md)
- **Our measurements**:
  - Capped persona pulls on 150 accounts (2026-10-07): 33 accounts with nobody, about 3 people per account, L3 at 17% and L2 at 11% of accounts. Full depth on Tuesday: 7–18 people per account. (Figures as provided in the assignment brief.)
  - September unfiltered roster: L1 499, L2 154, L4 114 across 48 accounts. Leasing agents and property managers are present when they are on LinkedIn.
  — [people-finder-bakeoff-2026-09-10.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/people-finder-bakeoff-2026-09-10.md)
- **Role taxonomies reach non-executives**: Fresh LinkedIn exposes "Entry Level" and "In Training" seniorities and a "Real Estate" function; atomus has 557 job functions; Sales Navigator exposes `function` and `seniority`. — [Freshdata docs](https://freshdata-9c77cfef.mintlify.app/api-reference/endpoint/big-employee-search); [atomus](https://apify.com/atomus/linkedin-company-employees); [Unipile API reference](https://developer.unipile.com/reference/linkedincontroller_search)

### Inferences
- **Leasing agents and assistants (L1)** are often non-degree roles. Pew's 10% LinkedIn usage among high-school-or-less adults implies a large share of them will never be findable through any LinkedIn-derived source. **Owners and managers (L2–L4)** are the likeliest to be on LinkedIn, but not always linked to the company page.
- **Live is not much fresher for small firms.** The bottleneck is members not updating or linking, not vendor crawl cadence. Paying for live-scrape freshness (e.g. Crustdata live at 2 credits) buys little over a monthly-refreshed dataset for these firms.
- **"Nobody found" usually means a missing link, not missing people.** The 33 empty accounts most likely combine three causes: staff who typed the employer rather than linking the page; a wrong or duplicate company page in Attio; and firms whose staff are not on LinkedIn at all. A free `company-people-stats` or `countOnly` style pre-check could separate "page has 0 associated members" from "filters too narrow".

### Gaps
- No direct statistic was found for the share of US property-management staff (or leasing agents) with LinkedIn profiles linked to their employer's page. Pew's education split is the closest proxy.
- No vendor publishes coverage rates for 11–50-employee companies specifically.

## Q5. What are the API terms and LinkedIn/legal risks of each route in 2026?

### Takeaway
LinkedIn enforces against suppliers, not buyers:
- **Proxycurl**: shut down in July 2025 after being sued.
- **ProAPIs**: permanently enjoined on Sept 16, 2026, with all LinkedIn data deleted and its APIs destroyed.

For us the practical risks are (1) a supplier vanishing overnight, as Proxycurl's customers experienced, and (2) restriction of our own LinkedIn seats if we run Sales Navigator or cookie-based scraping on them. Logged-out public-data routes (Bright Data) have the best legal footing. Account-based routes (Unipile) move the risk onto our own accounts.

### Cited Findings
- **Proxycurl case**:
  - LinkedIn v. Nubela/Proxycurl (N.D. Cal. 3:25-cv-00828) was filed on Jan 24, 2025. It pleaded breach of contract, fraud, CFAA, California's unfair competition law (UCL), Lanham Act dilution and misappropriation.
  - Proxycurl shut down on July 4, 2025, and judgment was entered on July 25, 2025.
  — [gtm-api.com, Proxycurl case](https://gtm-api.com/proxycurl-alternative/); [Nubela shutdown post](https://nubela.co/blog/goodbye-proxycurl/)
  - The settlement reportedly required deletion of LinkedIn-sourced data (secondary, citing StartupHub.ai). — [DataMagnet](https://www.datamagnet.co/post/proxycurl-alternatives-enrichlayer-2026/)
- **ProAPIs case**:
  - LinkedIn v. ProAPIs/Netswift/Rehmat Alam (N.D. Cal. 5:25-cv-08393-PCP) was filed on Oct 2, 2025. It alleged millions of fake accounts and resale "up to $15,000 per month".
  - A Final Judgment on Consent was signed on Sept 16, 2026. It permanently bars access "through impersonation, fake accounts, scraping, crawling, and/or the use of bots", bars reselling, and requires deletion of all LinkedIn data and destruction of the delivery "SDKs and APIs".
  - It is a consent judgment with no merits ruling, binding only the parties.
  — [Recording Law (2026-10-06)](https://www.recordinglaw.com/news/linkedin-proapis-scraping-permanent-injunction/); [Bloomberg Law (2026-09-17)](https://news.bloomberglaw.com/artificial-intelligence/startup-banned-from-using-linkedin-data-in-scraping-lawsuit); [BleepingComputer](https://www.bleepingcomputer.com/news/legal/linkedin-sues-proapis-for-using-1m-fake-accounts-to-scrape-user-data/)
  - LinkedIn's complaint also asked the court to order defendants "to notify all customers that purchased or otherwise acquired access to scraped data". — [LinkedIn v. ProAPIs complaint (PDF)](https://chatgptiseatingtheworld.com/wp-content/uploads/2025/10/LinkedIn-v.-ProAPIs.pdf)
- **hiQ case**: the Ninth Circuit held in 2022 that scraping public pages is not CFAA "unauthorized access". hiQ was nonetheless found in breach of the User Agreement and accepted a $500,000 judgment plus an injunction. — [gblock analysis (2026-09-22)](https://www.gblock.app/articles/linkedin-proapis-scraping-injunction-2026); [Bloomberg Law (2025-10-29)](https://news.bloomberglaw.com/artificial-intelligence/linkedin-battles-online-scrapers-in-perpetual-struggle-over-data)
- **Bright Data case**: logged-out public scraping is the only model with a favourable ruling (Meta v. Bright Data, 2024), per August research. — [prospecting-research.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/prospecting-research.md)
- **Enforcement pace**: commentary notes LinkedIn "removed two scraping operations in five months". The ProAPIs judgment "binds only these defendants". — [Newzino (2026-09-24)](https://newzino.com/story/linkedin-wins-court-order-blocking-mass-scraping-of-user-data-9c72bd)
- **How the routes differ**:
  - Unipile frames account-based APIs (each user's own linked session) as structurally different from "pre-built database" vendors. It admits it "is not a drop-in replacement for looking up any of millions of profiles you have no relationship to". — [Unipile Proxycurl alternative](https://www.unipile.com/proxycurl-alternative/)
  - HarvestAPI runs logged-in "resources" (account pools) for lead search and offers private pools and custom accounts. — [HarvestAPI Search Leads](https://docs.harvestapi.io/linkedin-api-reference/leads/search-leads.md); [HarvestAPI llms.txt](https://docs.harvestapi.io/llms.txt)
- **Supplier terms that matter**:
  - Enrich Layer and NinjaPear have 12-month commitments.
  - Coresignal credits roll over only on Premium and above.
  - Fresh LinkedIn credits do not roll over.
  - Evaboot credits roll over while subscribed.
  — [Enrich Layer pricing](https://enrichlayer.com/pricing); [gtm-api.com](https://gtm-api.com/proxycurl-alternative/); [coresignal.com/pricing](https://coresignal.com/pricing/); [APIMemo](https://apimemo.com/api/fresh-linkedin-profile-data); [Evaboot pricing](https://evaboot.com/pricing)

### Inferences
- **Risk tiers (inference)**:
  - **Lowest**:
    - Bright Data's logged-out public data
    - Coresignal, PDL and Crustdata, which do not disclose their exact collection method. They are database vendors whose supply could still be disrupted.
  - **Medium, supplier risk**: HarvestAPI/Apify, Fresh LinkedIn and Enrich Layer. These are logged-in or opaque-sourcing scrapers. HarvestAPI's lead search returns non-anonymised results, which implies logged-in sessions. Enrich Layer's lineage to Proxycurl is unresolved. Our exposure is mainly sudden loss of the feed, as with Proxycurl in July 2025. Avoid annual prepaid commitments with these.
  - **Medium-high, own-account risk**: Unipile, Evaboot or PhantomBuster on our seats, and any cookie-mode Apify actor. The breach is the automated access itself (UA §8.2), and the account lost would be a sending seat.
- **No sign that LinkedIn sues ordinary customers.** The ProAPIs complaint did seek customer notification, so data bought from a later-enjoined vendor could come with deletion pressure.

### Gaps
- No case was found of LinkedIn suing or contacting end customers of a scraping vendor.
- No public statement was found from HarvestAPI or Apify about how lead search is sourced (own accounts vs pools). Whether either has received LinkedIn legal action is unknown; none was found.
- Crustdata's and Coresignal's exact LinkedIn collection methods (logged-in vs public) are not disclosed in the sources reviewed.

## Q6. Ranked by emailable people per 11–50-employee PM account first, and cost per lead second: what does each viable option yield, and does it stack with Apify or replace it?

### Takeaway
- **Biggest gain is free.** Reconfigure the Apify actor we already pay for: one unfiltered roster per company, with titles classified locally, instead of the four persona pulls. On our own September data for 11–50-employee accounts, that roster showed:
  - an L2-type title (property/community/asset manager) at **72% of accounts, about 3.9 per account**, against the 11% L2 rate yesterday;
  - L3-type titles at 60% of accounts and L4 at 64%;
  - leasing agents (L1) at only 28%.
- **Every other LinkedIn-search route returns the same people.** Unipile Sales Navigator, Evaboot, HarvestAPI lead-search, Enrich Layer and Fresh LinkedIn all read the same "current company" index. They can only make those people cheaper, so they replace the roster rather than add to it.
- **Few routes can add people or emails:**
  - PDL with `required` work email, which charges only for records that carry an email;
  - Evaboot as an extra email rung;
  - possibly name-matched or public-index sources that catch staff who never linked the company page, but they are noisy.
- None of the additive routes has been measured on our accounts.

### Cited Findings
- **Re-analysis of our September roster** (`harvestapi/linkedin-company-employees`, Short, unfiltered, cap 50). Method: title keyword groups on the raw roster output; the four mis-sized large accounts excluded. Measured on 25 genuine 11–50 accounts with a roster run:
  - median **15.5 people per account** (mean 15.9);
  - 4 of 25 accounts that have a company LinkedIn URL returned **0 people** (16%);
  - 1 of 50 hit the cap at small size;
  - about 5% of roster people located offshore (e.g. Philippines virtual assistants).
  — raw data [e4_apify_raw.json](/Users/lukaeric/.superset/projects/gtm-hub/context/research/data/finder-bakeoff-2026-09-10/e4_apify_raw.json), sample [finder_sample.json](/Users/lukaeric/.superset/projects/gtm-hub/context/research/data/finder-bakeoff-2026-09-10/finder_sample.json)
- **Per-account title groups, same 25 small accounts** (L-labels follow this brief's level definitions, applied by keyword):

| Title group (our level) | People per account | Accounts with ≥1 |
|---|---|---|
| L4 owner/president/CEO/founder/principal/partner/broker-owner | 1.6 | 64% |
| L3 VP/director/head/operations/regional/district/portfolio manager | 2.3 | 60% |
| L2 property/community/asset/leasing/general/onsite manager (incl. assistants) | 3.9 | 72% |
| L1 leasing agent/consultant/specialist | 0.4 | 28% |
| Any title containing "leasing" | 0.8 | 36% |

  The most common single title was "property manager": 53 of 413 people. For comparison, the 51–250 band: L2 8.7 per account (74% of accounts), L3 7.8 (89%), L4 3.4 (95%), L1 1.7 (42%). — same raw data as above
- **Our current L pull covers only titles containing "Leasing"**, and no pull targets "Property Manager" or "Community Manager". The data above puts a "leasing" title at only 36% of small accounts, so the L pull cannot exceed that. — [tools/finder/config.py](/Users/lukaeric/.superset/projects/gtm-hub/tools/finder/config.py)
- **Email conversion on Apify-sourced names** (September, all sizes):
  - Learned-convention + verify reached **46%**, but a convention was learnable at only 22 of 44 accounts. The convention came from SuperSearch emails, a source now cancelled.
  - Prospeo found verified emails for **36% of Apify-backed names** on the hard residual (19% overall). By level: L4 11%, L3 20%, L2 23%.
  - Apify's own email mode on genuine 11–50 accounts returned **4 company-domain emails from 119 profiles**.
  - **19% of TAM domains are catch-all.**
  - Net: L2–L4 people with a verified email rose from 65 to 202 across 50 accounts (about 4 per account across sizes), and 33 of 50 accounts got an emailable L3 or L4.
  — [people-finder-bakeoff-2026-09-10.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/people-finder-bakeoff-2026-09-10.md)
- **Roster cost**: $3.50 for 1,449 people on 48 companies, about $0.0024 per person found and about $0.07 per account. The URN-to-slug resolve costs about $0.004 per chosen person. — [people-finder-bakeoff-2026-09-10.md](/Users/lukaeric/.superset/projects/gtm-hub/context/research/people-finder-bakeoff-2026-09-10.md)
- **PDL bills Person Search per record returned.** Passing `work_email` as `required` means "PDL charges only for responses that include it" (secondary, read Oct 1, 2026). — [Cleanlist, PDL pricing 2026](https://www.cleanlist.ai/blog/2026-09-01-people-data-labs-pricing-guide); [PDL Person Search reference](https://docs.peopledatalabs.com/docs/reference-person-search-api)
- **Evaboot** includes a verified email with each exported lead (1 credit). It claims 60–80% email discovery; that is a vendor claim, not small-firm specific. Its Email Finder (name + company) charges 1 credit only when an email is found. — [Evaboot pricing](https://evaboot.com/pricing); [ZoomInfo Evaboot review](https://pipeline.zoominfo.com/sales/evaboot-review)
- **Clado** contact lookup costs 4 credits ($0.04) per email found and nothing on a miss. — [Clado Get Contact Information](https://docs.clado.ai/api-reference/endpoint/get-contact-information)
- **Crustdata** contact enrich is Enterprise-only (403 on self-serve keys). **Coresignal** Contact Enrichment is "On demand" on the free tier and absent on Mini/Starter. — [Crustdata Pricing](https://docs.crustdata.com/general/pricing); [LeadOcean](https://leadocean.io/blog/crustdata-pricing); [coresignal.com/pricing](https://coresignal.com/pricing/)
- **Public-index tools** surface only a few people per company: a median of about 4 publicly for a 7-member company. A public-page actor measured 1–7 people per company regardless of size. — [PlayerSells benchmark](https://playersells.com/learn/linkedin-company-page-benchmarks-what-29742-pages-reveal); [viralanalyzer actor](https://apify.com/viralanalyzer/linkedin-company-employees-scraper-pro)

### Inferences
**Per-option estimate for an 11–50-employee PM account.** These are estimates from the evidence above, not new measurements. "Emailable" assumes our finder chain (convention + verify + Prospeo) applied to the names found.

| Rank | Option | Stack or replace | People found per 11–50 acct (by level) | Emailable people per acct (est.) | Cost per person found | Cost per emailable person (est.) | Confidence |
|---|---|---|---|---|---|---|---|
| 1 | **Apify `harvestapi/linkedin-company-employees`, one unfiltered Short roster per company, local title classification** | **Replaces** the 4 persona pulls (same actor) | ~16 total; L4 1.6, L3 ~2.3, L2 3.9, L1 0.4. ~16% of accounts return 0 | ~2–3.5 L2–L4 (6–8 candidates × 35–46% email resolve); L1 ~0.1–0.2 | ~$0.0024 (measured) | ~$0.03–0.06 + finder cost (Prospeo credit per hit) | Medium-high: people counts measured; email rate measured on mixed sizes |
| 2 | **PDL Person Search by company domain + title levels, `required: work_email`** | **Stacks** (matches on profile company name and website strings, so may catch staff who never linked the page; returns emails) | Unknown at 11–50 PM; LinkedIn-derived databases historically matched ~81% of 10–49-employee businesses (August, Apollo benchmark), titles 4–9 months stale | Records returned = emailable by construction; count unknown | n/a (billed only with email) | $0.224–0.28 | Low: untested; a 50-account test costs ≤ ~$56 at 200 records |
| 3 | **Evaboot** on a dedicated Sales Navigator seat (Sales Navigator search by company list + titles) or as Email Finder only | **Replaces** the roster step (same index) and/or **stacks** as an email rung after convention + Prospeo | Same people as #1 for the titles searched | Could raise email resolve if its 60–80% claim holds at small firms; unmeasured | ~$0.033 incl. email attempt | ~$0.04–0.06 if 60–80% holds; finder-only $0.033 per found | Low: vendor claim; needs seat ($99–120/mo) and puts that seat at risk |
| 4 | **Batched title search**: HarvestAPI `lead-search` or Apify `linkedin-profile-search`, 50 companies per query, broad title list (Property/Community/Asset/Leasing/Operations/Regional/Owner/President/Broker) | **Replaces** #1 once the useful titles are known | Subset of #1: ~6–8 titled people per account | Same rate as #1 on those people | ~$0.004 | ~$0.01–0.03 per account in search cost | Medium: same index; per-page price is a reseller observation |
| 5 | **Unipile Sales Navigator search** on connected seats | **Replaces** (same index) | ≈ #1 for titles searched; returns public slugs (saves ~$0.016/acct resolve) | Same as #1 | $0 marginal | Finder cost only | Medium on yield, but risk lands on our sending seats |
| 6 | **Coresignal multi-source**: free search by company + title, collect matches | **Maybe stacks** (multi-source, string-matched employer; unverified) | Unknown | Via our finder only (no email on Mini–Starter) | $0.03 (Premium) – $0.29 (Pro) | — | Low |
| 7 | **Public-index actors** (`memo23` $4/1K, `t0b0t` $6/1K, `generous_fog` $2/1K) | **Maybe stacks** for staff who name the employer in their headline but never linked the page | Thin: ~4–6 publicly surfaced per company | Low | $0.002–0.006 | — | Low |
| 8 | **Clado** (companies filter by name) | **Maybe stacks**, but name collisions (Exa analogue: 22% cross-confirmed, 13% email verify) | Unknown | Low per the Exa analogue | $0.01 | +$0.04 per email found | Low |
| — | Enrich Layer, Fresh LinkedIn, Bright Data dataset, Crustdata | **Replace** (same LinkedIn substrate); no emailable-yield advantage; Enrich Layer and PDL-level prices are higher | ≈ #1 at best | Same as #1 | Enrich Layer ~$0.06–0.10; Fresh LinkedIn ~$0.005–0.008; Bright Data ~$0.0025; Crustdata unknown | — | — |

- **The L1 ceiling is set by LinkedIn itself.** Leasing agents showed up at only 28% of small accounts even unfiltered, consistent with Pew's 10% LinkedIn use among high-school-or-less adults. No LinkedIn-derived option will reliably deliver L1. Expect L1 to come mostly from non-LinkedIn sources, which are outside this note's scope.
- **The about 16% of small accounts with zero LinkedIn people** cannot be fixed by any option in this note except possibly the string-matched databases (#2, #6, #8), which should be tested on exactly those accounts first.
- **Ranking logic.**
  - On emailable yield, #1 dominates: it is measured and it fixes the missing L2/L3 titles.
  - #2 and #3 are the only routes that plausibly add emailable people beyond #1, by adding records or raising email conversion.
  - #4 and #5 are cost plays on the same people.
  - #6–#8 are speculative add-ons for the residual.

### Gaps
- **Email conversion on small accounts only is unmeasured.** The 46% convention figure and Prospeo's 36% are mixed-size, and the convention step depended on SuperSearch emails, which are now cancelled.
- **The level labels here are keyword groups,** not our production classifier. "Regional/district manager" is counted as L3 and may overlap L2.
- **The yield estimates rest on 25 small accounts from September 2026.** They need confirmation on a fresh 50-account small-firm sample, ideally the 33 empty accounts from 2026-10-07 plus 17 controls.
