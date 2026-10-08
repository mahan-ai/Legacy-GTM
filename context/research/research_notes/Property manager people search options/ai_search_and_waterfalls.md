# AI-native web-search people discovery and enrichment waterfalls for small US residential PM companies (research notes, 2026-10-08)

Scope: (a) AI/web-search tools that find named people at a named small company from the open web, (b) waterfall aggregators that chain data vendors. Extends `context/research/prospecting-research.md` (Aug 2026), `people-finder-bakeoff-2026-09-10.md`, `email-finder-quality-evidence-2026-09-11.md`, `contact-data-vendors-discovery-2026-09-11.md`, `email-waterfall-providers-2026-09.md`. All web research done via Exa on 2026-10-08. No signups, no paid calls. One free Exa fetch of 8 homepages for a spot check.

Our own baseline, measured from `context/history/batch-index.jsonl` (6 batches, 2026-10-07, 135 searched accounts; 97 of the 107 tabled accounts are 11–50 staff):
- Finder (Apify LinkedIn persona search) found 413 people, 3.06 per searched account, for $4.79 (~$0.035/account).
- 11–50 accounts: 3.04 banked candidates per account, but only **1.07 benched emailable people per account**.
- Share of 11–50 accounts with any candidate at each level: L4 89% (86/97), L1 41%, **L3 20%, L2 10%**. 70 of 97 (72%) had no L2 or L3 at all.
- Contact step (Findymail + pattern + verify): 87 emails found of 236 tried = **37%**, $1.74 total (~$0.02 per found email).
- All-in finder + contact ≈ $6.53 / 90 emailable picks ≈ **$0.07 per emailable person**.
- Reading: on average ~2 named-but-unemailable people already sit in the bank for every 11–50 account. Email resolution is as large a lever as name discovery.

---

## Q1. Exa in 2026: Websets, people search, Agent/Research API — and does Websets fix the 13% name-collision problem?

### Takeaway
Exa now has three people-finding surfaces: plain people search ($7/1k requests, no domain filter), Websets (credit plans, can run a "hop" search scoped to an imported company list), and the new Agent API ($0.012–$1.00 per fixed-effort run, $0.02 per email found). Plain people search still cannot filter by company domain, so the name collisions behind our 13% verify rate are structural there. Websets' scoped hop search anchors people to imported company URLs and LLM-verifies each result. That should reduce collisions, but no evidence at small companies exists. It needs a 50-account test before any spend.

### Cited Findings
**People search (`/search`, `category: "people"`)**
- Indexes "1B+ public professional profiles aggregated from LinkedIn, company pages, and other sources. Index refreshed weekly." — [Exa People Search Reference](https://exa.ai/docs/reference/verticals/people-for-coding-agents)
- `includeDomains` and `excludeDomains` are **not supported** for people search (400 error). "Natural language is the only filter … encode all constraints in your query string." — [Exa People Search Reference](https://exa.ai/docs/reference/verticals/people-for-coding-agents)
- Each result's `workHistory[].company` holds only `{id, name}`. There is no company domain field. — [Exa People Search Reference](https://exa.ai/docs/reference/verticals/people-for-coding-agents)
- The `linkedin` category was replaced by `people`, with "profiles across the whole web, not just LinkedIn." — [Exa changelog](https://exa.ai/docs/changelog)
- Exa's own benchmark (1,400 role-based queries; Exa built it and runs it): Exa R@1 72.0%, R@10 94.5%, precision 63.3%. Brave R@1 44.4%. Parallel R@1 20.8%. — [exa-labs benchmark repo](https://github.com/ppl-ai/exa-labs-benchmarks); [Exa blog, Dec 2025](https://exa.ai/blog/people-search-benchmark). Seltz reran it and reports 0.91 HR@1 for itself. The open set is "entirely role-based discovery". — [Seltz, Sep 2026](https://seltz.ai/blog/people-search-benchmark). None of these benchmarks targets 11–50-staff local firms.
- Price: `/search` fast/auto $7 per 1k requests, instant $4 per 1k, +$1 per 1k results above 10. Deep search $12–15 per 1k. — [Exa pricing docs, modified 2026-09-25](https://exa.ai/docs/admin/pricing)
- Our measurement (Sep 2026): Exa people search matched 1,398 people across 50/50 accounts. Only 22% were confirmed by another source, and 13% of pattern emails verified (Apify-sourced names: 46%). "Exa is matching on company *name*." — `context/research/people-finder-bakeoff-2026-09-10.md`

**Websets**
- Plans: Starter $49/mo for 8,000 credits (100 results per Webset, 10 enrichments, import up to 1,000). Pro $449/mo for 100,000 credits (1,000 results per Webset, import up to 10,000). Enterprise custom. — [Websets billing](https://websets.exa.ai/billing)
- Credit costs: 10 per result matching all criteria, 0 for non-matching results, 5 per email or phone, 2 per row for other enrichments, 2 per resolved import row, 2 per API preview, 5 per API recall estimate. — [Websets billing](https://websets.exa.ai/billing)
- Free: 1,000 credits, Websets capped at 25 results. Top-ups go through "your point person" (manual). — [Websets FAQ](https://exa.ai/docs/websets/faq)
- **Scoped "hop" search** (graph traversal): a search can take `scope: [{source: "import"|"webset", id, relationship: {definition, limit}}]` with `limit` 1–10 per source entity. Example: `relationship: {definition: "investors of", limit: 3}`. — [Exa Websets OpenAPI spec](https://raw.githubusercontent.com/exa-labs/openapi-spec/refs/heads/master/exa-websets-spec.yaml); [Get a Search schema](https://exa.ai/docs/websets/api/websets/searches/get-a-search)
- Imports are CSVs keyed on URL ("we expect a column containing the key identifier for the entity - for now URL"), up to 50 MB. — [Create an Import](https://exa.ai/docs/websets/api/imports/create-an-import)
- `maxPeoplePerCompany` is a "soft cap … matching people from the same current employer company". This implies Websets resolves each person to a current-employer entity. — [Create a Search](https://exa.ai/docs/websets/api/websets/searches/create-a-search)
- Every item is verified against 1–5 natural-language criteria, and Websets returns `successRate` per criterion plus reference links. Criteria should be "confirmed from publicly available web content". — [Websets best practices](https://exa.ai/docs/websets/best-practices); [coding-agent API guide](https://exa.ai/docs/websets/api-guide-for-coding-agents)
- On entity resolution (2025, HN): "Deduplication is mainly driven by LLMs with search results as context." — [Exa team reply on HN](https://news.ycombinator.com/item?id=43908575)
- **API access by plan is unclear.** The official billing page lists no API row. Third-party pages contradict each other: one says API comes with Pro ([usethisai](https://usethisai.com/tool/exa-websets/)), another says Starter includes it ([SwitchTools](https://www.switchtools.io/tool/exa-websets)).
- Independent review (Sep 2026): "A Webset can be precise yet incomplete, or confidently reflect stale and conflicting public sources … verified should not be mistaken for guaranteed." — [DiscoverAI review, 2026-09-07](https://discoverai.tools/articles/exa-websets-ai-list-building-review-2026)

**Agent API (the successor surface for async research and list building)**
- Fixed-effort prices per request: minimal $0.012, low $0.025, medium $0.10, high $0.50, xhigh $1.00. Metered `auto`: $0.10 per Agent Compute Unit plus $0.005 per search call, default $5 cap. Contact enrichment: **$0.02 per email, $0.07 per phone, billed per contact found.** — [Exa pricing docs](https://exa.ai/docs/admin/pricing)
- Documented use: "Run multi-hop tasks like 'find companies, then find their decision makers'". `input.data` enriches existing rows. Contact fields are requested via JSON Schema `format: "email"`. — [Exa Agent quickstart](https://exa.ai/docs/agent/quickstart); [Agent API guide](https://exa.ai/docs/reference/agent-api-guide)
- Best-practice example tells the agent to "Verify employment on the company website or another current source" and to exclude "anyone whose current employment cannot be verified". — [Agent best practices](https://exa.ai/docs/agent/best-practices)
- Exa Connect lets a run attach partner data such as Fiber.ai at $0.02 per credit ("B2B database of companies and people"). — [Exa pricing docs](https://exa.ai/docs/admin/pricing); [Connect overview](https://exa.ai/docs/reference/agent-api/connect/overview)
- Agent is available in the Exa MCP as `agent_run`. — [Exa Agent quickstart](https://exa.ai/docs/agent/quickstart)

### Inferences
- **Plain people search will keep colliding on names.** There is no domain filter, and work history only holds company name plus an internal id, so "Horizon" or "Atlantic" stays ambiguous. Use it only as a tail, with a domain check afterwards.
- **Websets hop search is the right shape**: import ~5,350 company URLs, then search people with `relationship: "current employees in leasing, property management or operations roles"` and `limit` ≤10. It anchors people to a URL-resolved company and LLM-verifies each one. That should lift precision above 13%, but by how much is unknown.
- Most Websets people likely come from the same LinkedIn-heavy 1B-profile index. Expect heavy overlap with Apify names. Its gain would be verified current role plus an email column, not many new names.
- Websets cost at Pro rates ($0.00449/credit): about $0.045 per verified person + $0.022 per email ≈ **$0.07 per emailable person**, and imports cost about $48 for 5,350 rows. Two people per account across the TAM is ~107k credits, roughly one Pro month ($449). At Starter rates ($0.006/credit) it is about $0.09 per emailable person, but Starter caps a Webset at 100 results, so the TAM would need ~100+ separate Websets.
- **Exa Agent per account** (one run per account with `input.data` = domain + LinkedIn URL, `maxItems: 4`, email fields) costs about $0.025–0.10 + $0.02 per email. That is the agent-pipeline fit. It is untested on our accounts.
- The old "Research API" no longer appears on Exa's pricing page. Agent and Deep Search appear to replace it (inference from the current pricing page).

### Gaps
- No measurement anywhere of Websets or Exa Agent people precision at 11–50-staff local companies. Only a 50-account test (Websets free 1,000 credits ≈ 100 verified people) will answer the 13% question.
- Where Exa's $0.02 emails come from and how accurate they are: not published.
- Whether the Websets API works on the $49 Starter plan: not confirmed from an official source. Do not assume it does.

---

## Q2. Other agentic search: Parallel, Clay, Perplexity, Openmart, Serper + LLM, Firecrawl (price per company, quality evidence)

### Takeaway
Per-account web research is now cheap: $0.005–0.10 per company on Parallel Task, Exa Agent, Firecrawl or Serper + LLM. Practitioner bake-offs on local businesses consistently favour the plainest method: scrape the company's own site, then Google, and let an LLM read both. One comment reports Parallel beating Exa "by a huge mark" for local owners. Clay is still the wrong shape: the HTTP API sits behind Growth at $446/mo annual. Perplexity's Sonar Chat Completions API was retired on 2026-09-27. Openmart is the only local-business-native vendor with a domain → owner/decision-maker API, and it is unproven.

### Cited Findings
**Parallel**
- Task API: $0.005–$2.40 per request, 2,000 requests/min. FindAll: $0.03–$1 per match, 25 runs/hr, 10 min–1 hr latency. 5,000 free requests/month. — [Parallel pricing](https://parallel.ai/pricing)
- FindAll generators: preview $0.10 fixed + $0/match; base $0.25 + $0.03/match; core $2.00 + $0.15; pro $10 + $1.00. Enrichments are billed per match at Task processor rates. — [Parallel docs pricing](https://docs.parallel.ai/getting-started/pricing); [generator pricing](https://docs.parallel.ai/findall-api/core-concepts/findall-generator-pricing)
- Task processor rates per run: lite $0.005, base $0.01, core $0.025, core2x $0.05, pro $0.10, ultra $0.30 and up. — [DeepWiki summary of Parallel llms.txt, 2026-03](https://deepwiki.com/parallel-web/parallel-llms-txt/5.6-generator-tiers-and-pricing) (secondary source; it matches the Task range on the official page)
- Vendor-run FindAll benchmark (40 queries, covering "SMBs … and people"): recall FindAll Base 30.3%, Core 52.5%, Pro 61.3%; Exa 19.2%; OpenAI Deep Research 21%. — [Parallel FindAll page](https://parallel.ai/products/findall)
- Task API docs recommend passing both company name and website "to help the system disambiguate". Every output field returns citations, reasoning and a confidence level. — [Task best practices](https://docs.parallel.ai/task-api/best-practices); [Task enrichment example](https://docs.parallel.ai/task-api/examples/task-enrichment)
- Practitioner pattern (public Claude skill): Parallel Task (processor "base") finds 5 decision makers per company, Apollo fills missing emails, MillionVerifier verifies. No yield numbers given. — [claude-skill-registry lead-enrichment skill](https://github.com/majiayu000/claude-skill-registry/blob/main/skills/data/lead-enrichment/SKILL.md)

**Clay (pricing changed 2026-03-11)**
- Free: 100 Data Credits + 500 Actions/mo. Launch $167/mo annual (~$185 monthly): 2,500 credits + 15,000 Actions. Growth $446/mo annual (~$495 monthly): 6,000 credits + 40,000 Actions. Enterprise custom. **HTTP API integrations and webhooks: Growth and up.** "Clay API access" is listed under Enterprise. — [Clay pricing](https://www.clay.com/pricing); [HokAI, 2026-08-27](https://hokai.io/guides/what-clay-is-for)
- **Conflict:** Clay's own developer docs say the CLI and Public API ("Trigger functions, Claygents, or workflows") are "available across all Clay plans, including free and trial plans". Paid self-serve plans get 500 search results per request and 1M per year. — [Clay API & CLI docs](https://university.clay.com/docs/clay-api-cli). Reply.io (Sep 2026) says "full Clay API access sits on Enterprise". — [reply.io](https://reply.io/blog/clay-mcp/)
- People and company search through Clay MCP/CLI "is free … without consuming credits". Enrichment spends credits at table rates. MCP is OAuth-only, so not headless. The Public API uses a static user-scoped key, runs JSONL batches and sends webhooks. — [Jay Mount, 2026-09-29](https://jaymountconsulting.com/blog/clay-mcp); [Scalekit, 2026-08-10](https://www.scalekit.com/blog/clay-mcp-vs-api)
- MCP tool `find-and-enrich-contacts-at-company` takes a company domain or LinkedIn URL plus title filters. — [Apigene listing](https://apigene.ai/mcp/official/clay)
- Data Credits start at $0.05. One-time top-ups carry a 30% premium. "If an enrichment returns no result, you're not charged". Typical cost is 6–20 Data Credits per fully enriched record. — [Clay pricing FAQ](https://www.clay.com/pricing); [Clay docs: Actions & Data Credits](https://university.clay.com/docs/actions-data-credits)
- Contradiction: a third party says waterfall depth "consumes credits per provider attempted, not per result found". — [Scalelist, 2026-08-15](https://scalelist.com/clay-pricing/)

**Perplexity**
- "Sonar Chat Completions support ended on September 27, 2026". Users are pointed to the Agent API. The Search API costs $5 per 1k requests, or $1 per 1k with Fast Search. — [Perplexity pricing docs](https://docs.perplexity.ai/docs/getting-started/pricing); [Serpex blog, 2026-10-01](https://serp-frontend.vercel.app/blog/search-api-pricing-2026); [AI//COST](https://aicost.tools/llm-cost/perplexity/sonar/)

**Serper (Google SERP)**
- $1 per 1k on the $50 pack (50k credits), $0.75 per 1k at $375, about $0.30 per 1k on the $3,750 pack. 2,500 free queries. Credits last 6 months. — [serp.fast](https://serp.fast/tools/serper-dev); [Keirolabs comparison, 2026-04](https://keirolabs.cloud/blogs/comparisons/ai-search-api-pricing-compared)

**Firecrawl (rates effective 2026-09-04)**
- Scrape, crawl or map = 1 credit per page or call. JSON (LLM extraction) adds 4 credits per page. Search costs 2 credits per 10 results. `/agent` is dynamic (5 free runs per day; docs estimate ~100–500 credits per run). `/extract` is deprecated in favour of `/agent`. — [Firecrawl pricing](https://www.firecrawl.dev/pricing); [billing docs](https://docs.firecrawl.dev/billing); [choosing the extractor](http://docs.firecrawl.dev/developer-guides/usage-guides/choosing-the-data-extractor)
- 1,000 free credits/mo. Pay-as-you-go top-ups: $5 buys 1,000 credits on Hobby, 2,000 on Standard, 2,500 on Growth, 5,000 on Scale. — [Firecrawl pricing](https://www.firecrawl.dev/pricing)

**Openmart (local-business native)**
- API flow: search businesses, then `POST /api/v1/task/batch/find_people` with `{domain, company_name, title: "Owner or decision maker", max_k: 1–8, info_access: [EMAIL, PHONE]}` in batches of 1–100 companies. It returns a name, title, LinkedIn URL, email with a `verified` flag, and phones. "Contact enrichment works at the company-domain level." — [Openmart API docs](https://app.openmart.com/api-docs/search-to-owner-contacts)
- Pricing: names and titles are free. Owner/employee email costs 3 credits, phone 8 credits, business email 0.3 credits. One plan is $149/mo ($105/mo annual) and supports ~1,666 owner emails, which implies ~5,000 credits ≈ $0.09 per owner email. — [Openmart pricing](https://www.openmart.com/pricing)
- Vendor claims "97–99% data accuracy" and a monthly refresh. No independent test found. — [Openmart tutorial](https://www.openmart.com/product-tutorials/using-the-openmart-api-to-fetch-data)

**Practitioner comparisons of agentic search on local businesses**
- Six-way test (Smartlead finder, Prospeo, Blitz API, Exa, Parallel, site scrape + local LLM): "The winner was the boring one. Scrape the site, scrape Google, let a local model read both." On Exa and Parallel: "The cost per found owner just did not come out." — [Outbound PhD LinkedIn, 2026-07-31](https://www.linkedin.com/posts/outboundphd_i-got-anxious-that-we-were-leaving-data-on-activity-7488945337882226688-3zUl)
- A comment on that post: html2text + Gemma + Serper gave a "hit rate around 65%" on accounts that Prospeo, Blitz and AI Ark missed. "I ran a test with Exa, Parallel and Gpt web enrichment to find owners of local companies on the same list … parallel won by huge mark." No N given. — [same post](https://www.linkedin.com/posts/outboundphd_i-got-anxious-that-we-were-leaving-data-on-activity-7488945337882226688-3zUl)

### Inferences
- For an agent-run pipeline the cheapest per-company shapes are:
  - own fetch of /about, /team and /contact pages + a small LLM (~$0.00–0.01/account)
  - Firecrawl map + 3 JSON scrapes = 16 credits ≈ $0.04 (Standard top-up) to $0.08 (Hobby)
  - Serper, 3–5 queries ≈ $0.003–0.005
  - Parallel Task core ≈ $0.025
  - Exa Agent low/medium ≈ $0.025–0.10 + $0.02 per email
- FindAll and Websets are discovery-list tools, built for "find all X". Our job is per-company ("who works at X"), which fits per-row Task or Agent calls better.
- Clay adds a $446–495/mo floor on top of the same LinkedIn substrate. Clay's free search is tempting as a domain-anchored cross-check, but plan gating and API access conflict across sources. Verify before relying on it.
- Drop Perplexity Sonar from any design. It is retired.

### Gaps
- No N-sized measurement of Parallel vs Exa people-finding at local SMBs. The "huge mark" claim is one unquantified comment.
- Firecrawl Hobby and Standard base plan dollar prices were not on the fetched pages. Only credit amounts and top-up rates were.
- Openmart's coverage of PM firms, its L2/L3 depth, and email accuracy: no independent data.

---

## Q3. Waterfall aggregators: which do discovery (domain → people) vs email only; SMB find rates; price per found email; API/PAYG

### Takeaway
Most aggregators now do both: a people-search database by domain, plus a pay-on-found email waterfall. But the people databases are LinkedIn-derived (700M–1B profiles). They will mostly return names Apify already finds. Their real value for us is the email layer on names we already hold. Kitt adds an identity-server check for catch-all domains at $0.005 per found email. Enrow, Kitt and Wiza's main API are email-only.

### Cited Findings
| Vendor | People discovery by domain? | Email price (pay-on-found) | API / PAYG | Source |
|---|---|---|---|---|
| FullEnrich | Yes: Search API, "800M people, 50M companies", filter `current_company_domains`. Standalone profile 0.25 credit. | Work email 1 credit; Pro $29/500 → $0.058/credit down to $0.035 at 100k | API + MCP on every plan incl. free (50 credits). Credits roll over 3 months monthly, 12 months annual | [pricing.md, updated 2026-07-14](https://fullenrich.com/pricing.md); [Search API](https://fullenrich.mintlify.app/api/v2/people/search/post) |
| BetterContact | Yes: Lead Finder API with domain or company-LinkedIn filters and `limit_per_company`. "Credits spent … Zero unless enrich_email_address or enrich_phone_number was requested" | 1 credit per email + verification; Pro $49/1,000 → $0.049; Starter $15/mo | API on all tiers incl. Starter; catch-all verification on Pro+ | [Lead Finder POST](https://doc.bettercontact.rocks/api-reference/endpoint/lead_finder_post); [GET](https://doc.bettercontact.rocks/api-reference/endpoint/lead_finder_get); [pricing](https://bettercontact.rocks/pricing/) |
| LeadMagic | Yes: Employee Finder 0.05 credit per employee ("20 employees = 1 credit"), free if none. Role Finder 2 credits per person found, free on miss | Email 1 credit on valid; Essential $99/5,000 ($0.0198) to Ultimate $849/100k ($0.0085) | REST + MCP/CLI | [Employee Finder](https://leadmagic.io/docs/api-reference/employee-finder); [Role Finder](https://leadmagic.io/docs/api-reference/role-finder); [credits](https://leadmagic.io/docs/v1/credits) |
| Icypeas | Yes: Find People on a "700M+ profile" DB with `currentCompanyWebsite` / `currentCompanyId` filters; free count endpoint | Price per found email on its pricing page ($39 tier "1,000 found emails") | API + MCP on paid tiers | [Find People docs](https://api-doc.icypeas.com/leads-db/find-people/); [Deepline](https://deepline.com/docs/providers/icypeas/icypeas-find-people); [pricing](https://www.icypeas.com/pricing) |
| Surfe | Yes: `/v2/people/search` with `companies.domains` and `peoplePerCompany` 1–40; ⌈results/10⌉ search credits | Email credits per plan ($89/user/mo shows 1,000/mo) | "API (search & waterfall enrichment)" appears only on the top (Enterprise) tier | [Surfe search API](https://developers.surfe.com/public-009-search-people-v2); [pricing](https://www.surfe.com/pricing) |
| Wiza | API is enrichment (`individual_reveals`: LinkedIn URL or name + domain). Prospect search is in-app; an API page mentions "20+ filters" but asks you to book a call | Email 2 API credits on success; misses free; credits valid 12 months | API credits bought by slider or via sales | [Wiza API help, 2026-07](https://help.wiza.co/en/articles/14115896-wiza-api-everything-you-need-to-know); [Wiza API page](https://letflow.wiza.co/wiza-api) |
| Enrow | **No** (email finder, phone finder, verifier only) | $0.017 per email (Start); PAYG credits never expire | REST + webhooks; 50 free credits | [Enrow API](https://enrow.io/en/api); [pricing](https://enrow.io/en/pricing) |
| Kitt | **No** (email finder + verifier) | $0.005 per found email, $0.0015 per verification, PAYG; free tier for individuals (limits unpublished) | API on free and PAYG | [Kitt pricing](https://trykitt.ai/pricing); [GTM Directory, 2026-03](https://thegtmdirectory.com/tools/kitt) |
| Clay | Yes: free search via MCP/CLI/API (see Q2) | Data Credits from $0.05; waterfall billing disputed (see Q2) | HTTP API on Growth $446+/mo | [Clay pricing](https://www.clay.com/pricing) |

- Kitt "checks enterprise identity servers and email security gateways to decide whether a mailbox actually exists". It claims a sub-0.1% bounce rate and "up to a 78% find rate against LinkedIn data" (vendor, Sep 2024 own test). It is not a contact database. — [JMC data-source page](https://jaymountconsulting.com/data-sources/kitt); [GTM Directory](https://thegtmdirectory.com/tools/kitt); [OrbiSearch comparison](https://orbisearch.com/compare/kitt)
- FullEnrich claims ~80% find rate (vendor). The independent N=20,000 mixed-B2B test (Dropcontact-run) gives 48.3% with 3.6% bounce. Its own docs say ~40% bounce on unresolved catch-alls. — `context/research/email-finder-quality-evidence-2026-09-11.md`; [FullEnrich pricing](https://fullenrich.com/pricing)
- FullEnrich Search marketing claims "95% of any company's headcount" from "20+ aggregated sources" (vendor, unverified). — [FullEnrich Search](https://fullenrich.com/search)
- BetterContact is reported weaker under 20 staff. Icypeas is flagged weak for US Main-Street firms. — `context/research/email-finder-quality-evidence-2026-09-11.md`
- Our measured residual results: Prospeo found 19% of a 954-name hard residual, at 97% verifier pass. Its find rate was 36% on Apify-backed names vs 16% on Exa-only names. — `context/research/people-finder-bakeoff-2026-09-10.md` (E8)
- Catch-all share of our TAM: 211 of 1,090 domains (19%) catch-all, 14% unknown. — `people-finder-bakeoff-2026-09-10.md` (E7). On 337 US trades SMB domains, 64% of servers that gave a definite answer were catch-all. — [SimpleVerifier, 2026-10-03](https://simpleverifier.com/blog/find-emails-for-local-businesses)

### Inferences
- **Discovery vs email:**
  - Discovery + email: FullEnrich, BetterContact, LeadMagic, Icypeas, Surfe, Clay.
  - Email only: Enrow, Kitt, Wiza (API).
  - All the discovery databases are LinkedIn-derived. Expect their names to overlap Apify's live LinkedIn roster heavily, so they are not a source of the L2/L3 people we miss.
- **LeadMagic Employee Finder** costs ~$0.0004–0.001 per employee, vs Apify Short roster at $0.004 per profile. It is a candidate to *replace* Apify for names at lower cost, if its freshness holds. BetterContact Lead Finder search costs nothing until an email is found. These are replacement candidates, not additive name sources.
- **The additive value of aggregators is the email layer.** Running a pay-on-found waterfall (FullEnrich or BetterContact) on the ~2 banked-but-unemailable names per account, plus Kitt on catch-all domains, is the most direct way to raise emailable people per account.

### Gaps
- No vendor publishes a find rate for 11–50-staff firms or for property management. Benchmarks are mixed-B2B lists run by competitors.
- BetterContact Starter ($15) credit count; Icypeas per-result Find People cost; Surfe API tier price: not visible on fetched pages.
- Whether FullEnrich Search or BetterContact Lead Finder return people at 11–50 PM firms that Apify misses: unmeasured.

---

## Q4. Practitioner evidence (2025–2026) on what works for SMB / local-business prospecting at a few thousand accounts

### Takeaway
Practitioners targeting local businesses have converged on the same stack:
- Maps or a directory gives the account list.
- A cheap LinkedIn-matched database is checked first.
- Then the company website is scraped and read by an LLM, then a Google search.
- Then an email waterfall, double verification, and catch-alls sent separately.

Owner-name find rates of ~65–75% are reported. Owner email rates land around 30–60%. Almost all of this evidence is about owners (L4), not managers.

### Cited Findings
- 10,000 Google-Maps businesses → 7,542 owner names (75%) and 3,246 emails (32%). Method: LinkedIn match on the Maps domain first, then a Claude-built fetcher reading the homepage plus up to 20 linked pages, then Google Search and AI Overview via OpenWeb Ninja, then a second AI verification pass. Emails via Prospeo, then Smartlead, then the website. — [Ghiles Moussaoui, 2026-08-25](https://www.linkedin.com/posts/ghiles-moussaoui-b36218250_how-i-use-claude-code-and-google-maps-for-activity-7497980252485287936-0Ajb)
- A six-step owner waterfall behind "$3M+ in pipeline" for local businesses:
  - Owner names: LinkedIn via BlitzAPI → Yelp → website about/team/staff pages → Google "[business] owner [city]" → Facebook → state business registry.
  - Email verification waterfall: BlitzAPI → LeadMagic → Icypeas → Prospeo → MillionVerifier → BounceBan for catch-alls.
  - On local owners, "accuracy drops to 70-80%" in Apollo/ZoomInfo.
  — [Adam Abdur Rahman, 2026-06-03](https://www.linkedin.com/posts/adamrahman1_the-tech-stack-powering-3m-in-pipeline-activity-7467938665311260673-AX-t)
- A four-source owner-email waterfall in strict cost order: website scrape → Hunter → AI web search → verified pattern guess. "Search engines … bot-blocked fast", so they moved to APIs. — [Ardeshir Kohnouri, 2026-07-26](https://ardeshir.ai/writing/owner-emails)
- Serper Maps → review count as a size proxy → Clay waterfall over website/Facebook for the owner name → Prospeo by domain. Falls back to info@ for small local firms. — [James Barrell, 2026-06-29](https://www.linkedin.com/posts/james-barrell-b92520207_how-we-find-local-business-emails-at-scale-activity-7477303607592402945-gCOi)
- Vendor-published (LocalPipe, sells this service): owner names ~75%, owner/business emails 50–60%, direct phones ~20%. They put Apollo at ~20% names and ~10% emails, and "DIY Clay flows" at ~30%. — [LocalPipe, 2026-08-22](https://www.localpipe.io/blog/enrich-local-business-data-cold-outreach); [LocalPipe, 2026-10-08](https://www.localpipe.io/blog/get-verified-local-business-owner-emails-existing-list)
- Measured funnel on 337 US trades SMB sites (Oct 2026):
  - 52% published any email.
  - 111 used their own domain. Of those, 96 published role addresses and only 19 sites showed a named person's address.
  - 12% of domains had no MX.
  - 64% of definitively-answering servers were catch-all.
  — [SimpleVerifier, 2026-10-03](https://simpleverifier.com/blog/find-emails-for-local-businesses)
- **Our spot check (2026-10-08, n=8, homepage text only, first 2,500 chars).** Sample: random 11–50 batch accounts that had *no* L2/L3 from Apify.
  - triumphpm.com lists 12 named staff on the homepage, including "COO", "Property Manager", "Leasing Director" and "Vacancies Coordinator".
  - circlepointhomes.com names the founder/managing broker.
  - peacepropertiesaz.com shows the owner's direct email (kori@…).
  - winnemacproperties.com names leasing agents in testimonials.
  - The other 4 showed no names in the excerpt. Team or about subpages were not fetched.
  — Exa fetch of the 8 homepages; account list from `context/history/batch-index.jsonl`
- Prior REPORTED figures (Aug 2026 research): company team pages hit ~50–70%, BBB principal contacts 8/8 in a sample, and Google-search-then-verify gives 80%+ decision-maker hits on local SMBs. — `context/research/prospecting-research.md`

### Inferences
- Every independent practitioner stack puts the **company's own website first** among non-LinkedIn sources, and every one treats Exa or Parallel as optional tails at best.
- Owner/L4 is the easy level on the open web, and we already have L4 at 89% of accounts. The open-web lever that matters for us is **team or about pages listing property managers, leasing managers and ops heads** (L2/L3). PM firms market staff to owners and tenants, so team pages are plausibly common. The 1-in-8 homepage-only hit is a floor, not an estimate.
- Catch-all handling is mandatory in any design: 19% of our TAM, up to 64% in trades SMBs.

### Gaps
- No practitioner data on **non-owner** (L2/L3) discovery at local SMBs. Every published number is owner-focused.
- No PM-specific team-page prevalence measurement. Our n=8 homepage check is directional only.

---

## Ranking by emailable people per 11–50 PM account (coordinator priority, 2026-10-08)

### Takeaway
Ranked by expected extra emailable people per 11–50 account, with Apify kept as the base:
1. **Email waterfall on names already banked** (stack). About +0.3–0.6 per account at ~$0.005–0.06 per extra emailable person. Highest certainty, because ~2 named-but-unemailable people already sit in the bank per account.
2. **Company website team/about-page extraction with an LLM** (stack). About +0.3–1.0, and it is the only option that mainly targets the missing **L2/L3**. ~$0.01–0.30 per extra emailable person.
3. **Agentic per-account research tail: Parallel Task or Exa Agent** (stack, after #2). About +0.2–0.6 at $0.05–0.35.
4. **Serper Google / LinkedIn X-ray + LLM verify** (stack). About +0.2–0.5 at $0.01–0.05.
5. **Exa Websets hop search** (mostly overlaps Apify). About +0.1–0.4 at ~$0.07–0.10 plus a $49–449/mo plan.
6. **Database people-search by domain: LeadMagic, BetterContact, FullEnrich, Icypeas, Surfe, Clay** (replacement candidates for Apify, not additive). About +0.1–0.3 new names.
7. **Openmart owner contacts** (stack for L4 only). About +0.1–0.2 at ~$0.09 per owner email plus a ~$105–149/mo plan.

If #1, #2 and #4 stack as estimated, ~1.07 emailable per account could plausibly reach ~2 or more. Every number here is an estimate to verify on 50 accounts.

### Cited Findings
- Baseline per 11–50 account (measured): 3.04 banked candidates, 1.07 emailable, L3 at 20% of accounts, L2 at 10%, contact success 37%, ~$0.07 per emailable person. — `context/history/batch-index.jsonl` (computed 2026-10-08)
- Learned-convention verification resolves 46% of LinkedIn-roster names vs 13% of Exa-only names. Prospeo adds 19% on the hard residual. — `context/research/people-finder-bakeoff-2026-09-10.md`
- Pay-on-found email prices:
  - Kitt $0.005 — [Kitt pricing](https://trykitt.ai/pricing)
  - Enrow $0.017 — [Enrow pricing](https://enrow.io/en/pricing)
  - FullEnrich $0.035–0.058 — [FullEnrich pricing.md](https://fullenrich.com/pricing.md)
  - BetterContact $0.049 on Pro — [BetterContact pricing](https://bettercontact.rocks/pricing/)
  - Exa Agent $0.02 — [Exa pricing](https://exa.ai/docs/admin/pricing)
- Per-account research prices:
  - Parallel Task core $0.025 — [Parallel pricing](https://parallel.ai/pricing); [DeepWiki](https://deepwiki.com/parallel-web/parallel-llms-txt/5.6-generator-tiers-and-pricing)
  - Exa Agent $0.012–1.00 — [Exa pricing](https://exa.ai/docs/admin/pricing)
  - Firecrawl JSON scrape 5 credits/page — [Firecrawl billing](https://docs.firecrawl.dev/billing)
  - Serper $0.30–1.00 per 1k — [serp.fast](https://serp.fast/tools/serper-dev)
- Websets: 10 credits per verified person + 5 per email; $49/8k or $449/100k credits. — [Websets billing](https://websets.exa.ai/billing)
- LeadMagic Employee Finder 0.05 credit per employee; Role Finder 2 credits per person found. — [LeadMagic docs](https://leadmagic.io/docs/v1/credits)
- Openmart owner email 3 credits (~$0.09). — [Openmart pricing](https://www.openmart.com/pricing)

### Inferences
Per-option estimates. "Extra emailable" = additional named people with a usable work email per 11–50 account on top of today's 1.07. These are estimates built from the measured rates above, not measurements.

| Rank | Option | Stack or replace | Extra emailable / account (est.) | Levels gained | Cost / account | Cost / extra emailable person | Evidence strength |
|---|---|---|---|---|---|---|---|
| 1 | Email waterfall on banked unemailable names: FullEnrich or BetterContact pay-on-found, plus Kitt on catch-all domains | **Stack** (after Findymail + pattern) | +0.3–0.6. ~2 unemailable names/acct × 15–30% residual find rate (Prospeo got 19% on a harder residual) | All, mostly L1/L3/L2 already banked | $0.02–0.04 | $0.005–0.06 | Medium: our residual tests + independent mixed-B2B N=20k |
| 2 | Website team/about/contact page fetch + LLM extract (own fetch + Haiku-class model, or Firecrawl map + JSON scrape, or Exa /contents) | **Stack**: new non-LinkedIn names, domain-anchored | +0.3–1.0. Assumes 30–50% of accounts list 3–8 named staff × ~37–46% email resolve, plus occasional published direct emails | **L2/L3** (property manager, leasing manager or director, COO) and L1 | $0.005–0.08 | $0.01–0.30 including email lookup | Low–medium: n=8 spot check (1 full staff list on homepage alone), practitioner consensus, prior REPORTED 50–70% |
| 3 | Parallel Task (core) or Exa Agent (low/medium, `input.data` = domain + LinkedIn URL, max 4 people, verify-on-website instruction) on accounts still short after #2 | **Stack** as tail; overlaps #2 sources | +0.2–0.6 | L4 plus some L2/L3 | $0.025–0.12 (+$0.02 per Exa email) | $0.05–0.35 | Low: one comment says Parallel beat Exa for owners; another practitioner says neither paid off per owner |
| 4 | Serper Google: "owner/property manager/leasing manager" + company + city, plus `site:linkedin.com/in` X-ray by company name; LLM verifies against domain and city | **Stack**: catches LinkedIn profiles not linked to the company page, which Apify's roster misses | +0.2–0.5 | L4 most, some L3/L2 | $0.003–0.01 + LLM | $0.01–0.05 + email | Medium for owners (practitioner 65–80%), low for L2/L3 |
| 5 | Exa Websets hop search over imported company URLs (`relationship` = current leasing/PM/ops staff, limit ≤10) + email enrichment | Mostly **overlaps Apify** (same LinkedIn-heavy index); partial stack | +0.1–0.4 | L2/L3 if indexed | ~$0.15–0.30 at 2–3 people/acct | ~$0.07 (Pro) to $0.10 (Starter) + plan floor | Low: no SMB precision data; the 13% collision issue only partly addressed |
| 6 | DB people search by domain: LeadMagic Employee Finder, BetterContact Lead Finder, FullEnrich Search, Icypeas, Surfe, Clay search | **Replace** Apify as name source if cheaper and fresher; little additive | +0.1–0.3 new names | Same as Apify | $0.001–0.02 (search) + email | Cheapest names, but few new | Medium that names overlap (shared LinkedIn substrate); freshness unmeasured |
| 7 | Openmart `find_people` (domain → up to 8 "owner or decision maker") | **Stack** for L4 email only | +0.1–0.2 (we already have L4 at 89%) | L4 | ~$0.09 per owner email + $105–149/mo plan | ~$0.09–0.15 | Low: vendor claims only |
| — | Clay (Growth for HTTP API) | Replace-orchestration; adds no new substrate | n/a | n/a | $446–495/mo floor + credits | n/a | Ruled out on cost and shape (matches Aug 2026 verdict) |
| — | Perplexity Sonar | n/a | n/a | n/a | n/a | n/a | Retired 2026-09-27 |

- **Why #1 ranks first:** we already have the names. The bank holds ~3 people per account but only ~1 is emailable. Pay-on-found finders charge nothing on a miss, so the downside is near zero.
- **Why #2 is the strategic one for L2/L3:** it is the only source that does not depend on someone keeping an up-to-date LinkedIn profile linked to the company page. It is domain-anchored, which kills the Exa name-collision problem, and the names it returns are exactly the titles we miss. Names found on a company's own site should verify by convention at least as well as Apify names (46%), because they are real staff at that domain. That is an inference.
- **Stacking order suggested by the evidence:**
  1. Apify roster (keep)
  2. Website team-page extraction
  3. Serper X-ray / owner search for the rest
  4. Parallel or Exa Agent only for accounts still under target
  5. Email: Findymail/pattern → FullEnrich or BetterContact → Kitt on catch-alls

  This matches the practitioner consensus (LinkedIn-matched DB first, then site, then Google, then waterfall).

### Gaps
- Every "extra emailable per account" figure above is an estimate. The cheapest way to replace them with numbers is one 50-account test on the 70 "no L2/L3" accounts:
  - (a) team-page extraction, free tiers
  - (b) Serper, with 2,500 free queries
  - (c) Parallel Task, 5,000 free requests/mo
  - (d) Exa Agent and Websets, with the $10–20 free Exa balance and 1,000 Websets credits
  - (e) FullEnrich and BetterContact, 50 free credits each, on banked unemailable names
  - (f) Kitt free tier on catch-all domains
- No data on how many named people per 11–50 PM website team page, or how often PM sites publish direct staff emails.
- Whether LeadMagic or BetterContact rosters are fresher or broader than Apify's live LinkedIn roster at 11–50 accounts: unmeasured.
