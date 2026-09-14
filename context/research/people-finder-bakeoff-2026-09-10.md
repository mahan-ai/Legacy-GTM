# People finder bake-off — 50 held accounts, three sources, one waterfall (2026-09-10)

The question: Attio holds 1,893 ICP-size PM companies and 1,111 of them have
no free, verified person. How do we find people at accounts we already hold,
and what does an emailable senior contact cost?

Everything below was **measured today**, on the same 50 accounts, with the raw
outputs kept. Companion: `email-waterfall-providers-2026-09.md` (the vendor
landscape, verified against pricing pages).

## The sample

50 companies drawn from the 1,111 with a domain and zero free verified people,
stratified 13 / 13 / 13 / 11 across `11-50` × `51-250` and
`Third-party PM` × `Owner-operator`. 48 carry a company LinkedIn URL.

Two things the sample itself taught:

- **Four accounts were mis-sized in Attio.** `irtliving.com`,
  `crescentheights.com`, `billingsleyco.com`, `traditionsofamerica.com` sit in
  the 51-250 band and hold 72 to 240 people each in SuperSearch. They are
  large operators. Size on the TAM imports is still a weak field.
- **Two "domains" were `*.ueniweb.com` site-builder subdomains** and return
  nothing anywhere. A domain is not always a company.

## E0 · SuperSearch count and preview — free

`enrichment_count` and `enrichment_preview` cost nothing and accept a
`domains` list plus `level` or `title` filters. The count ignores
`show_one_lead_per_company`. Preview returns names, titles, LinkedIn URLs and
whether we already own the lead.

| Filter on the 50 domains | Leads |
|---|---|
| All levels | 1,695 (724 of them at the four oversize accounts) |
| Owner / Partner / CxO | 29 |
| VP / Director / Executive | 192 |
| Manager / Senior | 460 |

Excluding the oversize four and the two dead subdomains: ~970 people at 44
accounts, ~22 per account, already in SuperSearch with emails available at one
credit each.

## E1 · SuperSearch pull by domain — 115 credits

Two imports into lead lists, `skip_owned_leads` on, work-email enrichment on.

| Pull | Leads | Verified emails | Levels |
|---|---|---|---|
| L3/L4 seniority levels | 97 | | L4 34 · L3 60 |
| Sales persona titles (leasing mgr, maintenance mgr, regional mgr, ops) | 59 | | L2 57 |
| **Total** | **156** | **93** | 28 of 44 accounts covered |

63 leads arrived without an email despite `skip_rows_without_email`; 19 came
back on an alternate corporate domain (`apertopm.com` for `apertoliving.com`).
Match pulled leads to accounts on `payload.sourceCompanyDomain`, never on the
email domain.

**~3.3 verified senior people per covered account, 64% of accounts covered,
about 1.2 credits per verified email.** Lead-list imports did not move the
workspace lead count (18,712 of 25,000).

## E2 · Exa people search — $3.27

Three department queries per account, 25 results each, `category: people`.
3,720 hits collapsed to 1,398 people whose current employer name matched the
account. 50 of 50 accounts covered. By level: L4 190 · L3 323 · L2 213 ·
L1 496.

Then the check that matters: **only 22% of those people were confirmed by
either other source, and only 13% of their pattern-built emails verified**
against 46% for Apify's. Exa is matching on company *name*, and names like
"Horizon", "Excel", "Atlantic" collide. Treat Exa's people counts as an upper
bound and never pay a finder on an Exa-only name.

## E4 · Apify LinkedIn roster — $3.50

`harvestapi/linkedin-company-employees`, Short mode, one run per company
LinkedIn URL, 50 profile cap. 48 companies, 1,449 people, 43 accounts covered,
about $0.07 per account. Titles live in `currentPositions[0].title`; the
`headline` field is freeform and maps badly.

By level: L4 114 · L3 238 · L2 154 · L1 499 · unmapped 444.

**Join on the company LinkedIn URL is what makes this precise.** 23% of its
people were confirmed by another source, but 46% of its names resolved to a
verified email by convention alone, so the names are real. The August bake-off
reached the same conclusion for the same reason.

## E3 · The email waterfall — 204 credits + $2.76

Inputs: 985 L2 to L4 names with no email after E1.

**Step 1 · learn the convention, construct, verify.** From the 93 SuperSearch
emails, 22 of 44 accounts yielded a convention (`flast` 13, `first` 5,
`firstl` 3, `first_last` 1). Instantly verification costs 0.25 credit and is
async (POST, then GET after ~30 s).

| Arm | Names | Verified | Rate | Credits per verified |
|---|---|---|---|---|
| Learned convention, Apify-sourced names | 160 | 73 | **46%** | 0.5 |
| Learned convention, Exa-sourced names | 349 | 47 | 13% | 1.9 |
| Three common patterns, no convention known | 100 | 11 | 11% | 6.8 |

**Step 1b · Apify email mode** on six accounts, 40 profiles each: 160 of 240
profiles carried an address, 153 at the company domain, $2.76 total. A
60-address sample verified at 68%. That is ~$0.04 per verified work email
with no per-name lookup and no extra vendor key.

**Correction, 2026-09-11: that yield is a large-account artifact.** Five of
those six accounts were the mis-sized large operators. Re-run on eight genuine
`11-50` accounts (119 profiles, $1.24): **17 profiles carried an address and
only 4 were at the company domain**. On the firms we actually target, Apify's
email search returns almost nothing. It stays in the chain only for accounts
above ~50 staff.

**Net effect on the 50 accounts**

| | Before | After |
|---|---|---|
| L2 to L4 people with a verified email | 65 | **202** |
| Accounts with an emailable L3 or L4 | 18 | **33** of 50 |

Spend: 319 credits (~$2.70) and $6.26 in cash, of which the Exa $3.27 should
not be repeated.

## What it costs per account

Per account, the chain that worked: one SuperSearch pull for seniors with
emails, one Apify roster run, convention-plus-verify on the roster, Apify email
mode for the rest.

| | Per account | For the 1,111 empty accounts |
|---|---|---|
| Instantly credits | ~6.5 | ~7,200 |
| Cash (Apify) | ~$0.13 | ~$145 |
| Emailable L2 to L4 people | ~4 | ~4,400 |

Credits available today: 5,481, and the **Hyper Credits subscription is set to
cancel on 2026-09-18**. That covers ~850 accounts at this rate, then either
the plan renews or the paid finders in the companion doc take over.

## The design this settles — `tools/finder/`

1. **Count and preview, free.** Decide per account how many seniors exist
   before spending a credit.
2. **Roster from the company LinkedIn URL** (Apify), titles from
   `currentPositions`, classified by `enrich.target_level`. SuperSearch by
   domain in parallel for the seniors that come with a verified email.
3. **Rank per lane** (L4 podcast/mentorship, L3 ops, L2 personas, L1
   content), one person per department, in planner demand order.
4. **Waterfall only the ranked names**, pay-per-use only since 2026-09-11
   (order and evidence in `super-waterfall-payg-2026-09-11.md` §0): Tomba on
   the top two names to seed the convention → learned convention on the rest
   → verify (Apify `vulnv` or Reoon) → Enrow → Wiza where a public LinkedIn
   slug exists. Apify email mode only above ~50 staff. Never on Exa-only
   names. No Instantly credits anywhere.
5. **Write everyone to Attio** with `email_verification` stamped; the
   planner's fill step takes it from there.

## Still untested

- Pay-on-found finders on our residual (Enrow, Prospeo free tiers, $0).
- All 16 conventions instead of 3 on no-convention accounts (100 credits).
- Whether Instantly `custom_flow` charges its 2 credits on a miss.
- Catch-all share across the 1,033 TAM domains.
- Apify email mode on small (11-50) accounts specifically; today's six were
  mostly the oversize ones.

## E5 · Apify pay-per-result actors as the Instantly-free waterfall (2026-09-11)

Owner rule from today: no more Instantly credits, pay-per-use only. Apify is
already usage-billed, so its Store actors were the first candidates.

**Verifiers, against 218 addresses with an Instantly verdict (120 verified,
98 invalid):**

| Actor | Price | Agrees with Instantly | Notes |
|---|---|---|---|
| `vulnv/email-validator` | $0.002 | **217 of 218** | plain valid/invalid |
| `sumitr_mardy/email-verifier` | $0.002 | 205 of 218 | flags catch-all: 34 risky, 12 of which Instantly had passed |
| `blessiticus/email-verifier-pro` | $0.00085 | 174 of 218 | rejected 44 good addresses as risky |

Verification no longer needs Instantly or a new account.

**Name+domain finders** (`clearpath`, `gp1991`, `snipercoder`): all three
failed on a 100-name batch (400 on input, two runtime failures). Low-user
actors; not a dependable rung. Tomba and Enrow, both verified pay-per-use,
are the path.

**LinkedIn-URL finders** (`pequod-labs`, `crustapi`): 0 of 60, $0 charged,
because every URL from the Short-mode roster is an obfuscated URN. The
Full-mode roster returns public slugs for all 359 of its profiles, so the URL
rung costs the Full roster ($8 per 1k) up front.

Raw outputs: `data/finder-bakeoff-2026-09-10/e5_apify_bakeoff.json` and
`e3b_apify_email_small.json`.

## E6 · Resolving roster URNs to public LinkedIn slugs (2026-09-11)

`harvestapi/linkedin-profile-scraper` with `profileIds` (the `ACwAA…` id from
the Short-mode roster) and mode "Profile details no email ($4 per 1k)":
**10 of 10 resolved to a public slug**, $0.036 for the batch, ~$0.004 per
person. The output also carries `currentPosition[0].companyName`, which
caught one stale roster entry (a person now at a different employer) for
the same $0.004.

So the LinkedIn-URL rung is unblocked without the $8-per-1k Full roster:
run Short ($4 per 1k) for the whole roster, rank, then resolve only the ~4
ranked names per account. Cost per account for the slug step: ~$0.016.
Raw: `data/finder-bakeoff-2026-09-10/e6_urn_resolve.json`.

## E7 · Catch-all share of the TAM (2026-09-11)

One probe address per domain (`zqv7catchallprobe@<domain>`) through the
pay-per-result verifier `sumitr_mardy/email-verifier`, all 1,090 TAM domains,
$2.18.

| Result | Domains | Share |
|---|---|---|
| Mailbox not found (server rejects unknowns, verification is definitive) | 729 | 67% |
| **Catch-all** (server accepts anything, SMTP cannot confirm a mailbox) | **211** | **19%** |
| Unknown (SMTP timeout or greylisted; re-probe later) | 148 | 14% |
| No MX record (dead or parked domain) | 2 | 0% |

One in five accounts is catch-all. On those, "verified" from any SMTP-based
step means nothing, so the finder needs a catch-all-aware rung there
(LeadMagic `is_domain_catch_all`, Findymail's refund-backed finds, or a
catch-all resolver) and Attio needs a distinct `email_verification` state for
"catch-all, unconfirmed". The 148 unknowns are a retry list, not a verdict.
Raw: `data/finder-bakeoff-2026-09-10/e7_catchall_scan.json`.

## E8 · Prospeo on the residual (2026-09-11)

First paid finder measured. Prospeo `bulk-enrich-person`, name path only
(`first_name`, `last_name`, `company_website`, plus `company_linkedin_url`
where Attio holds it), `only_verified_email` on, 954 names after the
once-off normalisation. Luka's plan: 5,000 credits for one month via coupon.

| | Value |
|---|---|
| Found, all status `VERIFIED` | **179 of 954 (19%)** |
| Credits spent | 179 (one per found, misses free, as documented) |
| Pass the Apify verifier | 170 of 176 (**97%**) |
| Agreement with the 102 convention-verified addresses | 63 same, 3 different |
| At the account domain | 111 of 179; the rest on alternate corporate domains |
| Verification method | SMTP 132, BounceBan 47 (catch-all domains) |
| Public LinkedIn slug returned | 179 of 179, free |
| By level | L4 24 of 228 (11%) · L3 87 of 433 (20%) · L2 68 of 293 (23%) |
| By name source | Apify-backed 147 of 411 (36%) · Exa-only 103 of 658 (16%) |

Reading: on the hard residual, Prospeo adds about one in five, and what it
adds is clean. Owners are the thinnest: 11% of L4s. The free slug on every
hit removes the $0.004 resolve for those people. Raw:
`data/finder-bakeoff-2026-09-10/e8_prospeo_raw.json`.
