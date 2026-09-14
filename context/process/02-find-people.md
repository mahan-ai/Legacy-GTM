# 2 · Find people

**Job:** turn an ICP account into a ranked bench of people with verified work
emails, and write everyone found, emailed or not, to Attio.

**State:** every station below was **measured** on 50 held accounts on
2026-09-10 and 09-11 (`../research/people-finder-bakeoff-2026-09-10.md`).
None of it exists as a tool yet; the test harness lived in a session
scratchpad and was lost, so `tools/finder/` is a build from the measured
design, not a refactor.

## Inputs and outputs

| In | Out |
|---|---|
| account with `domains`, `linkedin` company URL, `employee_range`, `sub_niche` | people rows: name, title, slice, level, LinkedIn slug, email, email state (Verified / catch-all / none), bench flag |
| today's lane demand from the planner (how many L4 / L3 / L2 / L1 to look for) | the account's learned email convention and catch-all result |

## The stations, designed state

| Step | Provider | What happens | Measured |
|---|---|---|---|
| 1. Roster | Apify `harvestapi/linkedin-company-employees`, Short mode | company LinkedIn URL in, every staff member out with name, title, location, obfuscated LinkedIn URN | ~30 per account, 43 of 48 accounts covered, $0.07 per account |
| 2. Classify and rank | our title classifier, `tools/ingest/enrich.py` | title to L1 to L4 and function; that pair is the **slice**; pick ~4 to 10 per account across distinct slices in lane-demand order | L4 8%, L3 16%, L2 11%, L1 34% of a roster, 31% unmapped titles |
| 3. Resolve and check | Apify `harvestapi/linkedin-profile-scraper`, `profileIds` input | URN to public LinkedIn URL, plus current employer; leavers dropped here | 10 of 10 resolved, $0.004 each, caught one leaver |
| 4. Convention | our code | learn the domain's email pattern from any verified address, build the rest, verify | 46% of roster names where a pattern is known; 11% by blind guessing; patterns known for half the domains on day one, rising as finds seed them |
| 5. Finders, pay-on-found | Findymail, then Prospeo, then Anymailfinder | name + domain + slug in, verified address out; a miss costs nothing | 20%, 19%, 18% on the hard residual; zero disagreements with proven addresses; heavy overlap, two vendors reach 21% not 29% |
| 6. Verify | Apify `vulnv/email-validator` | every address; catch-all domains get their own state | 217 of 218 agreement with Instantly's verifier, $0.002 |
| 7. Hand off | CSV into `tools/ingest` | everyone, with or without email, with slice and bench flag | existing tool, 10 rows in 113 s |

## Why this order

- **Rank before you pay.** The waterfall runs on 4 to 10 ranked names, never the whole roster. Emails are the cost; names are nearly free.
- **Names must be precise before any paid step.** Roster names verify at 46% by convention, Exa people-search names at 13%. Exa is out for names and in only for locating a missing company LinkedIn URL.
- **Free before paid.** Convention plus verification produced more verified emails than any vendor, at a fraction of the cost.
- **Cheapest pay-on-found first.** Since misses are free, order only decides who gets paid for overlapping finds.
- **Apify's own email mode is out for our band.** 67% address rate on large firms, 3% at the company domain on 11-50 staff firms.

## What 1,000 ranked names become on a first run

| Rung | In | Found | Left | Cost |
|---|---|---|---|---|
| Pre-check, slug, employer | 1,000 | | 930 | $4 |
| Convention | 930 | 215 | 715 | $1 |
| Findymail | 715 | 143 | 572 | $7 |
| Prospeo | 572 | ~46 (8% incremental, haircut) | 526 | $1 |
| Anymailfinder | 526 | ~26 (5% incremental, haircut) | 500 | $2 |
| Verify | 430 | 417 pass, ~65 on catch-all domains | | $1 |

About 350 send-ready, 65 catch-all, 585 without an email, $16. Steady state, once conventions cover most domains, nearer 450 to 500 send-ready.

## Providers, decided

| Provider | Role | Plan | Evidence |
|---|---|---|---|
| Apify | roster, URN resolve, verification | usage-billed, STARTER | measured |
| Prospeo | finder rung, returns the public slug free, mobiles | 5,000 credits to ~Oct 11, then Starter $49 | 19% on the residual, 97% verify |
| Findymail | finder rung, catch-all aware, refund | **Business $249, 15,000 finds + 15,000 verifier credits a month, from day one** (decided 09-14) | 20% on the same names, best independent evidence |
| Anymailfinder | third rung, on probation | $29 / 400 now, bigger packs as volume needs (decided 09-14) | 18% |
| GetProspect, Hunter, Tomba, Wiza, YepAPI, Verifox, Icypeas, Enrow | tail options | not bought | see `../research/free-tier-api-access-2026-09-11.md` and `paid-api-entry-tiers-2026-09-11.md` |

Rule learned twice the hard way: a vendor's free tier includes an API key only when a hands-on signup proves it. Research says yes and is wrong.

## Schema this station writes

Person: `name` (components), `job_title`, `target_level`, `role_type`, `linkedin` (slug), `email_addresses`, `email_verification`, plus the missing `slice` and `bench` fields. Company: the missing `email_convention` and `catch_all` fields. See `01-crm-schema.md` § What the schema is missing.

## Open, to be settled inside the first real runs

1. Whether the slug and company page lift Findymail's 20% and Prospeo's 19%. Free to test with credits held.
2. Real incremental of the third rung on all 954 names, not a 190-name prefix.
3. Whether Findymail should run before Prospeo on the 19% of domains that are catch-all.

## Current state vs designed state

| Piece | Current | Designed |
|---|---|---|
| Roster, resolve, convention, verify | scripts existed, lost with the scratchpad; raw results kept in `../research/data/finder-bakeoff-2026-09-10/` | `tools/finder/` stations 1 to 4 and 6 |
| Finder adapters | Prospeo, Findymail, Anymailfinder, Hunter, GetProspect written and smoke-tested, lost with the scratchpad | one adapter per vendor in the repo, save-as-you-go, stop on credit refusal |
| Ranking into slices | done by hand per batch | station 2 in code, driven by lane demand |
| Hand off | CSV built by hand | the tool writes the ingest CSV |
