# Session log — the account-mapping sprint of 2026-08-13

Written 2026-08-31 on request, after an 18-day gap. What happened that day,
what it proved, what was deliberately **not** built, and where to pick up.
Working data lives in `account-mapping.md` (Rounds 9–13); this is the
narrative companion and the resume point.

**One-line summary: in one day and ~$3, every link of the "fill Attio with
ICP accounts" chain went from estimate to measured number — and the verdict
is that majority coverage of the 6,724 TAM is one-to-two months of Instantly
credits we already pay for. Nothing has been built or deployed yet; the
sprint ended exactly at the measurement→build boundary.**

---

## 1 · Where the day started

- Objective (from `account-mapping.md` §1): fill the top of funnel with
  in-ICP property-management companies. Coverage stood at **603 / 6,724 =
  9%** of residential PM firms in the 10–249 band.
- The held base was shallow and burnt: 1.48 people per company, 97% already
  contacted, ~11 sendable people total.
- Constraints: **$400 budget, no agency, account-first.**
- Eight rounds of measurement existed (Rounds 1–8, previous sessions);
  the §7 gate — "resolve domains for the 610 registry firms" — was untested.
- The estimate-revision log's warning stood: every projection to date had
  shrunk when measured.

## 2 · Timeline of the session

### a. Asset recovery (unglamorous, load-bearing)
`registry_pm_firms.csv` — the 610 verified TX+NY PM firms from Round 8 —
existed only in a **wipe-on-reboot scratchpad** (`/private/tmp`). Recovered
into the repo root. Connecticut's Socrata registry was then pulled (22
net-new firms) → **640 firms, TX 403 / NY 215 / CT 22**, each with the
designated broker's name. NY city fields re-joined from the source registry.
Conclusion recorded: the Socrata registry frontier is tapped; more states
mean scraping non-API portals (CA DRE is the next real candidate).

### b. Round 9 — the §7 domain-resolution gate · ~$1
Stratified 120-firm sample, 4 parallel Sonnet agents, search-then-verify
(name + state + address; never the first result), 11 minutes.

**Result: 68% resolved to a verified own domain** (82/120; 95% CI 60–77;
TX 68% / NY 69%). The gate read "≥70% viable / <40% dead" → **lane viable.**
The 82 domains were merged into `registry_pm_firms.csv`; per-firm evidence
in `registry_domain_test.csv`. First projection in the whole effort to
survive measurement. Also observed: 14% of firms are real but have no own
site (directory/portal only), 18% unfindable — the "web-dark tail."

### c. Round 10 — three free lane probes
- **CT-log harvesting: dead.** Buildium uses a wildcard cert; tenant slugs
  never reach transparency logs. Closes that idea permanently.
- **NARPM directory: off-limits.** Public but licence-prohibited for
  solicitation; the compliant route to the NARPM signal is Data Axle.
- **Data Axle "High-Volume Property Managers" on AWS Data Exchange: real
  and $0.** Claims employee count, property types, portfolio size, PMS
  flags, IREM/NARPM certifications. Needs a ~5-min subscribe in Luka's AWS
  console. **Still not done as of 2026-08-31 — it's the one outside task.**

### d. Strategy reframe (chat, not a round)
Two first-principles corrections that shaped everything after:

1. **Nobody sells the 6,724.** It's a Census *count*, not a roster. The
   job is assembling candidates from sources, verifying each firm, and
   tracking coverage against 6,724 as a denominator.
2. **Sources are commodity candidate mass; the verification layer is the
   moat.** Vendor size fields can't be trusted (later proven absent
   entirely); the only trustworthy ICP gate is reading each firm's own
   website. Any source plugs into the same verify pipe.

Luka set two standing rules mid-session (both saved to memory):
- **Account-first sequencing** — companies until squared away; people later.
- **Delegate execution to Sonnet/Opus agents** — the main model only does
  strategy, orchestration, and verdicts.

### e. Round 11 — the in-band coverage test · $0, zero credits
The decisive question from `account-gap-strategy.md`: is the missing 6,121
**invisible to LinkedIn** or merely **never pulled**? Instrument: SuperSearch
count endpoint (counts/previews are free), with a discovered trick — name
matching is contains-style, so generic names were disambiguated with a
state filter using HQ states pulled from Attio. 77 ground-truth firms in
three tiers:

| Tier | Found in SuperSearch |
|---|---|
| 35 known in-band residential firms (Apollo lineage) | **35/35 = 100%**, median ~25 leads each |
| 27 registry firms WITH own websites | 14 = 52% |
| 15 registry firms with NO own site | 2 = 13% |

**Verdict: it's a pulling problem.** Web-dark ≈ LinkedIn-dark, and the ICP
band is the professionalized segment. Best-read in-band coverage 70–90%.
Round 7's scary 35% was a tier-blend artifact. Bonus finding: known in-band
firms carry ~25 leads each in SuperSearch vs ~11 sendable people in the
whole held base — the credits can also refill burnt accounts (parked, per
account-first). Data-quality find: **166 of 201 explicit-residential
in-band Attio companies have their domain as their display name** — import
artifact, cleanup pass owed. Evidence: `instantly_coverage_test.csv`.

### f. Round 12 — the export sample · 100 credits
100 leads imported from the PM pool (title "Property Manager", US) into
Instantly list **"SuperSearch sample 2026-08-13"**
(`7ab8e799-e7d6-470b-84fe-f3c84c5e722d`) with work-email enrichment.

| Question open since Round 5 | Measured |
|---|---|
| Credits per exported lead | **1.0 exact** (verification included) |
| Domain in export | **100/100 rows** — `companyDomain` + `sourceCompanyDomain` |
| Verified emails | 100/100 |
| Leads → distinct companies | 100 → ~90 (feared big-firm skew absent) |

Two build-shaping details: join on **`sourceCompanyDomain`** (the LinkedIn
company site; the email-derived field is wrong ~10% of the time), and the
`employeeCount` filter is **silently ignored by the API** (echoed back
empty) — size gating is entirely ours, which was already the plan.

### g. Round 13 — the in-ICP rate · ~$1
The 90 companies classified on their own websites by 3 Sonnet agents
(Rule 0 company gate, Rule 3 third-party-vs-owner-operator, multi-signal
size). A 4th Sonnet agent assembled the evidence CSV; its tally was
cross-checked against my independent count — matched.

| Verdict | n | % |
|---|---|---|
| **Clean ICP** | **16** | **17.8%** |
| Borderline (residential third-party, mixed lines) | 11 | 12.2% |
| Owner-operator (Rule 3 kill) | 21 | 23.3% |
| Commercial/CRE (Rule 0 kill) | 21 | 23.3% |
| Third-party but >250 staff | 9 | 10.0% |
| HOA / STR / not-PM / solo | 12 | 13.3% |

**The exchange rate: ~6.3 credits per verified ICP account.** Key insight:
47% of the pool is owner-operators + commercial firms wearing "Property
Manager" titles — Rule 3 is the highest-value filter in the system and only
the firm's own website can apply it. Evidence:
`supersearch_sample_classified.csv` — **its 16 ICP rows are the staged
first import batch.**

## 3 · The measured chain (all of it)

| Link | Number | Round |
|---|---|---|
| Registry firm → own domain | 68% (CI 60–77) | 9 |
| ICP band present in SuperSearch | 100% of known in-band; 70–90% best read | 11 |
| Credit → lead | 1.0, domain + verified email included | 12 |
| Lead → distinct company | ~0.9 | 12 |
| Company → clean ICP | 17.8% (+12.2% borderline) | 13 |
| **Credits → verified ICP account** | **~6.3** | 12+13 |
| Monthly capacity at 20k credits | ~2,400–3,200 verified accounts | derived |
| Net-new rate vs held base | ≥85% | 11 |
| Unreachable web-dark tail | ~13–18% of TAM — written off | 9+11 |

Majority coverage (~3,400 total, ~2,760 net-new) ≈ **1–2 credit months**,
under $150 of new cash against the $400 budget. Free rate multipliers
identified but untested: exclude-list of seen majors (7 companies ate 17 of
100 credits; Greystar alone 4), and a "Property Management" company-name
include filter — both testable with $0 count calls.

## 4 · What exists right now (verified 2026-08-31)

| Asset | Where | State |
|---|---|---|
| 640 registry firms, 82 with domains | `registry_pm_firms.csv` | in repo, **uncommitted** |
| Round 9 per-firm evidence | `registry_domain_test.csv` | in repo, uncommitted |
| Round 11 per-firm evidence | `instantly_coverage_test.csv` | in repo, uncommitted |
| Round 13 verdicts + **16 ready ICP accounts** | `supersearch_sample_classified.csv` | in repo, uncommitted |
| Rounds 9–13 + revised strategy + next steps | `context/research/account-mapping.md` | in repo, uncommitted |
| 100-lead sample list | Instantly, id `7ab8e799…722d` | confirmed alive |
| Standing rules (account-first; delegate to Sonnet/Opus) | memory | active |

**Nothing from this effort is committed to git** — it all sits as
untracked/modified files on `main`. One repo change appeared during the gap
that is *not* from this effort: `context/research/bakeoff-results.md`.

## 5 · What was deliberately NOT built (the deploy gap)

The sprint stopped at the measurement→build boundary. Outstanding, in
dependency order:

1. **Classify station as repo code** — the Round 13 logic (homepage fetch +
   LLM applying Rule 0/3/size) as an ingest station on the `llm.py`
   OpenRouter pattern, plus a `supersearch` `Mapping` in `sources.py` keyed
   on `sourceCompanyDomain`. Agents proved the logic; production needs code.
2. **First Attio import** — the 16 verified accounts through ingest
   dry-run → Luka review → `--apply`. Zero accounts have been written.
3. **Data Axle AWS subscribe** — Luka's 5-minute console click. Not done.
4. **Registry lane finish** — ~520 firms still without domain attempts
   (~$3, under an hour with the Round 9 harness).
5. **Rate-multiplier count tests** — exclude-list + name-filter, $0.
6. **Production monthly loop** — import slice → dedupe → classify →
   `--apply` → grow exclude list → repeat. Not started.

## 6 · Watch items on resume

- **Instantly billing looks odd (2026-08-31 check):** the API still shows
  **15,086 available credits** — the same balance as when we left, meaning
  August's remaining credits were never spent — but plan metadata now
  returns null renewal/interval and `total_credits: 100`. Could be an API
  quirk or a lapsed/changed subscription. **Check the Instantly billing
  page before planning any pull.** (The strategy's economics assume the
  $300/mo 20k-credit plan keeps renewing.)
- Instantly shipped new features during the gap (company-level lists,
  "lead finder agents"). Unexplored; company lists in particular might fit
  the account-first flow. Worth 10 minutes before building around lead
  lists.
- Round 13's 17.8% carries ±8 at 95% CI on n=90; treat the rate as
  per-slice and re-measure as slices go deeper.
- The 18,278→18,678 outreach-lead count moved during the gap — campaigns
  ran; no impact on this effort.

## 7 · Resume here

1. **Luka, 5 min:** open Instantly billing page — confirm the Hyper Credits
   plan state. Then AWS console → Data Exchange → subscribe to the free
   Data Axle PM dataset.
2. **Say "build it":** Sonnet agents build the classify station + source
   mapping (~1–2 h), then the 16 accounts get staged as an Attio dry-run
   for approval — the first real coverage movement since 9%.
3. Then: registry stragglers, rate-multiplier tests, and the first
   production slice.
