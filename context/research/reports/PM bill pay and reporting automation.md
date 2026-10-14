# AppFolio already covers most of Martin's ask

Most of what Martin wants already exists, and much of it sits inside AppFolio, which Weststar already pays for. On bills, AppFolio reads and codes bills that reach it, and its new Accounting Performer (available since Sept 29, 2026) routes them for approval and runs most of the month-end close (vendor claim). Nobody covers the steps around that end to end: pulling every bill off utility sites and out of the mail, catching the ones that never arrived, and checking each one before a person releases owner money. California trust law keeps that last click with a named, authorized person anyway. On reports, AppFolio already auto-sends each owner a packet. The open work is getting the books right before it runs, and writing owner notes on why the numbers moved. Mason, as publicly sold, is a maintenance agent and touches neither pain. Nairon could build a drafts-only piece in 2 to 4 weeks without touching money. But the lane is crowded and AppFolio is bundling this into its plans, so the business case is unproven. Yes, ask before recommending anything. Two answers decide it: where the bill time actually goes, and what Weststar's owners get beyond the AppFolio packet.

## Mason does maintenance; AppFolio already does more than Martin may know

**Weststar at a glance**
- 3,500+ units in 333+ buildings around LA. Mostly apartment buildings, many rent-controlled or Section 8 ([Weststar about](https://weststarproperty.com/about/); [Weststar home](https://weststarproperty.com/home/)).
- About 50 staff: 29 in property management and 16 ALL FIX maintenance techs ([Weststar management team](https://weststarproperty.com/management-team/); [Weststar home](https://weststarproperty.com/home/)). That leaves roughly 3 to 5 people for accounting and admin (inference). ZoomInfo lists three accountant titles ([ZoomInfo](https://www.zoominfo.com/pic/weststar-property-management-inc/369398765)).
- AppFolio holds the books. Weststar "handles all property related payments, including mortgage payments, property taxes, and insurance payments" ([Weststar home](https://weststarproperty.com/home/)).
- Reporting is part of the founding story. The partners started Weststar because they were "unhappy with the services, maintenance and reporting" from prior managers ([Weststar management team](https://weststarproperty.com/management-team/)).
- A 2022 accountant job post said owner reports go out "by the 15th of the month". This is stale ([LinkedIn post, 2022](https://www.linkedin.com/posts/christopher-jenks_hi-friends-please-share-we-are-looking-activity-6995601647011856384-8N2q)).

**What Mason is**
- mason.com shows a dead hosting page ([mason.com](https://mason.com)). The PM product is Mason at thisismason.com. It's made by Enduring Labs in San Francisco, founded 2025, with about 9 staff ([Crunchbase](https://www.crunchbase.com/organization/mason-a842); [LinkedIn](https://linkedin.com/company/this-is-mason)). This is almost certainly the "Mason" Martin means (inference). It's the only PM product by that name, and it plugs into AppFolio.
- It's a maintenance agent: intake, vendor dispatch, follow-ups and closeout. It says it "closes 80% of work orders on its own" (vendor claim) ([Mason home](https://www.thisismason.com/)).
- Its only bill work is maintenance invoices. It chases vendors, codes receipts, flags not-to-exceed overages and routes each bill to the ledger ([Mason invoicing](https://www.thisismason.com/invoicing)).
- Its API has no leasing, rent ledger, delinquency or general ledger resources ([Mason API reference](https://www.thisismason.com/docs/api-reference)). Martin's "leasing and delinquencies" may be AppFolio's own Leasing Performer and Tenant Debt Collections ([GlobeNewswire, 2026-06-16](https://www.globenewswire.com/news-release/2026/06/16/3312820/36405/en/appfolio-deepens-agentic-ai-across-leasing-accounting-and-resident-operations.html); [AppFolio accounting page](https://www.appfolio.com/property-manager/accounting-reporting)). Don't correct him. It doesn't change the answer.
- One to watch: Mason is hiring to "extend Mason past his roots in maintenance". The post is undated ([Dover job post](https://app.dover.com/apply/enduring-labs/788992a6-32b4-4d6d-a327-fe83032f4e82)).

**Who covers what for Weststar today**

| Step | Mason | AppFolio, native | Still open |
|---|---|---|---|
| Maintenance invoices | Chases, codes, flags overages, posts ([Mason invoicing](https://www.thisismason.com/invoicing)) | Reads PDF invoices | Covered |
| Getting recurring bills in | No | Email or upload inbox. Paid "Automated AP" service where AppFolio staff scan mailed bills ([AppFolio Automated AP](https://info.appfolio.com/additionalservices-automated-ap.html)). No portal login found | Utility portals, missing-bill check |
| Entering and coding | No | Smart Bill Entry. Accounting Performer claims "99% accuracy" on payee, property and amount (vendor claim) ([AppFolio accounting page](https://www.appfolio.com/property-manager/accounting-reporting)) | Mostly covered |
| Fixed bills like mortgages | No | Repeat bills ([Cloud5, 2024](https://cloud5accounting.com/tracking-expenses-with-appfolio/)). Loan Tracking ([AppFolio accounting page](https://www.appfolio.com/property-manager/accounting-reporting)) | Mostly covered |
| Approving | No | Bill Approval Flows on Plus and Max ([AppFolio press, 2024](https://www.appfolio.com/newsroom/appfolio-unleashes-realm-x-ai-capabilities)) | Covered |
| Paying | No | eCheck, mailed paper checks, AvidXchange ([appfoliobookkeeping.com](https://www.appfoliobookkeeping.com/blog/appfolio-payment-methods); [AvidXchange](https://www.avidxchange.com/appfolio-integration/)). Pays "against the owner's full available funds" ([AppFolio accounting page](https://www.appfolio.com/property-manager/accounting-reporting)) | Release stays with a person |
| Month-end close | No | "Automates 5 of 8 standard month-end close steps" (vendor claim). Bank reconciliation "coming soon" ([GlobeNewswire, 2026-09-29](https://www.globenewswire.com/news-release/2026/09/29/3371181/36405/en/appfolio-introduces-the-new-realm-x-built-in-the-platform-that-already-knows-your-business.html)) | Partly |
| Owner packet | No | Auto-sends with every owner statement ([APM Help Ep. 2](https://www.apmhelp.com/educational-videos/appfolio-tutorials-ep-2-how-to-enter-a-new-ownership-entity)) | Covered |
| Notes on why numbers moved | No | Do-it-yourself via Realm-X or the Claude connector ([AppFolio–Claude](https://www.appfolio.com/newsroom/appfolio-connects-realm-x-to-anthropics-claude-2026)) | Open |

## Reading bills is solved; fetching them and the pay click are not

**What the 800 bills probably are**
- Weststar names mortgages, property taxes and insurance ([Weststar home](https://weststarproperty.com/home/)). It also collects each property's "service contracts" at onboarding ([Weststar home](https://weststarproperty.com/home/)).
- The rest is likely building utilities, trash and service contracts (inference). 800 bills over 333 buildings is about 2.4 per building a month (inference). We don't know the real mix. That's a question for Martin.
- Volume isn't the hard part. AppFolio says its customers average "over 3,000 new bills per month" (vendor claim) ([AppFolio smart AP](https://www.appfolio.com/articles/smart-accounts-payable)).

**What exists today**

| Option | Examples | What it does | Fit for Weststar |
|---|---|---|---|
| AppFolio native | Smart Bill Entry, Accounting Performer, Automated AP | Reads emailed or uploaded PDFs, codes them and routes approvals. Saves "15 hours per month on bill entry alone" (vendor claim) ([AppFolio accounting page](https://www.appfolio.com/property-manager/accounting-reporting)) | Already paid for. Limits: PDF only, only the first page of a multi-bill PDF, 50 files per email ([appfoliobookkeeping.com](https://www.appfoliobookkeeping.com/blog/smart-bill-entry-tips)). A pricing tracker says bill entry and close joined the Plus plan on Oct 5, 2026 ([PricingSaaS](https://pricingsaas.com/companies/appfolio/diffs/2026W41)) |
| Payments inside AppFolio | AvidXchange | Pays by card, ACH or check. "Zero transaction fees" on Plus and Max (vendor claim) ([AvidXchange](https://www.avidxchange.com/appfolio-integration/)) | Handles paying. Doesn't fetch bills |
| Full-service utility payers | Conservice, NES, Zego | Get, audit and pay every utility bill, then post it to the PM system. Conservice offers a "120% no late fee guarantee" (vendor claim) ([Conservice](https://www.conservice.com/solutions/expense-management/)). NES: "You fund NES once and we settle the rest" ([NES](https://submeter.com/utility-bill-pay/)) | Built for apartment portfolios, which is what Weststar runs. Utilities only. Conservice and NES list AppFolio ([AppFolio blog](https://www.appfolio.com/blog/utility-management); [NES integrations](https://submeter.com/integrations/)). No public pricing |
| AI startups that log into portals | Proply, UtilityFetch, Clyr, LDGR | Log into utility sites, pull bills, post draft payables. Proply works with AppFolio and says "we never touch your payments" ([Proply](https://www.tryproply.ai/)). UtilityFetch posts to AppFolio and doesn't claim to pay ([UtilityFetch](https://pmautomations.ai/utilityfetch)). Clyr says it pays and spots autopay ([Clyr](https://clyr.io/utility-bill-management)) | Small, early, no public pricing. One vendor case: RentFAM had 2 people on 2,500 to 3,000 invoices a month, about 70% utilities. Each got about 2 days a week back (vendor case study) ([LDGR](https://www.ldgrsystems.com/customers/rentfam/)) |
| Outsourced AP | Offshore bookkeepers | People working inside AppFolio for about $15 an hour ([OutXource](https://us.outxource.com/pricing/)) | Cheap labor sets the price floor |
| Generic AP tools | BILL, Ramp | Sync to QuickBooks, Xero, NetSuite. No PM system listed ([BILL integrations](https://www.bill.com/integrations)) | Poor fit for owner trust ledgers |

**What is genuinely unsolved**
- **No one tool covers every bill type.** Utility tools stop at utilities. We found nothing that also pulls mortgage, insurance and tax bills. That's a research gap, not proof nothing exists.
- **The "did every bill arrive?" check.** Utility payers chase missing utility bills. We found nothing that does this across all bill types on AppFolio.
- **Portals break.** Plan for 5 to 10% of portal pulls needing a human each month. That's a vendor's illustrative estimate ([CallSphere](https://callsphere.ai/blog/sixty-three-vendor-portals-no-export-button-what-changes-on-the-3rd-of)). Some utilities force a password reset every 60 to 90 days ([Nectar docs](https://docs.nectarclimate.com/developer-guide/connection-lifecycle)).
- **The pay click.** In California, only the broker or a specifically authorized, bonded person can withdraw trust funds, and the broker stays liable ([Cal. B&P §10145](https://law.justia.com/codes/california/code-bpc/division-4/part-1/chapter-3/article-1/section-10145/)). The DRE repeated on Oct 6, 2026 that the broker is "ultimately responsible" even when using software ([DRE update](https://dre.ca.gov/Newsroom/DRE_Updates/2026_10_06_Trust_Fund_Records.html)). So "AI pays the bills" really means AI prepares and a person clicks pay.
- **Fraud keeps a person in the loop too.** 79% of organizations saw payments fraud in 2024, and vendor-imposter fraud rose to 45% ([AFP](https://www.financialprofessionals.org/about/learn-more/press-releases/Details/survey-79-percent-of-organizations-were-victims-of-attempted-or-actual-payments-fraud-activity-in-2024)).

**What fixing it is worth**
- At the industry average of $9.84 per invoice, 800 bills cost about $7,900 a month. At the best-in-class $2.65 they cost about $2,100 ([Ardent Partners](https://payablesplace.ardentpartners.com/2026/01/state-of-epayables-part-nine-ap-benchmarks-and-best-in-class-performance/)). The roughly $70K-a-year gap is the most any vendor can pitch on cost (inference).
- Offshore labor at $15 an hour and about 6.5 minutes per portal bill comes to about $1,300 a month (inference, using the illustrative time from [CallSphere](https://callsphere.ai/blog/sixty-three-vendor-portals-no-export-button-what-changes-on-the-3rd-of)).
- AppFolio bundles bill entry into its plans. So the money is in avoided late fees and saved accountant hours. Data entry alone won't sell.

## Owner packets already send themselves; clean books and owner notes don't

**What AppFolio already does**
- Each owner can get a packet sent automatically with every owner statement: income statement, cash flow and balance sheet ([APM Help Ep. 2](https://www.apmhelp.com/educational-videos/appfolio-tutorials-ep-2-how-to-enter-a-new-ownership-entity)). Saved reports can be scheduled monthly ([APM Help Ep. 23](https://www.apmhelp.com/educational-videos/appfolio-tutorials---ep-23-transaction-reports)). Packets can also post to the owner portal ([Erickson & Assoc. guide](https://ericksonandassoc.com/wp-content/uploads/2026/01/AppFolio%20OwnersPortal%20QuickRefGuide_compressed.pdf)).
- Accounting Performer "continuously closes the books by detecting mismatches and surfacing resolutions" ([AppFolio newsroom](https://www.appfolio.com/newsroom/appfolio-deepens-agentic-ai-across-leasing-accounting-and-resident-operations)). Beta customers saved 17 hours a month (vendor claim) ([GlobeNewswire, 2026-09-29](https://www.globenewswire.com/news-release/2026/09/29/3371181/36405/en/appfolio-introduces-the-new-realm-x-built-in-the-platform-that-already-knows-your-business.html)).
- Realm-X now has Prompt-to-Dashboard on all plans ([Nasdaq](https://www.nasdaq.com/press-release/appfolio-introduces-new-realm-x-built-platform-already-knows-your-business-2026-09-29)). "Deep Data Analysis" is a beta for Plus and Max only ([AppFolio Summer 2026](https://www.appfolio.com/blog/product-update-2026-q2)).

**What's still manual**
- **Fixing errors.** "AppFolio generates owner statements automatically … until something goes wrong." Then someone traces it back through the ledger by hand. Common causes are late prior-period entries, duplicate management fees, and bills posted after the owner draw ([appfoliobookkeeping.com](https://www.appfoliobookkeeping.com/blog/appfolio-owner-statements-5-common-errors-and-how-to-fix-them?post_page=1)).
- **Custom packs.** Rebuilding statements in Excel "adds 2 to 4 days to every close". An AppFolio close at 300 to 1,500 units "should be completed in 8 to 10 business days" ([Analytix](https://www.analytix.com/blog/appfolio-bookkeeping-specialist-guide)).
- **Customization.** 38% of PM staff in AppFolio's own 2023 survey said they lack the report customization they need ([AppFolio blog, 2023](https://www.appfolio.com/blog/tips-and-tricks-for-customizing-your-appfolio-reports)).
- **Commentary.** One vendor guide calls variance notes "the single most-skipped section" and the one owners "value most" ([Layer3Labs](https://www.layer3labs.io/guides/property-management-reporting)). When a note is required comes from each management agreement, not a fixed rule ([IREM study guide](https://open-exam-prep.com/study-guides/irem-arm/budgeting-valuation-analysis/budget-variance-analysis)).

**What else exists**

| Option | Example | What it does | Note |
|---|---|---|---|
| Dashboards on AppFolio | RentViewer | 5 Power BI dashboards for $250 a month plus setup ([RentViewer](https://rentviewer.com/appfolio-dashboard)) | Dashboards, not owner letters |
| Custom owner-packet build | Rex Automaton | Pulls each owner statement and has AI draft a cover memo. Math is done in code. Live in 1 to 2 weeks ([Rex Automaton](https://rexautomaton.com/blog/automate-appfolio-owner-statements)) | A service build. Vendor claim |
| Tie-out checker | Tieout | Three-way tie-out from AppFolio exports. Read-only ([Tieout](https://gotieout.com/index.html)) | Checks only |
| Outsourced accounting | LedgerBPO and others | Owner statements by the 5th business day ([LedgerBPO](https://ledgerbpo.com/services/property-management-accounting/)). Market rate $9 to $25 per door a month ([Numetix](https://www.numetix.ai/resources/property-management-accounting-cost-what-you-should-expect-to-pay)) | Vendor price ranges |
| Big-vendor agents | Yardi Month-End Close Agent | Runs 30 reports and flags issues. Needs Yardi Voyager 8 ([Yardi Virtuoso](https://www.yardi.com/virtuoso/)) | Not on AppFolio |

**What is genuinely unsolved**
- We found no product on AppFolio that writes each owner a reviewed note on why the numbers moved, using work-order and leasing context.
- The sign-off. California requires a monthly trust reconciliation ([American Real Estate Journal](https://americanrealestatejournal.com/guides/property-management-trust-accounting-rules)). The DRE has revoked licenses after audits found trust shortages ([DRE RE13](https://dre.ca.gov/files/pdf/re13.pdf)). A person signs, always.

**A sanity check on Martin's framing**
- One bookkeeping blog guesses hand-built owner reports take 4 to 8 hours per property a month. It cites no source ([Steph's Books](https://stephsbooks.com/blog/property-management-accounting-guide)).
- At 333 properties that would be 1,300+ hours a month. A 3 to 5 person team can't do that (inference). So Weststar is almost certainly sending the AppFolio statement plus fixes and extras, not building 333 reports from scratch. Which part eats the time is the real question.

## Nairon could build a drafts-only layer in weeks, but the lane is crowded

**Hard lines for any build**
- **Never hold payment authority.** See the trust law above. If Nairon's software ever generated ACH files, it could count as a "Third-Party Service Provider" under Nacha's 2026 fraud rules (inference from [Nacha](https://www.nacha.org/rules/risk-management-topics-fraud-monitoring-phase-1)).
- **Serious tools all work this way.** Proply never touches payments ([Proply](https://www.tryproply.ai/)). Microsoft's payables agent blocks any vendor it creates until a human approves it ([Microsoft Learn](https://learn.microsoft.com/en-us/dynamics365/business-central/payables-agent)). One open-source AP agent's headline metric is "unsafe_auto_approvals = 0" ([GitHub](https://github.com/tahasiddiquii/invoice-ap-agent)).
- **Code computes the numbers. The model only writes the words** ([Rex Automaton](https://rexautomaton.com/blog/automate-appfolio-owner-statements)).

**What Nairon can reach depends on Weststar's AppFolio plan**

| Plan | API access | What Nairon could do |
|---|---|---|
| Core | None ([AppFolio pricing](https://www.appfolio.com/pricing)) | Work from scheduled report exports sent to an inbox, the workaround RentViewer uses ([RentViewer](https://rentviewer.com/appfolio-dashboard)) |
| Plus | Read-only ([AppFolio pricing](https://www.appfolio.com/pricing); [Aptly](https://aptly.helpkit.so/integrations/vVQpukZPcgx25GULuxrwjv/integrating-aptly-with-appfolio-api-plus-and-max-users/7eBtxbAky1ZW98PUBWt4Kx)) | Read bills, the ledger and owner statements. Enough for a missing-bill watch and owner notes |
| Max | Read and write | Also write unapproved draft bills |
| Stack partner | Create and bulk-create bills with an approval status ([AppFolio Stack APIs](https://www.appfolio.com/stack/partners/api)) | Needs AppFolio's partner review: application, security questionnaire, certification ([Partner Program](https://www.appfolio.com/stack/become-a-partner)). Timeline unknown |

- A third-party review counts 163 read-only reports, including Bill Detail, Aged Payables and Trust Account Detail. The limit is 7 requests per 15 seconds. Nothing in the API pays or reconciles ([Lohmann API report card](https://www.peterlohmann.com/api-grader/reports/appfolio.md)).
- A possible path with no write API (inference, untested): Nairon fetches bill PDFs and forwards them into AppFolio's Smart Bill Entry inbox. AppFolio's own AI then drafts each bill for approval.

**Three pilot shapes. Pick one based on Martin's answers.**

| Pilot | What it does | Needs | Risk | Time |
|---|---|---|---|---|
| A. Missing-bill watch | Learns each property's recurring bills from 6 to 12 months of AppFolio history. Flags any bill that isn't in by its usual date or is off its normal amount | Plus, read-only | Lowest. No writes, no money | About 2 weeks, then a shadow month |
| B. Bill fetch | Pulls bills from Weststar's 2 or 3 biggest utility portals and puts them in AppFolio as unapproved drafts | Portal logins, plus Max, Stack, or the inbox path | Medium. Credentials, MFA, exceptions | 3 to 4 weeks |
| C. Owner notes | For 10 to 20 properties, code computes month-over-month and budget gaps. AI drafts a short note for lines over the agreement's threshold. The accountant approves each one | Plus, read-only, plus work-order data | Low. Read-only | 2 to 4 weeks, including one month in draft |

- Comparable go-lives are 1 to 2 weeks for Mason's onboarding and for Rex's owner packets. Both are vendor claims ([Mason home](https://www.thisismason.com/); [Rex Automaton](https://rexautomaton.com/blog/automate-appfolio-owner-statements)).

**Why the business case is unproven**
- AppFolio is moving into the same work and bundling it into Plus. That comes from a third-party pricing tracker ([PricingSaaS](https://pricingsaas.com/companies/appfolio/diffs/2026W41)).
- At least six PM-focused AI startups already work on bills or books: Proply, UtilityFetch, Clyr, LDGR, IronLedger ([YC](https://www.ycombinator.com/launches/O54-ironledger-ai-ai-agents-for-property-accounting)) and Zilica ([Zilica](https://zilica.app/)).
- Weststar's buildings are exactly what full-service utility payers serve. If utilities are most of the 800, sending him to one of them may beat building something.
- This would be a new product line next to Nairon's leasing agent. That's Luka's call, not a default.

**Verdict**
- Technically realistic: yes, for a read-mostly, drafts-only layer.
- Commercially: only if Martin's answers point at fetching, missing bills, or owner notes. Pitching bill entry alone loses to AppFolio.

## Two answers decide what to build or recommend

- **Must we ask first?** For value, no. The map above is useful to him right now. For a recommendation or a pilot, yes. Without knowing where the time goes, we'd be guessing.

| If Martin says | We'd recommend | Nairon's role |
|---|---|---|
| Bill time goes into entering and coding | Turn on Smart Bill Entry or Accounting Performer. Use Automated AP for paper | None. Give the tip and earn trust |
| Bill time goes into getting utility bills | A full-service utility payer (Conservice, NES) or a portal-pull startup | Pilot A, then B if he wants one tool for every bill type |
| Bill time goes into approving and paying | AppFolio approval flows plus AvidXchange. A person still releases payment | Pilot A as a pre-pay check: funds, duplicates, amount vs last month |
| Owners get the plain AppFolio packet, and the time goes into fixing the books | Accounting Performer's close, or outsourced reconciliation | A small exceptions list before close |
| Owners get a custom pack or notes on top | Nairon owner notes | Pilot C, the strongest fit |

**The questions, in order**
1. Ask now: on the 800 bills, does the time go into getting them, entering them, or paying them?
2. Ask now: what do owners get beyond the AppFolio packet?
3. Later: which AppFolio plan is Weststar on, and has the team tried Accounting Performer? This decides what AppFolio already solves for free and what data Nairon can read.
4. Later: how do the 800 split by type, and how many already run on autopay? Autopay bills only need recording, not paying.
5. Later, low priority: does Mason or AppFolio handle leasing and delinquencies? It doesn't change this answer, but it matters for Nairon's leasing offer.

## Conclusion

- Martin's "no one that I know knows how to do that yet" is mostly an awareness gap. Tools that fetch and pay utility bills exist. They're small, have no public prices, and sell to bigger apartment owners. Giving him that map costs us nothing and earns the next reply.
- The missing piece sits around AppFolio, not inside it. Two questions stay open: "did every bill come in, and is it normal?" and "why did this owner's numbers move?" Both can be answered read-only, without touching money, and suit a 3 to 5 person accounting team. Bill entry is where AppFolio wins for free.
- Treat Martin's reply as a product decision. If the time sits in fetching bills or writing owner notes, there's a narrow pilot. If it sits in entry, the honest move is to point him at what he already pays for.

## Suggested next email to Martin

> Martin, thanks for spelling that out. I dug into both.
>
> On the bills, AppFolio just released an AI called Accounting Performer that reads and codes bills and routes them for approval. Depending on your plan you may already have it. It doesn't seem to pull bills off utility sites. A few companies do that for utilities, and some pay them too. I haven't found one that also covers mortgages, taxes and insurance.
>
> On reports, AppFolio can auto send each owner a monthly packet. I haven't found a product on AppFolio that writes each owner a note on why the numbers moved.
>
> Two questions so I know what to suggest:
> Where does most of the time on the 800 bills go, getting them in (portals, mail) or entering and paying them?
> Do your owners get the AppFolio packet, or something your team builds on top of it?

Why it's written this way:
- Every fact traces to a source above. It leaves out the "on Plus since Oct 5" detail because only a third-party tracker reports it.
- It names no startups, so we don't hand him competitors. If he asks, the names are Proply, UtilityFetch and Clyr for portal pulls, and Conservice and NES for full-service utility payment.
- It doesn't correct his Mason description.

**Questions to hold for later emails**
1. Which AppFolio plan are you on, and has your team tried Accounting Performer yet?
2. Roughly how do the 800 split between utilities, mortgages, insurance and taxes, and service contracts, and how many already run on autopay?
