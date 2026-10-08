# Single-vendor pay-per-found email finder APIs (US, October 2026)

Scope: single-vendor email finders, not waterfall aggregators or standalone catch-all verifiers (other notes in this folder cover those). Pages were fetched through Exa on 2026-10-08 unless a date is given. "Vendor-run" means the publisher sells one of the tools it scores. Volume scenario used for effective price: about 2,000 residual lookups a month at a 15% incremental hit, so about 300 finds a month. That scenario is an assumption, not a measurement.

## 1. Billing rule: which candidates truly charge only for a found email, and are catch-all or risky guesses charged?

### Takeaway
About a dozen vendors bill only for a verified find, and say so in their own docs: Kitt, Enrow, LeadMagic, Icypeas, Datagma, Tomba, GetProspect, Voila Norbert, Kendo, Minelead, Wiza, emailapi.ai, Bytemine, Generect, FindLeadEmails and emailfinder.dev. Datagma, emailapi.ai and FindLeadEmails go further and return catch-all guesses without charging for them. Hunter, Snov.io and Skrapp charge for unverified or catch-all results. YepAPI, OrbiSearch, FindThatLead and Seamless charge per call or per search, so they are not pay-per-found.

### Cited Findings

**Bills only for a verified find; catch-all handled inside the find**
- **Kitt**: "Do you only charge for verified emails? Yes, because we run a 'guess-and-check' algorithm that runs permutations of your inputs against our email verifier, by definition any result returned must have already been verified." The catch-all charge applies only to the separate Verify product: "Do you charge for unknown ("catchall") results? Yes" sits under "VerifyEmail Pricing FAQs" — [Kitt Pricing FAQs, 2026-04-20](https://help.trykitt.ai/en/articles/11739656-pricing-faqs). A third-party proxy that resells Kitt's API at cost says "Only found verified B2B emails are charged; email=no-results-found is a free miss" ($0.005/success), and verification "costs $0.0015 including invalid, unknown and catchall results" — [treg.to Kitt page](https://treg.to/tools/trykitt).
- **Enrow**: "credits are only consumed when a result is found... Email Finder | 1 per email found" — [Enrow Credits & Billing](https://docs.enrow.io/credits-billing). The finder returns only `valid`, `invalid` or `ongoing`, with "no 'maybe'". Enrow's stated reason: it "verifies even catch-all emails deterministically, so there's no need for a 'catch-all' category" — [Enrow Status Codes](https://docs.enrow.io/status-codes). It adds: "When no deliverable email exists, the finder returns none rather than a low-confidence guess" — [Enrow Email Finder API page](https://enrow.io/en/api/email-finder).
- **LeadMagic**: "Cost | 1 credit per valid email found... FREE if no email found (`null`)". Status is only `valid` or `null`. A find on an unrelated domain comes back as a free not-found with `domain_mismatch: true`, unless `allow_domain_mismatch` is set — [LeadMagic Find Work Email docs](https://leadmagic.io/docs/api-reference/email-finder). "Email Finder charges 1 credit when a `valid` email is returned; misses are free" — [LeadMagic Credits & Pricing](https://leadmagic.io/docs/v1/credits).
- **Icypeas**: the pricing page says "Pay For Verified Emails Only" — [Icypeas pricing](https://www.icypeas.com/pricing). Its API docs say status `DEBITED` means "an email address has been found and the credit has been debited" — [Icypeas Getting started](https://api-doc.icypeas.com/getting-started/). Results carry four certainty bands: ultra_sure, very_sure, probable, undeliverable — [FlowRunner Icypeas integration notes](https://flowrunner.ai/integrations/icypeas). Whether a "probable" result is debited is not stated on any vendor page fetched (see Gaps).
- **Tomba**: "If we can't find a valid email, your search is free!" and "Email Finder 5k, 1 credit per valid email found" — [Tomba pricing](https://tomba.io/pricing).
- **GetProspect**: "Every result is a real business email, checked for deliverability before a credit is deducted". It claims "Proprietary catch-all email verification", and "you are not charged for the not found emails" — [GetProspect pricing](https://getprospect.com/pricing).
- **Voila Norbert**: "I count only successful email founds, so you won't ever pay if you don't get results!" — [Voila Norbert pricing](https://www.voilanorbert.com/pricing). Catch-all handling is not described on the page.
- **Kendo**: "1 credit will be deducted for each contact details found... If Kendo couldn't find any details, no credits are deducted" — [Kendo pricing](https://kendoemailapp.com/pricing). The API page says "Billing: 1 credit per email · 5 credits per phone number · No charge on empty results" — [Kendo API page](https://kendoemailapp.com/home/api5).
- **Minelead**: "No credits are consumed when the finder doesn't return any emails or return bouncing emails" — [Minelead pricing](https://minelead.io/pricing).
- **Wiza (API credits)**: "2 credits per email enrichment... Credits are only consumed when data is successfully revealed" — [Wiza help, 2026-01-28](https://help.wiza.co/en/articles/13551713-how-to-purchase-api-credits).
- **Bytemine**: "1 credit per found contact. No charges for no_match". Bytemine says it does not pattern-guess: "If we don't have a real verified record, you get a clean no_match" — [Bytemine Email Finder API](https://www.bytemine.ai/email-finder-api).
- **Generect**: "Email Finder | $0.02 | per valid email found"; "Charged only for valid emails found" — [Generect pricing docs](https://docs.generect.com/billing/pricing).
- **emailfinder.dev**: "Credits charged only when we find a valid, deliverable email. Not found = free" — [emailfinder.dev](https://emailfinder.dev/).
- **Nymeria**: "We only count successful contact lookups, so you won't ever pay if you don't get results!" — [Nymeria pricing](https://www.nymeria.io/pricing).
- **RocketReach**: "A lookup is used if we find and verify email or phone, otherwise it is refunded" — [RocketReach pricing](https://rocketreach.co/pricing).
- **Clearout**: "4 credits are charged for a non-role based email address, and 2 credits... role-based... No credits are charged when the result shows email not found" — [Clearout Email Finder overview](https://docs.clearout.io/email-finder/overview).
- **Dropcontact**: "In case an email is not found by Dropcontact, it will be re-credited to you" — [Dropcontact pricing](https://www.dropcontact.com/pricing).

**Catch-all guesses returned but not charged**
- **Datagma**: "Unverifiable catchall emails are returned as 'Most Probable' and are not billed... 0 credits if no verified result" — [Datagma API page](https://datagma.com/api/). Its pricing FAQ says "You only pay when we find a verified email or phone. No match = no credit used" and "CatchALL emails don't count" — [Datagma pricing](https://datagma.com/pricing).
- **emailapi.ai**: "We do not charge credits for searches that do not yield a result or a risky email address. A risky email address is one that we cannot verify and this is usually due to the domain being configured as 'accept-all'". The response carries `credit_charged: false` for risky results — [emailapi.ai](https://emailapi.ai).
- **FindLeadEmails** (new vendor): "Catch-all | Domain accepts everything... | Free"; "Not found... Free"; "Repeat lookup... Free" — [FindLeadEmails home](https://www.findleademails.com/); [FindLeadEmails pricing](https://www.findleademails.com/pricing).

**Charges for unverified, unknown or catch-all results**
- **Hunter**: the Email Finder finds "the most likely email address"; "1 credit per call, charged only if an email is found" — [Hunter API help](https://help.hunter.io/en/articles/1970956-how-are-credits-counted). It returns a probable address with a score, not only verified ones. Hunter separately sells a 0.5-credit verify — [Hunter pricing](https://hunter.io/pricing).
- **Snov.io**: "Email Finder API... 1 credit for each email with a valid (green) or unknown (yellow) status" — [Snov.io What is a credit](https://snov.io/knowledgebase/what-is-a-credit/).
- **Skrapp**: "We only charge for deliverable emails marked as 'Valid' or 'Catch-all'" — [Skrapp pricing](https://skrapp.io/pricing).

**Not pay-per-found: per call, per search, or per research**
- **YepAPI**: "Email Finder... $0.04 / call... Each API call costs $0.04" — [YepAPI Email Finder](https://www.yepapi.com/email-api/finder). This changed since September, when it was $0.02/lookup ([contact-data-vendors-discovery-2026-09-11.md](../../contact-data-vendors-discovery-2026-09-11.md)).
- **OrbiSearch**: "Email finder | 1 credit per search" — [OrbiSearch pricing](https://orbisearch.com/pricing). Its own comparison page says "Kitt charges $0.005 per found email; OrbiSearch charges per search" — [OrbiSearch vs Kitt](https://orbisearch.com/compare/kitt).
- **FindThatLead**: "A credit is a search inside the tool. Every time you do a search, a credit is deducted" — [FindThatLead pricing](https://findthatlead.com/en/pricing).
- **Seamless.AI**: "Contact Search: Researching a contact uses 1 credit per contact"; API "Search = 1 credit per 10 returned results" — [Seamless credit types](https://webflow.seamless.ai/customers/education/articles/seamless-ai-credit-and-license-types). A competitor review says "The credit is spent on the research, not on the result" — [Cleanlist on Seamless, 2026-03-19](https://www.cleanlist.ai/blog/2026-03-19-seamless-ai-pricing-guide) (competitor source).
- **Swordfish**: sells "true unlimited with explicit fair use" rather than per-find credits; the pricing page was bot-blocked — [Swordfish unlimited credits](https://swordfish.ai/resources/contact-data-tools/unlimited-contact-credits/).
- **Mailmeteor**: the finder is a free manual tool. "For lists of dozens or thousands, get in touch about Mailmeteor's bulk enrichment API" — [Mailmeteor Email Finder](https://mailmeteor.com/tools/email-finder). No self-serve API.
- **Reoon and Emailable**: verification only, no finder. Reoon sells "Instant Credits $11.90 per 10,000 verifications" — [Reoon Email Verifier](https://emailverifier.reoon.com/). Emailable's feature list covers verification and enrichment of an existing address only — [Emailable](https://emailable.com/).
- **AnyLeads**: plan quotas ("Emails to discover with names" bundled into a $29+ AI-tools plan), not a per-find meter — [AnyLeads pricing](https://anyleads.com/pricing).

**What changed since September (2026-09-10/11 notes)**
- LeadMagic now says "Plans start at $99/mo" (Essential $99 / 5,000). The $49.99 Basic tier from September is gone — [LeadMagic credits](https://leadmagic.io/docs/v1/credits).
- Enrow's docs now confirm Luka's hands-on finding: "The Enrow API is available to customers with an active subscription or pay-as-you-go credits. If your account has neither, the API section won't be accessible" — [Enrow API Settings](https://docs.enrow.io/api-settings).
- Tomba correction. The $0.0089/found in `super-waterfall-payg-2026-09-11.md` counted free verification credits as finder credits. The slider shows "Total Credits 10,000 / Finder & Search 5,000 / Verification (free) 5,000 / $89", which works out to **$0.0178 per finder credit** — [Tomba pricing](https://tomba.io/pricing).
- YepAPI doubled its price to $0.04 and is billed per call (above).
- Icypeas now sells Premium at $39 for 4,000 credits, between Basic $19 / 1,000 and Advanced $89 / 10,000 — [Saleshandy Icypeas review, 2026-05-29](https://www.saleshandy.com/blog/icypeas/) (third party; the Icypeas page shows "Premium $39" but the credit count was not captured).
- Bytemine's free tier now reads "500 credits/mo for 12 months · Credit card required". Its pricing page returns 404 — [Bytemine pricing 404](https://www.bytemine.ai/pricing).
- Clearout's pricing guide says "Pay-as-you-go is no longer an available option for new users", while its pricing page still lists one-time payment — [Clearout pricing guide](https://clearout.io/pricing-guide/); [Clearout pricing](https://clearout.io/pricing/).
- New candidates not in the September notes: Kitt (named in the 10-08 report), Generect, FindLeadEmails, OrbiSearch (per search, so excluded), and EmailSneak, whose "API access (coming soon)" is on its $58 Advanced plan, so not usable — [EmailSneak pricing](https://emailsneak.com/pricing).

### Inferences
- Of the pay-per-found vendors, only Kitt, Enrow and LeadMagic state outright that a catch-all-domain result is either verified before it is returned or not returned at all. Icypeas claims catch-all verification but does not say whether its "probable" band is billed.
- Datagma, emailapi.ai and FindLeadEmails hand back free catch-all candidates. For us that is a free source of "best guess" addresses on the ~19% of our domains that are catch-all. They still need our own catch-all control before sending, and we already cap catch-all sends at one per account.
- Hunter, Snov.io and Skrapp would charge us for unverified guesses on exactly the hard residual we would send them. That breaks Luka's pay-per-verified rule. Hunter's per-found rate is cheap ($0.0245), but its effective cost per verified email is higher.

### Gaps
- Whether Icypeas debits a "probable"-certainty result: not found on any vendor page fetched. The credit-cost doc page returned empty content.
- Whether Verifox (10 credits per find) and LinkFinder AI (10 credits per business email found) charge on a miss: their pages state a per-find cost but no miss rule — [Verifox pricing](https://verifox.ai/pricing); [LinkFinder AI pricing](https://linkfinderai.com/pricing).
- Kitt's Free Forever "Unlimited Searches & Verifications*" asterisk: limits unpublished — [Kitt pricing](https://trykitt.ai/pricing); [GTM Directory on Kitt](https://thegtmdirectory.com/tools/kitt).
- Voila Norbert, Kendo, Minelead and Bytemine: how each treats catch-all domains is not described on the pages fetched.

## 2. Price per found email at 1,000–3,000 lookups a month, prepaid vs subscription, expiry, inputs, and the cheapest plan that unlocks the API (quoted)

### Takeaway
The cheapest per-found rates are Kitt ($0.005, usage-based), Icypeas (from $0.019, falling to ~$0.009 on Premium; credits never expire even after cancelling) and Enrow ($0.0125 PAYG pack, never expires). Next come Tomba ($0.0178, 12-month PAYG validity) and FindLeadEmails ($0.0099–0.018 packs). At our ~300 finds a month, monthly subscriptions (LeadMagic $99, Datagma $49, GetProspect $49, Hunter $49) cost $0.16–0.33 per find unless fully used. Packs and "credits never expire" plans fit our volume best. On API access, Enrow, LeadMagic and Icypeas explicitly need payment first. Kitt, Datagma, Hunter, GetProspect, Minelead and Tomba claim free-tier API access, but none of those claims has been tested hands-on, and two such claims failed in September.

### Cited Findings

**Master table: pay-per-found vendors**

| Vendor | Inputs (API) | Cheapest API-unlocking purchase (quoted) | List $/found | Effective $/found at ~300 finds/mo [E] | Prepaid vs sub; expiry | Sources |
|---|---|---|---|---|---|---|
| Kitt | name + domain/website; no LinkedIn-only lookup | Free Forever lists "API Access" (limits unpublished, untested); Pay As You Go "Starting at... $0.005 per found email" + "$5 per user" | $0.005 (first 1M/period), then $0.0025 | ~$0.005, plus $5/user if PAYG | usage-billed from a credit purchase; expiry "Not stated" | [Kitt pricing](https://trykitt.ai/pricing); [Kitt FAQ](https://help.trykitt.ai/en/articles/11739656-pricing-faqs); [OrbiSearch vs Kitt](https://orbisearch.com/compare/kitt) |
| Enrow | fullname + company_domain or company_name | PAYG pack "$125" for 10,000 (no smaller pack), or Start "$17/month / 1 000 Credits" (no rollover). API needs "an active subscription or pay-as-you-go credits" | $0.0125 (pack), $0.017 (Start), $0.0087 (Pro $87/10k) | $0.0125 on pack (33 months of runway at 300/mo) | PAYG "never expire"; Start doesn't roll over | [Enrow pricing](https://enrow.io/en/pricing); [RevenueFlow on Enrow, 2026-09-04](https://www.revenueflow.com/blog/enrow-pricing); [Enrow API settings](https://docs.enrow.io/api-settings) |
| Icypeas | firstname, lastname, domainOrCompany; separate Profile URL finder | Basic "$19 +VAT/Month... 1,000 found emails... API access". Clay docs (Sept): key "only available on paid plans" | $0.019 Basic; $0.00975 Premium ($39/4,000); $0.0089 Advanced ($89/10k) | ~$0.01–0.019 (buy one month, cancel; credits survive) | "They never expire, even if you downgrade or cancel" | [Icypeas pricing](https://www.icypeas.com/pricing); [Saleshandy, 2026-05](https://www.saleshandy.com/blog/icypeas/); [api-access-minimum-spend-2026-09-11.md](../../api-access-minimum-spend-2026-09-11.md) |
| Tomba | name + domain; LinkedIn URL → email (1 credit) | Slider minimum 5,000 total credits (2,500 finder + 2,500 free verifications) ≈ $44.50; "Browser extensions & API access"; PAYG "12 months validity" | $0.0178 | $0.0178 (2,500 finds last ~8 months, inside validity) | "Monthly or one-time purchase"; PAYG 12 months | [Tomba pricing](https://tomba.io/pricing) |
| FindLeadEmails | name + domain (assumed; endpoint `POST /api/v1/email/find`) | PAYG "$9 500 credits", "$29 2,000", "$99 10,000"; "The API uses the same wallet as the dashboard. There is no separate API SKU" | $0.018 → $0.0099 | ~$0.0145 on the $29 pack | "Credits never expire" | [FindLeadEmails pricing](https://www.findleademails.com/pricing) |
| Generect | not confirmed (endpoint `POST /email/find/`) | Prepaid USD balance; "New accounts start with a free starter credit"; "API usage requires a positive balance" | $0.02 | $0.02 | prepaid balance; expiry not stated | [Generect pricing](https://docs.generect.com/billing/pricing) |
| Datagma | fullName + company or linkedInSlug | Pricing page: Free column lists "API access" (untested); Regular "$49/mo" 3,000 emails/mo | $0.0163 | ~$0.16 (sub, unless cancel timing preserves rollover) | "Unused credits roll over for up to 12 months on paid plans" | [Datagma pricing](https://datagma.com/pricing); [Datagma API](https://datagma.com/api/) |
| LeadMagic | first/last/full name + domain/company_name, or profile_url | Essential "$99" / 5,000; API returns `402 org_closed` when "the account's subscription has ended" | $0.0198 (Essential) → $0.00849 (Ultimate) | ~$0.33 | monthly; rollover capped at 2×; annual no rollover | [LeadMagic credits](https://leadmagic.io/docs/v1/credits); [LeadMagic email finder](https://leadmagic.io/docs/api-reference/email-finder) |
| GetProspect | names + domains or company names (bulk); LinkedIn extension | Free "$0... 50 valid emails"; all plans list "API access" (Sept: "All our plans (including the Free plan) provide equal access"); Starter "$49 monthly" 1,000 valid | $0.049 | ~$0.163 | rollover "up to one of your monthly allowance" | [GetProspect pricing](https://getprospect.com/pricing); [free-tier-api-access-2026-09-11.md](../../free-tier-api-access-2026-09-11.md) |
| Hunter | domain + first/last name, or LinkedIn handle | Free "50 /month" (Sept: "You don't need a premium Hunter plan to use our API"); Starter "$49/month" ($34 yearly) 2,000 credits | $0.0245 monthly; charges unverified finds | ~$0.163 | "Credits reset monthly and don't roll over" | [Hunter pricing](https://hunter.io/pricing); [Hunter API help](https://help.hunter.io/en/articles/1970956-how-are-credits-counted) |
| Voila Norbert | name + domain | Valet "$49 / month... Up to 1,000 leads/month... Bulk & API usage included" | $0.049 | ~$0.163 | "Credit rollover" | [Voila Norbert pricing](https://www.voilanorbert.com/pricing); [Norbert API](https://www.voilanorbert.com/api/) |
| Kendo | `/emailbyname` (name + company), `/emailbysocial` (profile URL) | API page tiers "$17/mo" 600 credits up to "$129/mo" 10,000. Pricing page shows "API access" only beside custom/volume plans (conflict) | $0.028 → $0.013 | ~$0.057 | monthly | [Kendo API](https://kendoemailapp.com/home/api5); [Kendo pricing](https://kendoemailapp.com/pricing) |
| Minelead | full name + domain | Free "5 credits / month... API access and usage"; Starter "$39" 1k credits; Pro "$69" 10k | $0.039 / $0.0069 | ~$0.13 on Starter | monthly; "rolling credits system... from one year to the next" | [Minelead pricing](https://minelead.io/pricing) |
| Wiza | LinkedIn URL | One-time API credits "$0.025 per credit. Minimum purchase: 2,000 credits... = $50"; "You do not need to be on an API plan" | $0.05 (2 credits/email) | $0.05 | "These credits do not expire" | [Wiza help, 2026-01-28](https://help.wiza.co/en/articles/13551713-how-to-purchase-api-credits) |
| emailapi.ai | fname, lname, domain only | Packs "$25 500 credits" up to "$260 25,000"; free "25 credits... each month" | $0.05 → $0.0104 | ~$0.026 on the $65/2,500 pack | "Never expire" | [emailapi.ai](https://emailapi.ai) |
| emailfinder.dev | full or first/last name + domain/company; LinkedIn; role | Starter "€19/mo" (1,000 credits per Sept note) | ~€0.019 | ~€0.063 | "never expire while your subscription is active" | [emailfinder.dev](https://emailfinder.dev/) |
| Bytemine | first/last + companyDomain; LinkedIn URL; email; phone | Free "500 credits/mo for 12 months · Credit card required"; paid price not visible (pricing page 404) | unknown | unknown | unknown | [Bytemine Email Finder API](https://www.bytemine.ai/email-finder-api) |
| Clearout | name + domain/company | Starter $23/mo for 3,000 credits (third party, read from Clearout's page 2026-09-01); 4 credits per find | ~$0.031 (Starter), ~$0.023 (Pro $58/10k) | ~$0.077 | credits "never expire" and roll over | [Cleanlist on Clearout, 2026-09-01](https://www.cleanlist.ai/blog/2026-09-01-clearout-pricing-guide) (competitor source); [Clearout pricing guide](https://clearout.io/pricing-guide/) |
| Snov.io (charges unknowns) | name + domain | Starter "$39.00" lists "API & Webhooks"; Email Finder API "available on Starter, Pro and Ultra plans" | ~$0.039 (1,000 credits per Sept note) | ~$0.13 | monthly | [Snov.io pricing](https://snov.io/pricing); [Snov credit KB](https://snov.io/knowledgebase/what-is-a-credit/) |
| Skrapp (charges catch-all) | name + domain; LinkedIn | API Integration only on Enterprise: "$262... $349 /month... 50,000 credits" | $0.007 list | ~$1.16 | rollover; keep on cancel | [Skrapp pricing](https://skrapp.io/pricing) |
| Nymeria | profile URL, LinkedIn id or email only; search by first/last name + company | Nano "$39" (credit count unlisted: 100 per SyncGTM vs ~1,000 per Prospeo content) | $0.039–0.39 | ≥$0.13 | "Not in our monthly or annual plans" (no rollover) | [Nymeria pricing](https://www.nymeria.io/pricing); [Nymeria developers](https://www.nymeria.io/developers); [SyncGTM review](https://syncgtm.com/blog/nymeria-review-2026) |
| RocketReach | LinkedIn URL, name + company | Vendor: "users can access our API with any of the plans on our pricing page"; third parties: API on Ultimate only, $209/mo | ~$0.21–0.69 per lookup | ≥$0.21 | monthly rollover up to 12 months; annual none | [RocketReach Email Finder API](https://rocketreach.co/resources/products/rocketreach-email-finder-api/); [Visilead](https://visilead.co/pricing/rocketreach); [RevenueFlow](https://www.revenueflow.com/blog/rocketreach-search) |
| Dropcontact | name + company | Starter "79 €" / 500 emails; "API & MCP access" | ~€0.158 | ~€0.26 | sub; carryover only with active sub | [Dropcontact pricing](https://www.dropcontact.com/pricing); [paid-api-entry-tiers-2026-09-11.md](../../paid-api-entry-tiers-2026-09-11.md) |
| LinkFinder AI | name + company, domain | PAYG "$25 for 1,000 credits"; 10 credits per email found | $0.25 PAYG; $0.05 Professional ($99/20k) | ≥$0.05 | PAYG never expires | [LinkFinder AI pricing](https://linkfinderai.com/pricing) |
| Verifox | domain → roster → reveal; name + company | packs from "$9" (1,000 credits); "a find costs 10 credits"; ONE "$79/month" 15,000 | $0.09 → ~$0.035 | ≥$0.053 | "Credits never expire" | [Verifox pricing](https://verifox.ai/pricing) |

**Sales-gated or no self-serve API (out for MVP)**
- **ContactOut**: API "Contact Us" and "request a key by booking a meeting" — [LeadOcean on ContactOut API, citing ContactOut Sept 2026](https://leadocean.io/blog/contactout-api-alternatives) (competitor source).
- **UpLead**: "Full API Access" only on "Professional — Annual Billing Only — Let's talk" — [UpLead pricing](https://www.uplead.com/pricing/).
- **Seamless.AI**: paid tiers say "Contact sales"; annual renewals — [Overloop on Seamless, 2026-09-28](https://overloop.com/blog/seamless-ai-pricing) (competitor source).
- **Lusha**: "Reveal verified email address – 1 credit"; plans auto-renew; API terms not on the pricing page — [Lusha pricing](https://www.lusha.com/pricing/). The September note priced it at $0.09–1.25 per email ([email-waterfall-providers-2026-09.md](../../email-waterfall-providers-2026-09.md)).

**API-key caution, verbatim from vendors**
- Free-tier API is explicitly not available at Enrow (docs above), LeadMagic (`org_closed` 402 once a subscription ends — [LeadMagic credits](https://leadmagic.io/docs/v1/credits)), Icypeas (Clay docs, Sept note) and Skrapp ("API Integration | — | — | ✓" Enterprise only — [Skrapp pricing](https://skrapp.io/pricing)).
- Free-tier API is claimed by Kitt ("API Access" under the free plan — [Kitt pricing](https://trykitt.ai/pricing)), Datagma ("Free $0... API access" — [Datagma pricing](https://datagma.com/pricing)), Minelead ("API access and usage" on Free — [Minelead pricing](https://minelead.io/pricing)), Hunter, GetProspect and Tomba (Sept note), plus balance-funded starts at Generect and YepAPI. Per the standing rule in [api-access-minimum-spend-2026-09-11.md](../../api-access-minimum-spend-2026-09-11.md), none of these count until someone holds the key.

### Inferences
- **Fit for ~300 finds a month**:
  - Usage-billed Kitt, never-expiring Enrow and FindLeadEmails packs, Icypeas "buy a month, cancel, keep credits", Tomba's 12-month PAYG and Wiza's no-expiry pack all keep the real cost near list price.
  - Monthly subscriptions (LeadMagic, Datagma, GetProspect, Hunter, Voila Norbert, Minelead, Clearout) turn into $0.08–0.33 per find unless volume grows into them.
- **Cheapest pay-per-verified set that covers both input shapes and the catch-all problem**: Kitt (usage), Icypeas Premium ($39 once), Enrow ($125 pack) and Tomba (~$44.50 PAYG). About $210 up front, of which most is runway for many months. Wiza's $50 pack adds the only cheap LinkedIn-URL-only rung.
- **Datagma is the cheapest way to get free catch-all candidates** ("Most Probable" unbilled), if its free API tier is real. Otherwise it costs $49 a month.
- **Kendo's and Bytemine's API pricing** needs a direct check before either is considered: their pages conflict or are missing.

### Gaps
- Kitt's minimum credit purchase and whether its credits expire: not published ("Credits expire | Not stated" per [OrbiSearch vs Kitt](https://orbisearch.com/compare/kitt)).
- Bytemine paid tiers, and Generect's email-finder input fields: pages not reachable.
- Whether cancelling a Datagma subscription forfeits rolled-over credits: not stated.
- emailfinder.dev higher tiers: not captured ("Business" tier price not rendered).
- Tomba's PAYG price at the 5,000 minimum could not be read directly (slider). $44.50 is derived from "$8.90 per 1,000 credits".

## 3. Find-rate and accuracy evidence on small US businesses or real estate / property management

### Takeaway
No vendor and no independent test publishes find rates for 1–50-employee US firms or for property management. Every 2026 multi-tool benchmark found was vendor-run or vendor-affiliated, on mixed or enterprise-leaning B2B lists. Across the more transparent vendor-run tests, the most consistent signals are:
- Icypeas has very low false positives (0.5–1.3%) but middling coverage on mixed lists, and better coverage in North America.
- GetProspect reaches more "hard" contacts than Findymail or Prospeo.
- Kitt has no third-party test newer than 2024.
- Enrow's best evidence is still Dropcontact's 20k-contact test (40.9% real rate, 2.3% bounce).

### Cited Findings

**2026 multi-tool benchmarks (all vendor-run)**
- **Anymailfinder benchmark, published 2026-06-23, collected 2026-06-19 [vendor-run]**.
  - Sample: 5,000 decision-makers from Sales Navigator (~2,570 US) "across both small and large companies"; 36% of the sample was on catch-all domains.
  - Scoring: every returned email was judged by a BounceBan + ZeroBounce + MillionVerifier panel.
  - Coverage (false positives): Anymailfinder 86.4% (0.9%), GetProspect 71.2% (3.0%), Findymail 70.9% (3.3%), Dropcontact 69.4% (5.1%), Apollo 68.1% (6.5%), Clearout 60.2% (15.1%), Hunter 57.6% (9.3%), Skrapp 49.4% (17.5%), Icypeas 49.0% (0.5%), Snov.io 46.1% (15.2%), FindThatLead 45.7% (23.2%), Prospeo 45.2% (3.7%), Voila Norbert 41.3% (13.5%).
  - On the 629 "hardest contacts": Anymailfinder 61%, Apollo 29%, GetProspect 16%, Findymail 13%, Dropcontact 12%, Prospeo 9%.
  - LeadMagic was excluded "because of billing/access issues during testing"; Tomba "for temporary issues". No company-size split was published.
  - [Anymailfinder benchmark](https://anymailfinder.com/email-finder-benchmark)
- **OrbiSearch benchmark, 2026-08 [vendor-run]**.
  - Sample: 288 contacts taken from a comparison sheet "originally assembled by one of the competitors"; each returned email re-verified live.
  - North America (n≈95) validated rates: Apollo 71.6%, Icypeas 70.5%, Hunter 53.7%, People Data Labs 51.6%, LeadMagic 45.3%, Prospeo 40.0%.
  - "All 7 tools combined reach 89.6%... the other 6 tools together recover only 10.4 of the 20.8 percentage points OrbiSearch misses"; North American ceiling 91.6%.
  - [OrbiSearch benchmark](https://orbisearch.com/research/email-finder-benchmark)
- **Tomba benchmark, 2026-02 [vendor-run]**: 2,500 contacts searched by domain and by company name. Valid emails: Tomba 80.3%, Anymailfinder 77.5%, Findymail 75.1%, GetProspect 61.9%, Skrapp 42.8%, Hunter 37.6%, Voila Norbert 36.0%, Snov 20.1%, Prospeo 16.9%. Prospeo and Snov collapsed (0.8–0.9%) when given company names only — [Tomba GitHub repo](https://github.com/tomba-io/email-finder-comparison); [Tomba blog](https://tomba.io/blog/best-email-finder-in-2026).
- **Dropcontact 20,000-contact benchmark, updated 2026-02 [vendor-run]**. Sample: 9,800 US contacts; only name + company given; real sends. "Real rate = raw rate - hard bounces - wrong domains". Dropcontact 54.9%, Findymail 39.9% with a 6.2% error rate — [Dropcontact benchmark](https://dropcontact.com/email-finder-benchmark/). Earlier note: Enrow 40.9% with 2.3% bounce; Icypeas 31.6% with 1.0% bounce — [email-finder-quality-evidence-2026-09-11.md](../../email-finder-quality-evidence-2026-09-11.md).
- **Icypeas benchmark [vendor-run]**: 300 Sales Navigator prospects, deliberately including 1–10-employee firms (US, France, Germany, UAE). Icypeas, Wiza and Dropcontact found 79%. Bounce: Icypeas and Enrow 1.33%, Apollo 1.67%, market average 6% — [Icypeas benchmark](https://www.icypeas.com/product/benchmark-email-finders).
- **Kitt test, 2024-09 [vendor-run, stale]**: financial-services CEOs, run through Clay, validated with BounceBan. Valid-email find rate: Kitt 26.6% (97% accuracy), Findymail 26%, LeadMagic 20.4%, Dropcontact 18.8%, Prospeo 12.4%, Icypeas 4% — [Kitt benchmark post](https://trykitt.ai/blog/post/174/email-finder-benchmark-test-september-2024).
- **Clay catch-all test, 2025, as relayed by Prospeo [secondhand via a competitor]**: Findymail 94.99% quality at 100% coverage vs Kitt 76.47% at 94.91%; "Kitt AI's scores varied across runs - up to 91.33%" — [Prospeo: Findymail vs Kitt](https://prospeo.io/s/findymail-vs-kitt-ai).
- **Kevin Y. (agency), 2024-10 [practitioner, stale, not SMB]**: 2,500 US SaaS leads at 100–500-employee firms, BounceBan-verified. LeadMagic 84.08%, Findymail 83.6%, Apollo 77.16%, Icypeas 75.3%, Prospeo 69%, Datagma 47.76% — [LinkedIn post](https://www.linkedin.com/posts/kevin-y-419a91202_i-tested-6-of-the-largest-b2b-email-finding-activity-7251592659562049538-ZgtO).
- **Warmforge, 2026-07 [vendor-affiliated]**: 1,000 contacts; the author's own Leadsforge ranked #1 at 952. Findymail 689, Hunter 671, GetProspect 618, Anymailfinder 594, Voila Norbert 561, Skrapp 537 — [Warmforge](https://www.warmforge.ai/blog/best-email-finder-tools).
- **"SMB" segment figures to treat as unreliable.** b2b-email-finder.com lists Findymail at 93.2% accuracy and "SMB 93.2%" and recommends Findymail — [b2b-email-finder.com benchmark](https://b2b-email-finder.com/blog/email-finder-accuracy-benchmark-2026/). The same 8-tool numbers (93.2% / 83.2% / 1.2%) reappear in a dev.to post presented as the author's own test — [dev.to](https://dev.to/zackrag/email-finders-in-2026-the-benchmark-gap-nobodys-talking-about-32h5). Recycled numbers with an undisclosed author point to SEO content.

**SMB and local-business signals (not tool-specific)**
- An agency running local-business lists says "One email tool on its own finds valid emails for 40 to 60% of a list. Several in a row gets you to around 90%", and recommends "MillionVerifier on every email, then BounceBan on the catch-all domains" — [The Pipeline newsletter, 2026-10-05](https://the-pipeline-newsletter.beehiiv.com/p/how-we-scrape-google-maps-for-local-leads-full-process).
- Of 81,058 US property-management companies with a Google Maps listing, 74.2% list a website and 55.4% expose "at least one extractable public email" — [scrap.io](https://scrap.io/property-management-company-email-list-guide) (a scraper vendor).
- Common email pattern by company size: `{first}@` at 71.48% of 1–10-employee firms and 41.91% of 11–50-employee firms — [Prospeo content](https://prospeo.io/s/email-address-lookup-by-name) (competitor content, source analysis not shown).
- Earlier evidence (Sept note): in an Anymailfinder-run test, LeadMagic's catch-all bounce was "37.2%... large firms, 7.1% small", and "Icypeas... flagged weak for US Main-Street firms" — [email-finder-quality-evidence-2026-09-11.md](../../email-finder-quality-evidence-2026-09-11.md).
- Our own measurements:
  - Prospeo found verified emails for 19% of a hard residual — [people-finder-bakeoff-2026-09-10.md](../../people-finder-bakeoff-2026-09-10.md).
  - Leasing agents find at ~31% (brief).
  - Property-management lists sit on Google Workspace at 35–48% and Microsoft 365 at 37–38%, with 8–14% behind Proofpoint, Mimecast or Barracuda gateways — [prospect-esp-mix-2026-09-18.md](../../prospect-esp-mix-2026-09-18.md).

### Inferences
- **Independent numbers run at roughly half of vendor claims**, as the September note found. Expect any new single vendor to recover well under the 15–30% of our residual that the 10-08 report assumed, because our residual is what Findymail, Prospeo and Anymailfinder already missed. OrbiSearch's overlap data points the same way: after the best tool, six more recovered only half of its misses.
- **GetProspect** is the only non-current single-source finder with published evidence of reaching contacts others miss: 16% of the "hardest" 629, ahead of Findymail's 13% and Prospeo's 9%. That evidence is vendor-run.
- **Icypeas' and Kitt's catch-all methods target Google and Microsoft mailboxes.** Those are roughly 75–85% of our PM domains (our ESP mix), so their catch-all claims are relevant to our 19% catch-all share. Icypeas' 0.5% false-positive rate in a hostile vendor's test is a credible quality signal. Kitt's quality rests on 2024 vendor data and a 2025 Clay test where it trailed Findymail.

### Gaps
- No find-rate, accuracy or bounce data for any vendor on 1–50-employee US firms, real estate or property management. The only fix is our own same-sample test on the residual.
- No independent 2026 test of Kitt, Enrow, Datagma, Tomba, Kendo, Minelead, Bytemine, Generect, FindLeadEmails or emailapi.ai.
- The Anymailfinder and OrbiSearch datasets are downloadable (CC BY 4.0). A company-size split could be computed from them, but was not done here.

## 4. Data source per vendor, and which are likely to find different people than Findymail, Prospeo and Anymailfinder

### Takeaway
The candidates fall into four source families. Each overlaps with our stack in a different way.

| Family | Vendors | Overlap with our stack |
|---|---|---|
| Pattern + live SMTP | Kitt, Enrow, emailfinder.dev, FindLeadEmails, Mailmeteor, likely Voila Norbert | Largely duplicates our convention guess and Anymailfinder, except where they add catch-all resolution |
| Public-web crawl | Hunter, Tomba, Minelead | Finds addresses published on websites, which suits small-firm owners |
| Contact databases | LeadMagic, Icypeas, Bytemine, Kendo, Datagma, Generect, Wiza, Nymeria | Can return addresses that are not on the guessed pattern or domain |
| Undisclosed waterfall reseller | emailapi.ai | Likely re-buys the vendors we already use |

The most likely sources of new finds are the catch-all resolvers (Kitt, Icypeas, Enrow) on our 19% catch-all domains, and the crawl and database families on non-standard addresses.

### Cited Findings

**Pattern + live SMTP or identity-server checks**
- **Kitt**: "a 'guess-and-check' algorithm that runs permutations of your inputs against our email verifier" — [Kitt FAQ](https://help.trykitt.ai/en/articles/11739656-pricing-faqs). It also probes "the underlying enterprise identity server behind a given email address (eg: Okta, Onelogin, etc)", which it says is "only employed by Kitt AI". Its secure-email-gateway method "is extremely fragile" — [Kitt catch-all blog](https://trykitt.ai/blog/post/36/how-does-catchall-verification-work). Its finder targets "virtually any Google, Microsoft or Zoho email address" — [Kitt Impossible Email Finder](https://trykitt.ai/product/impossible-email-finder). It is "not a contact database" — [JMC on Kitt](https://jaymountconsulting.com/data-sources/kitt).
- **Enrow**: "determinist verifications that verify even catch-all emails" — [Enrow find-single docs](https://docs.enrow.io/api-reference/email-finder/find-single). Its underlying source is not disclosed on the pages fetched.
- **emailfinder.dev**: "We don't maintain a database of emails — we discover and verify them at the moment you ask" — [emailfinder.dev](https://emailfinder.dev/).
- **Mailmeteor**: "We test the most common email patterns... verify each candidate in real time via SMTP... cross-reference public databases" — [Mailmeteor finder](https://mailmeteor.com/tools/email-finder).
- **FindLeadEmails**: "charged only when we confirm the mailbox with the mail server" — [FindLeadEmails](https://www.findleademails.com/).
- **Anymailfinder (current)**: "We run those checks the moment you search - never from a stored database or cached results" — [Anymailfinder pricing](https://anymailfinder.com/pricing).
- **Dropcontact**: "operates exclusively with algorithms and does not use any contact databases" — [Dropcontact pricing](https://www.dropcontact.com/pricing).

**Public-web crawl**
- **Hunter**: an index of "about 150 million addresses, about 650 million public sources, and about 30 million pages crawled a day"; the Email Finder "says whether the address was found on a public page or guessed from public patterns" — [OSINTverse summary of Hunter's disclosures](https://osintverse.com/data). Hunter also now offers Multi-Domain Search: "The search itself is free. Revealing costs 1 credit per personal email address" — [Hunter API help](https://help.hunter.io/en/articles/1970956-how-are-credits-counted).
- **Tomba**: "Domain Searches... emails enriched with sources URL"; "Public business data only"; "Native & Exclusive Email Validation — Built in-house, never resold from a third party"; "450M+ contacts, 80M+ domains" — [Tomba pricing](https://tomba.io/pricing).
- **Minelead**: domain "Company Email Search" plus a "Google Maps Email Finder" — [Minelead pricing](https://minelead.io/pricing).

**Contact databases, some LinkedIn-derived**
- **Icypeas**: "We find emails using only open sources" — [Icypeas pricing](https://www.icypeas.com/pricing). It describes a "billion-plus record database... fully refreshed every month" and "a very unique technology allowing you to verify Google and Microsoft catchalls" — [Icypeas home](https://www.icypeas.com/).
- **LeadMagic**: the finder accepts a B2B profile URL and returns `employment_verified` — [LeadMagic email finder](https://leadmagic.io/docs/api-reference/email-finder).
- **Bytemine**: "Every match comes from a verified B2B contact record — not a guessed pattern... Sourced from 135M+ contacts" — [Bytemine Email Finder API](https://www.bytemine.ai/email-finder-api).
- **Kendo**: "Powered by 150M personal emails, 90M business emails and 12M verified direct dials" — [Kendo API](https://kendoemailapp.com/home/api5).
- **Nymeria**: enrichment by "profile url... LinkedIn identifier, or an email address" — [Nymeria developers](https://www.nymeria.io/developers). It states it does not "guess emails or fuzzy match people profiles" — [SyncGTM review](https://syncgtm.com/blog/nymeria-review-2026).
- **Generect**: sells "Real-time search & enrich" and "Database (cached) search & enrich" — [Generect pricing](https://docs.generect.com/billing/pricing). Its underlying source is not stated on that page.
- **Wiza**: LinkedIn-profile-based enrichment (API credits for "profile-only enrichment") — [Wiza help](https://help.wiza.co/en/articles/13551713-how-to-purchase-api-credits).

**Resellers and waterfalls behind a single brand**
- **emailapi.ai**: "query multiple data providers one-by-one... We don't disclose our providers, but you've probably heard of at least a few!" (operated by Leadfwd) — [emailapi.ai](https://emailapi.ai).
- **Kitt's view of the market [vendor, unproven]**: "many of these products simply use each other to generate results... using them in a waterfall means paying for the same underlying services to be hit over and over again" — [Kitt catch-all blog](https://trykitt.ai/blog/post/36/how-does-catchall-verification-work).

**Our current stack, as its vendors describe it**
- Prospeo describes its own data as a database with a "7-day data refresh cycle" and "5-step verification" — [Prospeo content](https://prospeo.io/s/best-email-search-engine) (vendor).
- Findymail "performs real-time verification during the finding process. If the email cannot be confirmed as deliverable, it returns nothing" — [b2b-email-finder.com](https://b2b-email-finder.com/blog/best-b2b-email-finder-tools/). This is likely an affiliated source.

### Inferences
- **Our first pass is already "convention + SMTP verify"**, and Anymailfinder is live-SMTP. Pure pattern + SMTP vendors without a catch-all method (emailfinder.dev, FindLeadEmails, Mailmeteor, probably Voila Norbert) should mostly re-find what we find. Their incremental yield is likely concentrated on catch-all and gateway-protected domains, where they either charge nothing (FindLeadEmails) or return nothing.
- **Kitt and Enrow differ from SMTP-only tools on catch-all and secured domains.** That is the one gap our stack is known to leave: 19% of our domains are catch-all. Icypeas combines a Google/Microsoft catch-all method with its own database. These three are the most plausible sources of *different* finds per dollar.
- **The crawl family (Hunter, Tomba, Minelead) suits owners and executives at small firms** who publish their address on the firm's site. Our own website station already captures some of that, so the overlap is unknown.
- **The database family can return addresses on a different domain or off-pattern.** Examples are a management company whose staff use a property-specific domain, or a first-name-only address shared by two people. LeadMagic, Bytemine and Kendo state database sourcing. LeadMagic's default `domain_mismatch` handling returns those as free misses, so it would need `allow_domain_mismatch: true` to surface them.
- **emailapi.ai is the riskiest for overlap.** Undisclosed providers, "you've probably heard of", plausibly include Findymail, Prospeo or LeadMagic-class vendors we already pay for.

### Gaps
- No vendor discloses which upstream providers it buys from. Reselling relationships between single vendors are asserted (Kitt) but not documented.
- Not stated on the pages fetched: Enrow's, Datagma's, Voila Norbert's and Generect's underlying data sources.
- No published measurement of overlap between any candidate and the Findymail → Prospeo → Anymailfinder chain. OrbiSearch's overlap data covers a different tool set (OrbiSearch, Apollo, Icypeas, Hunter, LeadMagic, Prospeo, PDL). Only a same-residual test would settle incremental yield.
