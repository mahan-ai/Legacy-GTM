# B2B contact databases and people-search APIs: company domain to named people plus work email, for small US residential PM firms (researched 2026-10-08)

Scope: vendors whose API takes a company domain (or company LinkedIn URL) plus title or seniority filters and returns named people with titles, LinkedIn URLs and work emails. Compared on 2026 price, API access terms, rate limits, and evidence of coverage at 11–50-employee firms. This extends the local files `prospecting-research.md` (Aug), `people-finder-bakeoff-2026-09-10.md`, `contact-data-vendors-discovery-2026-09-11.md`, `super-waterfall-payg-2026-09-11.md`, `paid-api-entry-tiers-2026-09-11.md`, `free-tier-api-access-2026-09-11.md` and `email-finder-quality-evidence-2026-09-11.md`, and does not repeat them.

Volume assumed in all arithmetic: about 5,000 accounts a month (250 a day over 20 working days). Search returns about 6 people per account, so about 30,000 person rows. Email lookups run on 4 people per account, so 20,000 lookups. Where a vendor charges only for found emails, I assume a 50% find rate (10,000 found). The 50% figure is a placeholder for cost illustration only and has not been measured.

---

## 1. Which vendors offer domain-to-people search (with email) via API in 2026, and which allow title or seniority filters?

### Takeaway
At least 15 vendors expose domain or company-scoped people search through an API with title or seniority filters. The ones that are self-serve, publicly priced and API-enabled on cheap or free tiers are Apollo, Prospeo, AI Ark, LeadMagic, Explorium, Hunter, Snov.io, Seamless.AI, BlitzAPI and LeadOcean. API access at RocketReach, ContactOut, Cognism, UpLead, Kaspr, Wiza and Amplemarket is sales-gated, seat-bundled or has no public price. Kaspr and Datagma take a LinkedIn URL or a name, not a domain, so they are finders rather than domain search tools.

### Cited Findings

**Vendor-by-vendor: endpoint, filters, access terms (vendor's own page quoted where possible)**

- **Apollo**
  - `POST /mixed_people/api_search` is "0 credits" and "doesn't return email addresses or phone numbers". It has a display limit of 50,000 records, 100 per page. It filters on `person_titles[]` (with `include_similar_titles`) used "in combination with the `person_seniorities[]` parameter". Free account access "Requires an Apollo account registered with a work email address." — [Apollo People API Search docs](https://docs.apollo.io/reference/people-api-search)
  - Email comes from People Enrichment: "1-9 credits per person, charged only if credit-consuming data is found: 1 credit for demographics/email; +8 credits if mobile phone is returned". Bulk enrichment handles up to 10 per request. — [Apollo API pricing](https://docs.apollo.io/docs/api-pricing)
  - The enrichment docs say "Apollo doesn't charge a demographic credit when `match_confidence` is `none`". A matched person can therefore cost 1 credit even with no email. — [Apollo People Enrichment](https://docs.apollo.io/reference/people-enrichment)
  - **API-access conflict on Apollo's own properties.**
    - The knowledge base says "API access is available on all Apollo plans. API call limits per minute, hour, and day vary by plan." — [Apollo KB: Use Apollo API](https://knowledge.apollo.io/hc/en-us/articles/4416173158541-Use-Apollo-API)
    - The pricing-page FAQ says "For more advanced or custom integrations, API access is available on Custom plans." — [apollo.io/pricing](https://www.apollo.io/pricing)
    - Third parties report that the plan cards list API from Free upward and flag the same contradiction. — [FullEnrich on Apollo pricing, 2026-03](https://fullenrich.com/content/apollo-pricing); [MarketIntelligenceTools, 2026-10-04](https://marketintelligencetools.com/reports/apollo-io-pricing/)
    - An apis.io listing claims Free and Basic have no API. It contradicts Apollo's KB and should be treated as unreliable. — [apis.io](https://apis.io/plans/apollo-enrich/apollo-enrich-plans-pricing/)
- **Prospeo**
  - `/search-person` takes 20+ filters, including `person_seniority`, plus API-only `company.websites` and `company.names` filters "to pre-filter on a list of companies". It returns no email; reveal goes through `/enrich-person`. Pricing: "1 credit is spent per search request that returns at least one person", 25 results per page, 25,000 results max, and repeat pages are free for 30 days. — [Prospeo Search Person API](https://prospeo.io/api-docs/search-person)
  - Plan table row "API Access: Free = Limited, Starter/Growth/Pro = ✓". — [Prospeo help: Plans and Pricing Overview](https://help.prospeo.io/en/article/plans-and-pricing-overview-cdloq9/)
- **AI Ark**
  - `POST /v1/people` costs "0.5 credits per returned result" and returns no emails. Filters include company "Name or Domain, Domain, LinkedIn", seniority, department and function, and current title. `POST /v1/people/preview` costs a flat 1 credit per page of 25–100 masked results. Find Emails by Track ID costs "1 credit per found email, 0 if not found", BounceBan-verified. — [AI Ark People Search docs](https://docs.ai-ark.com/reference/people-search-1); [AI Ark Quickstart](https://docs.ai-ark.com/docs/get-started)
  - On access, AI Ark's FAQ says: "Every plan includes full access to … the complete API, no features locked behind higher tiers", and "Free account: 100 credits/month … API access: API key available immediately in your settings". — [AI Ark FAQ](https://ai-ark.com/faq)
- **LeadMagic**
  - Employee Finder costs "0.05 credits per employee returned … 20 employees = 1 credit … FREE if no employees found", with the advice to "Filter by role client-side". Role Finder costs "2 credits per person found", "Returns the first matching person". — [LeadMagic Employee Finder](https://leadmagic.io/docs/api-reference/employee-finder); [LeadMagic Role Finder](https://leadmagic.io/docs/api-reference/role-finder)
- **Explorium (AgentSource)**
  - `fetch_prospects` filters by `business_id`, `job_level` (owner, c-suite, director, manager, non-managerial…), `job_department` (including "real estate"), `job_title`, `company_size` and more. — [Explorium fetch_prospects](https://developers.explorium.ai/reference/prospects/fetch_prospects)
  - `fetch-prospects` costs "1 credit per returned result". — [Explorium MCP docs](https://developers.explorium.ai/mcp-docs/agentsource-mcp)
  - Email via contacts enrichment costs "Email Only (2 credits)". — [Explorium contact details](https://developers.explorium.ai/reference/prospects/enrichments/contacts_information)
- **Hunter**
  - Domain Search costs "1 credit per 1 to 10 email addresses returned per domain". Multi-Domain Search is free to search, with reveal at 1 credit per personal email, and takes a `department` filter (example `department=executive`). — [Hunter API help](https://help.hunter.io/en/articles/1970956-domain-search)
  - Free plan includes "API access – connect Hunter to your workflows" with 50 credits a month. — [Hunter Free Plan help, 2026-08-14](https://help.hunter.io/en/articles/11060999-what-s-included-in-hunter-s-free-plan)
- **Snov.io**
  - Domain Search API returns "company info, emails and prospect profiles" and costs "1 credit for every prospect profile with an email". "The API rate is limited to 60 requests per minute." "If you're on a free plan, you can request test access by booking a personal demo." — [Snov.io API](https://snov.io/api)
  - The Starter plan feature list includes "API & Webhooks". — [Snov.io pricing](https://snov.io/pricing)
- **Seamless.AI**
  - "its public API is now included on every Seamless plan. Free accounts included … Free-tier users receive an API key on signup". — [Seamless press release, 2026-05-11](https://webflow.seamless.ai/news/releases/seamless-api-rollout)
  - Search costs "1 credit for every 10 results returned"; research (enrich) costs "1 credit per record submitted". Default rate limit is "60 requests per minute per endpoint". — [Seamless docs: rate limits and credits](https://docs.seamless.ai/rate-limits-and-credits)
- **Lusha**
  - Credits per the pricing page: "Reveal verified email address – 1 credit • Reveal a phone number – 5 credits". — [lusha.com/pricing](https://www.lusha.com/pricing/)
  - On API access, third parties say API starts at Pro and Premium is "API Advanced". — [SaaS Blue Book, 2026-07](https://www.saasbluebook.com/tools/lusha/); [Salesgear, 2026-07](https://www.salesgear.io/blog/lusha-pricing/)
  - This contradicts a Lusha docs line quoted in the 2026-09-11 local audit: "Every user gets their own API key by default, on every plan including Free".
  - A third party reading Lusha's docs reports "1 Credit minimum per API request" even when nothing is returned. — [RevenueFlow, 2026-08](https://www.revenueflow.com/blog/lusha-price)
- **RocketReach**
  - Lookup and search API exists. — [RocketReach API](https://rocketreach.co/api)
  - The knowledge base says "API — search call: None — /Search Endpoint — Searching does not use credits". — [RocketReach KB credits](https://knowledgebase.rocketreach.co/hc/en-us/articles/23024457785243-What-are-RocketReach-Credits)
  - A third party instead quotes the universal-credits docs as "1 credit per page of results (up to 100)", 2 credits per professional email and 6 per phone. Billing likely differs by plan type, so this is unresolved. — [RevenueFlow, 2026-06](https://www.revenueflow.com/blog/rocketreach-search)
  - No public dollar price per API credit. — [LeadOcean on RocketReach, 2026-09](https://leadocean.io/blog/rocketreach-alternatives)
- **ContactOut**
  - API is only on the custom Team/API plan; the "Free app plan (5/5/5 per day) does not include API access". People Search is capped at 60 requests a minute. — [APIbenchmarks](https://apibenchmarks.com/enrichment/contactout)
  - The pricing page lists Team/API as "Contact Us" and the API docs say to book a meeting for a key. — [LeadOcean, 2026-09](https://leadocean.io/blog/contactout-api-alternatives)
- **Cognism**
  - Both Standard and Pro list "MCP & API access", with 5 seats included and "1 credit = 1 revealed contact". Price is quote-only. — [cognism.com/pricing](https://www.cognism.com/pricing); [MarketIntelligenceTools, 2026-08](https://marketintelligencetools.com/reports/cognism-pricing/)
  - ColdIQ says API sits in a separately quoted Data-as-a-Service product. — [ColdIQ, 2026-07](https://coldiq.com/blog/cognism-pricing)
- **UpLead**: "Full API Access" appears only on Professional, "Annual Billing Only, Let's talk". — [uplead.com/pricing](https://www.uplead.com/pricing/)
- **Kaspr**
  - API is LinkedIn-ID input: "retrieve information about individuals … by searching for them using their LinkedIn ID". "Basic API access is available from our Starter plan onwards". — [kaspr.io/api](https://www.kaspr.io/api)
  - The pricing page row instead reads "API access - upon request". — [kaspr.io/pricing](https://www.kaspr.io/pricing)
  - Not a domain-to-people tool.
- **Amplemarket**
  - `/people/search` takes `company_domains`, `company_linkedin_urls`, `person_titles` and `person_seniorities`, at 300 requests a minute. — [Amplemarket Search people](https://docs.amplemarket.com/api-reference/searcher/search-people); [Amplemarket API intro](https://docs.amplemarket.com/api-reference/introduction)
  - "API access is included with your Amplemarket subscription at no additional cost." — [Amplemarket REST API page](https://www.amplemarket.com/integrations/rest-api)
- **LeadIQ**
  - GraphQL API plus MCP. `FindPeople` costs "0.1 UC per result"; a work email costs "1 UC per person" on the MCP rate sheet. "The direct GraphQL API is billed on its own ratesheet." — [LeadIQ developer reference](https://developer.leadiq.com/)
- **Wiza**
  - "To enable API access on your account, reach out to our customer support team". — [Wiza help](https://help.wiza.co/en/articles/8392662-wiza-s-api-everything-you-need-to-know)
  - Third party summary of Wiza docs: API prospect search returns 30 results at most per call; API credits cost $0.025 and an email costs 2 credits. — [LeadOcean on Wiza pricing, 2026-09](https://leadocean.io/blog/wiza-pricing)
- **People Data Labs**
  - "Person Search charges per record retrieved". The free tier's "emails, phone, & address data is obfuscated". — [PDL person pricing](https://www.peopledatalabs.com/pricing/person); [PDL Person Search reference](https://docs.peopledatalabs.com/docs/reference-person-search-api)
- **Bytemine**: `POST /v1/contacts/search` "Filter by title, seniority, department, location". Free tier is "500 credits/mo for 12 months", and the pricing page returned a 404. — [Bytemine developer suite](https://www.bytemine.ai/developer-suite)
- **Datagma**: "All plans include 10 seats, API access … CatchALL emails free", and the Free column lists "API access". It is an email/phone finder; I found no domain-to-roster endpoint on its pricing page. — [datagma.com/pricing](https://datagma.com/pricing)
- **Discovered (not on the brief's list)**
  - **BlitzAPI**: Employee Finder by `company_linkedin_url` with `job_level` and `job_function` filters, max 50 per page. "Search endpoints require a Company LinkedIn URL as input (not a domain)", but a domain-to-LinkedIn endpoint exists. Pricing is a flat $399, $499 (adds email) or $599 a month, unlimited under a fair-use policy. — [BlitzAPI Employee Finder](https://docs.blitz-api.ai/guide/concepts/employee-finder); [BlitzAPI unlimited pricing](https://docs.blitz-api.ai/guide/concepts/pricing-unlimited); [BlitzAPI appendix](https://docs.blitz-api.ai/guide/reference/appendix)
  - **LeadOcean**: `POST /v1/people/search` with `domain`, `jobLevel` (C-Team, VP, Director, Manager, Staff), `jobFunction` and `title`. Counting is free with `count=true`. A search costs "1 record per person returned". Free tier is 1,000 records one-off; Agency is $497 a month flat. — [LeadOcean find people at a company](https://leadocean.io/lead-sources/find-people-at-a-company)
  - **Openmart**: built for local businesses. `POST /api/v1/task/batch/find_people` takes `domain`, a free-text `title` and `max_k` of 1–8 contacts per company, and returns name, title, LinkedIn URL, verified email and phone. The docs warn that matching is at domain level and may return an organisation-level owner. — [Openmart find decision makers](https://app.openmart.com/api-docs/find-decision-makers); [Openmart search-to-owner-contacts](https://app.openmart.com/api-docs/search-to-owner-contacts)

#### What changed since the September 2026 research
- **Instantly SuperSearch** (about 3.3 verified seniors per covered account, 64% coverage, per local `people-finder-bakeoff-2026-09-10.md`) is no longer available to us (assignment background).
- **Apollo API access**
  - In the September local audit, Apollo was "explicit no" on free and "Custom only" for API.
  - Apollo's KB now says "API access is available on all Apollo plans". People API Search is "0 credits" and reachable by free accounts with a work email. The pricing-page FAQ still says Custom. — [Apollo KB](https://knowledge.apollo.io/hc/en-us/articles/4416173158541-Use-Apollo-API); [Apollo People API Search](https://docs.apollo.io/reference/people-api-search)
- **Seamless.AI**: API opened to every plan including Free on 2026-05-11. Universal Credits have been the only credit type for new accounts since 2026-04-01. Neither was in the September docs. — [Seamless release](https://webflow.seamless.ai/news/releases/seamless-api-rollout); [Seamless credit types](https://webflow.seamless.ai/customers/education/articles/seamless-ai-credit-and-license-types)
- **Explorium repriced and relaunched**
  - In September the Starter pack was $99.99 for 2,500 credits at $0.04 each (local `contact-data-vendors-discovery-2026-09-11.md`).
  - The current page (modified 2026-09-03) lists Lite $29.99 for 500 credits ($0.06), Starter $149.99 for 5,000 ($0.03), Growth $749.99 for 30,000 ($0.025) and Scale $7,499.99 for 500,000 ($0.015). Packs are valid 12 months, do not renew and are non-refundable. — [explorium.ai/pricing](https://www.explorium.ai/pricing/)
  - AgentSource v2 adds async jobs of up to 10,000 records and a contact waterfall. Emails cost 2 credits either way; external phones cost 15. — [Explorium AgentSource v2](https://www.explorium.ai/blog/product-updates/agentsource-v2-launch/)
- **AI Ark** (not covered in September): usage plan at $49 a month for 5,000 credits, API on every plan including free, and a published API credit sheet. — [ai-ark.com/pricing](https://ai-ark.com/pricing)
- **Prospeo**: reported to have "just rebuilt their entire database" and to have asked partners to test it. — [Noah Gill, LinkedIn, 2026-08-20](https://www.linkedin.com/posts/noah-gill-76296125b_ran-a-fun-test-and-saw-apollo-found-more-activity-7496150892514172928-bZFU)
  - Prospeo also sponsored a published 600-lead benchmark (Aug 2026). — [Growth Cab, 2026-09-07](https://www.growthcab.com/lead-generation-database-companies)
  - List prices are unchanged at $49, $99 and $249 a month. — [Supered, 2026-10-02](https://www.supered.io/blog/prospeo-pricing/)
- **New flat-rate, unlimited API vendors**: BlitzAPI at $399–599 a month and LeadOcean at $497 a month. Neither was in the September research.
- **Cognism** repackaged as Standard/Pro, with "MCP & API access" listed on both. — [cognism.com/pricing](https://www.cognism.com/pricing)

### Inferences
- Five vendors can replace SuperSearch's free count-and-preview step: Apollo People API Search (0 credits), AI Ark People Preview (1 credit per page), LeadOcean `count=true` (free), Prospeo search (1 credit per page of 25, with repeat pages free for 30 days) and Hunter Multi-Domain Search (free search, paid reveal). Each can size an account before any email spend.
- Kaspr, Wiza, ContactOut and Datagma are LinkedIn-URL or name finders, or sales-gated. None replaces the domain-to-roster step; at most they could be email rungs behind it.
- Apollo, Prospeo, AI Ark, Explorium, Amplemarket, LeadIQ, BlitzAPI and LeadOcean all draw from LinkedIn-derived graphs, so they share the structural blind spot documented in `prospecting-research.md`. Hunter and Snov index emails found on the public web plus patterns. Openmart indexes local-business directories. That makes Hunter, Snov and Openmart the structurally different sources.

### Gaps
- I could not see Apollo's company-domain filter parameter in the captured excerpt of the People API Search reference. Only `person_titles[]`, `include_similar_titles`, `person_seniorities[]` and `q_keywords` were visible.
- Whether Hunter's single-domain Domain Search accepts seniority or department filters: only Multi-Domain Search's `department` example was captured.
- Whether Snov's Domain Search can filter prospects by position.
- Whether Openmart's API is included on the $149 Starter plan. The pricing FAQ treats "Database" and "API" as distinct without saying which plans include the API.
- Explorium credit cost for `match-business`, the domain-to-business_id step. Not found.
- Datagma: no domain-to-roster endpoint found.

---

## 2. Price per person returned and per verified email at our volume; cheapest plan with API (quoted); rate limits

### Takeaway
At about 5,000 accounts and about 20,000 email lookups a month, four options land around $0.02–0.05 per account at list price: Apollo (free search, about $0.02 per email credit), Prospeo Pro, AI Ark and LeadMagic. Hunter and Snov are similar per account but return only web-found emails. The flat-rate options, BlitzAPI and LeadOcean, are about $0.10 per account. Explorium, Lusha and Openmart are about $0.18–0.35 per account. PDL runs about $1.50. RocketReach, ContactOut, Cognism, UpLead, Amplemarket and Wiza are quote-based, gated, or both. For comparison, today's stack is Apify at $0.03–0.15 per account plus Findymail at $249 a month. Measured, that is about $0.06 marginal and about $0.14 all-in per emailable person, at 1.07 emailable per account. Per Luka's priority, options are ranked first by emailable people per account; see the ranking table in Q3 Inferences.

### Cited Findings

**Cheapest plan with API, as stated by the vendor or a quoted plan table**

| Vendor | Cheapest plan that includes API (quote) | Price | Credits | Source |
|---|---|---|---|---|
| Apollo | KB: "available on all Apollo plans" (FAQ conflict: "Custom plans") | Free; Basic $49/seat/mo annual with 30,000 credits/yr upfront (per ZoomInfo's own blog, a competitor); monthly Basic $59 (apis.io) or $65 (Cleanlist), conflicting | 1 credit/email | [Apollo KB](https://knowledge.apollo.io/hc/en-us/articles/4416173158541-Use-Apollo-API); [ZoomInfo Pipeline review](https://pipeline.zoominfo.com/sales/apollo-api-review); [Cleanlist, 2026-03](https://www.cleanlist.ai/blog/2026-03-07-apollo-vs-zoominfo) |
| Prospeo | "API Access: Limited" on Free; ✓ from Starter | Starter $49/mo or $37/mo yearly; Growth $99 or $74; Pro $249 or $187 (per user) | 2,000 / 5,000 / 15,000 per month; add-on $10 per 1,000 | [Prospeo help](https://help.prospeo.io/en/article/plans-and-pricing-overview-cdloq9/); [Supered, 2026-10-02](https://www.supered.io/blog/prospeo-pricing/) |
| AI Ark | "Every plan includes … the complete API"; Free "API key available immediately" | Free (100 credits/mo); usage plan $49/mo for 5,000; "above 30K credits … $2 to $4 per 1,000 credits" | People Search 0.5/result; email 1/found | [AI Ark FAQ](https://ai-ark.com/faq); [ai-ark.com/pricing](https://ai-ark.com/pricing) |
| LeadMagic | Essential: "API, lm-tui & MCP Server Access" (Sept audit) | Essential $99 / 5,000; Growth $249 / 20,000; Professional $499 / 50,000; Ultimate $849 / 100,000 | Employee Finder 0.05/employee; Role Finder 2/found; email 1/valid | [LeadMagic credits](https://leadmagic.io/docs/v1/credits) |
| Explorium | All packages; free trial API key | Lite $29.99/500; Starter $149.99/5k; Growth $749.99/30k; Scale $7,499.99/500k | prospect 1/result; email 2 | [explorium.ai/pricing](https://www.explorium.ai/pricing/) |
| Hunter | Free plan "API access" | Starter $49/mo ($34 annual), 2,000; Growth $149 ($104), 10,000; Scale $299 ($209), 25,000 | Domain Search 1 credit per 1–10 emails | [hunter.io/pricing](https://hunter.io/pricing); [Hunter help](https://help.hunter.io/en/articles/11060999-what-s-included-in-hunter-s-free-plan) |
| Snov.io | Starter list: "API & Webhooks"; free plan by demo only | Starter $39/mo | 1 credit per prospect with email | [snov.io/pricing](https://snov.io/pricing); [snov.io/api](https://snov.io/api) |
| Seamless.AI | "included on every Seamless plan. Free accounts included" | Free 50 credits; Pro "Annual Credit Packages", price not public; Pro license 10,000 Universal Credits/month | search 1 per 10 results; research 1/contact | [Seamless release](https://webflow.seamless.ai/news/releases/seamless-api-rollout); [Seamless credit types](https://webflow.seamless.ai/customers/education/articles/seamless-ai-credit-and-license-types) |
| Lusha | Pro per third parties (docs conflict, see Q1) | Pro $69.90/mo monthly or $52.45 annual, 600 credits; Premium $399.90 or $299.95, 3,400; Scale custom (Vendr median $15,800/yr) | email 1, phone 5 | [lusha.com/pricing](https://www.lusha.com/pricing/) JSON offers; [Salesgear](https://www.salesgear.io/blog/lusha-pricing/) |
| Datagma | Free column lists "API access" | Free (90 emails/mo); Regular $49 (3,000 emails); $99 (7,500); Expert $249 (22,500) | pay on found | [datagma.com/pricing](https://datagma.com/pricing) |
| BlitzAPI | Any paid plan; 1,000 free trial records | $399 leads / $499 +email / $599 +phone, flat | unlimited (fair use) | [BlitzAPI pricing](https://docs.blitz-api.ai/guide/concepts/pricing-unlimited) |
| LeadOcean | Free 1,000 records; Agency | $497/mo flat | 1 record per person (free tier) | [LeadOcean](https://leadocean.io/lead-sources/find-people-at-a-company) |
| Openmart | API exists; plan gating not stated | Starter $149/mo ($105 annual); Pro price not captured | names/titles free; employee or owner email 3 credits; phone 8 | [openmart.com/pricing](https://www.openmart.com/pricing) |
| PDL | Pro self-serve | $98/mo for 350 records ($0.28); annual $0.224; tiers down to $0.20 | 1 credit/record | [PDL support: pricing & credits](https://support.peopledatalabs.com/hc/en-us/articles/25794271805211-Pricing-credits) |
| Kaspr | "Basic API access … from our Starter plan" vs "API access - upon request" | Starter $49/mo; Business $79–99/mo | per data point plus 1 export credit | [kaspr.io/api](https://www.kaspr.io/api); [kaspr.io/pricing](https://www.kaspr.io/pricing) |
| Wiza | Support must enable; API credits sold separately | $0.025/API credit, minimum 2,000 ($50) | email 2 credits ($0.05) | [Wiza help](https://help.wiza.co/en/articles/8392662-wiza-s-api-everything-you-need-to-know); [LeadOcean on Wiza](https://leadocean.io/blog/wiza-pricing) |
| LeadIQ | API exists; plan not stated; free tier can connect MCP | Pro $200/mo (third party) | FindPeople 0.1 UC; email 1 UC (MCP sheet) | [LeadIQ dev](https://developer.leadiq.com/); [TechYorker](https://techyorker.com/compare/demandbase-vs-leadiq-vs-kaspr-vs-wiza/) |
| Amplemarket | "included with your Amplemarket subscription" | $600/mo (page dated 2025-01, possibly stale) | credits per endpoint, not captured | [Amplemarket REST API](https://www.amplemarket.com/integrations/rest-api); [amplemarket.com/pricing](https://www.amplemarket.com/pricing) |
| UpLead | Professional only, annual, "Let's talk" | not public; Essentials $99 for 170 credits (≈ $0.58/contact, no API) | 1 credit/contact | [uplead.com/pricing](https://www.uplead.com/pricing/) |
| RocketReach | API rate limits listed per plan; no public $/credit | AeroLeads estimates Pro ~$250/mo and Ultimate ~$900/mo, unsourced | search 0 or 1 per page (conflict); email 2 | [RocketReach pricing](https://rocketreach.co/pricing); [AeroLeads, 2026-03](https://aeroleads.com/blog/rocketreach-api-pricing-2026-updated-rates-plan-comparisons/) |
| ContactOut | Team/API custom only | third party: "typically $2k-$4k/yr" | not public | [agentreadyapis](https://agentreadyapis.com/api/contactout/) |
| Cognism | Standard and Pro list "MCP & API access" | quote; buyer reports ~$15k–25k+/yr; 5-seat Standard ~$22,500 | 1 credit/contact | [ColdIQ](https://coldiq.com/blog/cognism-pricing) |

**Rate limits relevant to 250 accounts a day**
- **Prospeo**: search is 1/s, 30/min and 1,000/day on Starter, rising to 5/s, 180/min and 250,000/day on Pro. Enrich is 2,000/day on Starter, 5,000 on Growth and 500,000 on Pro. Free is 50/day. — [Prospeo API rate limits](https://help.prospeo.io/en/article/api-rate-limits-19vqf50/)
- **Apollo**: Free is 50/min, 200/hr and 600/day on general endpoints, per FullEnrich's reading of Apollo's rate-limit docs. Paid plans are higher. — [FullEnrich](https://fullenrich.com/content/apollo-pricing)
- **AI Ark**: 5 requests a second per key; up to 500 async jobs in flight. — [AI Ark Quickstart](https://docs.ai-ark.com/docs/get-started)
- **Seamless**: 60/min per endpoint. — [Seamless docs](https://docs.seamless.ai/rate-limits-and-credits)
- **Snov**: 60/min. — [Snov API](https://snov.io/api)
- **RocketReach**: Essentials allows 500 person searches a day; Ultimate allows 1,000 a day and 3,000 lookups a day. There is a global cap of 10 requests a second. — [RevenueFlow](https://www.revenueflow.com/blog/rocketreach-search)
- **ContactOut**: People Search 60/min. — [APIbenchmarks](https://apibenchmarks.com/enrichment/contactout)
- **Amplemarket**: people/search 300/min. — [Amplemarket API](https://docs.amplemarket.com/api-reference/introduction)

**Billing rules that change the cost**
- Pay-only-on-found, misses free: Prospeo enrich ("No result found: 0"), AI Ark Find Emails, LeadMagic finders, Datagma, Hunter Email Finder, Openmart (names and titles free). — [Prospeo credits](https://help.prospeo.io/en/article/how-prospeo-credits-work-yso5gk/); [AI Ark](https://docs.ai-ark.com/docs/ai-agents); [LeadMagic credit system](https://leadmagic.io/help/managing-credits/credit-system); [datagma.com/pricing](https://datagma.com/pricing); [openmart.com/pricing](https://www.openmart.com/pricing)
- Charged even on misses or per call:
  - Lusha has a 1-credit minimum per API request. — [RevenueFlow](https://www.revenueflow.com/blog/lusha-price)
  - AI Ark's bulk Export charges 0.5 per exported person whether or not an email is found. — [AI Ark](https://docs.ai-ark.com/docs/ai-agents)
  - Apollo's demographic credit is charged on a match without email. — [Apollo People Enrichment](https://docs.apollo.io/reference/people-enrichment)
- Credit expiry:
  - Apollo: "Unused credits expire at the end of each billing cycle", including add-ons, and "Add-on credits … renew automatically each billing cycle". — [apollo.io/pricing](https://www.apollo.io/pricing)
  - Prospeo: monthly credits do not roll over. — [Prospeo credits](https://help.prospeo.io/en/article/how-prospeo-credits-work-yso5gk/)
  - LeadMagic and Lusha (monthly) roll over up to 2×. — [LeadMagic](https://leadmagic.io/help/managing-credits/credit-system); [lusha.com/pricing](https://www.lusha.com/pricing/)
  - Explorium packs last 12 months and do not auto-renew. — [explorium.ai/pricing](https://www.explorium.ai/pricing/)

### Inferences
Cost at our volume is arithmetic from the list prices above, using the assumptions in the header: 30,000 person rows, 20,000 email lookups and an assumed 50% find rate where only finds are billed. Hit rates are not measured on our list.

| Vendor | Search cost | Email cost | ≈ Monthly | ≈ Per account |
|---|---|---|---|---|
| Apollo (annual seats, ~$0.02/credit) | $0 | ~20,000 credits (charged per match) | ~$400 in credit-equivalents; one Basic seat's 30,000/yr covers only ~1.5 months | ~$0.08 |
| Prospeo Pro $249 | 1,200 credits batched by `company.websites`, up to 5,000 per-account | 10,000 found | 11k–15k credits, fits Pro | ~$0.05 |
| AI Ark | 15,000 credits (0.5 × 30,000) | 10,000 found | 25,000 credits: ~$245 at $49/5k, or ~$60–120 at the >30k rate | ~$0.02–0.05 |
| LeadMagic Growth $249 | ~5,000 (Employee Finder at ~20 people per account × 0.05) | 10,000 found | ~15,000 credits | ~$0.05 |
| Hunter Growth $149 ($104 annual) | Domain Search ~5k–10k credits; emails included in results | n/a | $104–149 | ~$0.02–0.03 |
| BlitzAPI / LeadOcean | flat | flat | $497–499 | ~$0.10 |
| Openmart | names free | 10,000 found × 3 credits at ≈$0.03/credit (Starter is ~5,000 credits for $149, inferred from "1,666 owner emails" at 3 credits) | ~$900 | ~$0.18 |
| Explorium Growth packs | 30,000 credits | 20k–40k credits | $1,250–1,750 | ~$0.25–0.35 |
| Lusha | ≥5,000 credits (1-credit floor per request) | 20,000 | ~25,000 credits/mo is above Premium's 3,400; Scale at "$0.06/credit" ≈ $1,500 | ~$0.30 |
| PDL | 30,000 records × ~$0.25 | in record | ~$7,500 | ~$1.50 |

- On price alone, Prospeo, AI Ark, LeadMagic and Apollo are an order of magnitude cheaper than Explorium, Lusha and PDL. They are also cheaper than today's Findymail plus Apify spend per account. Price is not the binding constraint. Coverage is (Q3).
- Apollo's cost is the hardest to pin down: the API-plan contradiction, add-on credits that expire and auto-renew, and per-match charging. Get Apollo's API terms in writing before building on it.
- Two caveats on Prospeo. Batching domains into one search via `company.websites` cuts search credits but mixes accounts in one result page. And Starter's 1,000 searches a day leaves little headroom at 250 accounts a day if searches run per persona.

### Gaps
- Apollo's monthly Basic credit allotment and add-on price per credit in 2026: not found on Apollo's own page.
- Seamless Universal Credit dollar price: not published. A Prospeo-sponsored benchmark lists $175 per 1,000 emails. — [Growth Cab](https://www.growthcab.com/lead-generation-database-companies)
- RocketReach and ContactOut API dollar prices: not published.
- Openmart Pro plan price and API plan gating: not captured.
- LeadMagic API rate limits: not captured.
- AI Ark tier prices between 5k and 30k credits: only "$2–4 per 1,000 above 30K" is published.

---

## 3. Evidence of coverage at SMB size and in real estate / property management (vendor claims vs independent evidence)

### Takeaway
No neutral benchmark measures "% of 11–50-employee US property-management firms with at least one named person plus a verified email" for any vendor. The closest independent evidence says every LinkedIn-derived database is 9–14 points less accurate on companies with 1–50 employees than on enterprise. The 2026 multi-vendor tests that rank Prospeo first are all Prospeo-sponsored or run by Prospeo partners, and in several of them Apollo matched or beat Prospeo on raw coverage. Our own measurements on PM accounts remain the most relevant evidence: SuperSearch covered 64%, Apify 78–90% with anyone found, and Prospeo found 19% of the residual. Today's stack yields **1.07 emailable people per 11–50 account**, with 33% of accounts at zero (Oct 7, 97 accounts).

Ranked by estimated emailable people per account (see the ranking table under Inferences):
- Apollo, AI Ark, BlitzAPI/LeadOcean, Prospeo and Explorium cluster at an estimated 1.5–2.5 per account, and the evidence cannot separate them. Apollo has the most third-party reach evidence, and its sources are partly independent of LinkedIn, so it can stack on Apify.
- Hunter, Snov and Openmart add fewer people (about 0.3–1.0 per account) but use different substrates, so those people are additive.
- The September data says stacking a second source roughly tripled verified L2–L4 people.

### Cited Findings

**Independent of data vendors, but run by a verification vendor (BounceZero)**
- 50,000 contacts exported from paid Apollo, ZoomInfo and Lusha accounts, May 12 – June 2, 2026, matched on 12 industries and four size bands.
- Valid rates at 1–50 employees were Apollo 57.8%, ZoomInfo 63.1% and Lusha 61.5%, against 70.1%, 77.4% and 70.3% at 1,000+ employees.
- "Apollo's invalid rate at companies under 50 employees was nearly double its rate at enterprises". There were 312 dead domains (no MX record) in Apollo's SMB segment.
- Recommended rule: "treat every platform export as roughly 60% deliverable until verified".
- Source: [BounceZero, 2026-07-07](https://bouncezero.io/blog/apollo-zoominfo-lusha-email-accuracy-2026)

**Vendor-run, where the vendor ranks itself first**
- **Openmart**, 1,000 SMB records (1–250 employees, 5 industries):
  - Company match rate: Openmart 91%, Apollo 74%, ZoomInfo 63%.
  - On 1–9 employees: Openmart 88%, Apollo 61%, ZoomInfo 44%. Apollo "81% of records" on 10–49.
  - Email accuracy: Apollo 82%, Openmart 79%, ZoomInfo 71%.
  - Source: [Openmart benchmark](https://www.openmart.com/blogs/smb-local-business-data-api-benchmark-openmart-apollo-zoominfo)
  - These are the same 61% and 81% figures cited as a "REPORTED benchmark" in local `prospecting-research.md`, so that August figure is vendor-run.
- **Cleanlist**, 1,000 leads across 5 verticals, 70% US: email match Apollo 78% vs ZoomInfo 84%. "Apollo refreshes its database on roughly a quarterly cycle. ZoomInfo … lags 6+ months on SMBs". "both providers will show you records that have been stale for 4-9 months". — [Cleanlist, 2026-03-07](https://www.cleanlist.ai/blog/2026-03-07-apollo-vs-zoominfo)
- **Prospeo's own claims**: "66% coverage, 99% deliverability", from the local `email-finder-quality-evidence-2026-09-11.md`. Another Prospeo-promoting post claims "73% data coverage (vs Apollo's 62%)". — [Joe Wheatley, LinkedIn, 2026-02](https://www.linkedin.com/posts/the-joe-wheatley_prospeoio-v2-just-killed-apollo-cognism-activity-7424005894910373888-iHOU)
- **AI Ark** customer quotes on its own pricing page: "bounce rates are around 1%", and data "refreshed every 30 days". — [ai-ark.com/pricing](https://ai-ark.com/pricing)
  - The 10-contact "Apollo vs AI Ark" LinkedIn test is by Dean Fiacco, who appears as an AI Ark testimonial, so it is not independent. It reported current titles correct for Apollo 6/10 and AI Ark 10/10. — [Dean Fiacco, LinkedIn, 2026-06-06](https://www.linkedin.com/posts/deanfiacco_i-pulled-the-same-10-contacts-in-apollo-and-activity-7469123487220084736-yOV8)

**Practitioner tests, 2026, all with a Prospeo tie**
- **Growth Cab**, 600 leads, same day, BounceBan-verified. Disclosure: "Prospeo sponsored the source benchmark and I partner with the company".
  - Verified emails: Apollo 408 (68.0%), Prospeo 394 (65.7%), Seamless 387 (64.5%), RocketReach 377 (62.8%), Lusha 339 (56.5%), LeadMagic 261 (43.5%), Hunter 236 (39.3%), Icypeas 163 (27.2%).
  - Dead emails labelled valid: Apollo 24, RocketReach 63, Lusha 49, Prospeo 1.
  - The sample was not SMB-specific.
  - Source: [Growth Cab, 2026-09-07](https://www.growthcab.com/lead-generation-database-companies)
- **Noah Gill**, 102 live leads, 8 providers: Apollo 87 verified vs Prospeo 79. Prospeo "asked partners to test". — [LinkedIn, 2026-08-20](https://www.linkedin.com/posts/noah-gill-76296125b_ran-a-fun-test-and-saw-apollo-found-more-activity-7496150892514172928-bZFU)
- **112 leads**: Apollo and Prospeo tied at 84 valid; most tools found 63–75%. — [Mohan KM, LinkedIn, 2026-09-16](https://www.linkedin.com/posts/mohankm1_i-ran-a-benchmark-on-8-enrichment-tools-recently-activity-7505958759865782273-woG6)
- **500 leads**: verified coverage was Prospeo 85%, LeadMagic 79.5%, Seamless 78.6%, Hunter 72.8%, Apollo 71.8%, Lusha 71.3% and Icypeas 54.8%. The author says he has "referred them a ton of business". — [Dylan Bond, LinkedIn, 2026-09-01](https://www.linkedin.com/posts/dylan-bond-314703320_i-ran-500-leads-through-8-data-providers-activity-7500554074547777537-8ut_)

**Practitioner sentiment, r/coldemail thread (snapshot 2026-05-17)**
- An agency saw Apollo bounces climb from 8% to 11% to 13% and moved off; bounces then sat at 2–3%.
- A commenter: "apollo's been quietly degrading on the SMB and mid-market data layers". Another: "9% bounces on a fresh Apollo export even after filtering for Safe to Send / Verified only", with "roughly a quarter to a third" stale titles in a spot check of about 40 records.
- A counterpoint: under 3% bounce with Apollo plus ZeroBounce verification.
- Source: [Reddit snapshot](https://reddit.sentinel-team.org/posts/1teypme/snapshots/2026-05-17T00%3A18%3A03.833936Z)

**Property-management-specific (weak: anecdotes, vendors and list sellers)**
- A founder selling to PMs is quoted by an AI-prospecting vendor: "Most of the people I'm looking at, they have like two connections on LinkedIn … LinkedIn is not where they live." — [Origami, 2026-06-04](https://origami.chat/blog/property-management-software-prospecting-2026)
- **Proptech agency stacks**:
  - VeriFast's outbound (500–25,000-unit operators) "pulled data from ALN, Apollo, and multiple industry databases". — [Autopilot Growth](https://autopilotgrowth.io/results/verifast)
  - Alchemail's proptech campaign used Apollo and Sales Navigator, Clay, and manual research on the top 500 accounts. — [Alchemail](https://alchemail.io/blog/cold-email-case-study-proptech)
  - Both targeted mid and large operators, not 11–50-staff firms.
- **PM list vendors**:
  - PropertyManagerLists: 29k+ PM companies but "6k+ Named Contacts". — [propertymanagerlists.com](https://propertymanagerlists.com/)
  - Leadz.biz: "16% email coverage" across 234,832 PM listings, mostly generic addresses. — [leadz.biz](https://www.leadz.biz/property-management)
  - InfiniteLeadsHub: 33.3% of 77,206 PM companies have an email (generic business listings). — [InfiniteLeadsHub](https://infiniteleadshub.com/b2b-database/full-database/country/list-of-property-management-companies-in-united-states)
  - Openmart claims "40K+ US property management companies". — [Openmart PM database](https://www.openmart.com/databases/property-management)

**Our own measurements on PM accounts (internal, most relevant)**
- **Instantly SuperSearch (now gone)**: 64% of accounts covered, about 3.3 verified seniors per covered account. Source: local `people-finder-bakeoff-2026-09-10.md` §E1.
- **Apify LinkedIn roster**: 43 of 48 accounts had people. On yesterday's 150 accounts, 33 had nobody (78% had at least one person). L3 was found at 17% of accounts and L2 at 11%. Sources: local bake-off §E4; assignment background.
- **Prospeo** on the hard residual: 19% found, with L4 at 11%, L3 at 20% and L2 at 23%, and 97% of hits verified. Source: local bake-off §E8.
- **Email success**: about 36% of lookups succeed today (assignment background).
- **Current-stack baseline from the Oct 7 batches** (`context/history/batch-index.jsonl`, batches loop-oct07-b1 to b6, computed 2026-10-08):
  - 135 accounts searched and 413 people found, about 3.06 per searched account, for $4.79 of finder spend (about $0.035 per account).
  - On the 97 indexed 11–50-staff accounts, the `benched_emailable` field averages **1.07 emailable people per account**. 32 of the 97 (33%) had zero emailable people.
  - Contact-step spend was $1.74 across the batches.
- **Stacking worked in September.** On the 50-account bake-off, L2–L4 people with a verified email rose from 65 (SuperSearch alone) to 202 after adding the Apify roster plus convention and verify. Accounts with an emailable L3 or L4 rose from 18 to 33 of 50. Caveat: four mis-sized large operators inflate the counts. Source: local `people-finder-bakeoff-2026-09-10.md`, "Net effect" table.
- **Apollo's sources are not only LinkedIn.**
  - Apollo's database is "assembled from contributed data, public sources, and pattern inference". — [BounceZero](https://bouncezero.io/blog/apollo-zoominfo-lusha-email-accuracy-2026)
  - Data sourcing is described as "2M+ data contributors". — [Prospeo Biscred vs Apollo page](https://prospeo.io/s/biscred-vs-apolloio)
  - So part of Apollo's graph comes from email-signature contribution rather than LinkedIn profiles.

### Inferences
- The SMB penalty is consistent across sources and methods: about 58–63% valid on 1–50-employee contacts (BounceZero), and the 1–9-tier match collapse in Openmart's vendor-run test. Any LinkedIn-derived vendor should be expected to underperform on our 11–50 band compared with its headline numbers. The August conclusion still holds: the vendors drink from the same well.
- Coverage from the Prospeo-tied tests is mixed. Apollo found as many or more verified emails as Prospeo in 3 of the 4. Prospeo's edge is precision, meaning fewer dead "valid" emails, not reach. Since we already verify every address, precision matters less to us than reach.
- Hunter, Snov and Openmart draw on structurally different sources (web-crawled emails, local directories). They are the only candidates that could plausibly add people the LinkedIn-graph vendors cannot. Hunter scored low on reach in the general test (39.3%), but that test's sample was not small local firms.
- Because no external benchmark matches our ICP, the only decisive evidence will be a same-sample test on our own PM accounts, scored the way the September bake-off was.

#### Ranking by emailable people per 11–50-staff PM account, then by cost per emailable person (coordinator priority, 2026-10-08)

The order follows Luka's rule: first, more named people with a usable work email per account across L1–L4, especially L3 and L2; second, lower cost per emailable person. **Every per-account figure below is an estimate, not a measurement on our accounts.**

The estimates are anchored on these sources:
- our measured baseline of 1.07 per account (Oct 7);
- September SuperSearch, a LinkedIn-derived database queried by domain with emails attached: 93 verified emails across 44 accounts, about 2.1 per account and about 3.3 per covered account, on a mixed 11–50 and 51–250 sample;
- reach in 2026 general-list tests: Apollo 68%, Prospeo 66%, Seamless 65%, Lusha 57%, LeadMagic 44%, Hunter 39% ([Growth Cab](https://www.growthcab.com/lead-generation-database-companies), Prospeo-sponsored);
- the valid-rate penalty at 1–50 employees: Apollo 57.8%, Lusha 61.5% ([BounceZero](https://bouncezero.io/blog/apollo-zoominfo-lusha-email-accuracy-2026));
- Prospeo's 19% find rate on our residual names.

Cost per account comes from the Q2 arithmetic. Cost per emailable person = cost per account ÷ the midpoint of the estimate.

**What the "Mode" column means**
- **Stack**: a different data source. It adds new people on top of the Apify roster.
- **Replace**: the same LinkedIn substrate as Apify. It finds largely the same names, but returns emails in the same call.
- **Email rung**: it only finds emails for names Apify already found.

| Rank | Option | Est. emailable people per 11–50 account | Est. cost per emailable person (list) | Mode | Why, and confidence |
|---|---|---|---|---|---|
| — | **Baseline today** (Apify capped persona search + Findymail + convention) | **1.07 measured**; 33% of accounts at zero | ~$0.06 marginal; ~$0.14 all-in including the $199 Apify and $249 Findymail subscriptions at 5,000 accounts/mo | — | Measured on 97 accounts, Oct 7 |
| 1 | **Apollo** People API Search (free) + enrichment (1 credit per match) | 1.5–2.5 (the SuperSearch-class anchor; best measured reach in 3 of 4 2026 tests) | ~$0.03–0.05 (+ verification; SMB valid rate only 57.8%) | **Stack, partly**: contributor-network emails reach some people who are not on LinkedIn. Can also replace the Findymail rung | Low–medium. API-plan terms conflict (Q1). Stale-title risk of 4–9 months (Cleanlist) |
| 2 | **AI Ark** People Search + Find Emails (pay on found) | 1.5–2.5 (vendor claims of 400M profiles and 30-day refresh; no independent SMB data) | ~$0.01–0.03, the cheapest | **Replace** (LinkedIn-derived), or stack as a second LinkedIn-graph pass | Low: only vendor and testimonial evidence. Its 1-credit-per-page Preview can cheaply check whether an account has anyone |
| 3 | **BlitzAPI** Employee Finder + email ($499/mo flat) / **LeadOcean** domain search ($497/mo flat) | 1.5–2.5 (LinkedIn-based; LeadOcean's free `count=true` returns "mailable people" per domain before any spend) | ~$0.04–0.07 at 5,000 accounts/mo; drops as volume rises | **Replace** Apify + Findymail | Low: vendor docs only. Each has 1,000 free test records |
| 4 | **Prospeo** search-person (`company.websites`) + enrich | 1.2–2.0 as a search; as an email rung on Apify names, about +0.3–0.4 per account (19% of the ~2 names per account left without email) | ~$0.03 | **Replace** as search; **Email rung** on Apify names | Medium for the rung (measured 19%, 97% verified). Low for search. Owners thin (11%) |
| 5 | **Explorium** fetch_prospects + contacts (2 credits per email) | 1.5–2.5 (LinkedIn graph + contact waterfall) | ~$0.10–0.23 | **Replace** | Low; about 5× AI Ark's cost per person |
| 6 | **Seamless.AI** search + research | 1.5–2.5 (65% reach, 99% precision in the sponsored test) | unknown; ~$0.175 per email at the benchmark's list price | **Replace** (vendor claims real-time research) | Low; price not public |
| 7 | **Hunter** Domain Search (1 credit per up to 10 emails) | 0.3–1.0 named, non-generic emails per account | ~$0.03–0.08 | **Stack**: web-crawled emails with sources is a different substrate. It catches staff emails published on small firms' own sites | Low: no SMB-specific evidence. Generic inboxes (info@) must be filtered out |
| 8 | **Openmart** find_people (domain + title, up to 8 per company) | 0.5–1.0, mostly L4 owner | ~$0.09–0.18 (3 credits per email at ~$0.03 each) | **Stack**: local-directory substrate, owner-focused | Low: vendor-run benchmark only. API plan gating unknown |
| 9 | **Snov.io** Domain Search | 0.3–1.0 | ~$0.04 at Starter rate | **Stack** (email-index substrate) | Low; no evidence on SMBs |
| 10 | **LeadMagic** Employee Finder + email finder | 0.8–1.5 (44% reach in the sponsored test; 28.5% under 500 staff in the Anymailfinder-run test, per local `email-finder-quality-evidence-2026-09-11.md`) | ~$0.04–0.06 | **Replace** the roster; titles filtered client-side | Low |
| 11 | **Lusha** | 1.0–2.0 (57% reach; 61.5% SMB valid rate) | ~$0.15–0.30 | **Replace** | Low; expensive at volume |
| — | PDL | same substrate as Apify | ~$0.75 | Replace | Not viable on cost |
| — | RocketReach, ContactOut, Cognism, UpLead, Amplemarket | — | quote or seat-bundled | — | Not viable at MVP stage: sales-gated or no public price. RocketReach shipped 63 dead "valid" emails in the sponsored test |
| — | Kaspr, Wiza, Datagma | — | $0.05 per email and up | Email rung only (LinkedIn-URL or name input) | Not domain search |

**Further inferences on the ranking**
- **The estimates for ranks 1–6 overlap.** No evidence separates Apollo, AI Ark, BlitzAPI, LeadOcean, Prospeo and Explorium on reach for 11–50-staff PM firms. Apollo ranks first only because it has the most third-party evidence of reach, and because its contributor-network emails are partly independent of LinkedIn, which makes it the only one in that group with a real case for stacking.
- **The September bake-off favours stacking over replacing.** Adding a second source roughly tripled verified L2–L4 people, from 65 to 202 on 50 accounts. The options most likely to cut today's 33% zero-emailable share are therefore the ones built on a different substrate from Apify: Apollo's contributor graph, Hunter or Snov web-crawled emails, and Openmart's local directories. Replacing Apify with another LinkedIn-derived roster (AI Ark, BlitzAPI, LeadOcean, Explorium) mainly changes cost and freshness, not who is found.
- **A depth check is worth running before buying anything.** In September the full-depth Apify roster (50-profile cap) found L3 238 and L2 154 across 48 accounts, but yesterday's capped persona search found L3 at only 17% of accounts and L2 at 11%. Part of the L3/L2 gap may be the search depth cap rather than missing data. Caveat: the September counts are inflated by four oversize accounts. A same-sample comparison of capped and full depth (~$0.15 per account) would settle it.
- **Cheapest decisive next test.** Run the same ~50 already-processed 11–50 accounts through Apollo People API Search plus enrichment (free tier or one Basic seat), AI Ark (100 free credits plus $49), Hunter Domain Search (50 free credits), LeadOcean `count=true` (free), and Openmart. Openmart's free tier ("50 searches") is not stated to include the API, so it may need the $149 Starter plan. Score each the September way: new verified people per account that Apify missed, by level.

### Gaps
- No independent, N≥500 measurement of the share of 11–50-employee US PM or real-estate firms with at least one named person, for any vendor.
- No published data on freshness (job-change lag) specific to small real-estate firms. Only general claims: Apollo refreshes quarterly (Cleanlist), AI Ark every 30 days and Prospeo every 7 days (vendor claims).
- No independent test of AI Ark, BlitzAPI, LeadOcean or Openmart people coverage on SMBs. Every number available is vendor or affiliate content.
- BounceZero sells verification, so it has an interest in "verify everything". Its sample construction (matched exports) is described, but per-industry figures for real estate were not captured.

---

## 4. Which vendors cover non-executive roles (property managers, leasing managers, leasing agents) at small firms?

### Takeaway
Most API vendors can filter for non-executive roles: manager, staff, non-managerial and real-estate department filters are common. None publishes evidence of how many leasing agents or property managers it actually holds at 11–50-staff PM firms. In our own data, non-executive roles are the most numerous on LinkedIn rosters. Owners (L4) are the thinnest in paid finders. Directors and heads (L3) and managers (L2) are found at only 11–17% of accounts by our current search.

### Cited Findings
- **Filter support** for manager and staff levels and free-text titles:
  - Explorium `job_level` includes "manager", "non-managerial" and "junior", and `job_department` includes "real estate". — [Explorium fetch_prospects](https://developers.explorium.ai/reference/prospects/fetch_prospects)
  - BlitzAPI `job_level` includes `Manager`, `Staff` and `Other`, plus job-title keyword or exact match. — [BlitzAPI Find People](https://docs.blitz-api.ai/guide/concepts/find-people)
  - LeadOcean `jobLevel` includes `Manager` and `Staff`, plus `title`. — [LeadOcean](https://leadocean.io/lead-sources/find-people-at-a-company)
  - Apollo `person_titles[]` matches partial titles unless `include_similar_titles=false`. — [Apollo](https://docs.apollo.io/reference/people-api-search)
  - AI Ark offers seniority, department/function and current/previous title. — [AI Ark](https://docs.ai-ark.com/reference/people-search-1)
  - Amplemarket offers `person_titles`, `person_seniorities` and `person_title_exact_match`. — [Amplemarket](https://docs.amplemarket.com/api-reference/searcher/search-people)
  - LeadMagic Employee Finder has no server-side title filter ("Filter by role client-side"), and Role Finder "Returns the first matching person". — [LeadMagic](https://leadmagic.io/docs/api-reference/employee-finder)
  - Openmart `title` is free text with `max_k` up to 8. Its examples and the doc's default are owner and decision-maker, and the doc warns it may return an organisation-level owner. — [Openmart](https://app.openmart.com/api-docs/find-decision-makers)
- **Vendor marketing claims**:
  - Apollo: "Access property managers, facility leads, and leasing directors". — [Apollo leads page](https://www.apollo.io/leads/property-managers)
  - Openmart's PM database lists "First and last name of managing partners and owners", that is, owner-focused. — [Openmart PM database](https://www.openmart.com/databases/property-management)
- **Website-sourced non-executive names**: the PropertyManagerLists sample shows titles such as "Property Manager", "Rental Coordinator", "Office Manager", "Assistant" and "Agent" scraped from small firms' sites. It has only "6k+ Named Contacts" across 29k+ companies. — [PropertyManagerLists sample](https://www.propertymanagerlists.com/sample); [propertymanagerlists.com](https://propertymanagerlists.com/)
- **Our measurements (internal)**:
  - SuperSearch on 50 PM domains held 29 Owner/Partner/CxO, 192 VP/Director/Executive and 460 Manager/Senior. The Apify roster on 48 accounts gave L4 114, L3 238, L2 154, L1 499 and 444 unmapped. Both counts are skewed by four oversize accounts. Source: local `people-finder-bakeoff-2026-09-10.md` §E0, §E4.
  - Prospeo's find rate by level on the residual: L4 11%, L3 20%, L2 23% (local §E8).
  - Yesterday's run: L3 found at 17% of accounts and L2 at 11% (assignment background).

### Inferences
- At small PM firms, leasing agents and leasing consultants (L1) appear more often on LinkedIn than owners, because they are younger, job-mobile staff with profiles. LinkedIn-derived databases (Apollo, AI Ark, Prospeo, Explorium, BlitzAPI, LeadOcean) are therefore likely to cover L1 better than L4. The cost is faster title decay: high-churn roles go stale within the quarterly-to-6-month refresh cycles reported in Q3.
- The weak spots are L2 and L3 at 11–50-staff firms. "Head of operations" and "leasing manager" often do not exist as distinct titles there, because the owner or a single "property manager" holds them. Low L3 and L2 hit rates may partly reflect org structure, not only vendor coverage. That is a hypothesis to test, not a finding.
- Owner (L4) coverage is likely best served by non-LinkedIn sources: Openmart's owner focus, plus the state broker-licence and BBB stations from the August research. LinkedIn-graph vendors are thinnest at L4.

### Gaps
- No vendor publishes counts or coverage for "leasing agent", "leasing consultant", "leasing manager" or "property manager" titles at 11–50-employee firms.
- No independent test of title accuracy or freshness for high-churn leasing roles.
- Openmart's results for non-owner `title` values ("Leasing Manager") at PM firms are untested; its docs only show owner and marketing-head examples.
