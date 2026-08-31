# F2 — Contact finders

Research pass 2026-08-12. Ways to get people out of the 904 in-ICP PM companies
already in Attio.

Claims tagged **VERIFIED** (official docs / statute / vendor API reference) or
**CLAIMED** (vendor marketing, untested).

---

## The output contract (Luka, 2026-08-12)

F2 emits **one row shape**, and nothing else:

```
first_name · last_name · job_title · company · linkedin_url
```

**Email is out of scope.** Given a name, company and LinkedIn URL, a separate
waterfall system resolves the address. So no finder here is judged on whether it
returns an email, and email-finding vendors are not part of F2.

Two consequences, and they re-rank everything:

1. **A source without job titles is useless, not merely incomplete.** Title is
   what dispatch segments on and what makes a person routable at all.
2. **A source without LinkedIn URLs is weaker**, because that URL is the input
   to the waterfall and the canonical dedupe key.

### Which finders actually satisfy the contract

| Finder | name | job title | LinkedIn | Verdict |
|---|---|---|---|---|
| **Roster API** (LeadMagic employee-finder) | ✓ | ✓ | ✓ | **Primary** — returns the exact five fields |
| **Exa `category:people`** | ✓ | ✓ | ✓ (result URL) | **Primary** — same five fields, structured |
| **Team / leadership page** | ✓ | ✓ | sometimes | **Secondary** — catches people with no LinkedIn |
| **Apartments.com management block** | ✓ | ✓ | ✗ | Niche — on-site and leasing-office staff |
| **Job postings** | ✗ | proves role exists | ✗ | A signal, not a finder |
| **State licence rosters** | ✓ | **✗** | ✗ | **Fails the contract** |

---

## The target set — the whole org, not the licensed slice

Every finder below gets ranked against **these roles**, in-ICP (10–249
employees), counts from the TAM model:

| Layer | Roles | In-ICP |
|---|---|---|
| **C-suite** | CEO/President · COO · CFO | 1,992 |
| **Ops leadership** | Operations Manager · Director of Ops · VP of PM · Regional Manager · Director of PM | 13,978 |
| **Maintenance** | Maintenance Coordinator 12,726 · Maintenance Supervisor 5,094 · Director of Maintenance 797 | 18,617 |
| **Finance** | Bookkeeper · Property Accountant · Accounting Manager · Controller | 13,141 |
| **Other managers** | Leasing Mgr · Customer Service Mgr · Owner Relations Mgr · Portfolio Mgr · Office Mgr · HR · IT | 11,724 |
| **BD / Marketing** | BD Manager · Director of Marketing | 5,998 |
| | **Total** | **~65,000** |

Separately, the *licensed doer* layer — Property Manager 43,803, Leasing Agent
16,809, Assistant PM 14,834 — is ~75,000. Both matter. But they are found by
**completely different mechanisms**, and only one of them has a registry.

### Role-coverage matrix

Which finder actually returns which layer:

| Finder | C-suite | Ops leadership | Maintenance | Finance | Managers | Licensed doers |
|---|---|---|---|---|---|---|
| **Roster API + dept/seniority filter** | ●●● | ●●● | ●● | ●● | ●●● | ●● |
| **Team / leadership page** | ●●● | ●● | ○ | ○ | ● | ● |
| **Exa `category:people` by dept** | ●●● | ●●● | ● | ● | ●● | ●● |
| **Job postings** | ○ | ● | ●● | ● | ● | ● |
| **Apartments.com leasing office** | ○ | ● | ● | ○ | ● | ●● |
| **State licence rosters** | ● | ● | **○** | **○** | ○ | ●●● |

`●●●` primary source · `●●` workable · `●` incidental · `○` returns nothing

**The licence roster is one column, not the answer.** It is excellent at exactly
one layer — and that layer already has the *most* alternative sources, because
licensed staff are the most public-facing people at the firm.

---

## Family 1 · State licence rosters — the answer to the open question

**The open question was whether licence files list line-level property managers
or only the designated broker. Answer: line-level, in ~44 states.**

| Regime | States | What it means |
|---|---|---|
| Real-estate licence required | **~44 states** incl. CA, TX, FL, NY | Anyone paid to lease, collect rent or manage for an owner must be licensed |
| Separate PM licence | MT, OR, SC, SD, DC | A dedicated, lower-bar PM credential — SC's is literally "Property Manager-in-Charge" |
| No licence required | ID, KS (residential), ME, MD, MA, VT | Nothing to pull |

The load-bearing detail — **VERIFIED** across three independent sources: a
*salesperson* licence is sufficient for PM work when supervised by a broker.
Line staff hold salesperson licences. They are in the file.

### And the files carry employer linkage

| State | Linkage field | Evidence |
|---|---|---|
| **Florida** | `Employer's Name`, `Employer's License` on the real-estate licensee file | **VERIFIED** — published column layout |
| **Texas** | `Related License Full Name` = sponsoring broker for individuals | **VERIFIED** — published field spec |
| **Arizona** | Company search returns the firm's **employees**, designated broker and branch managers | **VERIFIED** |
| **Oregon** | PM licences are attached to a registered business name in eLicense | **VERIFIED** |

That linkage is what makes this a *contact* finder rather than just a company
finder: for a firm already in Attio, you can pull every licensee sponsored by it.

### What it covers, and what it doesn't

Mapped against the TAM's in-ICP roles:

```
COVERED     Property Manager 43,803 · Leasing Agent 16,809 · Assistant PM 14,834
            Owner 7,576 · brokers · leasing and PM directors
                                                    ≈ 90,000 of ~146,000 targetable

NOT COVERED Maintenance (coordinators, supervisors, techs) · Bookkeepers
            AP/AR · Admin Assistants · Resident Services Coordinators
```

Two real limits:

- **No job title.** You get "licensed salesperson sponsored by ABC Property
  Management". Whether they're a Leasing Agent or a Director of Operations is
  not in the file. Since dispatch segments on `seniority` and `role_type`,
  licence-sourced people need a title pass before they can be routed.
- **On-site managers employed directly by property owners are often exempt** —
  so the multifamily on-site layer is under-represented.

### Verdict: not a primary finder

Free and statutory, but it **fails the output contract** — no job title, no
LinkedIn URL. It returns a large undifferentiated bag of licensed names in which
the roles we actually want (CFO, COO, VP Ops, maintenance leadership) are an
unlabelled minority, and most of them aren't licensed at all.

Its real use is a **completeness cross-check**: after the primary finders run,
a licence roster tells you how many people at a firm you're still missing. That
is worth having. It is not where you start.

## Family 2 · Team pages — names and titles, almost never emails

Two-phase pattern, now standard: `/map` the domain → filter URLs matching
`/team`, `/about`, `/leadership`, `/people`, `/staff` → LLM schema extraction on
the survivors. Rigid CSS selectors are dead; every site is different, so
extraction is semantic.

| Vendor / approach | Cost per company | Note |
|---|---|---|
| DIY Playwright + LLM extract | Compute only | Render first — SPA team pages are empty in raw HTML |
| Firecrawl / fastCRW `/map` + `/scrape` with `jsonSchema` | ~2 credits + LLM | ~$13/mo Hobby tier covers 500 domains/month |
| NanoScrape website contact extractor | **$0.01** | CLAIMED |
| Apify website email extractor | Low single-$ per 1,000 | Yields 8–15 emails/domain, 3–6 named |

**Reliability is highest exactly where we need it** — one source rates team-page
extraction "High for sub-200-employee firms", which is our entire ICP.

**But the emails are a trap.** A purpose-built team-page extractor tested three
domains that published an email on the team page and found: one role mailbox,
one placeholder in example copy, and one literal `user@domain.com` template
string — **zero real personal addresses**. It returns emails on the company row
only, never attached to a person, because nothing on the page proves whose it
is. A competing vendor CLAIMS 38% of small-business sites publish a named
decision-maker's direct email. Contested; assume team pages give names and
titles, and derive the email separately.

One free win: ~20% of contacts are lost to Cloudflare email obfuscation unless
the extractor decodes it.

## Family 3 · Roster APIs — cheapest per person, degrades at small firms

One HTTP call per domain, LinkedIn-derived substrate.

| Vendor | Price | Filters | Note |
|---|---|---|---|
| **LeadMagic** employee-finder | **0.05 credits/employee — 20 per credit; FREE when none found** | limit | **VERIFIED** pricing table |
| **LinkFinder AI** `company_domain_to_employees` | 1 credit/employee | **department + seniority** | Server-side role filter |
| **Enrich Layer** employee listing | 3 credits/employee | boolean role search, current/past, recently-joined | Most controls, priciest |
| **Explorium** `fetch_prospects` | ~$0.03–0.04 | `job_level`, `job_department` | MCP-native |

The department/seniority filters matter here more than price: our role model is
37 roles across 6 departments and 5 bands, so a server-side `department=` filter
is the difference between pulling 10 relevant people and 200 to sift.

The known ceiling stands from the earlier research — this substrate structurally
under-covers small local firms, and ~50% of local-SMB decision-makers have no
LinkedIn profile. Expect it to work at the 51-250 accounts and thin out below.
LeadMagic's "free when none found" pricing makes testing that curve free.

## Family 4 · Agentic search — and the 30x decision inside it

### Exa has two products here, and they are priced 30x apart

**Route A — `/search` with `category: "people"`.** A plain API call. Returns
structured `person` entities: `name`, `firstName`, `lastName`, `location`,
`workHistory` (title, company, dates from/to), `educationHistory`. 1B+ profiles,
weekly refresh, 50M+ updates/week. **VERIFIED** from the API reference.

```
$7 / 1k requests — includes up to 10 results with text + highlights
$1 / 1k results  — for each result above 10
```

Exa's own MCP server ships a documented pattern for exactly our problem —
**query a company three times, by department**, then dedupe on LinkedIn URL:

```
"category:people property management at <firm>"
"category:people leasing at <firm>"
"category:people maintenance operations at <firm>"
```

**904 companies × 3 queries = 2,712 requests ≈ $19** for the entire base.

**Route B — Websets.** Asynchronous. You give it a query, up to 5 verification
criteria and up to 10 enrichments; it searches, verifies each candidate against
the criteria, and researches the enrichment fields. Credit costs **VERIFIED**
from the billing page:

```
10 credits   per result matching ALL criteria
 0 credits   per result that does not match          ← you only pay for hits
 5 credits   per email or phone number
 2 credits   per row for any other enrichment
 2 credits   per resolved result during import
```

Plans: Free 1,000 · **Core $49/mo** (8k credits, 100 results/webset, 2
concurrent) · **Pro $449/mo** (100k credits, 1,000 results/webset, 5 concurrent).

Our job priced through Websets:

```
import 904 domains        ×2   =   1,808
find 9,040 people         ×10  =  90,400
email for each            ×5   =  45,200
                          total ≈ 137,400 credits  ≈  $630
```

### Two Websets features that are aimed straight at F2

- **`maxPeoplePerCompany`** — a soft cap on how many matching people come from
  the same current employer. That is *the* F2 parameter, in the API, by name.
- **Imports + scoped search** — upload a CSV of the 904 domains, then either
  enrich every row (Config 1), score rows against criteria and drop failures
  (Config 3), or score the list *and* discover new matches (Config 4). **This is
  the ledger's C2 and F1 in one call.**
- **Monitors** — scheduled recurring searches. That is C3 and C6 for free.

### The call

**Route A, not Route B — because we already own the back half.**

Websets' $630 buys verification, enrichment and scheduling. We have all three:
P2 resolves, P3 enriches, P4 verifies, C3 schedules. Paying Exa to re-do our
pipeline inside their product is paying twice for the same station.

$19 to pull structured name/title/company for the whole base, into a pipeline
that already knows what to do with it, is the better trade. Websets earns its
price where there is no pipeline — which is not us.

### The caveat that matters most

**Exa's people benchmark does not cover our ICP.** They sampled executives and
founders at VC-funded startups, small-cap, mid-cap and large-cap public
companies. Not one category is a 10–250-employee local property manager. Their
state-of-the-art claim is real and irrelevant to us until tested on our list.

Also: for `category: "people"`, `includeDomains` **only accepts LinkedIn
domains** — so the index is LinkedIn-derived at its core and inherits the same
SMB coverage ceiling as the roster APIs. `excludeDomains` and date filters return
a 400. Natural language is the only filter.

### Parallel, for comparison

| Product | Shape | Price |
|---|---|---|
| **Entity Search** | Synchronous, seconds, recall-optimised, **not** individually verified | Cheap per request |
| **FindAll** | Async, evaluates every candidate against explicit match conditions, returns citations | Base $60 CPM · Core $230 · Pro $1,430 |

Published recall — vendor-run, different query sets, not comparable:

```
Parallel WISER benchmark   FindAll Pro 61% · Core 52.5% · Base 30% · Exa 19.2%
NewsCatcher (3rd party)    Exa Websets 19.6% recall / 83.7% precision
                           Parallel Core  5.5% recall / 77.7% precision
```

**Parallel optimises recall, Exa optimises precision.** For a tail station —
filling gaps the deterministic stations missed — precision is what you want: a
wrong person is worse than a missing one.

## Family 6 · X / Twitter — cheap to test, structurally wrong audience

### The audience question comes first, and the answer is no

Every 2025–2026 breakdown of where property managers actually are ranks the
platforms the same way, and X is absent or last:

```
YouTube    83% of US adults        Facebook   68%  ← local groups, 30–64 age band
Instagram  47%                     TikTok     33%
LinkedIn   30%+  ← the only B2B one that shows up in PM-specific guidance
X          not ranked in any PM-specific platform breakdown found
```

One PM-focused LinkedIn analysis reports a lead universe of 1,889,156 B2B
contacts with 20.5% flagged as decision-makers. Nothing comparable exists for X
in this vertical. Leasing agents, property managers and maintenance coordinators
at 10–250-person local firms are not on X in useful numbers.

### The mechanism, if it were the right audience

The real capability is **`/search-users` — profile search by bio keyword** —
which returns handle, display name, **bio, the website in the bio**, location and
follower counts. That bio website resolves to a domain, which is what makes it
joinable to our accounts. No email, by design.

That's a legitimate people-finder shape. It just needs the people to be there.

### The economics, which are genuinely interesting

X went **pay-per-use in February 2026 with no free tier**:

```
official X API   $5 / 1k post reads · $10 / 1k user profiles
                 2M post reads/month cap, 7-day search only
                 full-archive search = Enterprise, from $42,000/month
third parties    $0.02 / 1k tweets · $0.01 / 1k profiles  (up to 50x cheaper)
```

Third-party read APIs (Sorsa, xfetch, SocialCrawl, twtapi, CreatorCrawl) all
lean on *hiQ v. LinkedIn* for public logged-out data and offer 100–1,000 free
requests. Read-only by design, so no account-ban exposure.

### The call

**Not a station. A bounded experiment at most.** 100 free requests would settle
it: search bios for "property manager" + a metro and see whether anyone at a
10–250-person firm turns up. If PM staff aren't on the platform, the cheapest
API in this document is still worth nothing.

Where X might genuinely earn a slot later is **intent, not identity** — someone
publicly complaining about their PMS or asking for a vendor. That's a signal
source feeding a different system, not a contact finder.

## Family 5 · Property-side sources — people the other families can't see

These reach the on-site and maintenance layers that licence files exempt and
LinkedIn never had.

| Source | What it names |
|---|---|
| **Apartments.com `/details/management`** | Management company + **leasing office contact, phone, email** per building |
| **Job postings** | The role exists, at that firm, right now — and often names the hiring manager |
| **BBB principal contacts** | Owner name + exact title; 8/8 sampled hit in earlier research |
| **Review-reply signatures** | Owners sign Google/Birdeye replies, sometimes with a direct address |
| **NARPM directory** | High quality, ~15–25% coverage — **explicit anti-solicitation ToS**, manual only |

---

## The contact step — OUT OF SCOPE for F2

**Luka runs email resolution through a separate waterfall system**, fed by
name + company + LinkedIn URL. Nothing below is an F2 decision; it's kept as
reference for whoever specs that system.

Given name + domain, derive and verify the address. Convention frequencies
across millions of domains (**VERIFIED**, vendor-published):

```
first.last   35–40%      firstlast  10–12%      firstl  4–6%
first        15–20%      flast       5–7%       …16 conventions total
```

~20% of B2B domains are catch-all, where standard SMTP verification can't
confirm a mailbox.

| Vendor | Find | Verify | Catch-all handling |
|---|---|---|---|
| **LeadMagic** | 1 credit, free if null | 0.25 credits | **Resolves** catch-alls to valid/invalid |
| **GTMCLI** | 1 credit, free if not found | 0.25 credits | Timing analysis + learned conventions |
| **data-runner** | $0.012 | $0.003 | Flags, scores conservatively |
| **Hunter** (via gateway) | $0.012 | $0.006 | Standard |
| **Mailthentic** | 5 credits | — | Refunds on catch-all |
| **DeBounce** | 1–35 credits | — | Aborts on catch-all |

Everyone charges only on success, which makes this the lowest-risk station in
the whole pipeline. LeadMagic CLAIMS legacy verifiers return 48% of a 10k list
as inconclusive versus their 56% sendable — worth testing, not believing.

**Learn the convention once per company.** After two or three confirmed
addresses at a firm, every subsequent person at that domain is a construction,
not a lookup. With 904 companies and ~10 people each, that turns most of the
work into free string formatting.

---

## What this costs at our actual scale

904 accounts, target ~10 people each ≈ 9,040 people:

```
team-page extraction    904 domains × ~$0.01              ≈ $9
roster API              9,040 people ÷ 20 per credit      ≈ 452 credits
email find + verify     9,040 × ~$0.012                   ≈ $108
licence rosters         free
```

**Under ~$200 to take the 904 accounts from 1.48 people to ~10.** The cost is
build time, not data.

## Coverage estimate

| Layer | Best source | Reachable |
|---|---|---|
| PM / Leasing / Assistant PM / owners | Licence rosters (44 states) | ~90,000 of 146,000 in-ICP targetable |
| Directors, C-suite | Team pages + roster APIs | High |
| On-site / leasing office | Apartments.com management block | Medium |
| Maintenance, bookkeeping, admin | Team pages + job posts only | **Weakest — no registry exists** |

## What's untested

1. Whether a licence-file join actually matches our 904 firms by name — entity
   naming (DBAs, LLC suffixes) is where this succeeds or fails.
2. Roster API yield at 11-50 vs 51-250 accounts. LeadMagic is free when empty,
   so measuring the degradation curve costs nothing.
3. Team-page hit rate on PM firms specifically — do small PM shops publish a
   `/team` page at all?
4. Whether the title gap on licence-sourced people can be closed by inference,
   or needs a second source per person.
5. Exa vs Parallel on 20 known accounts, measuring correct-person rate.
