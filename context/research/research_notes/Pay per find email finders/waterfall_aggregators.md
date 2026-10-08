# Waterfall enrichment aggregators as add-ons behind Nairon's email waterfall (research notes, 2026-10-08)

Scope: services that query many email-data providers behind one API and charge per found email. Candidates are judged as a rung **after** our current chain: convention guess + vulnv verify → Findymail → Prospeo → Anymailfinder. Ranking rule (Luka): incremental verified emails on top of those three, then price per found email.

Method: Exa web search and fetch only, 2026-10-08. Vendor pricing and docs pages quoted where they rendered. No signups and no API calls. Extends `context/research/email-waterfall-providers-2026-09.md`, `super-waterfall-payg-2026-09-11.md`, `email-finder-quality-evidence-2026-09-11.md`, `paid-api-entry-tiers-2026-09-11.md` and `research_notes/Property manager people search options/ai_search_and_waterfalls.md` (Q3).

Labels: **V** = vendor's own claim or test. **C** = run by a competitor that ranks itself first. **I** = run by a party with no product in the test. **3P** = third-party write-up, not checked against the vendor.

---

## Q1. Which aggregators exist, and which underlying sources does each chain? How much do they overlap Findymail, Prospeo and Anymailfinder?

### Takeaway
Every big managed aggregator already chains at least one of our three vendors:
- **FullEnrich:** Findymail + Anymailfinder.
- **BetterContact:** Anymailfinder + Prospeo.
- **lemlist:** Prospeo + Findymail.
- **pipe0** and **Databar:** Prospeo and/or Findymail.

On our residual, their calls to those vendors will mostly miss again. Any lift has to come from the sources we don't run:
- broad databases: Apollo, People Data Labs, RocketReach, ContactOut, Lusha
- other pattern finders: Hunter, Enrow, Icypeas, LeadMagic, Datagma
- catch-all resolvers: LeadMagic, Icypeas, Kitt

BetterContact names the most non-overlapping sources. pipe0 and Deepline let us pick sources one by one.

### Cited Findings

**Managed waterfalls (vendor picks the order)**
- **FullEnrich.** "Waterfall enrichment across 25+ data sources." Pricing doc dated 2026-07-07. — [FullEnrich pricing.md](https://fullenrich.com/pricing.md)
  - Named providers: Apollo, Dropcontact, Hunter, Datagma, Findymail, RocketReach, BetterContact, Anymail Finder, Clearbit, ContactOut, Wiza, Snov "and more". — [FullEnrich blog](https://fullenrich.com/blog/waterfall-enrichment)
  - Order is "optimized based on the contact's geography and industry". — [FullEnrich waterfall page](https://fullenrich.com/waterfall-enrichment)
  - A 3P review also lists Enrow. — [The Automations Guide, 2026-07-13](https://theautomationsguide.com/blog/2026-07-13-fullenrich-vs-bettercontact-vs-surfe-waterfall-enrichment-co/)
  - Dropcontact names "Datagma, Wiza, Hunter, PeopleDataLabs, Clearbit" as FullEnrich partners. — [Dropcontact benchmark](https://dropcontact.com/email-finder-benchmark/)
  - Prospeo is not named on any FullEnrich page fetched.
  - **Overlap: Findymail and Anymailfinder confirmed; Prospeo unknown.**
- **BetterContact.**
  - The "Trusted data providers" page lists Enrow, Icypeas, Hunter, Datagma, Trestle, Forager, SocieteInfo, AnymailFinder, RocketReach, FinalScout, PeopleDataLabs, Snov, Kendo, Smarte, Wiza, Cleon1, Pipl and LeadMagic, plus verifiers UseBouncer and ZeroBounce. — [BetterContact trusted providers](https://bettercontact.rocks/trusted-data-providers/)
  - A blog list adds Apollo, ContactOut, Enrich.so, Nimbler, Prospeo, Tomba, "and five more database sources we can't name publicly". — [BetterContact blog, 2025-11-12](https://bettercontact.rocks/blog/untapped-leads/)
  - Pricing-page logos: RocketReach, Apollo, ContactOut, Datagma, PDL, Enrich.so, Prospeo, Hunter. — [BetterContact pricing](https://bettercontact.rocks/pricing/)
  - Order: "BetterAI algorithm … builds the optimal sequence". — [BetterContact](https://bettercontact.rocks/?fpr=simonandco)
  - **Overlap: Anymailfinder and Prospeo confirmed. Findymail appears on none of the BetterContact lists fetched.**
- **Waterfall.io.** "30+ sources", none named. Outcome-based billing, no public rate card, sync and async API. — [Waterfall.io pricing](https://waterfall.io/pricing)
- **Ocean.io.** "Waterfall enrichment (16+ data sources)", none named. — [Ocean.io pricing](https://www.ocean.io/pricing)
- **Pipecorn.** "Waterfall enrichment · 100+ providers". Custom routing (Lusha, Kaspr) only on its Scale plan. — [Pipecorn pricing](https://pipecorn.com/pricing)
- **Explorium (AgentSource v2).** Contact enrichment uses its own data first. It can then fall back to "verified external providers", with the source tagged on every result. — [Explorium AgentSource v2](https://www.explorium.ai/blog/product-updates/agentsource-v2-launch/)
- **Surfe.** "Powered by waterfall enrichment … checks multiple verified sources". No source list found. — [Surfe support](https://support.surfe.com/hc/en-gb/articles/35706455531026-What-is-the-Surfe-API)
- **Freckle.** "40+ data providers". A comparison page by competitor Deepline says the list is not disclosed. — [Freckle pricing](https://www.freckle.io/pricing); [Deepline vs Freckle](https://deepline.com/compare/deepline-vs-freckle)
- **Persana.** "Email Waterfall" over "100+ data sources". The site says "We're joining forces with Rox". — [Persana pricing](https://persana.ai/pricing)

**Configurable waterfalls (we choose and order the providers)**
- **pipe0.** Current default `person:workemail:waterfall@1`: LeadMagic 0.5 cr, Wiza 2 cr, Prospeo 1 cr, Amplemarket 3 cr, Hunter 1.3 cr. All bill "onSuccess". Defaults `allow_catch_all_emails: true` and `allow_risky_emails: true`. — [pipe0 catalog](https://www.pipe0.com/docs/pipe-catalog/person:workemail:waterfall/1)
  - Legacy chain: LeadMagic 0.5, Icypeas 0.5, Prospeo 1, Findymail 1, Hunter 1. — [pipe0 legacy docs](https://legacydocs.pipe0.com/docs/pipes/pipes-catalog/people:workemail:waterfall/1)
  - Claims to be "the only waterfall allowed to serve Amplemarket data" (V). — [pipe0 blog](https://www.pipe0.com/blog/best-waterfall-enrichment-tools)
- **Databar.** September 2026 catalogue. Credits charged per result:
  - name + company waterfall: Icypeas 3, Snov.io 4, Findymail 5, Prospeo 5, LeadMagic 5, Hunter 6, Datagma 6, RocketReach 9, People Data Labs 22
  - LinkedIn-URL waterfall: Muraena 2, Findymail 6, Prospeo 6, LeadMagic 8, RocketReach 9, Pubrio 9, ContactOut 9.5, Forager 14.5, PDL 22
  - verifier: Emailable, Bouncer or ZeroBounce, 1 credit each
  - — [Databar email waterfall guide](https://databar.ai/blog/article/how-to-set-up-an-email-waterfall)
- **Deepline.** "109+ named providers", BYOK or managed. Its `name-and-domain-to-email-waterfall` play runs in three phases:
  1. Deterministic patterns validated by LeadMagic (0.09 credit).
  2. Configured finder fallback.
  3. Optional ZeroBounce check.
  - It also ships SMB plays: `smb-business-email`, `llc-to-owner`, `smb-owner-contact`. — [Deepline waterfall docs](https://deepline.com/docs/features/waterfall-enrichment); [Deepline email play](https://deepline.com/docs/plays/task-email-waterfall-with-validation)
- **Bitscale.** Email waterfall credits: Apollo 8, Forager 5, ContactOut 4, BetterContact 3, Prospeo 2, Findymail 2, RocketReach 2, Hunter 2, Datagma 2, Snov 2, LeadMagic 1, Nimbler 1, Enrow 1. — [Bitscale provider directory](https://bitscale-900aa112.mintlify.app/playbook/provider-integrations-directory)
- **Cargo.** Find-email catalogue, credits per record: Icypeas 0.1; Findymail, Hunter, LeadMagic, Prospeo 0.5; FullEnrich, Dropcontact, Datagma, enrichCrm, Enrow 1. Waterfall.io `enrichContact` costs 2. — [Cargo skills: stage-action map](https://github.com/getcargohq/cargo-skills/blob/HEAD/cargo-gtm/references/stage-action-map.md); [Cargo waterfall.io playbook](https://github.com/getcargohq/cargo-skills/blob/HEAD/cargo-gtm/provider-playbooks/waterfall.md)
- **Clay.** "150+ data and AI providers". The user builds the waterfall. Each enrichment costs 1 Action even with your own key. — [Clay docs: Actions & Data Credits](https://university.clay.com/docs/actions-data-credits)
- **lemlist.** Email Finder & Verifier "checks up to 10 data providers". — [lemlist credits](https://help.lemlist.com/en/articles/8944295-credits-how-they-work)
  - Default email waterfall (API example): Lusha → Prospeo → Findymail → Datagma.
  - Custom waterfalls can be conditioned on country. — [lemlist API: list waterfalls](https://developer.lemlist.com/api-reference/endpoints/enrichment-waterfalls/list-enrichment-waterfalls)
  - Lusha is built in for paying users at no extra charge. — [lemlist help](https://help.lemlist.com/en/articles/7939921-enrich-leads-with-finder-verifier-and-phone)
- **Apollo.** Waterfall over "Apollo-integrated sources" (charged in Apollo credits) or external sources via our own API key. — [Apollo knowledge base](https://knowledge.apollo.io/hc/en-us/articles/34071121664781-Use-Waterfall-Enrichment)

**Listed by Luka but not multi-vendor aggregators** (single-source finders, or no email waterfall)
- **LeadMagic.** "Searches multiple data sources" internally, but it is sold as its own finder and appears as a *source* inside BetterContact, pipe0, Databar, Bitscale and Cargo. — [LeadMagic email finder](https://leadmagic.io/product/email-finder)
- **Icypeas.** "We find emails using only open sources" (own engine). — [Icypeas pricing](https://www.icypeas.com/pricing)
- **Datagma.** Single source. Also a rung inside FullEnrich, BetterContact and lemlist. — [Datagma pricing](https://www.datagma.com/pricing)
- **Kitt.** Email finder plus identity-server verifier. — [GTM Directory: Kitt, 2026-10-07](https://thegtmdirectory.com/tools/kitt)
- **Crustdata.** Cached dataset keyed on LinkedIn URL or business email. It does not take name + domain. — [Crustdata contact enrich](https://docs.crustdata.com/person-docs/contact/enrich)
- **Captain Data.** "Find People" (name + company → profile) at 2 credits. No email product found. — [Captain Data pricing](https://www.captaindata.com/pricing)
- **Enrich.so.** API "Look up Contact Information". It is itself a source inside BetterContact. — [Enrich.so docs](https://docs.enrich.so/)
- **Kaspr.** Credit pricing for a LinkedIn-extension product. — [Kaspr pricing](https://www.kaspr.io/pricing)
- **Unify.** Seat-based GTM platform that resells vetted vendors. — [Unify pricing](https://www.unifygtm.com/pricing)
- **Bouncer.** Appears only as BetterContact's verifier. No finder waterfall found.

### Inferences
- **Overlap math.** We only send our residual (Findymail, Prospeo and Anymailfinder all missed). So:
  - An aggregator's Findymail, Prospeo or Anymailfinder rung will mostly miss again. That costs us nothing on pay-per-found, but it dilutes the hit rate.
  - The new coverage comes from sources outside our three.
  - By count of named non-overlapping sources: BetterContact (~15 named + 5 undisclosed) > FullEnrich (~9 named) > Databar ≈ Bitscale ≈ pipe0 (configurable) > lemlist (Lusha, Datagma).
- **The non-overlapping sources split into three kinds:**
  - **Broad LinkedIn-derived databases** (Apollo, PDL, RocketReach, ContactOut, Lusha, Forager, Amplemarket). Strong where the person has a current LinkedIn profile. Our 11–50-staff PM staff often don't.
  - **Pattern + SMTP finders** (Hunter, Enrow, Icypeas, Snov, Tomba). Largely the same method as our convention + verify step. Expect low incremental yield.
  - **Catch-all resolvers** (LeadMagic, Icypeas, Kitt identity-server, Findymail). These matter most for us: 19% of our TAM domains are catch-all (bake-off E7).
- **Configurable orchestrators turn the aggregator decision back into the single-vendor decision, with one integration.** That fits "add 3–4 pay-per-found providers" without signing four contracts. They are pipe0, Deepline, Databar and Bitscale, with Cargo and Clay as heavier options.

### Gaps
- No aggregator publishes its full, current source list or its routing order for US SMB contacts.
- Waterfall.io, Ocean.io, Surfe, Freckle and Pipecorn name none of their sources.
- Whether FullEnrich calls Prospeo, or whether BetterContact calls Findymail, could not be confirmed.
- Persana's status after the Rox merger (API continuity, pricing) is unclear. Treat it as sunsetting.

---

## Q2. Billing rules, price per found email, API access terms and cheapest plan

### Takeaway
"Pay only when found" hides three different rules:
- **Strict valid-only.** BetterContact with catch-all verification on, LeadMagic, Anymailfinder, Datagma (catch-alls free), Waterfall.io, Ocean.io, Pipecorn.
- **Found incl. catch-all/risky is billed.** FullEnrich (charges Deliverable, High-Probability *and* Catch-all), lemlist (charges "risky"), pipe0 (catch-all allowed by default).
- **Some misses billed.** Databar bills a provider's result even if it then fails verification. Apollo's waterfall and Deepline's managed waterfalls can bill attempted lookups.

Cheapest API-capable entry points, per found email:
- **pipe0 LeadMagic rung:** ~$0.015.
- **Deepline + Icypeas:** ~$0.014–0.016. $0 platform fee, but misses may be billed (see Q2).
- **BetterContact Pro:** $0.049, at $49/mo.
- **FullEnrich:** $0.055–0.058, at $29/mo. The free trial includes the API.

### Cited Findings

**FullEnrich**
- **Credits.** 1 per work email, 3 per personal email, 10 per mobile. A failed lookup is 0.
- **Rollover.** 3 months on monthly plans, 12 on annual.
- **API on every plan.** "Waterfall enrichment, search, API, MCP … from the Free trial up". Free = 50 credits, no card.
- **Monthly tiers.** $29/500 ($0.058), $55/1,000 ($0.055), $104/2,000 ($0.052), $255/5,000 ($0.051), $499/10,000 ($0.050), $3,500/100,000 ($0.035).
- **Annual from $312/yr** for 6,000 credits ($0.052).
- **BYOK is Enterprise only.**
- — [FullEnrich pricing.md, last_updated 2026-07-07](https://fullenrich.com/pricing.md)
- **Catch-all billing contradicts the pricing page.** The API docs say: "If a Deliverable, High Probability, or Catch-all email is found, 1 credit will be used."
  - Statuses: DELIVERABLE "2% bounce rate"; HIGH_PROBABILITY "9% bounce rate (those are emails that are catch-all, but likely valid)"; CATCH_ALL "higher bounce rate than high_probability".
  - — [FullEnrich credits doc](https://docs.fullenrich.com/api/v2/general/credit.md); [FullEnrich email status](https://docs.fullenrich.com/api/v2/general/email-status.md)
  - The pricing page instead says "Credits are spent only when data is found and passes verification" — [FullEnrich pricing.md](https://fullenrich.com/pricing.md)
- **Re-enrichment.** Re-enriching the same contact within 3 months is free (deduped). Not within the same bulk, and not for simultaneous requests. — [FullEnrich credits doc](https://docs.fullenrich.com/api/v2/general/credit.md)

**BetterContact**
- **Starter.** $15/mo. API & integrations ●, "Only charged when valid" ●, catch-all email verification **–**.
- **Pro.** $49/mo for 1,000 credits (= $0.049/email). Catch-all verification included.
- **Enterprise.** From $799/mo above 20,000 credits. "Use your own API keys" (BYOK) is Enterprise only.
- **Rollover and trial.** Credits roll over, capped at 2× the plan. Annual = 2 months free. 50 free credits.
- — [BetterContact pricing](https://bettercontact.rocks/pricing/)
- Starter's credit count is not shown on the page. FullEnrich's comparison article states "$15/mo, 200 credits" (= $0.075). — [FullEnrich comparison, 2026-09-14](https://fullenrich.com/content/best-waterfall-enrichment-tools)
- **Catch-all billing contradicts the pricing page.**
  - Pricing page: "No charge for catch-alls whatsoever".
  - API docs: "Catch-all emails are charged when catch-all verification is off. When it is on, only emails that come back `catch_all_safe` are charged." Undeliverable or not-found: no charge. — [BetterContact credits doc](https://doc.bettercontact.rocks/api-reference/credits.md)
  - Reading: on Starter (no catch-all verification), catch-alls are billed.

**Waterfall.io**
- "A credit is deducted only when we return a verified result … one credit covers the entire waterfall."
- "Why there is no public rate card": rates are quoted after a free benchmark on your records. "Commitments and minimums are set at contract." — [Waterfall.io pricing](https://waterfall.io/pricing)
- Via Cargo, `enrichContact` = 2 Cargo credits. — [Cargo waterfall.io playbook](https://github.com/getcargohq/cargo-skills/blob/HEAD/cargo-gtm/provider-playbooks/waterfall.md)

**pipe0**
- Billing is per operation. Waterfall providers use `onSuccess`, meaning "at least one output field marked completed". Errors and `no_result` cost nothing. — [pipe0 billing](https://www.pipe0.com/docs/billing)
- Credit prices per provider: see Q1.
- The pricing page is a slider and showed no dollar amounts. — [pipe0 pricing](https://www.pipe0.com/pricing)
- 3P (Sep 2026) plan prices:
  - Starter $49/mo for 1,600 credits (~$0.031/credit); Professional $149/5,000; Enterprise $349/12,000.
  - Free tier 20 credits. PAYG credits "never expire". Up to 15,000 objects per API request.
  - — [SyncGTM pipe0 review, 2026-05-24, updated for Sep 2026](https://syncgtm.com/blog/pipe0-review-2026)
  - Implied price per found email at Starter: LeadMagic ≈ $0.015, Prospeo ≈ $0.031, Hunter ≈ $0.040, Wiza ≈ $0.061, Amplemarket ≈ $0.092.

**Databar**
- **Plans.** Build $99/mo for 5,000 credits ($0.0198/credit), with BYO keys and up to 5 custom HTTP APIs. Scale $495/mo for 50,000 ($0.0099).
- **Trial and rollover.** 100 trial credits. Credits roll over 1 month on monthly plans. — [Databar pricing](https://databar.ai/pricing)
- **Results that fail verification are still billed:** "A returned result is charged even if it fails verification … plus the verifier's credit for each check." Example: Icypeas fails, then Findymail passes = 3 + 1 + 5 + 1 = 10 credits. — [Databar email waterfall guide](https://databar.ai/blog/article/how-to-set-up-an-email-waterfall)
  - Implied cost at Build for an Icypeas-found email + verify (4 credits): ≈ $0.079. Findymail found + verify (6 credits): ≈ $0.119.

**Deepline**
- **Pay as you go.** $0/month + usage, "No minimum usage". 10 credits = $1 ($0.10/credit). Purchased credits valid at least 12 months.
- **BYOK.** 50K provider-key calls/month free, then $0.005/call. Deepline "does not mark up the provider's charge".
- **Managed prices.** Icypeas email finding "starting at $0.014". Icypeas verification from $0.002.
- **Misses:** "Managed waterfalls may pass through costs for an attempted lookup."
- **Growth plan.** $395/mo, includes $200 usage.
- — [Deepline pricing](https://deepline.com/pricing)

**Clay** (pricing changed 2026-03-11, captured in prior notes)
- **Plans.** Free 100 Data Credits + 500 Actions. Launch $167/mo annual (~$185 monthly) for 2,500 credits + 15,000 Actions. Growth $446/mo annual (~$495 monthly) for 6,000 credits + 40,000 Actions. HTTP API integrations and webhooks: Growth and up. — [prior notes, Q2](../Property%20manager%20people%20search%20options/ai_search_and_waterfalls.md), citing [Clay pricing](https://www.clay.com/pricing)
- **Credits on found.** Data Credits roll over up to 2× the monthly limit; Actions do not. Docs example: "Find emails (90% success) → 45 Data Credits (0.5 per email × 90)", which implies credits only on found. Each enrichment also costs 1 Action, even with your own key. — [Clay docs: Actions & Data Credits](https://university.clay.com/docs/actions-data-credits)
- **Conflict:** a third party says waterfall depth "consumes credits per provider attempted". — [Scalelist, via prior notes](https://scalelist.com/clay-pricing/)

**Apollo**
- **Native enrichment.** "1 credit for demographics or email … If no credit-consuming data is found, the request consumes 0 credits."
- **Waterfall:** "some vendors consume credits per lookup even when no data is found. Email waterfall enrichment typically uses 1–4 credits, but … may result in 20+ credits." — [Apollo API pricing](https://docs.apollo.io/docs/api-pricing); [Bulk People Enrichment](https://docs.apollo.io/reference/bulk-people-enrichment)
- **Verified-only mode** charges "for each unverified email found before locating a verified email". — [Apollo knowledge base](https://knowledge.apollo.io/hc/en-us/articles/34071121664781-Use-Waterfall-Enrichment)

**lemlist**
- **Charging.** Email Finder & Verifier costs 5 credits. "Charged only when lemlist returns a deliverable or risky email."
- **Rollover.** Plan credits reset monthly. Add-on and top-up credits roll over. — [lemlist credits](https://help.lemlist.com/en/articles/8944295-credits-how-they-work)
- **Price.** "Lead data enrichment" add-on $20/mo ($16 annual) for 2k credits (= 400 emails), i.e. **$0.05 per email** ($0.04 annual). It sits on top of the Email plan at $69/mo ($55 annual), which lists "CRM integrations & API". — [lemlist pricing](https://www.lemlist.com/pricing)

**Ocean.io**
- **Charging.** "Only verified counts." 1 credit per verified email. "Double email verification (incl. catch-alls)."
- **Minimum.** Subscription minimum is 9,000 credits: $384/yr ($0.043/email). The calculator's 1,700 credits/mo comes to ~$99/mo ($0.058).
- **API and expiry.** "Platform, API, MCP, Webhook & Clay" on all plans. One-time credits valid 3 months. — [Ocean.io pricing](https://www.ocean.io/pricing)

**Pipecorn**
- **Price.** 1 verified email = 3 credits. Build $83/mo annual for 2,000 emails ("1 email = $0.041"; the feature table says $0.049). Grow $233/mo annual for 6,000 ($0.039). Scale $583/mo annual for 16,000 ($0.036).
- **Charging and API.** "Never billed on bounces." API on Build and up, rate-limited by tier. Credits "roll over forever" while subscribed. — [Pipecorn pricing](https://pipecorn.com/pricing)

**Explorium**
- **Packs.** Lite $29.99 for 500 credits ($0.06), Starter $99.99 for 2,500 ($0.04), Growth $749.99 for 25,000 ($0.03). Credits valid 12 months. — [Explorium pricing.md](https://www.explorium.ai/pricing.md)
- **Email price.** "Email Only (2 credits)", so about $0.08–0.12 per email at the small packs. — [Explorium contacts enrichment API](https://developers.explorium.ai/reference/prospects/enrichments/contacts_information)
- **Fallback emails.** Waterfall emails "stay at 2 either way" (own data or external fallback). — [AgentSource v2](https://www.explorium.ai/blog/product-updates/agentsource-v2-launch/)
- Whether a miss is billed: not stated on the pages fetched.

**Surfe**
- The plan grid shows "Waterfall Enrichment API" as "–" on Free, Essential and Pro. The top tier lists "API (search & waterfall enrichment)", so it is Enterprise-gated.
- Email finder allowances: 240/yr (Free), 1,800 (Essential), 12,000 (Pro). — [Surfe pricing](https://www.surfe.com/pricing)

**Cargo**
- 1.5K credits from $165/mo (~$0.11/credit). Enrichment is "priced by the data provider". — [Cargo pricing](https://www.getcargo.ai/pricing)
- Implied price per found email: FullEnrich ≈ $0.11, Findymail/Prospeo/LeadMagic ≈ $0.055, Icypeas ≈ $0.011. Cargo's skill notes say aiArk "bills 0 on no-email". — [Cargo stage-action map](https://github.com/getcargohq/cargo-skills/blob/HEAD/cargo-gtm/references/stage-action-map.md)

**Freckle**
- Free 250 credits. "Build … Starting from $99/mo" includes HTTP API and BYO keys.
- The FAQ answers on the pricing page are literally "Lorem ipsum" (page not finished). — [Freckle pricing](https://www.freckle.io/pricing)

**Unify**
- $20/seat/mo for 800 credits. "Email enrichment averages 1 credit per record (in rare cases up to 10)." Top-ups carry over 12 months. — [Unify pricing](https://www.unifygtm.com/pricing)

**Single-source comparators** (useful as individual rungs inside a configurable orchestrator)
- **LeadMagic.**
  - Email Finder: 1 credit "only … when a `valid` email is returned". Catch-all resolves "to valid or not found".
  - Essential $99 for 5,000 credits ($0.0198). Rollover capped at 2× monthly.
  - — [LeadMagic docs](https://leadmagic.io/docs/v1/introduction); [When credits are charged](https://leadmagic.io/help/managing-credits/when-credits-are-charged)
- **Datagma.**
  - Regular $49/mo for 3,000 emails ($0.0163). "CatchALL emails don't count". "Do you charge for empty results? No."
  - API on all plans incl. Free (90 emails/mo). Rollover up to 12 months. — [Datagma pricing](https://www.datagma.com/pricing)
- **Icypeas.**
  - Basic $19/mo +VAT for 1,000 found emails, with API access and catch-all verification.
  - Credits "never expire, even if you downgrade or cancel". — [Icypeas pricing](https://www.icypeas.com/pricing)
- **Kitt.** "Billed per found result", $0.0015 per verification. Free Forever plan includes the API. — [GTM Directory: Kitt](https://thegtmdirectory.com/tools/kitt)
  - $0.005 per found email per earlier notes; Kitt's own pricing page did not render the numbers. — [prior notes Q3](../Property%20manager%20people%20search%20options/ai_search_and_waterfalls.md); [Kitt pricing](https://trykitt.ai/pricing)
- **Crustdata.** Business emails cost 1 credit per matched person, +0.5 with `verified: true`. "Identifiers with no match are free." Contact enrich is on "Enterprise plans". — [Crustdata pricing](https://docs.crustdata.com/general/pricing)
- **Enrich.so.** "One credit equals one successful API call that returns data … no-match results are not charged." Growth $49/mo for 100,000 credits. "Unused credits do not roll over." — [Enrich.so pricing](https://enrich.so/pricing)

### Inferences
- **For an automated pipeline, only "valid-only" billing is safe without a second verify.** FullEnrich, lemlist and pipe0 (at defaults) will bill catch-all or "risky" results. On FullEnrich's own figures those bounce at ≥9%. Our pipeline should:
  - keep only `DELIVERABLE` (FullEnrich) or `catch_all_safe`/valid (BetterContact Pro);
  - set `allow_catch_all_emails:false` on pipe0;
  - re-verify through vulnv either way;
  - treat paid-but-unusable results as part of the cost.
- **Price per *usable* find, cheapest first:**
  1. pipe0 LeadMagic ≈ $0.015
  2. Deepline managed Icypeas ≈ $0.014–0.016, plus possible attempted-lookup pass-through
  3. Ocean.io annual ≈ $0.043
  4. BetterContact Pro $0.049, catch-all-safe only
  5. lemlist $0.05, plus a $55–69 base plan
  6. FullEnrich $0.055–0.058, effective price higher if High-Probability and Catch-all results get discarded
  7. Explorium $0.08–0.12
  8. Databar $0.08–0.12 including failed-verification charges
  9. Cargo and Clay $0.05–0.11 plus platform floors
- **At our volume, per-find price barely matters; floors do.** The ~240 names with no email, even at a 30% hit and $0.05, cost ~$4. Lowest-commitment entry points that include the API:
  - FullEnrich free trial (50 credits, API included), then $29 a month
  - BetterContact Starter $15 (but catch-alls billed), or Pro $49
  - pipe0 free 20 credits, then $49
  - Deepline $0 platform, usage only
  - Explorium $29.99 one-time pack (12-month validity)
  - Kitt free plan
- **Ruled out by floors:** Clay (API on Growth, $446–495/mo), Surfe (Enterprise-only API), Waterfall.io (contract) and Persana (sunsetting).

### Gaps
- pipe0's own dollar-per-credit table did not render. Plan prices come from one 3P review. Confirm in the dashboard before buying.
- Deepline's minimum top-up, and exactly which managed waterfalls bill attempted lookups, are not stated.
- BetterContact Starter credit count is not on its own page.
- Kitt's per-find price is not on any page fetched today. The $0.005 is from earlier notes.
- Explorium and Ocean.io miss-billing rules for email specifically are not documented on the pages fetched.
- Apollo's dollar cost per credit at the plan with API access was not re-verified today.

---

## Q3. Independent evidence of incremental find rate on top of single vendors, especially small US businesses

### Takeaway
- **No neutral test exists.** Every large test is run by a competitor.
- **The best two (both C) disagree.**
  - Anymailfinder's N=5,000: FullEnrich and Anymailfinder roughly tie on coverage. FullEnrich adds ~5 points only on the hardest 629 contacts, at 4× the false positives.
  - Dropcontact's N=20,000 (company-name input): FullEnrich beats Findymail by 8.4 real points, but with 11.7% wrong-domain results.
- **No SMB-specific aggregator data exists.** The one measured local-SMB funnel shows 64% catch-all among servers that answer. A waterfall cannot fix that without catch-all resolution.

### Cited Findings
- **Dropcontact benchmark** (C, updated Feb 2026, N=20,000: 9,800 US / 9,700 EU / 500 other). Input was first name, last name and company name only: "No website URL. No LinkedIn profile." Every found email was live-sent. — [Dropcontact benchmark](https://dropcontact.com/email-finder-benchmark/)

  | Tool | Gross find | Hard bounce | Wrong domain | Real rate |
  |---|---|---|---|---|
  | FullEnrich | 57.0% | 3.6% | 11.7% | 48.3% |
  | Findymail | 42.5% | 1.1% | 5.2% | 39.9% |
  | Enrow | 44.6% | 2.3% | 5.8% | 40.9% |
  | Icypeas | 33.9% | 1.0% | 5.8% | 31.6% |
  | Dropcontact (author) | 55.9% | 0.9% | 1.0% | 54.9% |

  - BetterContact: "11.2% unusable email rate … 4.7% hard bounces, 6.4% domain errors".
- **Anymailfinder 14-tool benchmark** (C, data collected 2026-06-19, N=5,000 Sales Navigator decision-makers, ~2,570 US, "small and large companies"). Verified by a BounceBan / ZeroBounce / MillionVerifier panel. No live send. ~36% of the sample sat on catch-all domains. — [Anymailfinder benchmark](https://anymailfinder.com/email-finder-benchmark)

  | Tool | Coverage | False positives |
  |---|---|---|
  | FullEnrich | 87.1% | 4.0% |
  | Anymailfinder (author) | 86.4% | 0.9% |
  | Findymail | 70.9% | 3.3% |
  | Prospeo | 45.2% | 3.7% |
  | Apollo | 68.1% | 6.5% |
  | Icypeas | 49.0% | 0.5% |

  - Hardest 629 contacts (found by only 1–3 tools): FullEnrich 66%, Anymailfinder 61%, Apollo 29%.
  - The blog version says FullEnrich reached "62%" of the rare ones. Internal conflict. — [Anymailfinder blog](https://anymailfinder.com/blog/best-email-finder-tools)
- **FullEnrich's own comparison republishes the Anymailfinder result** ("the independent study where we lose") and cites the 66% hard-contact figure. — [FullEnrich, 2026-09-14](https://fullenrich.com/content/best-waterfall-enrichment-tools)
- **Pipecorn benchmark** (V, N=567 leads from 10+ agencies, 48% with a LinkedIn URL). Valid-email coverage: Pipecorn 82%, BetterContact 73%, FullEnrich 71%. On 6–12-month-old CRM records Pipecorn led by 18 points. — [Pipecorn guide, 2026-07-21](https://pipecorn.com/blog/waterfall-enrichment-guide); [Pipecorn benchmark, 2026-01-28](https://pipecorn.com/blog/benchmark-best-waterfall-enrichment-tools)
- **pipe0 founder's benchmark** (V, N=100). Resolved: pipe0 96%, Surfe 90%, FullEnrich 72%. Cost per work email 4.5¢ / 9¢ / 5.5¢. Latency per work email: Surfe 10.4 s, FullEnrich 13.1 s. — [Florian Martens, Medium, 2026-09-13](https://florian-martens.medium.com/best-waterfall-enrichment-apis-in-2026-3920ce0cadc9)
- **CUFinder "tested" list** (V, N not given). Clay 95%, BetterContact 94%, FullEnrich 91%, Prospeo 89%, Findymail 85%. No N and no verification method published. Low credibility. — [CUFinder, 2026-06-20](https://cufinder.io/blog/best-waterfall-enrichment-tools/)
- **Diminishing returns per added provider.** Outbound Kitchen 2026 B2B Mobile Data Benchmark, 1,400 US contacts, 10 providers: "a second provider adds meaningful lift, a third adds roughly three points more, a fourth about two, and a fifth barely registers." Phones, not emails. Seen only secondhand. — [SaaS Briefing, 2026-09-29](https://saasbriefing.com/posts/waterfall-enrichment-vendor-comparison-for-b2b-contact-data)
- **Small vs large companies** (C, Anymailfinder vs Findymail, N=5,000). Deliverable emails per 100 prospects:
  - small companies: Anymailfinder 76, Findymail 65
  - large companies: Anymailfinder 72, Findymail 58
  - Catch-all bounce after validation: Anymailfinder 3.2%, Findymail 17.2%. — [Anymailfinder vs Findymail, 2026-03-18](https://anymailfinder.com/blog/findymail-vs-anymail-finder)
- **Local US SMB funnel** (I-ish: a verifier vendor measuring the funnel rather than a finder, N=337 trades businesses, 11 metros, 2026-10-01).
  - 52% of loaded sites published any address.
  - 96 of 111 own-domain addresses were role addresses.
  - 12% of domains had no MX.
  - Of 145 servers giving a definite answer, **93 (64%) were catch-all**. — [SimpleVerifier, 2026-10-03](https://simpleverifier.com/blog/find-emails-for-local-businesses)
- **Local-SMB vendor claim** (V/marketing, no N). "General B2B tools often land below 20% on Google Maps leads". Apollo and Hunter "often under 20%". — [LocalPipe, 2026-09-26](https://www.localpipe.io/blog/best-email-finder-tools-cold-outreach-local-businesses)
- **Our own (measured).**
  - ~51% of lookups find an email on the first pass.
  - Prospeo + Anymailfinder recover ~19% of Findymail's misses (Luka's brief, 2026-10-08).
  - 19% of TAM domains are catch-all (`people-finder-bakeoff-2026-09-10.md`, E7).
  - Earlier 11–50 batches: 37% of tried names found (prior notes).

### Inferences
- **Incremental lift over our three is likely single digits.**
  - On the most comparable list (Anymailfinder's, US-heavy, decision-makers, name + domain), FullEnrich's lift over Anymailfinder alone was ~0.7 points overall and ~5 points on the hardest contacts.
  - We already run Anymailfinder *plus* Findymail *plus* Prospeo, so the remaining gain should be smaller still.
  - A rough planning figure is +3–10% of the residual. This is an inference, not a measurement.
- **Dropcontact's 8.4-point FullEnrich lead over Findymail doesn't transfer to us.** It came from company-name-only input, where FullEnrich's wrong-domain rate was 11.7%. We pass a domain, which removes most of that advantage and most of that error.
- **The SMB residual is dominated by catch-all domains and people with no digital footprint.** That is not a "missing database" problem. So:
  - The aggregators most likely to help are the ones whose pay-on-valid rule includes **catch-all resolution**: BetterContact Pro (catch_all_safe), LeadMagic, Icypeas, and Kitt's identity-server check.
  - Plain LinkedIn databases help least.
- **The only trustworthy number is our own residual test.** Pay-on-found makes it nearly free:
  - Run each candidate's free tier on the same 100–240 residual names.
  - Count vulnv-verified, domain-matched finds.
  - Free starting points: FullEnrich 50, BetterContact 50, pipe0 20, Kitt free, Ocean trial, Explorium 100.

### Gaps
- No test of any aggregator on 11–50-employee US firms, property management or real estate.
- No published incremental lift of an aggregator measured *on the misses of named single vendors*. Every test compares tools head-to-head on full lists.
- The Outbound Kitchen benchmark was not found at source. It is phones, not emails.
- Anymailfinder's catch-all verdicts rest on BounceBan alone, and it ran no live send.

---

## Q4. API fit for an automated pipeline (async, bulk, rate limits, latency)

### Takeaway
- **FullEnrich and BetterContact** are both async, batch ≤100 contacts per call, and webhook-first. FullEnrich is slow (avg ~56 s per contact, 60 calls/min). BetterContact POSTs are not idempotent (a retry double-charges).
- **pipe0** takes up to 15,000 objects per request (3P).
- **Deepline** is CLI/agent-native.
- **LeadMagic** (as a rung) has the cleanest automation contract: 600 req/min, bulk jobs with signed webhooks.

All fit our Lambda/CLI pipeline. Handle idempotency and webhook receipt explicitly.

### Cited Findings
- **FullEnrich.**
  - Webhooks are "the recommended way to receive enrichment results"; polling the GET endpoint is optional. — [FullEnrich llms.txt](https://docs.fullenrich.com/llms.txt)
  - Limits: "60 API calls per minute … up to 100 contacts in one bulk … up to 6,000 contacts per minute". Queue of 100 concurrent enrichments per workspace. — [FullEnrich rate limit](https://docs.fullenrich.com/api/v2/general/ratelimit.md)
  - Latency: "around 45-60 seconds per contact … (average is 56s)". FullEnrich says it rejects ">30% of the data our providers return". — [FullEnrich quality over speed](https://docs.fullenrich.com/api/v2/implement-in-product/quality-over-speed.md)
  - Results are stored 3 months for GDPR, then the enrichment ID errors. — [FullEnrich credits doc](https://docs.fullenrich.com/api/v2/general/credit.md)
- **BetterContact.**
  - `POST /async` takes 1–100 leads with first name, last name and `company_domain` ("materially better results than a company name"). Results via `GET /async/{id}` or webhook.
  - "Submissions are not idempotent: retrying a POST that had actually succeeded … consumes credits twice."
  - 402 when the balance is empty. Status `on_hold` when it runs out mid-flight ("do not resubmit"). Every payload carries `credits_consumed`. — [BetterContact enrich endpoint](https://doc.bettercontact.rocks/api-reference/endpoint/create.md); [credits](https://doc.bettercontact.rocks/api-reference/credits.md)
  - Rate limits: 100 req/min (Starter, under 1,000 monthly credits); 200 req/min (Pro). Runaway retry loops can get the account "blocked". — [BetterContact rate limits](https://doc.bettercontact.rocks/api-reference/api_rate_limits.md)
- **Apollo.**
  - Waterfall requests require a `webhook_url`. Results arrive asynchronously. `credits_consumed` is absent from the sync response "because enrichment is still running".
  - Bulk endpoint: up to 10 people per request. — [Apollo bulk enrichment](https://docs.apollo.io/reference/bulk-people-enrichment)
- **lemlist.** "All enrichment APIs are asynchronous", via GET by `enrichmentId` or webhooks. Waterfalls can be created and reordered via API. — [lemlist Enrich Data API](https://developer.lemlist.com/api-reference/endpoints/enrich/enrich-data)
- **Databar.**
  - `POST /v1/waterfalls/email_getter/run` takes provider IDs in order plus a verifier ID. It returns a task ID to poll.
  - "Task data is kept for 24 hours". — [Databar guide](https://databar.ai/blog/article/how-to-set-up-an-email-waterfall)
- **pipe0.** Providers are ordered via the `config.providers` array. "Max batch size is 15,000 objects per request" (3P). — [pipe0 legacy concepts](https://legacydocs.pipe0.com/docs/pipes/pipes-concepts); [SyncGTM review](https://syncgtm.com/blog/pipe0-review-2026)
- **Deepline.**
  - CLI/API/MCP. `deepline plays check …` validates a play without spending.
  - Data retention: 60 days on Pay as you go. — [Deepline waterfall docs](https://deepline.com/docs/features/waterfall-enrichment); [Deepline pricing](https://deepline.com/pricing)
- **Surfe.** People enrichment is capped at 50,000/day, 20,000/hour and 10,000/minute. 403 on insufficient credits. — [Surfe credits & quotas](https://developers.surfe.com/credits-and-quotas)
- **Crustdata.** Batch contact enrich via job + webhook. Up to 25 identifiers per sync call. Needs a LinkedIn URL or business email. — [Crustdata batch](https://docs.crustdata.com/person-docs/contact/batch)
- **LeadMagic (rung).**
  - Sync finder at "600 requests/minute". `credits_consumed` in each response.
  - Bulk Jobs up to 500,000 rows with "signed callbacks". — [LeadMagic API guide, 2026-02-20](https://leadmagic.io/blog/email-finder-api-developers-guide)
- **Waterfall.io.** "Sync & Async solution". Every response "carries a usage object". — [Waterfall.io pricing](https://waterfall.io/pricing)

### Inferences
- **Our ingest Lambda needs three things for any managed aggregator:**
  - a webhook receiver (we already proxy Smartlead webhooks via Vercel, so the pattern exists);
  - an idempotency key in `custom_fields` to stop BetterContact double-charges;
  - a status filter before writing to Attio.
- **FullEnrich's ~1-minute latency is fine for nightly batches.** It is wrong for anything synchronous.
- **Configurable orchestrators (pipe0, Deepline) add one integration but keep per-source control.** That makes them the closest fit to "add 3–4 providers behind our waterfall". We could put LeadMagic, Kitt, Icypeas or Apollo rungs after our three without four contracts.

### Gaps
- pipe0's sync-vs-async behaviour and rate limits were not read from its own docs today.
- Ocean.io, Pipecorn and Explorium rate limits not captured.
- Webhook signing and retry semantics for FullEnrich and BetterContact not read.

---

## Q5. Ranking for Nairon's slot: incremental verified emails on our residual, then price per found email

### Takeaway
On the evidence we have, the order to **test** on our residual (not buy) is:
1. **BetterContact Pro.** Widest non-overlapping source set; valid-only billing incl. catch_all_safe; $0.049; $49 floor.
2. **pipe0 or Deepline as a configurable rung.** LeadMagic catch-all resolution + Apollo/Amplemarket/Hunter; ~$0.015–0.09; lowest floors.
3. **FullEnrich.** Highest coverage in the two competitor benchmarks. But it overlaps Findymail and Anymailfinder and bills catch-all/high-probability; $0.055; free API trial.
4. **Kitt** (single-source) for catch-all domains only. ~$0.005; free plan with API.

Everything else is either contract-gated, seat- or platform-heavy, or has no evidence. Drop-list: Clay, Surfe, Waterfall.io, Persana, Freckle, Unify, Captain Data, Cargo, Databar, Explorium, Crustdata, Kaspr, lemlist.

### Cited Findings
- BetterContact chains Apollo, RocketReach, PDL, ContactOut, Hunter, Enrow, Icypeas, LeadMagic, Datagma, Wiza, Forager, Pipl and others, plus 5 undisclosed. Charges only `catch_all_safe` catch-alls when catch-all verification is on (Pro+). — [BetterContact providers](https://bettercontact.rocks/trusted-data-providers/); [BetterContact blog](https://bettercontact.rocks/blog/untapped-leads/); [credits doc](https://doc.bettercontact.rocks/api-reference/credits.md)
- BetterContact's Dropcontact result: 4.7% hard bounce and 6.4% domain errors on company-name input. — [Dropcontact benchmark](https://dropcontact.com/email-finder-benchmark/)
- FullEnrich: 87.1% coverage at 4.0% FP vs Anymailfinder 86.4% at 0.9% (C). 66% vs 61% on hardest contacts. — [Anymailfinder benchmark](https://anymailfinder.com/email-finder-benchmark)
- pipe0 default rungs LeadMagic → Wiza → Prospeo → Amplemarket → Hunter, all onSuccess. — [pipe0 catalog](https://www.pipe0.com/docs/pipe-catalog/person:workemail:waterfall/1)
- LeadMagic resolves catch-alls "to valid or not found" and charges only on valid. — [LeadMagic email finder](https://leadmagic.io/product/email-finder)
- Kitt "checks enterprise identity servers … to confirm the address is live" (V). Free plan includes API. — [GTM Directory: Kitt](https://thegtmdirectory.com/tools/kitt)
- 19% of our TAM domains are catch-all (measured, `people-finder-bakeoff-2026-09-10.md`). 64% of definite-answer local trades servers are catch-all. — [SimpleVerifier](https://simpleverifier.com/blog/find-emails-for-local-businesses)

### Inferences
- **Decision rule for the test.** Rank by vulnv-verified, domain-matched finds per 100 residual names. Break ties on price per usable find.
  - A candidate that adds fewer than ~5 per 100 is not worth an integration, even if free.
  - This is in line with the ~2–3-point marginal lift reported for 4th–5th providers in the (phone) benchmark.
- **The catch-all slice should be tested separately.** About 19% of domains are catch-all, and that is where our three vendors (Findymail especially, per the C test) are weakest. Kitt, LeadMagic and BetterContact Pro are the catch-all specialists.
- **Instantly's `custom_flow` route from the September notes is gone.** The Instantly plan lapsed 2026-09-18 (`super-waterfall-payg-2026-09-11.md`). Any multi-provider rung now has to be one of the above or self-chained.

### Gaps
- No measurement of any candidate on our residual. The ranking above is evidence-weighted, not measured.
- Undisclosed sources (BetterContact's 5, all of Waterfall.io's and Ocean.io's) make overlap with our three unknowable without a test.
