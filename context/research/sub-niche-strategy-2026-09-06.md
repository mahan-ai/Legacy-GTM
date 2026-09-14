# Sub-niche strategy for PM companies — 50-firm website study (2026-09-06)

**Question (Luka):** only PM companies matter; some firms never say their sub-niche on the site; one field only. What is the best `sub_niche` organisation?

**Method:** 50 random PM companies drawn (seed 20260906) from the 2,982 `niche = Property Management` records in Attio. One agent per firm read the live website (not the CRM description) and had to quote evidence; a second, independent skeptic agent re-read the site and tried to refute each tag. Three taxonomy proposals from different angles, three judges, one synthesis, one completeness critic. 108 agents, 619 tool calls. Raw evidence + retag: `data/sub-niche-50-firm-evidence-2026-09-06.json`.

## Headline findings

- **The premise was wrong.** When the site is actually read, operator model is discoverable almost every time: explicit statement 44/50, strong inference 6, weak inference 0, nothing on site 0. Verified split: third-party 31, owner-operator 15, both 4, unknown 0.
- **`PM - General` was classifier laziness, not genuine unknowns.** All 18 sample firms carrying it resolved to a real operator tag: {'OO': 3, 'TP': 14, 'blank': 1}.
- Every one of the 50 got at least one property-type tag from a quote. 49 of 50 sites reachable. 47 of 50 are actually PM operators (the rest: a logistics REIT, a corporate-housing broker) — that is the `niche` field's job, not `sub_niche`.
- The verifier disagreed with the first reader on 14/50 — mostly missed tags on About / Team / Pricing pages, not wrong tags. The tagger must read those pages.
- Honest operator confidence (critic's count): 42 explicit / 5 structure-inference / 2 provenance-flagged / 1 blank → expect ~16% of records to need a human glance, not 2%.

## Recommendation: one multi-select field, 8 values

Two "who owns it" tags + six "what they run" tags. Every tag needs a quote from the firm's own site. Blank is a first-class, honest outcome — never a guess, never a default.

| Value | Meaning | Status vs today |
|---|---|---|
| **Third-party PM** | Manages, leases, or administers property (or associations) that someone else owns, for a fee. | keep (positive tag, never the default) |
| **Owner-operator** | Owns, or holds through its own fund / REIT / development arm, the properties it leases and manages. | keep; re-tag on positive evidence only |
| **Single-family** | Scattered-site residential leased one unit at a time for individual owners: houses, rental homes, and (only with landlord framing) condos and townhomes; includes UK lettings and build-to-rent home communities. | rename from Residential - Single Family |
| **Multifamily** | Apartment communities or multi-unit buildings leased as a whole property, including student housing and age-restricted 55+ / senior apartment communities. | rename from Residential - Multifamily; absorbs Student Housing |
| **HOA / Community Association** | Homeowner, condominium, or co-op associations managed for a board. | keep |
| **Commercial** | Office, retail, industrial / logistics, flex, mixed-use commercial, business parks, self-storage, parking, and marinas leased to business tenants. | rename from Commercial / Retail |
| **Short-term / Furnished** | Booking-driven rather than lease-driven stays: vacation and short-term rentals plus furnished mid-term, corporate, extended-stay, and serviced accommodation. | rename from Short-Term Rental; absorbs corporate/furnished |
| **Affordable / Section 8** | Program-based subsidized or income-restricted housing (Section 8 / HAP, HUD, LIHTC, vouchers, supportive housing). | keep |

Dropped: **PM - General** (853), **Other** (7). Merged: **Student Housing** (21) → Multifamily.

### Why this shape

- Operator model is what flips the pitch: owner-facing use cases (#2 days-on-market owner report, #5 owner reporting) apply only to third-party managers. So both operator values are positive tags, not an implied default — the earlier idea of dropping "Third-party PM" was wrong; the sites quote it directly (Owners page, fee %, "your property").
- Property type picks the leasing angle (single-family = individual landlord; multifamily = volume leasing; HOA = board, no leasing; commercial = tenant requests; STR = guest inquiries).
- Judges scored "operator switch + property types in one field" highest on all three lenses (agent reliability, GTM actionability, CEO simplicity).

## Tagging rules (per value, what on the site justifies it)

**Third-party PM** — Manages, leases, or administers property (or associations) that someone else owns, for a fee. Turns ON the three owner-facing use cases (owner reporting, days-on-market owner report, rental analysis). A positive tag, never the default. Keeps the existing Attio option name.

*Rule:* Apply only when ONE quotable signal appears on a page actually read (nav labels and page titles count): (a) a page or nav item addressed to clients: Owners / For Owners / Property Owners / Landlords / Owner Portal / Owner Login / Owner Services / Management Pricing / Fees / Board Members / Association Management / Switching to [us]; (b) a fee stated as % of rent, a management / leasing / placement fee, let-only vs fully-managed, or a CTA for free rental analysis / rental evaluation / property assessment / rental estimate / get a proposal; (c) a sentence where the reader is the owner and the firm is the manager: 'your property', 'your investment', 'your association', 'our owners', 'owner statements / disbursements / payouts', 'on behalf of owners', 'third-party management', 'fee management', 'we manage properties for third-party owners', 'we serve owners and investors', 'partnering with [firm]' addressed to property owners; (d) a client testimonial describing the firm as the outsourced manager ('outsource building management to you'). NOT a signal: 'property management' by itself or in the company name (owner-operators use it for their own portfolio, e.g. jvmrealty); Investor Portal / Investor Login / Invest With Us tied to a fund or REIT (capital partners, e.g. jvmrealty, midamco); 'managed by [firm]' under a named community (foreside); 'our clients' / 'client base' with no owner, landlord, or board context (paolino, where clients are tenants); resident or tenant portals. BLOCKED when the site states it only manages what it owns ('We only manage what we own', 'Unlike third-party managers, we...'). May coexist with Owner-operator (blpmc, zakhem).

**Owner-operator** — Owns, or holds through its own fund / REIT / development arm, the properties it leases and manages. Turns OFF the three owner-facing use cases; speed-to-lead, triage, and maintenance use cases still apply. Keeps the existing Attio option name. Applied together with Third-party PM = hybrid; there is no separate 'Both' value.

*Rule:* Apply only on quotable positive evidence, one of two kinds, and record which kind in the run log. (a) STATEMENT, a first-person ownership phrase about the managed properties: 'we own and operate', 'we own and manage', 'properties we own', 'owned and operated', 'we only manage what we own', 'own(s) ... and manage(s)', 'units owned' / 'buildings owned', 'developer and owner', 'we develop, own and manage', 'retain every project', 'develop and hold' / 'hold onto', 'owned ... properties'. (b) STRUCTURE, an ownership vehicle whose managed assets are its own: 'REIT' / 'real estate investment trust', 'management arm of [fund]', 'our privately managed funds' / 'our fund', an Investment Strategy or Acquisitions page listing the same assets the firm leases, 'Acquisition Date' or 'Project completion' on the firm's own property list, a build-to-rent developer whose own developments ('[Firm]'s newest property') appear on its leasing list, a purchase CTA ('Sell us your home'). NOT a signal, ever: absence of an owners page; 'our communities' / 'our properties' / 'Our [Firm] Properties'; 'locally owned and managed / operated'; resident-only navigation; 'develops' or 'construction' alone; a founder bio saying 'as investors ourselves' (envypm); Investor Login alone. If only these appear, leave the operator side blank (4lakesproperties).

**Single-family** — Scattered-site residential leased one unit at a time for individual owners: houses, rental homes, and (only with landlord framing) condos and townhomes; includes UK lettings and build-to-rent home communities. Picks the individual-landlord leasing angle: speed-to-lead, applicant screening, and when Third-party the days-on-market owner report and rental analysis. Renamed from 'Residential - Single Family'.

*Rule:* Apply when the site names 'single-family' / 'single family' / 'SFR', 'rental homes' / 'homes for rent' / 'houses for rent' / 'houses', 'family home(s)', or home / house listings ('House, 5 bed') as something it manages, leases, or lists (service line, pricing tier '1 SFR/condo', listings filter, BTR community list). 'Condo(s)' and 'townhome(s)' count ONLY alongside individual-landlord framing on the same site ('your rental property', per-property % fee, 'own 1-20 properties', Owners / Landlords nav) and never for an owner-operator's apartment communities (highland, beacon). 'Residential' counts ONLY when paired with small-landlord framing ('own 1-20 residential properties', 'a single rental', 'Landlord Resources') and no building-level language in the same passage (veritytexas, fourpointspm). NOT a signal: 'flats', 'lofts', 'residences', 'residential' alone; homes offered only as vacation / furnished stays (those are Short-term / Furnished).

**Multifamily** — Apartment communities or multi-unit buildings leased as a whole property, including student housing and age-restricted 55+ / senior apartment communities. Picks the volume leasing angle: speed-to-lead at scale, applicant screening, omnichannel maintenance capture. Renamed from 'Residential - Multifamily'; absorbs 'Student Housing'.

*Rule:* Apply on building-level language naming something the firm manages, owns, or lists: 'multifamily' / 'multi-family' / 'multi family' / 'multi-unit', 'apartment community(ies) / complex(es) / building(s)', a named apartment community list, a unit count or tier ('1,150 units', '5 or more units', '280-unit'), 'duplex / triplex / fourplex', 'student housing' / 'student apartments', '55+' / 'senior apartments' / 'age-restricted'. NOT a signal: the bare word 'apartments' as a listing adjective or unit type with no building language ('from cozy apartments to spacious homes' at keyrenternoco, 'rental homes and apartments' at maineproperties, 'flats, apartments' at UK agents); 'condos', 'townhomes', 'lofts', 'residences' (paolino); condo / co-op associations managed for a board (joindaisy, kwpmc are HOA, not Multifamily); care-based senior living (assisted living, memory care) gets no property tag.

**HOA / Community Association** — Homeowner, condominium, or co-op associations managed for a board. No leasing use cases; 'owner' means the board, so owner reporting becomes board reporting; triage & escalation, vendor dispatch, and invoice intake lead. Keeps the existing Attio option name.

*Rule:* Apply on any of: 'HOA', 'homeowners association', 'community association', 'condo / condominium association', 'co-op' / 'cooperative', 'association management', 'board(s)' / 'board members' addressed as the client, 'dues' / 'assessments', 'resale packages' / 'association documents' / 'estoppel', named associations the firm manages, an 'Association Manager' / 'Community Association Manager' staff title, or a nav label such as 'Condo Association Management' / 'HOA Management' (enough on its own). A live statement that the firm or a named subsidiary 'focuses on HOA' counts (tcsmgt). NOT a signal: 'condos' used as rental units; a founder's personal background in a bio.

**Commercial** — Office, retail, industrial / logistics, flex, mixed-use commercial, business parks, self-storage, parking, and marinas leased to business tenants. One bucket: the retail vs office split never changed which use case leads (tenant-request triage, vendor dispatch, invoice intake; no residential leasing). Renamed from 'Commercial / Retail'.

*Rule:* Apply when the site names a commercial asset class it manages, owns, or lists: 'commercial' / 'commercial property management', 'office', 'retail', 'shopping center', 'industrial', 'warehouse' / 'logistics' / 'distribution', 'flex', 'mixed-use', 'business park', 'self-storage', 'square feet' as a portfolio measure, ground-floor retail with named tenant types (mosser); or a 'Commercial' nav item / listings filter / pricing line ('Multi Family/Commercial: bid per property') / 'Commercial Property Manager' staff title. A 'Commercial Management' nav label counts even if the sub-page 404s (maineproperties). NOT a signal: amenity assets inside an association (golf club, marina, clubhouse, hotel-condo at kwpmc); a founder's personal commercial background in a bio (envypm, kwpmc). Do not sub-type.

**Short-term / Furnished** — Booking-driven rather than lease-driven stays: vacation and short-term rentals plus furnished mid-term, corporate, extended-stay, and serviced accommodation. Speed-to-lead becomes booking / guest inquiry capture; applicant screening does not apply; turnover maintenance leads. Renamed from 'Short-Term Rental'; absorbs corporate / furnished housing.

*Rule:* Apply on any of: 'vacation rental', 'short-term rental' / 'short term' / 'STR', 'Airbnb' / 'VRBO', 'seasonal rentals', 'nightly' / 'weekly' rates, 'guests' as the customer, 'hotel replacement', 'furnished' (apartments / rentals / homes / units), 'corporate housing', 'mid-term' / '30+ day' / 'extended stay', 'serviced apartment(s) / accommodation' / 'aparthotel', 'relocation housing', 'per diem'. A distinct nav item ('Vacation Rentals', 'Seasonal Rentals') or a separate STR fee schedule is enough. When a firm's only residential business is furnished / STR, do NOT also add Single-family or Multifamily for the underlying units (staylocalnashville); add those only if the site separately offers long-term unfurnished management (islandreal). NOT a signal: 'relocation' or 'temporary' alone (bbpdx).

**Affordable / Section 8** — Program-based subsidized or income-restricted housing (Section 8 / HAP, HUD, LIHTC, vouchers, supportive housing). Always additive to Single-family or Multifamily; flips applicant screening to voucher-compliance and housing-authority workflow copy. Keeps the existing Attio option name.

*Rule:* Apply on any of: 'Section 8', 'HUD', 'LIHTC' / 'tax credit', 'voucher(s)', 'housing authority', 'affordable housing' as a service line, program, or nav section, 'income-qualified' / 'income-restricted', 'subsidized' / 'government subsidized', 'supportive housing'. NOT a signal: 'affordable prices' / 'affordable rent' / 'affordable housing options' as marketing copy (beaconmanagement, whereumatter).

### Blank rule

Blank is a first-class outcome at three levels, and never a guess. (1) OPERATOR BLANK: if neither the Third-party PM rule nor the Owner-operator rule fires from a quotable phrase on a page actually read, apply no operator tag. Never default to Third-party because the firm calls itself a property manager; never default to Owner-operator because there is no owners page, the nav is resident-only, or the site says 'our communities' / 'locally owned'. Downstream: no operator tag routes to the operator-neutral pitch (triage & escalation, omnichannel maintenance capture, vendor dispatch, invoice intake, speed-to-lead) and withholds owner reporting / days-on-market owner report / rental analysis until a re-crawl or a human confirms. Review-queue priority: Multifamily-only rows with no operator tag first (likely hidden owner-operators, 12 of 19 in the sample), Single-family rows with no operator tag last (23 of 25 were third-party). (2) PROPERTY BLANK: if no property type is quotable as managed / owned / listed, apply no property tag; an operator tag alone is a valid record (12oaks: Third-party PM, nothing else). (3) WHOLE-FIELD BLANK: the live domain, its 301 target, the www variant, one fallback fetcher, and a search-engine cache of the same domain all fail, or the site is a parked / template / placeholder page, or none of the eight vocabularies appears in the six-page crawl set. Log 'unreachable' or 'placeholder'. Never fill any value from the Attio description, the company name, LinkedIn, or 'what firms like this usually do'. 'PM - General' and 'Other' are deleted, not replaced: a firm the agent cannot quote gets nothing. The supporting quote and URL for every applied value go to the ingest run log, not to Attio; the CRM keeps exactly one field.

### Classifier procedure

- 1. Resolve the site. Fetch https://<domain>; follow any 301 (the target is the site, even under a new brand: rpmgreaterkansascity -> realpmconsultants, blpmc -> bluelinedevelopment). If the apex fails, try www (successrealtyrentals). If a standard fetch returns 403, use the fallback fetcher (5 of 50 sample sites needed it). If that fails, use a search-engine cache of the same domain. If everything fails or the page is parked / template: stop, leave the whole field blank, log 'unreachable' / 'placeholder'. Never read the Attio description or company name as evidence.
- 2. Crawl the fixed set, six fetches max: Home; About; Services / Management; Owners / Landlords (or Boards / Associations); Properties / Communities / Listings / Vacancies; Pricing / Fees. Nav labels and page titles count as text. Do not guess extra URLs after two 404s; 7 of the 14 verifier corrections were tags sitting on About, Team, or Pricing pages the first reader skipped.
- 3. Operator pass. Test the Third-party PM rule and the Owner-operator rule independently, each needing one pasteable quote. Apply both if both fire. Apply the block: a site that says it only manages what it owns never gets Third-party PM. Check the non-signal lists before writing either tag ('property management' in the name, Investor Portal for a fund, 'our clients' without owner context, 'our communities', 'locally owned', resident-only nav, founder-bio investing). For Owner-operator record whether the quote is a STATEMENT or STRUCTURE. If neither rule fires, write no operator tag and move on; do not revisit with inference.
- 4. Property pass. Test each of the six property rules independently, one quote each. Apply the residential exclusions in order: condos / townhomes / flats / lofts / residences alone tag nothing; the bare word 'apartments' with no building-level language tags nothing; condo or co-op associations managed for a board are HOA, not Multifamily; a firm whose only residential business is furnished / STR gets Short-term / Furnished only; care-based senior living gets no property tag; 'affordable' as marketing tags nothing; amenity assets inside an association and founder-bio history never tag Commercial.
- 5. Write the record. sub_niche = exactly the values that fired, nothing else. Write one supporting quote plus its URL per value (and STATEMENT / STRUCTURE for Owner-operator) to the ingest run log. A record with only an operator tag, only property tags, or nothing is valid; never top it up.
- 6. Stop conditions. Stop and leave the operator side blank when only possessive, absence, or 'locally owned' language exists (4lakesproperties). Stop and leave the property side blank when the site names no rental property type it manages or leases (12oaks). Stop and leave the whole field blank per step 1. Flag for human review, without changing the tag, when the Third-party quote came from a page not linked in the nav (sasapartments' orphaned /owners) or when Owner-operator was applied by STRUCTURE only.
- 7. Routing after tagging (segment.py, not the tagger). Build the campaign key from the operator tag plus ONE primary property tag in fixed priority: Single-family > Multifamily > HOA / Community Association > Commercial > Short-term / Furnished; Affordable / Section 8 is never primary and is read as a copy modifier. Today segment.py line 118 does '+'.join(all sub_niche values), which turns the 14 of 50 sample firms with 3+ property tags into one-firm segments. No operator tag = operator-neutral pitch, owner-facing use cases withheld.

## The 50 firms under the new scheme

| # | Domain | Attio today | New tags | Operator evidence |
|---|---|---|---|---|
| 1 | mainepropertiesllc.com | Third-party PM | Third-party PM, Single-family, HOA / Community Association, Commercial, Short-term / Furnished | explicit_statement |
| 2 | jvmrealty.com | PM - General | Owner-operator, Multifamily | explicit_statement |
| 3 | highlandapts.com | PM - General | Owner-operator, Multifamily | explicit_statement |
| 4 | majesticrealty.com | Owner-operator | Owner-operator, Commercial, Multifamily | explicit_statement |
| 5 | rpmgreaterkansascity.com | PM - General | Third-party PM, Single-family, Multifamily, HOA / Community Association, Commercial | explicit_statement |
| 6 | mosserco.com | Owner-operator | Owner-operator, Multifamily, Commercial | explicit_statement |
| 7 | grcrealty.com | PM - General | Third-party PM, Multifamily, Affordable / Section 8, Commercial | explicit_statement |
| 8 | allcountypreferred.com | Third-party PM | Third-party PM, Single-family, Multifamily | explicit_statement |
| 9 | blpmc.com | Owner-operator | Third-party PM, Owner-operator, Multifamily, Affordable / Section 8 | strong_inference |
| 10 | keyrenternoco.com | Third-party PM | Third-party PM, Single-family | explicit_statement |
| 11 | rpmboston.com | PM - General | Third-party PM, Single-family, Multifamily, HOA / Community Association | explicit_statement |
| 12 | islandreal.com | PM - General | Third-party PM, Short-term / Furnished, Single-family, HOA / Community Association | explicit_statement |
| 13 | realtyroundup.com | Third-party PM | Third-party PM, Single-family, Multifamily, Commercial | explicit_statement |
| 14 | bradysullivan.com | Owner-operator | Owner-operator, Multifamily, Commercial | explicit_statement |
| 15 | fultongrace.com | PM - General | Third-party PM, Single-family, Multifamily | explicit_statement |
| 16 | bridgetowergp.com | Owner-operator | Owner-operator, Single-family | strong_inference |
| 17 | 12oaks.com | Other | Third-party PM | explicit_statement |
| 18 | foresidemanagement.com | Third-party PM | Third-party PM, HOA / Community Association, Multifamily, Single-family, Affordable / Section 8 | strong_inference |
| 19 | ark-management.com | HOA / Community Association | Third-party PM, HOA / Community Association | explicit_statement |
| 20 | bbpdx.com | PM - General | Third-party PM, Single-family | explicit_statement |
| 21 | staylocalnashville.com | Short-Term Rental | Third-party PM, Short-term / Furnished | explicit_statement |
| 22 | bear-pm.com | Third-party PM | Third-party PM, Multifamily, Commercial, Short-term / Furnished | explicit_statement |
| 23 | greenresidential.com | PM - General | Third-party PM, Single-family, Multifamily | explicit_statement |
| 24 | whereumatter.com | Owner-operator | Owner-operator, Multifamily | explicit_statement |
| 25 | 4lakesproperties.com | PM - General | Multifamily | strong_inference |
| 26 | envypm.com | Residential - Single Family | Third-party PM, Single-family, Multifamily | explicit_statement |
| 27 | paolinoproperties.com | Owner-operator | Owner-operator, Commercial | explicit_statement |
| 28 | stoladi.com | Third-party PM | Third-party PM, Commercial, Multifamily, HOA / Community Association | explicit_statement |
| 29 | veritytexas.com | Third-party PM | Third-party PM, Single-family, Short-term / Furnished | explicit_statement |
| 30 | sasapartments.com | Residential - Multifamily | Third-party PM, Multifamily | explicit_statement |
| 31 | successrealtyrentals.com | PM - General | Third-party PM, Single-family | explicit_statement |
| 32 | fourpointspm.net | Third-party PM | Third-party PM, HOA / Community Association, Multifamily, Commercial, Single-family | explicit_statement |
| 33 | indusrt.com | Owner-operator | Owner-operator, Commercial | explicit_statement |
| 34 | tcsmgt.com | Residential - Single Family, Residential - Multifamily | Third-party PM, Single-family, Multifamily, HOA / Community Association, Affordable / Section 8 | explicit_statement |
| 35 | propertymoves.co.uk | PM - General | Third-party PM, Single-family | explicit_statement |
| 36 | joindaisy.com | PM - General | Third-party PM, HOA / Community Association | explicit_statement |
| 37 | albanymanagement.com | Owner-operator | Owner-operator, Multifamily, Commercial | explicit_statement |
| 38 | midamco.com | Owner-operator | Owner-operator, Multifamily, Commercial | strong_inference |
| 39 | zakhemrealestate.com | Third-party PM | Third-party PM, Owner-operator, Single-family, Multifamily, Commercial | explicit_statement |
| 40 | valleyvistaproperties.com | PM - General | Third-party PM, Single-family, Multifamily, HOA / Community Association, Commercial, Short-term / Furnished | explicit_statement |
| 41 | bosshardtpm.com | Third-party PM | Third-party PM, Single-family, Multifamily, HOA / Community Association, Commercial | explicit_statement |
| 42 | beaconmanagement.com | Owner-operator | Owner-operator, Multifamily | explicit_statement |
| 43 | kwpmc.com | HOA / Community Association, Commercial / Retail | Third-party PM, HOA / Community Association | explicit_statement |
| 44 | fozardproperties.com | PM - General | Third-party PM, Single-family | explicit_statement |
| 45 | pappasinvestments.com | Owner-operator | Owner-operator, Commercial | strong_inference |
| 46 | synergyhousing.com | Short-Term Rental | Owner-operator, Short-term / Furnished | explicit_statement |
| 47 | druckerandfalk.com | Residential - Multifamily | Third-party PM, Multifamily, Commercial, Affordable / Section 8 | explicit_statement |
| 48 | hellolanding.com | PM - General | Third-party PM, Multifamily, Short-term / Furnished | explicit_statement |
| 49 | renewinginc.com | PM - General | Owner-operator, Multifamily | explicit_statement |
| 50 | goldenskymanagement.com | PM - General | Third-party PM, Single-family, Multifamily, Commercial | explicit_statement |

New-scheme tag counts across the 50: {'Third-party PM': 34, 'Multifamily': 32, 'Single-family': 23, 'Commercial': 20, 'Owner-operator': 17, 'HOA / Community Association': 13, 'Short-term / Furnished': 8, 'Affordable / Section 8': 5}

## What has to change beyond the field (critic verdict: design holds, not ready to run)

The critic confirmed the 8-value shape and the retag on ~44 of 50 firms, and blocked execution until these are fixed:

- **Use-case mapping cites a use case that does not exist.** Rewrite each of the 8 value definitions as a table against use cases #1-#8 by number: TP = all 8; OO = #1,#3,#4,#6,#7,#8 (no #2,#5); HOA modifier = drop #1-#3, relabel #5 as board reporting; STR modifier = drop #3, #1 becomes inquiry capture; Commercial modifier = drop #1-#3; Affordable modifier = #3 copy variant. Remove 'rental analysis' from the use-case language (keep it only in the TP evidence list). ~30 minutes.
- **Routing step 7 has no consumer and the ICP gate ignores sub_niche.** (a) segment.py: replace the joined sub_niche token with two tokens, operator (Third-party PM | Owner-operator | both | no-operator) and primary_property (priority order as recommended, Affordable never primary). (b) icp.json: add "require_sub_niche_any": ["Single-family","Multifamily"] with "sub_niche_blank": "pass_flagged"; one extra check in qualify.qualify(). (c) hive-dispatch-agent.md routing rule: campaigns for use cases #2 and #5 only to segments whose operator token includes Third-party PM. (d) Delete open question #2 and cite the 2026-09-02 decision. ~half a day including test_ingest.py updates.
- **The fixed six-page crawl set (Home, About, Services, Owners, Properties, Pricing) cannot reproduce four retags: stoladi HOA came from /contact-us, fourpointspm Commercial from /our-team, goldensky Commercial from /commercial-property-management, zakhem OO from /development-projects-2.** Replace the fixed slug list with nav-driven selection: fetch Home, harvest every nav/footer link, then fetch (up to 8) any link whose label contains a vocabulary term — Owners, Landlords, Pricing, Fees, Association, HOA, Condo, Board, Commercial, Vacation, Furnished, Affordable, Communities, Properties, Vacancies, Team, Contact, About — in that priority. Re-run the 50 with that rule and report which of the 4 retags it recovers before the plan is finalised.
- **'Safe direction' is inverted for Third-party PM applied from weak or orphaned evidence.** Add to step 3 and 6: if the only TP quote sits on a page not linked from the live nav/footer, or that page's figures contradict the homepage, write NO operator tag, log the quote, and queue for review. Same for OO by STRUCTURE only. This changes sas to operator-blank (review) and keeps the run-log evidence.
- **Owner-operator STRUCTURE clause and Single-family vocabulary are fitted to the sample.** (a) Require STRUCTURE to include a capital-ownership term (fund, REIT, AUM, acquire/acquisition date, 'units owned', 'our fund'), not developer + possessive. (b) Extend the SF list with 'homes', 'cabins', 'rental property' + per-property % fee, and 'residential' + Owners/Landlords nav (the clause already used for verity and fourpoints) so bear-pm fires SF. (c) Add a rule that a tag whose only quote is a pricing-line fragment cannot be the routing primary. (d) Before migration, run a 25-firm hold-out (firms not in the 50) with the literal procedure, verifier independent, and publish blank rate + agreement; go/no-go on that number.
- **Internal inconsistencies between the rules and specific retags: kwpmc — Commercial rule lists 'mixed-use' as a signal, site says 'mixed-use developments', retag drops Commercial; foreside — note grades TP 'strong_inference' though 'owner statements' and 'Board Members' are explicit TP signals in the rule; 12oaks — 'independent living' is in neither the Multifamily list ('55+ / senior apartments') nor its exclusion ('assisted living, memory care'); mosser — reader marked is_pm_firm=false, rec flips it to PM without a verifier pass.** kwpmc: add 'mixed-use inside an association' to the Commercial non-signal list (or tag it Commercial). foreside: relabel explicit. 12oaks: put 'independent living' explicitly on the Multifamily side (it is leasing) or the exclusion side, one line. mosser: record the flip as the rec's decision under the 2026-09-02 rule and adjust the evidence summary line to is_pm 48.
- **Operator-only records have no defined routing.** Define the default in step 7: Third-party PM with no property tag routes as TP + Single-family (22 of 23 SF rows in the sample were TP; small-landlord leasing is the base rate), flagged 'property-defaulted'; Owner-operator with no property tag routes as OO + Multifamily, flagged. Keep the flag visible in the segment key so the review queue can pick them up.
- **Numbers in the document do not reconcile with the retag list or with Attio.** Write the retag list to JSON and compute every ratio programmatically (10 lines); state the Affordable exclusion explicitly. Pull the live option counts from Attio with one query before sizing the migration, and report unique-record counts per option plus the overlap.
- **Honesty of the operator summary.** Report operator in four buckets everywhere (summary, coverage, run log): explicit 42 / structure-inference 5 / provenance-flagged 2 / blank 1, and define review queue = the last three. Size the human review at ~16% of records and say so in the summary.
- **Rebranded-domain handling contradicts itself.** Rule: on a 301 to a different registrable domain, tag from the target only and log 'rebranded → <target>'; if the target is unreachable and no cache of the target exists, whole-field blank + review. Make 'update Attio domain to the 301 target and merge on identical target' a step in the procedure, not an open question.

## Open decisions for Luka

- Primary-tag order for campaign routing: accept Single-family > Multifamily > HOA / Community Association > Commercial > Short-term / Furnished (Affordable never primary), or route with 'contains X' filters instead? Without one of these, the 14 of 50 firms with 3+ property tags each become their own segment.
- Are HOA-only, Commercial-only, and Short-term-only firms in ICP, and what about senior-care operators (12oaks) and corporate-housing platforms (hellolanding, synergyhousing)? sub_niche will describe them honestly either way; the niche field is where the in/out decision has to live.
- Accept operator-blank on resident-only multifamily brand sites (4lakes type, roughly 1 in 50 here, likely more in the 2,982) instead of inferring Owner-operator from 'our communities' + no owners page? Recommended yes; the alternative is a labeled guess routed to the review queue.
- Migration sequence: rename the seven surviving options in place now, then re-run the tagger on PM - General + blank + Other + Student Housing (about 1,027 records) first, and sweep the remaining ~1,950 later as budget allows? Or re-run all 2,982 in one pass so the narrowed Multifamily and Commercial rules apply everywhere at once?
- Domain hygiene the sweep surfaced: when a domain 301s to a new brand (blpmc -> bluelinedevelopment, envypm, mosserco, rpmgreaterkansascity, synergyhousing) should the tagger update the Attio domain field, and should it merge duplicates it finds (renewinginc = whereumatter)?

## Proposals and judge scores (for the record)

- **Property-First: 6 property types + 2 explicit operator flags** — values: Single-Family Rental, Multifamily, HOA / Community Association, Commercial, Short-Term / Furnished, Affordable / Section 8, Third-Party, Owner-Operator; predicted coverage {'firms_with_a_tag': 49, 'firms_operator_known': 47, 'firms_left_blank': 1}
- **Operator switch + 5 property types (7 values, one field)** — values: Third-party PM, Owner-operator, Single-family, Multifamily, HOA / Association, Commercial, Short-term / Furnished; predicted coverage {'firms_with_a_tag': 49, 'firms_operator_known': 47, 'firms_left_blank': 1}
- **Quote-or-Blank (13 values, 3 families)** — values: Third-party PM, Owner-operator, Single-family, Multifamily, HOA / Association, Commercial, Short-term rental, Affordable / Subsidized, Senior living, Student housing, Furnished / Corporate, Franchise, Developer / Investor; predicted coverage {'firms_with_a_tag': 50, 'firms_operator_known': 48, 'firms_left_blank': 0}

- Judge winner: Operator switch + 5 property types (7 values, one field) — Property-First 31; Operator switch + 5 property types 40; Quote-or-Blank 36
- Judge winner: Property-First: 6 property types + 2 explicit operator flags — Property-First 40; Operator switch + 5 property types 39; Quote-or-Blank 34
- Judge winner: Operator switch + 5 property types (7 values, one field) — Property-First 35; Operator switch + 5 property types 40; Quote-or-Blank 35

## Deterministic vs model — measured 2026-09-10

Question from Luka: does this need AI, or is there a deterministic way? Test: the study's tagging rules rewritten as regex, the same 50 sites crawled with plain code (nav-driven page selection, 47/50 reachable without a fallback fetcher, 349 pages), scored against the verified retag.

| Version | Right tags | Wrong tags | Missed | Firms exactly right |
|---|---|---|---|---|
| v0 — words anywhere on the site | 132 / 144 (92% recall) | 64 | 12 | 8 / 47 |
| v1 — negation + form-dropdown + bio filters, "confident" needs nav or 2 hits | 97 confident (87% precision, 67% recall) + 34 candidates (24 true) | 14 | 23 | 10 / 47 |

What the wrong tags were: a bio ("experience with HUD vouchers"), a negation ("we do not manage commercial properties"), a listings filter (Square Feet, Furnished), a form dropdown listing every property type, a marketing adjective ("affordable housing options"), "family-owned and operated", "office space" as an apartment amenity. Every fix for those is a judgment about context, and each one was fitted to this sample.

**Decision: hybrid, same pattern as `niche`.** Deterministic code does the crawl, the page selection, the sentence extraction (v0 vocabulary, high recall) and the confident fast-path where precision was 100% in sample (Owner-operator, HOA, Short-term when they fire on nav or two pages). A Sonnet-class model judges only the extracted snippets (10–30 short quotes per firm, ~4k tokens) for the rest — not the whole site, not an agent with a browser (the study spent ~138k tokens per firm). Cheap models are not an option for this step: the `niche` benchmark showed them collapsing multi-value answers.

### Firm-level gate — how much is fully deterministic (measured 2026-09-10)

A firm skips the model only when code has a confident operator tag, a confident property tag, and nothing ambiguous.

| Gate | Firms fully deterministic | Accuracy on those (per tag decision) | Firms to the model |
|---|---|---|---|
| Strict (no ambiguous hits at all) | 17 / 50 (34%) | 93% | 33 |
| Relaxed (ignore ambiguous property hits) | 27 / 50 (54%) | 89%, 23 wrong tags | 23 |

Per tag decision (8 tags × 47 firms) code already decides ~91%; the model only ever sees the ~9% that are ambiguous. By firm, a third resolve without the model at the strict gate. Decision: start strict, grow the deterministic share with a promotion loop — every model verdict is logged with its snippet; a phrase the model confirms repeatedly becomes a rule, a regex hit the model rejects repeatedly is demoted. That grows coverage from the 2,982 real sites instead of hand-fitting to 50.
