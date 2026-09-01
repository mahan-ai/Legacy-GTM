# Account-Based Prospecting for Agents — Deep Research (2026-08-07)

Question: an agent gets 50 named accounts/day (US property-management SMBs, 10–200
employees), must find the decision-makers at each (owner / broker / director of PM /
ops), and write them to Attio. Enrichment is solved. What is the best mechanism for
the *people discovery* step?

Six research streams ran in parallel via Exa: (1) people-data APIs, (2) AI-native
search, (3) browser agents + LinkedIn, (4) GTM platforms, (5) niche PM-industry
sources, (6) practitioner ground truth. Claims below are tagged where it matters:
VERIFIED (vendor docs / court records / directly fetched pages), REPORTED
(practitioner or third-party accounts).

---

## The verdict

**The best mechanism for this niche is not any single vendor — it is a cascade,
deterministic-first, agentic-search tail** (the same shape as the ingest pipeline):

1. **State broker-license data** (bulk files, pre-ingested, local join) — every PM
   firm legally must name a designated broker; in small firms that person is usually
   the owner. ~90–100% structural coverage in licensed states. Free, legally the
   cleanest source in this entire research.
2. **Company team page** fetch + LLM extract (~50–70% hit rate).
3. **BBB "Principal Contacts"** lookup (8/8 spot-checked profiles named the owner
   with exact title).
4. **Agentic web search tail** (Exa people index or Google-search-then-verify) for
   whatever is still missing + currency verification. Published hit rates on local
   SMBs: 80%+ (REPORTED, practitioner).
5. **Cheap roster API** (LeadMagic Employee Finder, ~$0.001–0.003/person) only for
   the larger accounts (50+ employees) where LinkedIn coverage actually works.

All-in cost: **~$0.05–0.15/account → under $10/day at 50 accounts/day.**

Why not the obvious approaches: the LinkedIn-derived substrate that Apollo, PDL,
Coresignal, ZoomInfo, Lusha, and every "people database" share **structurally misses
this niche** — ~50% of local-SMB decision-makers have no LinkedIn profile
(REPORTED, multiple sources); Apollo matched 61% of 1–9-employee and 81% of
10–49-employee businesses (REPORTED benchmark), with titles 4–9 months stale. The
vendors differ on price (1000x spread) but not on coverage — they all drink from
the same well, and the well doesn't contain small local companies.

The spot-check that proves it: **Brun Property Management** (Knoxville, ~5 staff,
800 units). Website names nobody. LinkedIn nearly useless (two different "Marc
Brun"s in TN, bare profile, 9-follower company page). But: NARPM member directory →
hit; BBB → "Marc Brun, Owner/Broker"; Birdeye review replies → signed
"Marc Brun - marc.brun@brunpm.com". The niche sources found the owner *and his
direct email*; the commodity stack found nothing.

---

## Approach 1 — People-data APIs (pass a domain, get employees)

The "find people at company X" call has collapsed to fractions of a cent. The
premium vendors charge 100–1000x more for the same LinkedIn-derived rosters; their
premium is contact data + brand, not better SMB coverage.

| Vendor | Roster call | Cost/person | MCP | Freshness evidence |
|---|---|---|---|---|
| **LeadMagic** | Employee Finder by domain (0.05 cr/employee; free if none found) | ~$0.001–0.003 | Yes, all plans | Live lookup; no static DB (claim) |
| **Prospeo** | /search-person, 500 domains/request | ~$0.001–0.02 | Yes | LinkedIn-derived |
| **CompanyEnrich** | /people/search (free Preview API) | ~$0.002–0.02 | Yes | Unproven, newer vendor |
| **Explorium** | fetch-prospects via AgentSource MCP — most agent-native design (sample previews, cost display, session memory) | ~$0.03–0.04 | Yes, best UX | 50+ sources (marketing) |
| **Apollo** | mixed_people/api_search — $0 per search on a $59/mo seat | ~$0 + seat | Yes (OAuth, 27+ tools) | ~Quarterly; SMB stale 4–9 mo (REPORTED) |
| **Forager.ai** | person_role_search | ~$0.015–0.022 | No | ~3-week full recrawl (best-in-class claim) |
| **Coresignal** | Free ES search + paid collect (agent-friendly: look before you pay) | $0.07–0.39 | Yes | SMB records 3–4 mo old (REPORTED) |
| **PDL** | Person Search (ES/SQL) | $0.20–0.28 | Community only | Monthly index rebuild (VERIFIED) |
| **ZoomInfo** | Person Search API | $0.50–2.00; ~$50k/yr floor (REPORTED) | Unconfirmed | 44% match on micro-SMBs; 6+ mo stale |
| **Cognism** | DaaS, custom | $15k+/yr platform floor | No | EMEA-focused |

Takeaways: (a) if a LinkedIn-substrate call is needed at all, LeadMagic/Prospeo
price it near-free; (b) Explorium and Apollo have the most mature MCPs; (c) no
vendor in this class fixes the niche-coverage ceiling.

## Approach 2 — AI-native search (agent researches the open web)

- **Exa** — deepest product surface for people-finding: `/search` with
  `category: "people"` (1B+ profiles, weekly refresh, structured work history per
  result, $7/1k requests); **Websets** (agentic list-builder: CSV of companies in,
  LLM-verified people out with reference links; $49/mo Core, $449/mo Pro,
  ~$0.05/verified person); **Agent API** ($0.10–0.50/run, documented use case is
  literally "find companies, then find their decision makers"); MCP server.
  Production AI-SDR customers (11x: 7.2M searches; monday.com). Caveats: reported
  missing-data complaints on Websets prospecting output; a competitor benchmark
  (Linkup, vendor-run but reproducible repo) showed 56% correct-person on people
  enrichment — **verify, never trust one source**.
- **Parallel.ai** — best per-entity economics: Task API core processor =
  $0.025/account with per-field citations + confidence; Task Groups for daily
  batches; Entity Search $0.005 for up to 100 people candidates. Zero independent
  prospecting evidence yet; people search is a 2-month-old beta. Worth a bake-off.
- **Firecrawl** — the team-page arm: `/map` domain → find /team page → `/scrape`
  with JSON schema ≈ $0.005/account when a team page exists; `/agent` covers the
  no-team-page case at ~$0.08–0.42/run. No people index — blind when the web page
  doesn't exist.
- **The Google layer** (Serper $0.30–1.00/1k, SerpAPI, Brave, Tavily, Linkup) —
  LinkedIn X-ray + "owner of {company} {city}" searching still works and is still
  standard practice; a practitioner reports **80%+ decision-maker hit rate on
  local-service SMBs** with a search-then-verify prompt (REPORTED). Volatility is
  real: Google's SearchGuard broke nearly every SERP scraper overnight in Jan 2025;
  Google sued SerpAPI Dec 2025 (DMCA claims largely dismissed Jul 2026, amending).
- Working stacks doing this today: Claude Code + search MCPs at ~$2–8 per 50-account
  run (REPORTED, open-source template exists); Claude+Websets→Clay→CRM (first run
  found zero prospects — criteria phrasing has a learning curve).

## Approach 3 — Browser agents / LinkedIn automation

- **Enforcement climate**: LinkedIn escalated to vendor-level action —
  **it deleted HeyReach's company page and banned its founder in March 2026**
  (REPORTED, two corroborating sources). Proxycurl was sued and shut down July 2025
  (VERIFIED). LinkedIn's production JS probes ~4,900 known extension IDs, growing
  ~12/day (REPORTED with code evidence). Practical rule from the court record:
  fake accounts + resale = lawsuit territory; your own paid seat at moderate
  volume = account-restriction territory (contract, not criminal). Bright Data's
  logged-out public scraping is the only judicially blessed model (Meta v. Bright
  Data, 2024).
- **Viability at 50 accounts/day**: research-only actions (views/searches) are the
  most tolerated class; consensus safe envelope is ~80–150 profile views/day/seat.
  50 accounts × 3–5 page loads ≈ the ceiling for one seat; fine split across two.
  The only longitudinal practitioner datapoint runs ≤20 actions/day (one month,
  zero warnings). Untested-in-public at 50/day on one seat. Never on the personal
  founder account.
- **Cost reality**: vision/computer-use agents ≈ $1.50–3/account (not competitive).
  Scripted browser (Stagehand/Playwright on Browserbase $20–99/mo, Kernel ~$0.06/hr,
  Airtop — the only vendor with first-party LinkedIn auth-persistence recipes) ≈
  $0.02–0.10/account.
- **The shortcut**: account-based LinkedIn APIs run the stealth cloud browser on
  your own Sales Nav seat and expose "search people at company X" as one HTTP
  call — **Unipile €49/mo (unlimited calls) or Linked API $74/mo (has MCP + CLI
  for agents)**. Same risk profile as the DIY browser, none of the build.
- **HeyReach's own API is send-only**: campaigns, lists, inbox, webhooks, MCP — but
  it cannot run a Sales Nav search programmatically. Discovery must happen upstream;
  push finished lead lists into HeyReach lists/campaigns via its API.

## Approach 4 — GTM platforms

- **Clay** — now genuinely headless (2026): build a "find 3 decision-makers at this
  domain + email waterfall" function once in the UI, trigger per-account via
  `POST /routines/{id}/run`, webhook back. Native bidirectional Attio integration
  (March 2026). But: HTTP API requires Growth ($446+/mo), realistic spend
  $450–900/mo with discipline, credit-burn horror stories are the #1 complaint
  (a 500-row table with one AI column = 12,500 credits), 4–6-week learning curve,
  and Claygent-via-credits is 15–50x the cost of your own model key (REPORTED,
  practitioner-verified). Wrong shape for 50/day small-TAM.
- **Attio itself** — shipped agent Workflows (June 2026), web-research attributes
  with citations, and a hosted MCP (23 tools, reads auto-approved / writes
  confirmed). **It cannot discover net-new people** — enrichment only decorates
  records you already have. But it can host orchestration: Attio Workflow → external
  MCP block → write records is architecturally supported today.
- **Explorium / Ocean.io** — the two credible "data-for-agents" rentals. Explorium:
  prepaid credits, ~$135–180/mo at this volume, purpose-built MCP. Ocean.io:
  cheapest credible API-first option ($32/mo entry, ~$0.064/credit,
  people-at-domain endpoint, likely <$100/mo). Both unproven on this niche — test
  with free tiers.
- **AI SDRs (11x, Artisan, AiSDR…)** — discredited as a category: 70–80% of 11x
  customers used break clauses within 3 months (REPORTED via TechCrunch);
  documented fake-customer claims; verified first-person accounts of 7,000–20,000
  sends producing zero meetings. None sells its research layer as a standalone API.
  The failures are overwhelmingly in the *sending* layer — which is exactly the
  part not being bought here.

## Approach 5 — Niche property-management sources (the differentiator)

| Source | Hit rate | What you get | Posture |
|---|---|---|---|
| **State broker/PM license DBs** | ~90–100% structural (every firm must name a broker; usually the owner in small firms) | Person name ↔ firm affiliation | Statutory public records. **FL** (weekly CSVs incl. CAM/HOA managers), **CA** (daily licensee ZIP with broker↔corp relations), **TX** (bulk file + Socrata API; contact fields redacted per SB510), **AZ/OH/CO** (bulk/roster downloads), **MT/SC/OR** (standalone PM licenses; SC's "Property Manager-in-Charge" is a literal decision-maker flag) |
| **Company team pages** | ~50–70% | Names, titles, bios, sometimes emails | Probe /about, /team, /our-team, /staff → LLM extract |
| **BBB profiles** | ~70–80% of firms with profiles; 8/8 sampled had owner name + exact title | "Principal Contacts" + DBA names (helps entity-match back to license data) | Public pages; BBB ToS prohibits bulk scraping — per-account lookups low-risk in practice |
| **NARPM directory** | ~15–25% of PM companies; ~100% quality when present (5,529 publicly listed members, enumerable GET params) | Owner-skewed members: name, designations, company, address, phone, bios | **Explicit anti-solicitation ToS with legal threat** — the only source here with one. Decide consciously; don't automate casually |
| **Review-reply signatures** (Google/Birdeye/Yelp) | ~30–50% | Owners sign replies — sometimes with direct email | Public; cheap confirmation signal |

Bonus layers: PM-software footprints (`*.appfolio.com`, `*.managebuilding.com` links
confirm an operating PM company + tech stack); AppFolio/Buildium case-study
libraries and TrustRadius/G2 reviewer identities (name + title + company);
NARPM Broker/Owner conference speaker pages (~60+ named owner-operators) and
NARPM Radio episode descriptions (parseable Podbean feed) as high-intent seed
lists; Colorado's HOA registry names the management company + designated agent
with email, downloadable. Niche list vendors exist: PropertyManagerLists.com
(29K PM companies, $99/state, $799 nationwide — coverage uneven, sample first),
Openmart (40K PM companies, owner contacts, weekly refresh).

## Approach 6 — What practitioners actually run (mid-2025 → 2026)

Ten real stacks documented (all cited in stream notes). The convergent
architecture:

> Deterministic data layer (cheap APIs / registries / MCP source) → LLM agent for
> research, scoring, tail cases → scheduled orchestration (cron / GitHub Actions /
> n8n) → CRM as system of record via API/MCP → **human gates the send**.

Representative datapoints:
- Solo founder: Claude Code skills + Apollo API + **Attio MCP** + Perplexity;
  rejected Clay as "too UI-heavy and too expensive" (VERIFIED writeup).
- Anthropic's own US mid-market sales lead: Claude Cowork scored a 4,000-account
  book overnight with per-dimension rationale (VERIFIED first-person).
- Clay's largest agency user splits work: Claude Code for TAM building + email
  finding, Clay only for final-mile delivery/rate-limit queuing; scrapes Google
  Maps + websites for SMB owner extraction — because that's where SMB owners are.
- DIY builders at $47–500/mo replacing $1,800–5,000/mo platforms; ~2–3 hrs/mo
  maintenance (breakage: webhook schema drift, rate limits).
- Survey of 200 GTM operators: 79% of Claude Code users build SDR research tools;
  only 27% replaced an existing tool — Claude Code orchestrates the stack rather
  than replacing it.

Recurring failure modes: LLM-fabricated LinkedIn URLs (5–30% — always load-check),
single-source trust (every benchmark disagrees; multi-source agreement is the QA),
credit-metered platform markups (4–50x vs direct keys), autonomy collapse (the AI
SDR postmortems), and undefined ICP amplified by an agent (14k messages → 5
replies).

---

## Recommended architecture (v1)

Per account, stations in order — stop as soon as 1–3 people are confirmed by 2+
independent sources:

1. **License join** — pre-ingested state bulk files → designated broker/PMIC name.
2. **Team page** — probe standard URLs, LLM-extract name/title pairs.
3. **BBB + review-signature scan** — principal contacts, confirmation, DBA names.
4. **Agentic search tail** — Exa people-category search (or Serper+verify) for
   gaps; verify currency of everyone found ("still there?").
5. **Roster API fallback** — LeadMagic employee-finder for 50+ employee accounts.
6. **Write** — merge-safe into Attio (existing `attio.py`); queue segment →
   HeyReach list via its API. Log evidence per person (source URLs, confidence).

Economics: ~$0.05–0.15/account fully resolved → **<$10/day**. No subscriptions
except possibly Exa PAYG and a LeadMagic starter pack. No LinkedIn account at
risk. Every station emits evidence, so the loop is auditable — same philosophy as
the ingest pipeline (deterministic first, model for the tail, dry-run by default).

## Addendum (2026-08-07): CBP size-class distribution vs the Notion TAM analysis

Luka's Notion "Property Management TAM Analysis" (~380–410K office contacts,
78.9K employer businesses, 707.7K workers) verifies at the aggregate level —
pulled the raw Census CBP 2023 file (cbp23us.zip, NAICS 53131, US, all LFOs):
78,886 establishments, 707,721 employees. But the size-class split changes the
operating conclusion:

| Employees | Establishments | Workers |
|---|---|---|
| <5 | 51,361 (65%) | 88,384 |
| 5–9 | 15,202 (19%) | 97,959 |
| 10–19 | 6,660 (8%) | 88,359 |
| 20–49 | 3,521 (4.5%) | 104,153 |
| 50–99 | 1,196 | 82,564 |
| 100–249 | 678 | 102,593 |
| 250+ | ~268 | 143,709 |

- Only **~12,300 establishments have 10+ employees** — the floor implied by a
  "3–5 contacts per account" depth requirement. 65% of the "real businesses"
  can't yield that depth.
- **47% of the workforce sits in 50+ employee establishments** (the
  Greystar/FirstService platform world) — excluded if the ICP is SMB.
- CBP counts *establishments* (offices), not firms — multi-office platforms are
  counted once per office, so the firm count is somewhat lower still.
- Practical outreach TAM for a 10–200-employee ICP: ~12K accounts × 3–5 people
  × findability ≈ **40–60K contacts**, ~10–15% of the 380–410K workforce
  ceiling. At 2K contacts/day that is a 20–30 day full sweep — the
  build-once/refresh-forever architecture is the whole engine, not an option.

### Master contactable table (Luka's 3-level ICP model, 2026-08-07)

ICP decision: **10–250 employees** (12,055 establishments; residential 8,927 /
commercial 3,128 per CBP 531311/531312 split). Person model: 5 departments
(leasing, PM/fulfillment ops, maintenance, + finance & BD at larger firms) ×
3 levels — L1 doers (champions/influencers), L2 dept heads/directors
(decision-makers), L3 C-suite/owners (budget). Bottom-up ABM: all levels are
outreach targets. Findability baked in (owners ~90%; directors 60–80%; licensed
doers via state rosters ~50–70%; maintenance doers 20–40%).

| Size (companies) | L1/co | L2/co | L3/co | Tot/co | Tier total | ~Units/co | ~Rev/co |
|---|---|---|---|---|---|---|---|
| <5 (51,361) | 0–1 | ~0 | 1 | 1–2 | ~51–103K | 75–300 | $200–500K |
| 5–9 (15,202) | 1–2 | 0–1 | 1 | 2–4 | ~30–60K | 250–700 | $550K–1.1M |
| 10–19 (6,660) | 4–8 | 1–2 | 1–2 | 6–12 | ~41–79K | 550–1,400 | $1.1–2.1M |
| 20–49 (3,521) | 10–16 | 3–4 | 1–2 | 14–22 | ~50–77K | 1,200–3,000 | $2.4–4.5M |
| 50–99 (1,196) | 21–33 | 4–5 | 2–3 | 27–41 | ~32–49K | 2,800–7,000 | $5.5–10M |
| 100–249 (678) | 42–70 | 5–8 | 3–4 | 50–82 | ~34–56K | 6,000–15,000 | $12–23M |
| 250–499 (182) | 60–110 | 8–12 | 3–5 | 70–125 | ~13–23K | 14,000–35,000 | $28–52M |
| 500+ (~86) | 100–200 | 12–20 | 4–6 | 115–225 | ~10–19K | 40,000+ | $80M+ |

ICP (10–249) level totals: L1 ~115–195K · L2 ~26–38K · L3 ~15–26K →
**~160–260K contactable**; decision-layers-only (L2+L3) ≈ 47–65K. Unit/revenue
anchors: ~40–100 doors/employee (NAA staffing standard vs lean SFR),
~$1.5–2.5K/door/yr (≈$80–150K revenue/employee; commercial ~$255K/employee per
Vertical IQ).

Open items before building:
- Bake-off on 50 known accounts: Exa people-search vs Parallel Task vs
  Serper+verify for the tail station (measure correct-person rate, not vibes).
- Sample PropertyManagerLists/Openmart against the same 50 to decide if a
  purchased lookup table beats live resolution.
- Decide the NARPM posture (explicit ToS threat) — recommend manual-only.
- Verify TN/NC/GA license bulk availability (top target states).
