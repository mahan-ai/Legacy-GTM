# Super waterfall, pay-per-use only (2026-09-11)

Decision record. Extends `email-waterfall-providers-2026-09.md` (vendor landscape) and `people-finder-bakeoff-2026-09-10.md` (measurements on 50 held accounts). Owner rules: no Instantly credits for leads, accounts or verification; pay-per-use only; every PAYG claim checked on the vendor's own page; everything measured before trusted; target ~10,000 contacts a month.

Pricing was re-audited 2026-09-11 against vendor pricing, checkout, help and terms pages. `corr.` marks a figure that changed on verification.

## 0. Corrections from runs made the same afternoon

**Correction to §1, same evening.** "API without a plan: yes" for Enrow was
inferred from the existence of API docs, not verified; Luka's own signup
got free finds and no API key. The question "does the free tier issue an
API key" was re-checked per vendor with quoted sources in
`api-access-minimum-spend-2026-09-11.md`: free key on Findymail, Tomba,
Anymailfinder, LeadMagic, Datagma and Hunter; paid unlock on Enrow ($17
Start), Icypeas ($19 Basic); Wiza unclear (one-time $50 pack is the safe
path). Prospeo is already on a paid plan (5,000 credits, coupon).

Three measurements landed after the synthesis below was written. They change
the order in section 2 and the cost model in section 3; read them first.

1. **Apify email mode collapses on small accounts.** The 67% address rate
   came from the mis-sized large operators. On eight genuine `11-50`
   accounts, 119 profiles produced 17 addresses and only 4 at the company
   domain ($1.24). Step 2 is therefore **only for accounts above ~50 staff**.
   On the firms we target, the convention has to be seeded by a pay-on-found
   finder (Tomba, then Enrow), not by Apify. The "60% before any paid finder"
   line in section 3 no longer holds for the small-account majority.
2. **A pay-per-result verifier on Apify matches Instantly.** Against 218
   addresses with an Instantly verdict: `vulnv/email-validator` agreed on
   217 at $0.002 each; `sumitr_mardy/email-verifier` agreed on 205 and flags
   catch-all domains (34 flagged, 12 of which Instantly had called verified);
   `blessiticus/email-verifier-pro` rejected 44 good addresses. No new
   account is needed for verification. Reoon at $0.00119 stays the cheaper
   option once an account exists.
3. **The LinkedIn-URL rung is blocked by the roster format.** harvestapi's
   Short mode returns obfuscated URNs (`/in/ACwAA…`) for all 1,487 profiles;
   its Full mode returns public slugs for all 359. Two Apify LinkedIn-to-email
   actors returned nothing on URNs and charged $0. Wiza and any URL finder
   need the Full-mode roster ($8 per 1k profiles) or a URN-to-slug step.
   Three Apify Store name+domain finder actors failed outright on a 100-name
   batch; treat that family as unreliable and use Tomba and Enrow instead.

Revised order for `11-50` accounts: roster (Short) → rank ~4 → Tomba on the
top 2 names → learned convention on the rest → verify (Apify `vulnv` or
Reoon) → Enrow → Wiza only where a public slug exists. Apify email mode is
inserted after ranking **only** for accounts above ~50 staff.

Indicative cost at 10,000 names a month under that order, with the finder
hit rates still unmeasured on our list: seeds 5,000 Tomba lookups at a 30%
find rate ($13), convention verifies 10,000 × $0.002 ($20), Enrow on a 4,000
residual at 20% ($10), pre-send verify ($12), roster runs ($175). About
**$230 a month plus Wiza**, but the Tomba and Enrow rates are the whole
model and experiments E4 and E5 decide it.

## 1. Pay-per-use, verified

**Yes.** Credits bought once, no plan required, API works off the balance.

| Provider | PAYG mechanism | Minimum purchase | Credit expiry | API without a plan | $/found email at 10k/mo | Pay on found | Verified on |
|---|---|---|---|---|---|---|---|
| Enrow | one-time credit pack | $125 for 10,000 (corr.: no pack below 10k; "Custom from 1,000" is a subscription tier) | never (Terms 6.2) | yes, REST + MCP | $0.0125 | yes | enrow.io/en/pricing, terms |
| Tomba.io | "Pay as you go" toggle, no auto-renew | $44.50 for 5,000 | 12 months | yes, REST + bulk | $0.0089 | yes; verify included free | tomba.io/pricing |
| Wiza | one-time API credit pack (help-center only, not on pricing page, corr.) | $50 for 2,000 | never | yes, stated explicitly | $0.05 (2 credits); mobile $0.125 | yes | help.wiza.co/13551713 |
| Hunter.io Data Platform | annual credit pack, auto-renews unless cancelled | $61/yr (1,000 finds + 1,000 verifies) | 12 months | yes | ~$0.05 at min config; 10k rate not published (slider) | yes (corr.: confirmed on help.hunter.io) | hunter.io/data-platform |
| Reoon | "Instant Credits" one-time pack | $11.90 for 10,000 | never | yes | verifier: $0.00119/verify | n/a, unknowns refunded | reoon.com/email-verifier |
| MillionVerifier | one-time credit pack | ~$37-39 for 10,000 | never | yes (buy on web only) | verifier: ~$0.0037 | n/a, risky refunded | millionverifier.com |
| Verifalia | one-time pack on free account | $7.90 for 1,000 (corr.) | never | yes | verifier: ~$0.0049 (corr., USD from third-party quotes; own page localised) | n/a | verifalia.com/pricing |
| Bouncer | one-time credit pack | $8 for 1,000 | never | yes | verifier: ~$0.006 (10k tier third-party) | n/a, unknowns free | usebouncer.com/pricing |
| Emailable | one-time credit pack | $38 for 5,000 | never | yes | verifier: ~$0.0076 | n/a, unknowns refunded | emailable.com/pricing |
| NeverBounce | one-time credit pack | $8 for 1,000 | 12 months | yes | verifier: $0.008 | n/a, duplicates free | neverbounce.com/pricing |
| ZeroBounce | one-time pack, separate from ONE plan | $39 for 2,000 | never | yes | verifier: $0.0129 | n/a, unknowns free | zerobounce.net/pricing |

**Unclear.** Something on the vendor's page reads as PAYG but a plan sits underneath, or the price is not published.

| Provider | What is unclear | Cheapest plan covering 10k/mo | Effective $/found |
|---|---|---|---|
| Icypeas | billed monthly, but credits never expire after cancel (buy once, cancel) | Advanced $89/mo, 10,000 | $0.0089 |
| Scrubby | PayGo toggle at $0.008/credit, ~$10 min; API access without a plan unverified | Growth $97/mo, 15,000 | verifier $0.0064 |
| Snov.io | "Pay as you go" banner is pay-on-success marketing; no plan-less checkout found | Starter $39/mo, 1,000; 10k tier not resolved | ~$0.039 |
| Datagma | homepage lists "Large Volume Pay As You Go", contact sales, no price (corr.: softened from "no") | Expert $249/mo, 22,500 | $0.0111 |
| LeadMagic | top-ups sold only inside an active plan; functionally no | Growth $249/mo, 20,000 | $0.01245 |
| RocketReach | docs mention a "$5 Base" credit tier; no checkout found | Custom from $6,000/yr | not published |

**Subscription only.** Credits, add-ons and top-ups all require an active renewing plan.

| Provider | Cheapest plan covering 10k/mo | Effective $/found |
|---|---|---|
| Prospeo | Pro $249/mo, 15,000 (add-ons are recurring, per help center) | $0.0166 |
| Findymail | Business $249/mo, 15,000 | $0.017 |
| Anymailfinder | $199/mo, 10,000 | $0.02 |
| GetProspect | Growth 20K $199/mo (standalone $29 pack is verify only) | $0.0199 |
| Muraena | $89/mo on pricing page vs $149/mo in API docs, 10,000; live contradiction (corr.) | $0.0149 at the safer figure |
| Cleanlist | Scale $449/mo annual, 15,000/mo (corr.: re-tiered; top-up $0.10 needs a paid plan) | $0.0299 |
| Skrapp | Enterprise $349/mo, 50,000; only tier with API | $0.0349 |
| BetterContact | $399/mo, 10,000 | $0.0399 |
| Persana | Pro $400/mo, 18,000; site says it is sunsetting into Rox | ~$0.04 |
| Apollo | Basic $49/mo annual, ~2,500/mo, plus recurring add-ons | ~$0.03-0.06 |
| FullEnrich | slider; $0.055 at 1,000 tier, 10k rate not published (corr.: $499 figure unverifiable) | unverified |
| Dropcontact | Starter $79/mo, 500; 10k price behind slider | not published |
| Kaspr, Lusha, Surfe, ContactOut, Clay | plan or sales quote for any API use | $0.11-0.14, custom, custom, custom, $0.01-0.30 |
| TrueList | Basic $39/mo unlimited verifies | verifier $0.0039 at 10k |

## 2. The super waterfall, pay-per-use only

Every Instantly step is replaced. Pay-on-found rungs go cheapest first; a miss costs nothing. Hit shares marked *measured* come from the 50-account bake-off; *haircut* means the prior doc's ~20%-of-residual assumption for rungs with no independent number on our list.

| Step | Provider | Input | Why here | Price | Expected hit on residual |
|---|---|---|---|---|---|
| 0 | Apify `harvestapi/linkedin-company-employees`, Short mode | company LinkedIn URL | replaces SuperSearch count and preview; gives names, titles, person URLs | ~$0.07 per account, ~30 staff | 43 of 48 accounts covered (measured) |
| 1 | Rank per lane, ~4 names per account | roster titles | only ranked names go downstream | free | n/a |
| 2 | Apify Full + email search mode, **accounts above ~50 staff only** (see §0) | company LinkedIn URL | seeds the convention where it works | $12 per 1k profiles, ~$0.04 per verified | 67% on large accounts; **3% at the company domain on `11-50` accounts** (measured) |
| 3 | Learned convention per domain | first, last, domain, seeds from step 2 | free string build; only verification is paid | verify only | 46% where a convention is known; 11% blind (measured) |
| 4 | Verify: Apify `vulnv/email-validator` now, Reoon once an account exists | every candidate address | 217/218 agreement with Instantly (measured); replaces the 0.25-credit verify | $0.002 (Apify) or $0.00119 (Reoon) | n/a |
| 5 | Tomba | first, last, domain | cheapest pay-on-found finder | $0.0089 | unverified; haircut |
| 6 | Enrow | first, last, domain | independent 40.9% hit, 2.3% bounce | $0.0125 | haircut |
| 7 | Wiza | person LinkedIn URL, **public slug required** (Full-mode roster, see §0) | only PAYG finder taking a URL; most expensive, so last | $0.05 | unverified; haircut |
| 8 | Reoon pre-send pass | every resolved address | nothing is sent unverified | $0.00119 | n/a |
| opt | Wiza mobile | person LinkedIn URL | only PAYG mobile source | $0.125 | not published |
| opt | Hunter Data Platform | first, last, domain | 57.6% in a competitor-run test; annual auto-renew, so experiment only | ~$0.05 | unverified |

Exa: not reasonable for names. Its people matched on company name and only 13% of their built emails verified. Reasonable for one job: locating the company LinkedIn URL for accounts that lack one (2 of 50 in the sample). Never pay a finder on an Exa-only name.

## 3. Cost model at 10,000 contacts a month

10,000 ranked names enter the waterfall each month. Reoon at $0.00119 per verify.

**60% resolution (6,000 emails).** Reached before any paid finder.

| Step | Arithmetic | Found | Cost |
|---|---|---|---|
| Apify email mode, capped to ranked profiles | 10,000 x $0.012 | 6,700 addresses, 4,560 verified (67% x 68%) | $120.00 |
| Verify Apify addresses | 6,700 x $0.00119 | | $7.97 |
| Convention on 5,440 residual | 5,440 x $0.00119 | 1,440 (26%; below the measured 46% because only 22 of 44 accounts yielded a convention) | $6.47 |
| Pre-send pass | 6,000 x $0.00119 | | $7.14 |
| Total | | 6,000 | $141.58, $0.024 per email |

**75% resolution (7,500 emails).** Paid rungs must find 1,500 of the 4,000 residual.

| Step | Arithmetic | Found | Cost |
|---|---|---|---|
| Steps above, less pre-send | | 6,000 | $134.44 |
| Tomba, haircut 20% of 4,000 | 800 x $0.0089 | 800 | $7.12 |
| Enrow, haircut 20% of 3,200 | 640 x $0.0125 | 640 | $8.00 |
| Wiza, closes the gap | 60 x $0.05 | 60 | $3.00 |
| Pre-send pass | 7,500 x $0.00119 | | $8.93 |
| Total | | 7,500 | $161.49, $0.022 per email |

If the Apify email mode cannot be capped to the ranked profiles, step 2 runs on the whole roster: 2,500 accounts x 30 profiles x $0.012 = $900. That is the single largest unknown and experiment E2 settles it.

**Name discovery.** 10,000 names at ~4 usable per account = 2,500 roster runs x $0.07 = $175.00.

**Monthly total:** $316.58 at 60%, $336.49 at 75%. Minimum packs to open: Enrow $125 (10,000 credits, never expire, ~15 months at 640 finds), Tomba $44.50, Wiza $50, Reoon $11.90 per 10,000 (about 20,000 verifies a month, ~$24).

Supply check: Attio holds 1,111 empty accounts and 1,893 ICP accounts in total. 2,500 accounts a month exceeds both. Account supply, not enrichment cost, caps throughput.

## 4. Where a subscription would actually be cheaper

| Provider | PAYG | Cheapest plan | Ratio | Break-even |
|---|---|---|---|---|
| Enrow | $0.0125 | Pro $87/mo, 10,000 = $0.0087 | 1.4x, under 2x | 6,960 finds a month; expected Enrow volume ~640 |
| Hunter | ~$0.05 at min config | Growth ~$114/mo, 10,000 = ~$0.011 | ~4.5x on the min config; 10k PAYG rate not published | not computable |
| Wiza vs subscription-only finders | $0.05 | LeadMagic Growth $249/mo = $0.01245 | 4x | 6,640 Wiza finds a month to repay $249; expected ~60 |
| Verifiers | Reoon $0.00119 | TrueList $39/mo unlimited = $0.0039 | PAYG cheaper | none |

Recommendation: take none. Enrow is under 2x. The two above 2x only pay back at rung volumes 10x to 100x what the model predicts, and Hunter's real PAYG rate at 10k is unpublished. Revisit only if a measured rung exceeds its break-even for two consecutive months.

## 5. Experiment protocol

Same 50 accounts, the 985 residual names on disk. Cheapest evidence first. Free tiers before any pack.

| # | Step tested | Sample | Metric | Cost | Promote / demote |
|---|---|---|---|---|---|
| E1 | Reoon as verifier | 100 addresses with a known Instantly verdict (73 verified, 27 failed) | agreement with Instantly | $0 (100 free instant credits) | ≥95% agree: Reoon is the verifier. Else run MillionVerifier trial pack ($4.90/2,000) on the same 100 |
| E2 | Apify email mode on small accounts, and whether the run can be capped | 10 accounts in the 11-50 band, 40 profiles each | address share, verified share (Reoon), cost per verified; can the actor take a profile list or cap | ~$4.80 (400 x $0.012) | verified share ≥40%: step 2 stays first. <25%: demote below Tomba. No cap possible: re-run cost model at $900 |
| E3 | Convention seeded from Apify addresses | ranked roster names at the E2 accounts, ~300; plus 100 no-convention names with all 16 patterns | verified rate vs 46% and 11% | ~$0.50 (Reoon) | ≥35% keeps step 3. 16 patterns ≥20% replaces the 3-pattern guess |
| E4 | Tomba | 25 residual names on the free tier, then 500 on the $44.50 pack | found rate, Reoon-verified rate | $0, then $44.50 | found ≥15% and verified ≥90%: rung 5. Found <10%: drop |
| E5 | Enrow | 50 residual names that failed Tomba, free credits | incremental found, verified | $0 | incremental ≥15%: buy the $125 pack. <5%: drop |
| E6 | Wiza | 100 names with a LinkedIn URL that failed rungs 3-6; 20 free, then $50 pack | incremental found, verified | $0, then $50 | incremental ≥10%: keep last. Else drop; mobile stays optional |
| E7 | Hunter Data Platform | 50 residual names on the 50 free credits | incremental found, verified | $0 | beats Enrow's incremental: consider the $61/yr pack, cancel renewal on purchase. Else skip |
| E8 | Exa for company LinkedIn URL | the accounts in the 1,111 lacking a URL, capped at 50 | URL found and matches the domain's site | ~$0.02 per search (bake-off: $3.27 for 150) | ≥80% correct: Exa fills missing URLs. Never used for names |
| E9 | One alternative Apify Store roster-with-email actor | the 10 E2 accounts | verified emails per dollar vs harvestapi's ~$0.04 | ≤$5 | cheaper per verified at equal coverage: swap. Else stay |

Run E1 to E3 in one day, E4 to E7 the next. Total cash before any pack: under $6. All packs together: $231.40.

## 6. Accounts to create

| Provider | Purpose | Free tier | Card for free tier | Minimum spend |
|---|---|---|---|---|
| Reoon | verifier | 100 instant credits | no | $11.90 for 10,000 |
| Tomba | finder rung 5 | 25 credits a month | unverified | $44.50 for 5,000 |
| Enrow | finder rung 6 | 50 finds + 200 verifies | unverified | $125 for 10,000 |
| Wiza | finder rung 7, mobile | 20 + 5 a month | unverified | $50 for 2,000, bought via the help-center path |
| Hunter.io | E7 only | 50 credits a month | no | $61 a year, auto-renews |
| MillionVerifier | E1 fallback only | trial pack may appear | unverified | $4.90 for 2,000 trial, ~$37-39 for 10,000 |

Apify and Exa: existing accounts, usage billed. Instantly: no further credit purchases; the plan lapses 2026-09-18.
