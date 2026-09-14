# Contact finder input compatibility, part 2 (2026-09-11)

Judge's record, continuing `contact-finder-input-compatibility-2026-09-11.md`. Same contract (section 1 of part 1), same rules. This part judges Enrow, Tomba, Icypeas and Datagma, their verifiers, and the roster source.

The findings delivered to this judge contained only those four providers; the Datagma verification block arrived truncated. Wiza, Hunter, FullEnrich, BetterContact, Apollo and Dropcontact were not in the findings and get no verdict.

New measured fact used throughout: a Short-roster URN resolves to a public slug via `harvestapi/linkedin-profile-scraper` (`profileIds` input, mode "Profile details no email", $4 per 1k). 10 of 10 resolved at ~$0.004 per person. The output carries `currentPosition[0].companyName`, a free current-employer check.

## 1. Provider input requirements

`corr.` marks an item corrected during verification.

| Provider | Endpoint used | Required inputs | LinkedIn URL forms | Company identifier | Name format | Extra inputs | Billing on unknown | Sync/async | Bulk size | Rate limit | Docs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Enrow | `POST /email/find/single`, `POST /email/find/bulk` | `fullname` + (`company_domain` or `company_name`) | Email Finder takes none. Phone Finder `linkedin_url`: public slug in every example; URN not documented; 400 `Invalid linkedin_url format` exists, accepted forms not listed | either; `company_domain` bare or full URL; `company_name` disambiguated only by `settings.country_code` | `fullname` single string (Email Finder); `first_name` + `last_name` (Phone Finder) | `settings.country_code`; `custom` echo | 1 credit only when found; `qualification` binary `valid` / `invalid`, no catch-all value by design | async: POST returns `id`; poll `GET ...?id=` or `settings.webhook` | 5,000; same per-item price | 10 POST/s per key; one bulk POST counts once; GET unlimited | docs.enrow.io/api-reference/email-finder/find-single.md |
| Tomba | `GET /v1/email-finder` | (`domain` or `company`) + (`full_name` or `first_name`+`last_name`) | Email Finder takes none. LinkedIn Finder `url` (path `/v1/linkedin` in docs, `/v1/linkedin-finder` on marketing, corr.): public slug in every example; Sales Navigator and Apollo URLs claimed; URN not documented | either; `company` minLength 3, maxLength 75; `domain` wins if both sent | first+last or full | `enrich_mobile`; `webhook_url` | 1 credit only on a valid email; misses free per marketing pages, not the API reference; same query within a month free | sync default, 180 s timeout advised; `webhook_url` async | CSV up to 10,000 rows, duplicates skipped | per plan: Free 1 rps / 2 rpm / 5 per day; Basic 3 / 50 / 500; Growth 5 / 80 / 1,000; Pro 8 / 150 / 4,000; PAYG 20k 10 / 200 / 4,000; 50k+ unlimited; 429 with `Retry-After` | docs.tomba.io/api/finder |
| Icypeas | `POST /api/email-search`; `POST /api/bulk-search` task `email-search` | `firstname` or `lastname` (at least one) + `domainOrCompany` | Email search takes none. `GET /api/scrape/profile?url=`: public slug only in examples; `wrong_linkedin_url` fires on non-`/in/` paths; URN not documented; output `lid` is the slug | one field `domainOrCompany`; matching logic not documented | separate `firstname`, `lastname`; no full-name input | `custom.webhookUrl`, `custom.externalId` | per found; NOT_FOUND free; credit amount per found email not in findings | async: POST returns `item._id` and `success` (validation errors also return HTTP 200); poll `POST /api/bulk-single-searchs/read` or webhook | 5,000 rows `[firstname, lastname, domainOrCompany]`; `user` required on some doc variants | email-search 10/s; bulk-search 1/s; results read 30/min | api-doc.icypeas.com/find-emails/email-discovery/ |
| Datagma | `GET /api/ingress/v8/findEmail` (also shown as `v6`, not reconciled) | `apiId` + (`firstName`+`lastName` or `fullName`) + `company` | Email finder takes a company page only (`linkedInSlug`). Person URLs anywhere: `https://linkedin.com/in/username` only; Sales Navigator and VMID URLs rejected with 409 `Use regular LinkedIn URL`; URN not among documented forms | one field `company`: "Domain name or Company name"; `linkedInSlug` (`/company/<id>`, `/company/<slug>/`, `/sales/company/<id>`) raises match rate "by at least 20%" | first+last or full, mutually exclusive | `linkedInSlug`; `findEmailV2Country`; `findEmailV2Step` | "0 credits if no verified result"; catch-all "Most Probable Email" not billed; per-verified amount not in findings | sync only, no database | none; single GETs | 10 requests/s | datagmaapi.readme.io/reference/ingressservice_findemailv8 |
| Wiza, Hunter, FullEnrich, BetterContact, Apollo, Dropcontact | not in the findings received | | | | | | | | | | |

Phone paths: Enrow `POST /phone/single` takes `linkedin_url` or `first_name`+`last_name`+`company_domain`, 40 credits per found (50 legacy, corr.), bulk 3,000. Tomba `GET /v1/phone-finder` takes `email`, `domain` or `linkedin`; price conflicts across Tomba's own pages (corr.). Icypeas: not shipped. Datagma `GET /api/ingress/v1/search` takes `username` (slug URL) or `email`; billing not documented.

## 2. Compatibility verdicts

Roster modes: Short ($4 per 1k, URN only), Full ($8 per 1k, slug), or Short plus the $0.004 resolve on ranked names.

**Enrow: COMPATIBLE WITH TRANSFORMATION on the Short roster.** Email Finder takes `fullname` as one string. Build `firstName + " " + lastName` after stripping credentials, the same free string work Findymail needed in part 1. Send `company_domain` = `domains`. Never send `company_name`: the only disambiguation is `settings.country_code`, and ~79% of older Attio names are the domain string. Cost: 1 credit per found, $0 on miss. Phone Finder name path is COMPATIBLE NOW at 40 credits per found. The `linkedin_url` phone path needs the resolve; URN not documented.

**Tomba: COMPATIBLE NOW on the Short roster.** Send `first_name`, `last_name`, `domain` = `domains`. Sync. Guards: the Free plan allows 5 calls a day; only marketing pages say misses are free. LinkedIn Finder needs the resolve; URN not documented, and the path is unsettled between `/v1/linkedin` and `/v1/linkedin-finder`.

**Icypeas: COMPATIBLE NOW on the Short roster.** Send `firstname`, `lastname`, `domainOrCompany` = `domains`. The results read is 30 per minute, so use `POST /api/bulk-search` in 5,000-row batches with `custom.webhookUrlBulkDone`. Check `success`, not the HTTP code. `GET /api/scrape/profile` needs the resolve, 1.5 credits per found; URN not documented.

**Datagma: COMPATIBLE NOW on the Short roster.** Send `firstName`, `lastName`, `company` = `domains`, and `linkedInSlug` = Attio `linkedin` on the 48 of 50 accounts that hold it. No bulk, sync only, fan out under 10 requests/s. Phone `/v1/search` needs the resolve; Datagma documents `/in/username` only, so a raw URN is expected to 409.

**Wiza: COMPATIBLE NOW on the Short roster** (verdict added from the docs
findings the judge did not receive; source docs.wiza.co, Start Individual
Reveal). `POST /api/individual_reveals` takes one of: `profile_url` (public
slug; the help center says Sales Navigator and Recruiter URLs also work; URN
not documented), or `full_name` plus `company` or `domain`, or `email`.
So the name path runs today: build `full_name` from `firstName + lastName`
(credentials stripped), send `domain` = `domains`, set
`enrichment_level` = `partial` for email only or `phone` for mobiles.
Async: POST returns a job id, poll `GET /api/individual_reveals/{id}` or
pass `callback_url`. Output: `data.email`, `data.email_status` (`valid`,
`risky`, `unfound`), `data.emails[]`, `data.phones[]`, and `credits.api_credits`
broken out by cause. Billing only when data is returned; `scrape_credits`
is 1 when the profile matched. Attio: `valid` writes Verified; `risky` writes
the catch-all state; `unfound` writes nothing. This retires the earlier
assumption that Wiza is URL-only; the slug resolve is optional for it.

**Hunter, FullEnrich, BetterContact, Apollo, Dropcontact: NO VERDICT.** Their
docs findings exist in the workflow journal but were not judged; none is in
the current waterfall.

Transformation costs: string work $0; URN resolve ~$0.004 per person on ranked names only; Full instead of Short +$0.004 per profile across the whole roster, so the resolve wins whenever not every row reaches a URL rung.

## 3. Output contracts and how they map to Attio

Rule unchanged from part 1: Verified only for a definitive positive; catch-all gets its own state; our probe (19% of TAM domains catch-all) gates every Verified write from a binary vocabulary.

| Provider | Fields returned | Status vocabulary | Catch-all / confidence flags | Write to `email_addresses` | Write to `email_verification` |
|---|---|---|---|---|---|
| Enrow | `email`, `qualification`, `info.company_domain`, `info.fullname`, `info.firstname`, `info.lastname`, `custom`; bulk `stats.valid`, `stats.credits_cost.{initial,refunded,final}` | `valid`, `invalid`, `ongoing` | none; binary by design | `email` when `qualification` = `valid` | Verified, unless our probe marks the domain catch-all: then the catch-all state |
| Tomba | `email`, `score` 0-100, `accept_all`, `webmail`, `disposable`, `pattern`, `verification.status`, `sources[]`, `phone_data[]` | `verification.status`: `valid`, `invalid`, `accept_all`, `webmail`, `disposable`, `unknown` | `accept_all` boolean, `score` | `email` when `verification.status` = `valid` or `accept_all` | Verified only for `valid` with `accept_all` false; `accept_all`: catch-all state; `unknown`: unverified |
| Icypeas | `items[].results.emails[].email`, `certainty`, `mxRecords`, `mxProvider`, `firstname`, `lastname`, `fullname`, `gender`; `phones[]` empty | `items[].status`: `NONE`, `SCHEDULED`, `IN_PROGRESS`, `DEBITED` official; `FOUND`, `NOT_FOUND`, `DEBITED_NOT_FOUND`, `BAD_INPUT`, `INSUFFICIENT_FUNDS`, `ABORTED` third-party only | `certainty` (observed `ultra_sure`; enum not documented) | `email` when `status` = `DEBITED` | Verified only for `certainty` = `ultra_sure` and domain not catch-all by our probe; other values unverified until the enum is documented |
| Datagma | `email`, `emailDomain`, `status`, `patterns[]`, `mxfound`, `smtpCheck`, `cachAll` (spelled so) | `status` enum not documented; `valid` seen once; buckets "Email Output" and "Most Probable Email Output" | `cachAll`, `smtpCheck` booleans | `email` when `smtpCheck` true, or `cachAll` true (free, probable) | Verified only for `smtpCheck` true and `cachAll` false; `cachAll` true: catch-all state |

## 4. Roster source

Documented input and output of `harvestapi/linkedin-company-employees` were not in the findings. Below is the contract as measured on 50 accounts.

| Mode | Price | Input | Output per person | Public slug |
|---|---|---|---|---|
| Short | $4 per 1k | company LinkedIn URL | `firstName`, `lastName`, `currentPositions[0].title`, `currentPositions[0].companyName`, `location`, `openProfile`, `premium`, `linkedinUrl` | no: URN `/in/ACwAA...` on 1,487 of 1,487 |
| Full | $8 per 1k | same | Short fields plus public slug URL and more profile fields | yes: 359 of 359 |
| Full + email search | $12 per 1k | same | Full plus `emails[]` | yes; `emails[]` mostly above ~50 staff, almost never at 11-50 |

Nothing in Short mode yields a public slug. The resolve closes that: `harvestapi/linkedin-profile-scraper`, `profileIds` = the URN, mode "Profile details no email", ~$0.004 per person, 10 of 10 resolved, plus `currentPosition[0].companyName` to check against the roster's `companyName`.

Recommended roster mode per rung:

| Rung | Mode | Why |
|---|---|---|
| Enrow Email Finder | Short | `fullname` + `company_domain` |
| Tomba Email Finder | Short | first+last + `domain` |
| Icypeas email-search | Short | first+last + `domainOrCompany` |
| Datagma findEmail | Short | first+last + `company` + `linkedInSlug` |
| Enrow Phone Finder name path | Short | first+last + `company_domain` |
| Tomba LinkedIn Finder, Icypeas scrape/profile, Enrow phone `linkedin_url`, Datagma `/v1/search` | Short + resolve on ranked names | URN not documented anywhere; Datagma documents slug only |
| Full, Full + email | not needed | resolve is cheaper than a whole-roster Full run |

## 5. Verifiers

| Verifier | Endpoint | Input | Output | Catch-all semantics | Billing |
|---|---|---|---|---|---|
| Enrow | `POST /email/verify/single`; `/email/verify/bulk` (5,000) | `email`; bulk `emails[]` | `email`, `qualification`, `custom` | none: `valid` / `invalid` / `ongoing`; `invalid` here means undeliverable, unlike the finder; docs claim deterministic catch-all handling | 0.25 credit per check, always charged |
| Tomba | `GET /v1/email-verifier` (query param or path segment, inconsistent, corr.) | `email` | `status`, `result`, `score`, `accept_all`, `mx_check`, `smtp_server`, `smtp_check`, `greylisted`, `block`, `gibberish`, `disposable`, `webmail`, `regex`, `smtp_provider`, `whois.*` | `status` `accept_all` and `accept_all` boolean; `result` `deliverable` / `undeliverable` / `risky` (`unknown` per one wrapper) | 1 credit per verification; failed free; accept-all does not consume |
| Icypeas | `POST /api/email-verification`; bulk task `email-verification` (5,000) | `email` | via `bulk-single-searchs/read`; verification result fields not in findings | not documented as a distinct case | 0.1 credit per tested email, charged per attempt |
| Datagma | no standalone verifier; `smtpCheck` and `cachAll` ride on findEmail | | | | |

Write rule: Tomba `result` = `deliverable` with `accept_all` false writes Verified; `risky` or `accept_all` true writes the catch-all state. Enrow `valid` writes Verified only after our own catch-all probe, because its vocabulary carries no catch-all signal. Icypeas is unusable for `email_verification` until its verification output is documented.

## 6. Runnable-today waterfall across both parts

Once-off normalisation, all free: bare `domain` with no scheme or `www`, drop `*.ueniweb.com`; strip credentials after a comma from `lastName`; emit `full_name` alongside `first_name` and `last_name`; pass Attio `linkedin` as the company page only to Prospeo and Datagma; never use domain-string company names.

**Rungs that run on the Short roster after that normalisation.** Order is a price question; every one is documented pay-on-found, except Tomba, where miss-free is marketing text only.

1. Tomba `email-finder`: first+last + `domain`, sync, 1 credit per valid.
2. Datagma `findEmail`: first+last + `company` + `linkedInSlug`, sync, catch-all free.
3. Icypeas `email-search`: first+last + `domainOrCompany`, async bulk, per found.
4. Enrow `email/find`: `fullname` + `company_domain`, async, 1 credit per found.
5. Part 1: Prospeo, LeadMagic, Anymailfinder (first+last + domain), Findymail (`name` + `domain`); see part 1 for the subscription gate.

**Rungs that need the slug resolve, ~$0.004 per person, ranked names only.** By price per found: Findymail `business-profile` 1 credit, Prospeo `linkedin_url` 1, Anymailfinder `linkedin_url` 1, Tomba LinkedIn Finder 1, Icypeas `scrape/profile` 1.5, LeadMagic `b2b-profile-email` 5, Enrow Phone Finder 40 (phone), Datagma `/v1/search` (phone, billing not documented). The resolve's `currentPosition[0].companyName` check runs first and drops people who have left.

**Not placeable:** Wiza, Hunter, FullEnrich, BetterContact, Apollo, Dropcontact, pending their findings.

Open checks on the 50 held accounts: (1) 20 URNs to Tomba LinkedIn Finder and Icypeas `scrape/profile`, expect rejection. (2) Tomba miss billing on 10 known-miss names. (3) Datagma `linkedInSlug` lift. (4) Icypeas `certainty` and Datagma `status` enums across 100 finds.
