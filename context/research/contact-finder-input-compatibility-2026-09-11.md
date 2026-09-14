# Contact finder input compatibility (2026-09-11)

Judge's record. Question: can Prospeo, Findymail, LeadMagic and Anymailfinder consume what our find-people system actually produces? Reasoned only from the verified documentation findings (2026-09-11) and the data contract measured on 50 accounts (2026-09-10/11). Context: `super-waterfall-payg-2026-09-11.md`, `email-waterfall-providers-2026-09.md`, `people-finder-bakeoff-2026-09-10.md`.

The Anymailfinder findings arrived truncated after the Find Decision Maker Email endpoint. Its sync, bulk-size and rate-limit cells below say so.

## 1. Our per-person data contract

| Field | Source | Availability | Format | Caveats |
|---|---|---|---|---|
| `domains` | Attio account | 100% of processed accounts | bare domain | a few are site-builder subdomains (`*.ueniweb.com`), not company domains |
| `name` (company) | Attio account | 100% | string | real on 2026-09 TAM imports; ~79% of older accounts carry the domain string as the name |
| `linkedin` (company page) | Attio account | 48 of 50 | company URL | none |
| `employee_range` | Attio account | 100% | bucket | weak: 4 of 50 mis-sized |
| city / state | Attio account | sometimes | free text | none |
| `firstName`, `lastName` | Apify harvestapi, Short mode | 100% of roster rows | plain strings | credentials can ride on the name (e.g. `Jane Doe, CPM`); no provider documents handling |
| `currentPositions[0].title` | Apify Short | 100% | free text | source of `target_level` |
| `currentPositions[0].companyName` | Apify Short | 100% | free text | roster-side only; employer domain not independently confirmed |
| `location` | Apify Short | 100% | free text | none |
| `linkedinUrl` (URN) | Apify Short, $4 per 1k | 1,487 of 1,487 | `https://www.linkedin.com/in/ACwAA...` | never a public slug |
| `linkedinUrl` (public slug) | Apify Full, $8 per 1k | 359 of 359 | `/in/<slug>` | costs the Full run |
| `emails[]` | Apify Full + email search, $12 per 1k | mostly above ~50 staff; almost never at 11-50 | array | unverified |
| `target_level`, `role_type` | derived from title | 100% | L1-L4 | none |
| learned convention, candidate emails | derived per domain | only where 2+ verified addresses exist | unverified strings | not an input any provider takes |
| Instantly SuperSearch preview | free, no credits | seniors only, ~50 per call | `firstName`, `lastName`, `jobTitle`, `linkedIn` public slug, `companyName` | availability after 2026-09-18 unknown |

Not available: personal emails, phones, any existing work email, public slug in Short mode.

## 2. Provider input requirements

`corr.` marks an item corrected during verification.

| Provider | Endpoint used | Required inputs | LinkedIn URL forms | Company identifier | Name format | Extra inputs that raise hit rate | Billing on unknown | Sync/async | Bulk size | Rate limit | Docs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Prospeo | `POST /enrich-person`, `POST /bulk-enrich-person` | one combo: `first_name`+`last_name`+(`company_name` or `company_website` or `company_linkedin_url`); or `full_name`+same; or `linkedin_url` alone; or `email` alone; or `person_id` alone | public slug only documented; URN not documented; output field `linkedin_member_id` exists but is not an input | either; docs "advise strongly against" `company_name` alone, prefer `company_website`; submitting more than one recommended | first+last or full | `company_linkedin_url` alongside `company_website`; `only_verified_email` | not charged on `NO_MATCH`; status is only `VERIFIED` or `UNAVAILABLE`; identical record free within 90 days | sync (no polling pattern shown) | 50 per REST call; 25 via MCP (corr.) | Free 1/s, 20/min, 50/day (corr.); Starter/Growth/Pro 5/5/30 per s, 2000/5000/500000 per day; bulk counts per record, not per call (corr.) | prospeo.io/api-docs/enrich-person |
| Findymail | `POST /api/search/name`; `POST /api/search/business-profile` | `name` + `domain`; or `linkedin_url` | full URL or bare username (`johndoe`); URN not documented | one field `domain`: "Company domain (best) or company name" | full name only, one string | `webhook_url` for async; `/api/verify` afterwards (1 verifier credit always) | one finder credit only if a verified email is found; no `catch_all` field in `/api/verify` | sync default; per-request `webhook_url` async | no bulk endpoint; parallel calls | 300 concurrent global; `business-profile` 30 concurrent sync | app.findymail.com/docs |
| LeadMagic | `POST /v1/people/email-finder`; `POST /v1/people/b2b-profile-email` | (`first_name`+`last_name` or `full_name`) + (`domain` or `company_name`); or `profile_url` | full URL or bare username; "Public profiles only"; URN not documented | either; `domain` "more accurate", `company_name` "might match similar names" | first+last or full | `profile_url` as an alternative body; `email-validation` after (0.25 credit, `unknown` free) | 1 credit only on `valid`; null free; `valid_catch_all` bills as found; `b2b-profile-email` 5 credits on found | sync; `/bulk/submit` async with `callback` | inline `rows`, `csv`, `fileUrl`; up to 500,000 rows per job | Email Finder 600 req/min; Mobile Finder 300; Profile Search 300 or 100 (sources conflict) | leadmagic.io/docs/api-reference/email-finder |
| Anymailfinder | `POST /v5.1/find-email/person` | (`full_name` or `first_name`+`last_name`) + (`domain` or `company_name`); or `linkedin_url` alone or combined | public slug in every example; URN not documented | either; `domain` preferred and used first; a name in `domain` is resolved to a domain | first+last or full | `linkedin_url` "together with name and company" | 1 credit only when a valid email is found; risky, blacklisted, not found free; repeats within 30 days free | not in the truncated findings | bulk JSON with `full_name_field_index` etc.; size not in findings | not in the truncated findings | anymailfinder.com docs (find-email/person) |

## 3. Compatibility verdicts

Two roster modes: Short ($4 per 1k, URN only) and Full ($8 per 1k, public slug).

**Prospeo: COMPATIBLE NOW on the Short roster.** Send `first_name`, `last_name`, `company_website` = `domains`, plus `company_linkedin_url` = `linkedin` where held. That is a documented minimum-match combo. Do not send `company_name` alone: docs warn against it, and ~79% of older Attio names are the domain string anyway. The `linkedin_url` path needs the Full roster or a URN-to-slug step; URN acceptance is not documented. Cost of the name path: 1 credit per found, $0 on miss.

**Findymail: COMPATIBLE WITH TRANSFORMATION on the Short roster.** `/api/search/name` takes one `name` string. Build it as `firstName + " " + lastName` after stripping credentials. Free, done once in the finder. Pass `domains` in `domain`. `business-profile` needs a public slug, so the Full roster ($8 per 1k, $0.004 more per profile than Short) or a resolve step; URN not documented. No bulk endpoint, so fan out calls under the 300-concurrent limit.

**LeadMagic: COMPATIBLE NOW on the Short roster.** Send `first_name`, `last_name`, `domain` = `domains`. Strip scheme and `www` (docs: `acme.com`, not `https://www.acme.com`). `b2b-profile-email` needs a public slug and costs 5 credits per found, five times the name path, so use it only where the name path missed and a slug exists.

**Anymailfinder: COMPATIBLE NOW on the Short roster.** Send `first_name`, `last_name`, `domain` = `domains`. `linkedin_url` is optional and can be combined with name and company, so the Full-roster slug is a hit-rate booster, not a requirement. URN acceptance not documented.

Common transformations, all free string work: strip credentials from `lastName`; reject `*.ueniweb.com` domains before any call; never fall back to Attio `name` when it equals the domain string; deduplicate re-sends to use the Prospeo 90-day and Anymailfinder 30-day free windows.

Slug transformation cost: run Full instead of Short, +$4 per 1k profiles ($0.004 per person). The bake-off's E6 shows a cheaper measured route: resolve only the ~4 ranked URNs per account at ~$0.004 per person via `harvestapi/linkedin-profile-scraper`, leaving the rest on Short.

## 4. Output contracts and how they map to Attio

Rule: `email_verification` = Verified only for a definitive positive. Catch-all or risky gets its own state. Our own probe (bake-off E7) found 19% of TAM domains are catch-all, so a domain-level check gates every Verified write.

| Provider | Fields returned | Status vocabulary | Catch-all / confidence flags | Write to `email_addresses` | Write to `email_verification` |
|---|---|---|---|---|---|
| Prospeo | `person.email.email`, `person.email.status`, `person.email.revealed`, `person.email.verification_method` (`SMTP` or `BOUNCEBAN`), `person.email_mx_provider`, `person.linkedin_url` (public), `person.person_id`, `company.employee_range` | `VERIFIED`, `UNAVAILABLE` only | none; binary vocabulary | email when `status` = `VERIFIED` and `revealed` = true | Verified, unless our probe marks the domain catch-all: then the catch-all state |
| Findymail | `contact.name`, `contact.domain`, `contact.email`; `/api/verify` returns `verified` boolean and `provider` | found or error (402/423); `verified` true/false | none documented; no `catch_all` field | `contact.email` | Verified (bounce refund backed); catch-all domains from our probe get the catch-all state |
| LeadMagic | `email`, `status`, `credits_consumed`, `employment_verified`, `mx_provider`, `mx_record`, `is_domain_catch_all`, bundled company fields; `email-validation` returns `email_status` | `valid`, `valid_catch_all`, `not_found` (OpenAPI); validation: `valid`, `invalid`, `unknown` | `is_domain_catch_all` boolean, `valid_catch_all` status | `email` when status is `valid` or `valid_catch_all` | Verified only for `valid` with `is_domain_catch_all` false; `valid_catch_all` or `is_domain_catch_all` true: catch-all state; `unknown`: unverified |
| Anymailfinder | email plus person fields; decision-maker endpoint also returns `person_first_name`, `person_last_name` (null if the name could not be confidently split), `person_full_name`, `person_linkedin_url` | valid, risky, blacklisted, not found (from the billing text) | risky is the catch-all-like state and is free | email when valid | Verified for valid; risky: catch-all/risky state, never Verified; blacklisted: do not write |

Extra Attio value per provider: Prospeo `person.linkedin_url` and LeadMagic bundled `company_linkedin_url` backfill the 2 of 50 accounts without a company page; Prospeo `company.employee_range` and LeadMagic `company_size` can flag the mis-sized accounts.

## 5. What this changes in the finder design

**Minimum roster mode per rung.**

| Rung | Mode needed | Why |
|---|---|---|
| Prospeo name path | Short | first+last+`company_website` |
| Findymail `search/name` | Short | full name string + `domain` |
| LeadMagic `email-finder` | Short | first+last+`domain` |
| Anymailfinder `find-email/person` | Short | first+last+`domain`; slug optional |
| Any `linkedin_url` / `profile_url` rung | Full, or Short + E6 resolve | URN not documented anywhere |

**Field normalisation, done once at the top of the finder.**

1. `domain`: bare, no scheme, no `www`; drop `*.ueniweb.com`.
2. `first_name`, `last_name`: strip trailing credentials after a comma; keep both, and also emit `full_name` for Findymail.
3. `company_linkedin_url`: pass to Prospeo; nothing else takes it on the name path.
4. Company name: only from the 2026-09 TAM imports; never the domain-string names.
5. Slug: resolve only for ranked names that reached a URL rung.

**11-50 staff accounts.** Every name+domain rung is usable there, because none depends on roster emails. Only Apify email mode is size-bound. Anymailfinder and Findymail resolve a name to a domain, which helps nothing here since we always hold the domain.

**Runnable today, Short roster, no transformation beyond string work:** Prospeo name path, LeadMagic `email-finder`, Anymailfinder `find-email/person`. Findymail joins after the one-line full-name build. All four are documented pay-on-found, so a miss costs nothing and order is a price question. Note that `super-waterfall-payg-2026-09-11.md` classifies Prospeo, Findymail and Anymailfinder as subscription-only and LeadMagic as unclear; input compatibility does not change that gate.

**After one transformation (public slug):** the URL rungs open in this order by price per found: Findymail `business-profile` (1 credit), Prospeo `linkedin_url` (1 credit), Anymailfinder `linkedin_url` (1 credit), LeadMagic `b2b-profile-email` (5 credits).

**Bulk shape.** Prospeo: 50 per call, rate limit counted per record. LeadMagic: `/bulk/submit` with `callback`. Findymail: parallel single calls. Anymailfinder: bulk JSON, size not in findings.

## 6. Open checks

Each is a test on the 50 held accounts. Misses are free on every finder, so cost is the paid hits.

1. **URN acceptance.** Send 20 Short-roster URNs to Prospeo `linkedin_url`, Findymail `business-profile`, Anymailfinder `linkedin_url`. Expect `NO_MATCH` or error. Cost: at most 1 credit per hit per provider; LeadMagic `b2b-profile-email` excluded at 5 credits.
2. **Credential suffixes.** 20 names carrying `, CPM`-style suffixes, sent raw and stripped to LeadMagic `email-finder`. Compare hit counts. Cost: up to 40 credits.
3. **Domain-string company names.** 20 older accounts, Prospeo with `company_name` only versus `company_website` only. Measures the mismatch the docs warn about. Cost: up to 40 credits.
4. **Catch-all vocabulary.** The catch-all domains in the 50 from our probe, through LeadMagic `email-finder` and Prospeo `enrich-person`. Does Prospeo return `VERIFIED` where LeadMagic returns `valid_catch_all`? Cost: up to 2 credits per name.
5. **Prospeo bulk billing on misses.** One 50-record `bulk-enrich-person` call; `total_cost` must equal the `matched` count. Cost: matched count in credits.
6. **Findymail `search/name` miss shape.** 10 names known to have no email. Is a miss a 200 with no contact, or a 402/423 error? Cost: $0.
7. **Anymailfinder 30-day dedup.** Re-send 25 already-found names; credits consumed should be 0. Cost: $0 if the docs hold.
8. **Company LinkedIn URL lift at Prospeo.** 50 names with and without `company_linkedin_url` alongside `company_website`. Cost: up to 100 credits, minus the 90-day free re-enrich window.
