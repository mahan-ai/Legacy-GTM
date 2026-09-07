# Company-search tools for TAM mapping — deep research · 2026-09-05

Four parallel research passes (M&A-grade engines · practitioner consensus ·
AI-native search · SMB coverage benchmarks), run after the Instantly
people-search lanes hit exhaustion (~4,900 companies extracted, best vein 80%
consumed). Question: what is the best company-level discovery engine for
exhaustive niche mapping (PM now, a new niche every month)?

## The convergent answer

Three of four passes independently landed on the same immediate move, and the
practitioner consensus is unambiguous: **for local-SMB niches, company
discovery comes from industry directories, registries, and maps — not from
B2B contact databases.** Apollo/ZoomInfo-class tools held 12–15% of the
companies practitioners needed in offline verticals; even Clay's own team
says their native DB is weak on SMB and points at Maps/Openmart.

## The stack, ranked by cost-effectiveness for gtm-hub

1. **AllPropertyManagement.com scrape via Apify** (~$5–20, hours):
   ~49,000 US PM companies self-listed in the industry's national directory —
   name, site, property types, address. Existing actors
   (`scrapesage/property-management-leads-scraper` with `scrapeNationwide`,
   `piotrv1001/all-property-management-scraper`). The single biggest coverage
   jump available at any price. Caveat: skews to firms that list themselves;
   needs size enrichment.
2. **Exa Websets API** (~$540 for 10k verified companies; we already have
   Exa): natural-language company search with LLM verification, billing only
   per verified match (10 credits/hit, misses free). 1,000 results/webset cap
   → split by state (~51–150 runs). No native headcount field — add an
   enrichment column (2 cr/row). Third-party benchmark: 19.6% recall / 83.7%
   precision on event-type queries (only independent number that exists);
   recall for company enumeration unpublished — spot-check against the
   directory scrape.
3. **Google Maps categories via Apify** ($4–6 per 1,000 places): the
   practitioner default for local-business TAM. Use Maps categories not
   free-text; filter to has-website. Gap-filler behind 1–2.
4. **Registries** (state broker licenses; no PM-specific rosters exist —
   ARELLO/RELD aggregate 4.4–4.9M individual licensees): the denominator and
   honesty meter, as per the August plan. Individual-level; heavy filtering
   to reach company level.
5. **Data Axle** (free AWS Data Exchange samples first): the only SMB-depth
   source with independent validation (Forrester Wave Leader Q1 2026,
   phone-verified records). Mail/phone-oriented; >20% email bounce reported.
   Supplement, not primary.

## Skip list (with reasons)

- **Openmart** — coverage claims (87–91% match) are its OWN blog post; zero
  G2 reviews, one negative Trustpilot alleging chargebacks; 18-month-old
  company. Free-tier test only; never a paid bet without self-validated
  match rates.
- **Ocean.io** (weak US/SMB, G2 3.1, 5% ICP match reported) · **Keyplay**
  (scoring layer, no discovery) · **Grata/Inven/SourceScrub/Cyndx** ($15–60k/yr
  PE tools; Grata is the best-in-category if budget ever allows) ·
  **Coresignal/PDL/UpLead/D&B** (LinkedIn-indexed, reproduce the Apollo gap)
  · **Clay/Persana/Unify/ZoomInfo GTM** for discovery (enrichment layers over
  the same databases; Clay stays valuable downstream).
- **NARPM/IREM directories** — small (5.5k individuals / ~450 firms), terms
  prohibit scraping.
- New entrants to pilot cheaply later: **Serava.AI** ($199/mo, names PM as a
  vertical, registry-driven, no API), **Vemra** (license-verified local graph,
  $0.01/call MCP), **Canonical.ai** (Exa competitor, claims near-zero index
  overlap with Exa — different misses).

## The TAM denominator, corrected

Best-methodology estimate of ALL US third-party PM companies: **~31,000**
(Peter Lohmann 2026-08, derived from 2024 Rental Housing Finance Survey:
~6.9M third-party-managed doors ÷ ~220 doors/company). By doors: <25 doors
~9k · 25–99 ~8k · 100–499 ~10k · 500–1,999 ~2.8k · 2,000+ a few hundred.
The census 6,724 (SUSB 10–249 employees) and the doors-based bands don't
reconcile cleanly — the true 10–250-EMPLOYEE third-party population may be
**3–7k firms**, meaning our ~1,581 held third-party accounts could already be
25–50% of the real market. Solo-filer counts (253k) and IBISWorld's 340k are
noise — never use them. AppFolio's 22,751 customers (Q2'26 10-Q) is a useful
software-side cross-check.

## Sourcing rule (Luka, 2026-09-05)

**Clear domains beat emails at the discovery stage.** The domain is the join
key (Attio resolves on it) and the classification substrate; emails are gravy
that Stage-2 waterfalls can always recover. Never drop a discovered company
for lacking a business email — rows without a derivable domain go through
resolve-then-classify (search the company name+city, verify identity on the
site, then classify) rather than being discarded.

## Execution plan adopted

1. Apify AllPropertyManagement nationwide scrape → dedupe vs ~5k seen →
   classify swarm → import with icp_status (the standing pipeline).
2. Exa Websets state sweep for what the directory misses; spot-check recall
   both ways.
3. Instantly: finish the title-synonym vein opportunistically; retires to
   Stage-2 people-refill after.
4. Registry sweep stays as the denominator project.

Full agent reports: session research, 2026-09-05. Companion catalog:
`account-finder-vendors.md` (2026-08-12) — this doc supersedes its
recommendations where they conflict.
