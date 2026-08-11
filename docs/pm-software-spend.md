# PM Software & Technology Spend — research summary (2026-08-07)

Six Sonnet+Exa research agents (small firms / mid firms / platforms / custom-
software threshold / vendor catalog / services-vs-subscriptions). The full
detail lives in the Google Sheet's **"Software & Tech"** tab (vertical, 5 stage
blocks + maturity ladder + rules). This doc holds the load-bearing conclusions.

## Budgets (recurring SaaS, all-in, midpoints)

| Stage | Doors | Recurring | Services (steady / project-year) |
|---|---|---|---|
| Micro (<5 emp) | 50–250 | ~$19K/yr (~$11/door/mo) | $2K / $4K |
| Small (5–19) | 250–1,200 | ~$80K/yr (~$13/door/mo) | $10K / $20K (migration) |
| Mid (20–99) | 1,200–5,000 | ~$360K/yr @3K doors (~$10/door/mo) | $25K / $30–100K |
| Large (100–499) | 5,000–30,000 | ~$175/unit/yr (→$110 by 25K) | $50K / $80–250K |
| Platform (500+) | 20,000+ | ~$90/unit/yr; IT <1–2% of revenue | $100K / $150–500K |

Real anchor: RL Property Management (700 doors) publishes $77K/yr = 3.9% of
revenue. ProfitCoach benchmark: high-profit firms $10.33/door/mo (3.7%),
low-profit $22 (8.7%) — more tech spend correlates with LOWER profit;
discipline beats scale at every size.

## The custom-software answer (Luka's hypothesis: CONFIRMED)

No organically-grown PM company under ~5,000 doors builds bespoke software.
The ladder: spreadsheets (→150 doors) → Zapier/Airtable glue (→1,000+; Lohmann
runs 700 doors on it) → paid consultants ($2.5K–$25K projects; $40–90K ops
layer at 800–1,000 doors) → first tech FTE at 2,000–12,000 units ("Systems
Manager" $70–175K — admin+BI, not engineering) → real product engineering only
at 25K–60K+ units, and always thin layers (data warehouse, portals) ON TOP of
a commercial PMS. Evernest renewed AppFolio at 23K doors. "Platform builders"
(Darwin, Mynd, Poplar, Great Jones) were VC-funded software companies from day
one — different species. Failure file: Great Jones (brand collapsed), Castle
(folded), Tropicana (60 errors/mo), Atria (dead <1yr), Fortress V1 ($350K
scrapped at 20K units).

AI-era shift (2025–26): task-level internal tools have democratized (a
25-person firm's marketing manager shipped an iOS app with GPT-4o; $50 of AI
tokens replaced a 5-figure integration quote) — but platform-level builds have
not moved down. 85% of PM AI use is general ChatGPT/Claude seats (IREM
n=1,827).

## PMS market share by stage (added 2026-08-07, 5-agent research)

Full table in the sheet's "PMS by Stage" tab. Headline shares (midpoints;
derivations from surveys, SEC filings, 26-firm named census, job postings —
no unbiased size-segmented survey exists):

- **<5 emp**: Buildium 32 / DIY tools 22 / DoorLoop 18 / Rentec 9 / AppFolio 7
  (50-unit minimum excludes tiny firms by design)
- **5–19**: Buildium 30 / AppFolio 27 (crossover at 150–200 doors) / DoorLoop
  11 / Rentvine 9
- **20–99 (flagship)**: AppFolio ~48 / Rent Manager 14 / Buildium 9 (losing) /
  Propertyware 9 (collapsing — forced-migration emails Aug 2024) / Yardi 7 /
  Rentvine 6 (fastest riser)
- **100–499**: AppFolio 35 (ceiling ~15–20K doors; Evernest 32K = custom) /
  Yardi 27 / proprietary 17 / mixed 17
- **500+**: Yardi 60 / RealPage 17 / Entrata 12 / proprietary layers 10;
  **multi-PMS is the norm** (Greystar: 3 Yardi instances; PURE: 30 regional
  PMS instances; avg firm runs 6–10 tools)

Unit-share bars (overlapping, not a pie): Yardi ~15M, MRI 15.6M (intl-heavy),
AppFolio 9.5M (SEC), RealPage-combined 9M, Rent Manager 5.5M, Entrata 2.5M
(S-1). Key traps: RealPage's antitrust list = revenue-management adoption, not
PMS; employee count ≠ door count; SEO sites circulate fabricated NARPM survey
stats (two agents independently caught them).

Migration flows to track as trigger events: Propertyware→AppFolio/Rentvine
(active exodus), Buildium ceiling at 500–800 doors, AppFolio→Rentvine on
accounting-architecture mismatch, TOPS→Enumerate (HOA, forced).

## Strategic reads for Nairon

1. **The services gap**: AI-for-PM is a barbell — <$1K/mo voice-wrapper
   subscriptions (dozens, thin) vs $50–250K enterprise builds. The **$10–50K
   project band is nearly empty** (only Rex Automaton's $12–25K voice builds).
2. **The case-study gap**: no named small-SFR AI-leasing success story with
   results exists anywhere; all AI wins are 2,500+ unit multifamily. First
   documented SFR case study = ownable category moment.
3. **AppFolio eats the budget** ($103/unit/yr blended ARPU incl. payments) and
   gates its API (read=Plus, write=Max) — the gating is why the integration-
   services market exists.
4. Real project anchor: $81K AI implementation at a 400-unit/12-staff firm,
   $168K yr-1 benefit, 9.7-month payback (consultant-published, detailed).
5. Key vendors in every real stack: AppFolio, Buildium, Property Meld,
   LeadSimple, Tenant Turner/ShowMojo. AI competitive set: EliseAI ($2.2B,
   enterprise), Vendoroo (SFR riser, $400/mo min), Aptly, Zuma, + the
   sub-$1K/mo wrapper swarm.
