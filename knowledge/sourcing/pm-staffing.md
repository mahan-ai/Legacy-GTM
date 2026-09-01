# PM Staffing Benchmarks — raw material for TAM-by-role estimates

Collected 2026-08-07 by the industry-canon research agent during role-dictionary
validation. This is the evidence base for filling "Breakdown by Job Title"
(role headcount per company size). The dictionary itself lives in the Google
Sheet ("Roles & Synonyms" + "Classifier Rules" tabs); this doc holds the
staffing ratios.

## SFR hiring order (door-count triggers)

| Doors | What appears | Source |
|---|---|---|
| 15–20 | First hire: virtual/administrative assistant | DoorGrow |
| 40–50 | Maintenance Coordinator (DoorGrow) / 60–80 (LevelPM — "frees 15–20 hrs/wk") | DoorGrow, scaledoors.com |
| 60–80 | Leasing Specialist (DoorGrow) / 80–120 part-time Leasing Agent (LevelPM) | both |
| 80–100 | First Property Manager (DoorGrow) / 120–150 (LevelPM) | both |
| 100–200 | Bookkeeper (LevelPM); "consider a General Manager" at ~100 (Buildium) | both |
| 150+ | Business Development Manager | LevelPM, Buildium |
| 200+ | Org chart: CEO/Owner + Operations Manager + BDM over Leasing/Maintenance/Accounting/CS teams; ~5+ staff at 200–400 doors | DoorGrow |
| 500+ | Executive team stage | DoorGrow |
| 1,000+ | COO, analyst, project manager, investor relations, marketing manager, IT manager | Second Nature |

Maintenance-specific (Buildium): PT coordinator ~100 doors → FT coordinator
~200 → first in-house tech 500–600 → in-house team 1,000–1,200 → maintenance
manager 2,400+.

## Cross-model capacity ratios

- **Doors per total employee: 40–70** (below 40 margins suffer, above 80
  service suffers) — Revaya 2026. NARPM/ProfitCoach benchmark: 41 avg → 59
  top-quartile units per direct team member.
- Doors per PM: portfolio-model ceiling ~150; task/departmental model up to
  ~350; 50–75 manual / 100–150 with software / 150–200+ automated (Veyra).
- Doors per APM: 100–150 scattered SFR, 200–300+ concentrated multifamily.
- Maintenance coordinator: one per 400–800 doors (30–40 work orders/week).
- Accounting: one seat per 500–1,000 doors.
- Pod model (Lohmann): squads of 3 (PM lead + PM assistant + maintenance
  coordinator) per ~300 units.
- Scaling breakpoints: 200 / 500 / 1,000 / 2,000 doors; ProfitCoach zones:
  <500 heavy overhead, 500–750 optimal, 750–1,000 "scaling valley", 1,000+
  real economies.
- NARPM labor taxonomy: Direct = admin, accounting staff, leasing agents,
  maintenance coordinators, PMs, inspectors, VAs. Management = owners,
  director of ops, director of HR, sales & marketing. Top quartile: 65% of
  workforce offshore.

## Multifamily on-site (headcount is per PROPERTY, not per company)

- NAA: ~1 office + 1 maintenance per 100 units (actual 2019: 1 FTE per 45
  units). Standard team: Community Manager, APM, Leasing Consultant,
  Maintenance Supervisor, Maintenance Tech, Groundskeeper.
- ~300-unit community = CM + APM + leasing agent (+1 FTE per ±100 units);
  service team 3–4 (supervisor, 2 techs, porter — Cortland runs 1:100).
- PM exists at virtually every 50+ unit property; maintenance supervisor above
  ~150 units; 1 leasing pro per 100–125 occupied units.
- Corporate layer: Regional Manager per ~5–8 properties / 1,000–1,400 units;
  Senior PM oversight from 500+ units; true RM from 1,500+.
- Career ladder (NAAEI): Leasing Consultant → Leasing Manager → APM →
  Community Manager → Regional. Comp medians: leasing $39K, APM $49.2K,
  CAPS-holder regionals $136.5K. Bullpen Class A: PM $110–150K, VP/Director
  $175–225K, Head of PM $275–500K.

## HOA / community association

- CAI 2025 benchmark (94 firms): communities per FT manager — 8–10 (35% of
  firms), 5–7 (20%), 11–13 (20%), 14+ (17%). Support staff per manager:
  mostly 0.5–1.5 FTE.
- Practitioner range: 6–15 communities per portfolio manager; break-even ~26;
  premium firms cap at 5.
- On-site at large communities (1,000+ units): GM/executive director + admin,
  teams up to 50+; staff often W2 of the management company (payroll
  pass-through at 15–25% markup) — inflates employee counts without office
  roles.
- Credential ladders: CMCA → AMS → PCAM (+LSM for on-site GMs). IL/FL/NV
  license CAMs; IL legally bans "property manager" title for HOA managers.

## Audit corrections (2026-08-07, 8-agent adversarial pass)

Ground truth: Census SUSB 2022 (Economic Census receipts year), firm-level,
NAICS 531311 Residential Property Managers, US. Parsed directly from
`us_state_naics_detailedsizes_2022.txt`:

| Size | Firms | Employment | Payroll | Receipts | Receipts/firm | Receipts/emp |
|---|---|---|---|---|---|---|
| <5 | 27,183 | 43,119 | $2.28B | $11.09B | $408K | $257K* |
| 5–9 | 5,673 | 37,327 | $1.83B | $6.96B | $1.23M | $186K |
| 10–19 | 3,269 | 43,305 | $2.24B | $6.61B | $2.02M | $153K |
| 20–49 | 2,080 | 59,110 | $3.15B | $8.02B | $3.86M | $136K |
| 50–99 | 788 | 49,017 | $2.61B | $5.84B | $7.41M | $119K |
| 100–199 | 475 | 50,613 | $2.87B | $7.04B | $14.8M | $139K |
| 200–499 | 377 | 76,692 | $4.48B | $10.54B | $27.9M | $137K |
| 500+ | 246 | 148,192 | $9.97B | $22.27B | $90.5M | $150K |

*<5 receipts/emp inflated because owners often aren't on W2 payroll.
Commercial (531312) is a separate population: 15,914 firms, $44.2B receipts.

Key corrections applied to the tier tabs:
1. **Revenue** raised 30–60% at most tiers (model had priced 2017-era fee-only
   economics); every tab now carries a revenue definition line.
2. **Firms replace establishments** as TAM denominators (small tiers halve,
   500+ triples to 246 firms).
3. **Segment split is mandatory**: same headcount = SFR office firm
   ($136–200K/emp) vs multifamily manager (85% staff on-site, fee-only
   $23–45K/emp) vs HOA (10x doors per employee). Tabs are SFR-primary with
   variant notes.
4. **Org fixes**: maintenance techs at 5–9+; bookkeeper at <5; co-owner
   pairs; BDM 0–1 at 10–19; techs bimodal (0 or 3+); HR/IT at 50+; C-suite
   softened at 100–249; regionals 4–8; 500+ on-site blocks raised
   (techs 180–450, ACMs 60–150, leasing 70–150).
5. **Contactability**: at 100+ employees only 15–25% of staff are corporate;
   at 500+, 85–92% are on-site — reachable buyers ~100–150 per 1,000
   employees. LinkedIn undercounts PM headcount ~3x (Classifier Rules 10–11).
6. **RPU updated**: ~$250–290/door/mo average today (~$3–3.5K/yr), top
   quartile $317–335; the $1,809–2,000/yr figures are 2017-era.
7. **Offshore labor**: ~32% of workforce average (top quartile 65% per
   NARPM/ProfitCoach; other sources say 17–25%) — invisible in W2 counts.

## Roadmap (Luka, 2026-08-07): tier field guides

The tier tabs grow into a full mental model per tier — org structure +
headcount (done), then **P&L per tier**: expense lines (payroll ratios are
already in — 26–45% of receipts by tier), margin benchmarks (ProfitCoach: avg
16.5%, top 35%, "scaling valley" at 750–1,000 doors), vendor stack per size,
and the in-house transition points (maintenance in-house at ~500–600 doors,
offshore staffing waves, when CSM/call-center forms, etc.). Goal: sit with any
PM company, know its tier, and know its whole machine. Not started — parked
until Luka green-lights.

## Modeling implications

1. **SFR**: office-based; headcount ≈ doors ÷ 40–70; role appearance follows
   the hire-order table. A 10-person SFR firm ≈ 400–700 doors.
2. **Multifamily**: model per-property on-site teams + thin corporate layer;
   a "10–250 employee multifamily firm" is mostly on-site staff.
3. **HOA**: managers ≈ communities ÷ 8–10, each with ~1 support FTE, plus
   central accounting; watch pass-through on-site staff inflating size.
4. **Org model matters**: portfolio shops = many PMs, few specialists;
   departmental shops = one-of-each specialist. The NARPM CRMC audit asks
   which — it's a real, discoverable company attribute.
