# PM bill pay and owner reporting automation: build feasibility for Nairon

Scope: what it would take for Nairon to build an AI agent that (a) handles ~800 recurring bills a month for a US third-party property manager's owner clients and (b) drafts monthly per-property financial reports. Research date: 2026-10-14. Sources older than 2024 are flagged inline as **[pre-2024]**. Vendor marketing claims are flagged as **[vendor claim]**. Third-party API "report cards" and unofficial specs are flagged as **[third-party]**.

Context note: the prospect uses "Mason" for maintenance, leasing and delinquencies. The closest match found is Mason (thisismason.com), an AI maintenance orchestration platform that integrates two-way with AppFolio, Rentvine, Buildium, Propertyware and Property Meld ([Mason](https://www.thisismason.com/); [Mason API docs](https://www.thisismason.com/docs/api-reference/api.md)). So the prospect's PMS is most likely one of those five (inference). A sibling note in this folder (`mason_and_weststar.md`) covers Mason and the prospect in more depth.

---

## 1. APIs and data access: what each PMS lets you read and write

### Takeaway
Writing bills (payables) through an API is possible on most mid-market PMSs: AppFolio (partner API or the Max plan), Buildium (Premium plan), Rentvine (all plans, free), Propertyware and Rent Manager. Yardi and Entrata are gated behind paid partner agreements. **No PMS found exposes a clean "release this payment from the trust account" API that an outside agent should use.** The realistic MVP is: write *unapproved draft bills* into the PMS, and let a human approve and pay them inside the PMS.

### Cited Findings

**AppFolio**
- The official AppFolio Stack partner API supports "Get a bill, create a bill, bulk create bills, or update a bill." Bills carry `ApprovalStatus`, `LineItems` (GL account, property, unit), `AccountNumber` "for utility billing", `VendorId` and `WorkOrderId`. It also exposes General Ledger Accounts, General Ledger Details, Journal Entries (read), Bank Accounts (read) and Attachments upload — [AppFolio Stack APIs](https://www.appfolio.com/stack/partners/api)
- Conflict: an aggregator (Jentic) describes its imported AppFolio Stack spec as "read-only" and GET-only — [Jentic](https://jentic.com/apis/appfolio.com/appfolio). AppFolio's own page lists create and update for bills, so the official source should win. Jentic's spec is likely a partial import (inference).
- Stack partner onboarding means an application, a "security compliance questionnaire", a final review, signed terms of service, then development and certification before listing — [AppFolio Partner Program](https://www.appfolio.com/stack/become-a-partner)
- Customer-side API access depends on the plan. Core has no API. Plus has "AppFolio API (read only)". Max has "AppFolio API (read/write)" — [AppFolio pricing](https://www.appfolio.com/pricing); the same split is confirmed by integrators [Aptly help center, updated Mar 2026](https://aptly.helpkit.so/integrations/vVQpukZPcgx25GULuxrwjv/integrating-aptly-with-appfolio-api-plus-and-max-users/7eBtxbAky1ZW98PUBWt4Kx) and [BureauRelay](https://bureaurelay.com/integrations/appfolio).
- **[third-party]** The AppFolio Reports API v2 has 163 read-only report endpoints. They include General Ledger, Cash Flow, Income Statements, Balance Sheets, Aged Payables, Bill Detail, Owner 1099s, Trust Account Balance, Trust Account Detail and Security Deposit Funds Detail. The rate limit is 7 requests per 15 seconds. The same review found that "no API surface manages trust accounts, initiates payments, or performs reconciliation." One production key covers each database, with no scoped read-only credential — [Peter Lohmann API report card (operator session 2026-09-01)](https://www.peterlohmann.com/api-grader/reports/appfolio.md)
- AppFolio Max's Database API is marketed as "read-and-write capabilities… robust API auditing and user credentialing" — [AppFolio Max article](https://www.appfolio.com/articles/appfolio-property-manager-max)

**Buildium**
- The Open API requires a Premium subscription. The rate limit is 10 concurrent requests per second, with HTTP 429 when exceeded. Premium includes one free sandbox — [Buildium developer docs](https://developer.buildium.com/docs)
- The Premium plan is listed at "starting at $400/month" and includes Open API — [Buildium pricing, Dec 2025](https://www.buildium.com/pricing/)
- Endpoints include create, update and retrieve bill. They also include create bill payment, create one payment for multiple bills with one check, and upload a bill file. Bill payment webhooks exist (`Bill.Payment.Created/Updated/Deleted`) — [Buildium API reference](https://developer.buildium.com/api-docs); [LeadSimple Buildium client BillsApi](https://github.com/LeadSimple/buildium/blob/main/docs/BillsApi.md)
- `CreateBillPaymentRequest` takes `bank_account_id`, `entry_date`, `memo`, `check_number` and `lines`. Required permissions are Accounting > Bills View/Edit and Bank Accounts View/Edit — [CreateBillPaymentRequest](https://github.com/LeadSimple/buildium/blob/main/docs/CreateBillPaymentRequest.md)

**Rentvine**
- The API is "fully open and included in your subscription. There are no usage restrictions or additional charges for access." Keys are generated per user role, so permissions can be scoped — [Rentvine Help Center, Aug 2026](https://help.rentvine.com/en/articles/16575275-tip-of-the-week-30-guide-to-rentvines-open-api)
- Accounting endpoints: list/create/get/update bills, void bill, **approve bill**, print bill PDF, search payables, deposits, vendors CRUD — [Rentvine API docs](https://docs.rentvine.com/)
- About 177 operations. Owner statements are first-class objects with PDF download. There are 12 "accounting diagnostics" endpoints (escrow mismatch, negative bank accounts, bank reconciliation lapse, vendor insurance lapse and others). No published rate limit. Signed webhooks exist but are undocumented. The single plan is "as low as $1.50/unit" — [LaunchEngine Rentvine API guide, Aug 2026](https://launchengine.com/guides/rentvine-api); endpoint list confirmed in the open-source client [Launch-Engine/rentvine](https://github.com/Launch-Engine/rentvine)
- An AP vendor already posts coded bills via `POST /accounting/bills`, creates vendors and uploads invoice files. It notes "Journal entries are search-only in Rentvine's API" — [Vergo Rentvine integration](https://www.getvergo.com/integrations/rentvine)
- Mason calls Rentvine "the only truly API-native company in property management" — [Rentvine blog quoting Mason CEO](https://www.rentvine.com/blog/how-rentvine-mason-give-property-managers-247-maintenance-coverage-without-the-overhead)

**Propertyware (RealPage)**
- Bills: get/create/bulk create/update/delete, credits, bill payments (create, bulk create, update), vendor checks, and `/bills/autobills` to "create auto bills for a vendor." A changelog note says the bill `approvalStatus` field "can be used to approve/unapprove/reject Bills via API." When the approval workflow is on, "newly created bills will default to an 'unapproved' state" — [Propertyware Open API docs](https://app.propertyware.com/pw/apidocs/)
- Older spec text marks bill payment and vendor check writes as BETA: "Write access is only available to customers who have opted in to our beta program" — [API Evangelist Propertyware spec **[third-party]**](https://raw.githubusercontent.com/api-evangelist/propertyware/refs/heads/main/openapi/propertyware-bills-api-openapi.yml). The official changelog shows several of these as "Beta has been removed", so current status may differ (conflict noted).

**Rent Manager**
- The Web API (WAPI12) "provides both 'read' and 'write' access to your database" — [Rent Manager software customization](https://www.rentmanager.com/software-customization/). It is RESTful with token auth (`X-RM12Api-ApiToken`) and auto-paginates over 1,000 records — [Rent Manager 12 Web API technical PDF](https://info.rentmanager.com/hubfs/PDFs/Technical%20Documentation.pdf). A BI connector exposes "Bills" and "Bill Details" — [Domo Rent Manager connector](https://www.domo.com/docs/s/article/360043435833)
- **[third-party]** Customers must enable the API and provision tokens, and vendors need the Integrations Program ("175-partner"), "often at extra cost". No sandbox and no published rate-limit table — [Supergood API Report Card, Oct 2026](https://supergood.ai/api-report-card/rentmanager)
- LeapAP builds AP on it: it posts approved bills with images to Rent Manager and releases ACH/check/virtual card payments through its own payments engine — [LeapAP Rent Manager integration](https://www.leapap.com/integrations/rent-manager-integration)

**Yardi Voyager**
- The Interfaces Program "requires an annual license fee per interface… in some cases… per-transactional." The Standard Interface Partnership requires the company to be "two years old and have at least three active Voyager clients" — [Yardi: Become an Interface Partner](https://www.yardi.com/company/become-an-interface-partner/)
- Historical price: "an annual fee of $25,000 per interface". Certification "can take 3-6 months" — [Yardi France partner page, 2019 **[pre-2024]**](https://www.yardi.fr/services/interfaces/become-interface-partner/). The ~$25K per interface figure is repeated by [Supergood **[third-party]**](https://supergood.ai/api-report-card/yardi-voyager) and [Truto **[third-party]**](https://truto.one/blog/overcoming-legacy-api-constraints-when-integrating-with-yardi-and-realpage/)
- Payables API: "Third parties can import updated and new vendors, and payables with or without check information to Voyager." Listed payables partners include AvidXchange, PredictAP and Property Meld — [Yardi Find an Interface Partner, Feb 2025](https://www.yardi.com/en-gb/company/find-an-interface-partner/)
- It is SOAP: `ItfVendorInvoice` with `ImportVendorInvoices_Login` and `GetVendorInvoices_Login`. The spec was "written by API Evangelist… not validated against a live endpoint" — [APIs.io Yardi Vendor Invoicing **[third-party]**](https://apis.io/apis/yardi/yardi-vendor-invoicing-api/)
- Yardi terms for one data-exchange program forbid partners from using "web automation tools that would mimic an individual's access" — [Yardi ILSS Terms of Use, Sep 2025](https://resources.yardi.com/legal/ilss-tou/). That excerpt is from the ILS program; whether the same clause covers payables interfaces was not confirmed.

**Entrata**
- "Using the Entrata API requires an agreement between your company and Entrata" — [Entrata API info](https://docs.entrata.com/api/v1/documentation)
- The vendors service has `sendInvoices` (inserts an invoice batch; `IsPosted` allows inserting posted invoices; v2 adds payment association), `updateInvoices`, `getInvoices`, `voidApPayments` and `sendVendors` — [Entrata API docs](https://ach.entrata.com/api/v1/documentation); [sendInvoices](https://ach.entrata.com/api/v1/documentation/sendInvoices)
- It is RPC-style: every service is one POST, with the method named in the body — [Fibric Entrata integration](https://www.fibric.io/integrations/c/cn-entrata)

**Native competition inside the PMS**
- AppFolio's "Realm-X Accounting Performer" handles "coding bills, reconciling accounts, closing the books, and preparing budget forecasts." AppFolio claims early customers save an average of 15 hours per month on bill entry, 99% accuracy on payee/property/amount, and automation of 5 of 8 standard month-end close steps — [AppFolio accounting page **[vendor claim]**](https://www.appfolio.com/property-manager/accounting-reporting)
- AppFolio Smart Bill Entry has processed "more than 56 million invoices." AppFolio customers enter "over 3,000 new bills per month" on average. Realm-X Flows supports bill approval flows by amount, property, vendor type and budget/work-order/PO scope — [AppFolio smart AP article](https://www.appfolio.com/articles/smart-accounts-payable)

### Inferences
- For a Rentvine or Buildium-Premium prospect, a 2–4 week build that writes draft bills is technically straightforward. For AppFolio, it depends on whether the prospect is on Max (self-serve read/write) or whether Nairon gets Stack partner approval, which is a multi-step review of unknown length.
- Yardi and Entrata are not viable for a quick pilot. Yardi's 2-year/3-client bar alone rules Nairon out of direct Voyager writes today.
- Buildium's "create bill payment" fields (bank account, date, check number) look like *recording* a payment in the ledger, not *sending* money. The docs reviewed do not say it triggers an EFT. Treat it as bookkeeping, not money movement, until verified.
- If the prospect is on AppFolio, Nairon is competing with AppFolio's own bundled Accounting Performer and Smart Bill Entry. The differentiation has to come from intake (getting the bills in), exceptions and owner-specific context, not from extraction.
- Mason already processes maintenance invoices and writes them back to the PMS. So the gap is likely the *recurring, non-maintenance* bills: utilities, HOA dues, insurance, property tax, mortgages and service contracts. This needs confirming with the prospect.

### Gaps
- No official rate limits or fees found for the AppFolio Stack partner program, and no stated timeline for Stack partner approval.
- Could not confirm whether Rentvine's API can *pay* a bill (it shows approve/void/print and search payables, but no pay endpoint was seen).
- Could not confirm current Entrata or Rent Manager partner fees.
- Not verified which PMS the prospect actually uses.

---

## 2. Bill intake: getting ~800 bills a month into the system

### Takeaway
There is no single intake channel that covers everything. Emailed PDFs are the easy majority. Paper mail can be digitized cheaply with a virtual mailbox. Utility bills can come from utility-data APIs or portal-login agents, but coverage is partial and credentials break regularly (password resets, MFA). HOA, insurance, tax and mortgage statements have no API path. Plan for a multi-channel inbox plus a "missing bill" tracker rather than full automation.

### Cited Findings
- AppFolio Smart Bill Entry takes forwarded email or drag-and-drop. It accepts **PDF only**, reads **only the first page** of a multi-bill PDF, and caps uploads at **50 files per email**. Duplicate detection works on reference number per vendor — [AppFolio bookkeeping guide](https://www.appfoliobookkeeping.com/blog/smart-bill-entry-tips); [Cloud5 Accounting, 2021 **[pre-2024]**](https://cloud5accounting.com/appfolio-smart-bill-entry/)
- AppFolio also sells "Automated AP" as a service: "invoices are forwarded to AppFolio via mail or email, where our team receives, scans, and processes all documents." Bills post for the customer's approval, then flow to electronic payment — [AppFolio Automated AP](https://info.appfolio.com/additionalservices-automated-ap.html)
- AppFolio's Smart Bill Entry models: per-customer random-forest models for vendor and property, and a shared transformer model for amount and invoice number. They are validated offline, then in "shadow-mode" before release. 10M+ invoices were processed in 2022 — [AppFolio engineering blog, Nov 2022 **[pre-2024]**](https://engineering.appfolio.com/appfolio-engineering/2022/11/11/understanding-invoices-with-document-ai)
- Capture failure modes: invoices buried in the email body, duplicates, and mail with no attachment. Off-the-shelf models now read clean PDF invoices reliably, "which is why extraction alone is rarely the reason to build something custom." A custom AP workflow build runs roughly $25K–$80K per workflow plus 15–20% a year in maintenance — [SFAI Labs, Aug 2026 **[third-party consultancy estimate]**](https://sfailabs.com/guides/anatomy-invoice-processing-automation-property-management-firm)
- **Mail scanning (Earth Class Mail):** mailbox plans are $29, $39 and $79 a month. Scanning is included up to 20 pages per document, then $0.10/page (B&W). Expedited scanning is $15/item — [ECM pricing](https://www.dev.ecm.network/pricing); [ECM pricing details](https://help.earthclassmail.com/hc/en-us/articles/31865871790999-Virtual-Mail-Pricing-Details). It can auto-open, scan and "Automatic Send to Bill.com". A **notarized USPS Form 1583** is required — [BILL Vendor Pay help: Connect with Earth Class Mail](https://vendorpayhelp.bill.com/hc/en-us/articles/360007252471-Connect-with-Earth-Class-Mail). ECM now offers an MCP server with a read-only mode for AI agents — [ECM public docs](https://reference.earthclassmail.com/)
- **UtilityAPI:** bill data "is only available in a limited number of utilities" — [UtilityAPI bill data](https://utilityapi.com/products/bill-data). Ongoing monthly monitoring costs $3.00/meter/month pay-as-you-go, down to $2.40 prepaid. On-demand history costs $1.50/month of data, or $12 flat for 8–12 months. API calls are free — [UtilityAPI pricing](https://utilityapi.com/pricing). The accounting/payments API covers only ~17 named utilities (e.g., PG&E, SCE, SDG&E, National Grid, Ameren) — [UtilityAPI API docs](https://utilityapi.com/docs/api)
- **Arcadia (Plug):** claims "95% coverage of US residential and commercial utility accounts" and 2M+ connected accounts **[vendor claim]** — [Arcadia utility data](https://www.arcadia.com/api-utility-bill-interval-data). The primary method is login credentials. Uploaded bill PDFs are the fallback. Landlord-issued bills must be English only — [Arcadia docs: uploaded bills](https://docs.arcadia.com/docs/uploaded-bills-processing)
- **Credential fragility:** a utility-data provider documents that collection stops on `PASSWORD_INCORRECT`, `MFA_TOKEN_EXPIRED` and `NEW_PASSWORD_NEEDED`. Forced resets are "common every 60–90 days on some providers". Connections are checked weekly — [Nectar connection lifecycle](https://docs.nectarclimate.com/developer-guide/connection-lifecycle). Another names utility website downtime and unannounced site changes as the main reliability problems — [Bayou Energy, Mar 2025](https://blog.bayou.energy/2025/03/05/requirements-reliable-utility-data-management/)
- **Browser agents for portals:** aggregator networks "can still leave 20 to 30 percent of locations unaccounted for." RPA scripts break when portal layouts change, and MFA needs per-provider handling — [Deck blog **[vendor claim]**](https://www.deck.co/blog/pull-utility-bills-automatically-from-provider-portals). Another vendor claims "98%+" bill-fetch success **[vendor claim, unverified]** — [Vespine](https://vespine.io/security)
- A PM-specific AI bookkeeping startup already "log[s] into utility websites for you, find[s] all your accounts, and automatically download[s]" bills. It integrates with AppFolio and Yardi Breeze — [Proply](https://www.tryproply.ai/)
- Microsoft's Business Central Payables Agent (GA Nov 2025) watches an M365 mailbox for vendor invoice PDFs and creates draft purchase invoices for review. It starts with overhead expenses such as utilities, rent and phone bills — [Microsoft Learn release plan](https://learn.microsoft.com/en-us/dynamics365/release-plan/2025wave1/smb/dynamics365-business-central/automate-payables-processes-payables-agent)

### Inferences
- 800 bills a month is about 40 per business day (800 ÷ ~20). That is well under AppFolio's own 3,000/month customer average, so volume is not the hard part. Coverage and exceptions are.
- Rough unit cost for utility data via UtilityAPI: if (assumption) half the bills, ~400, are utility meters on monthly monitoring, that is about $960–$1,200 a month before coverage gaps. Arcadia pricing was not found.
- A sensible intake design: (1) one forwarding inbox for emailed PDFs (likely the majority, to be verified with the prospect); (2) a virtual mailbox for paper; (3) a recurring-bill calendar per property/account that flags "expected bill not received by day X." The calendar is what makes 800 *recurring* bills manageable, because missing bills cause late fees and shutoffs.
- Portal-login agents are where the maintenance burden lives (credentials, MFA, resets). Keep them out of the first pilot, or limit them to a handful of the highest-volume utilities.

### Gaps
- No independent (non-vendor) data was found on success rates for utility portal scraping or AI browser agents.
- No intake channel was found for HOA dues, insurance premiums, property tax or mortgage statements other than email, mail or portal.
- No breakdown was found of what share of a typical PM's recurring bills arrive by email, paper or portal.

---

## 3. Payment execution and controls: trust rules, fraud and how far AI is allowed to go

### Takeaway
Owner funds sit in regulated trust accounts. State law ties withdrawals to the broker or specifically authorized, bonded people, and the broker stays liable regardless. Payment fraud aimed at AP (vendor impersonation, bank-detail changes) is common and rising. NACHA's 2026 rules now require every business that originates ACH to monitor for it. Across 2025–2026 AP products, the consistent pattern is: **AI codes, flags and recommends, and a human approves and releases money.** Narrow exceptions exist (card payments, small vendors under a threshold) but they are opt-in. Nairon's MVP should never hold payment authority.

### Cited Findings

**Trust-account rules (state examples)**
- California: a broker must deposit owner funds in a trust account and keep them there "until disbursed by the broker in accordance with instructions from the person entitled to the funds." Withdrawals need the signature of the broker, or of a salesperson, broker-associate, or **unlicensed employee with fidelity bond/insurance at least equal to the maximum trust funds they can access**, each "specifically authorized in writing." Such arrangements "shall not relieve" the broker of liability — [Cal. B&P §10145](https://law.justia.com/codes/california/code-bpc/division-4/part-1/chapter-3/article-1/section-10145/); [10 CCR §2834](https://www.law.cornell.edu/regulations/california/10-CCR-2834); [DRE Trust Funds guide](https://www.dre.ca.gov/files/pdf/re13.pdf)
- California DRE (Oct 6, 2026): "Whether you are using physical records or accounting software, or you hire a bookkeeper… the broker or designated officer is ultimately responsible for maintaining complete, compliant records" — [DRE update, 2026-10-06](https://dre.ca.gov/Newsroom/DRE_Updates/2026_10_06_Trust_Fund_Records.html)
- Oregon: the property manager "must be an authorized signer on each clients' trust account… and is solely responsible for the receipts and disbursements." Owners may not be signers. Security deposits must sit in a separate account — [OAR 863-025-0025](https://oregon.public.law/rules/oar_863-025-0025). Monthly three-way reconciliation (bank statement, journal, owner ledgers) must be done within 30 days of the statement date — [Oregon REA trust account brochure](https://www.oregon.gov/rea/brokerage/cta/Documents/CTA-Brochure.pdf)
- Arizona: "On a monthly basis the broker must complete a three-way reconciliation… and provide an explanation for any variation" — [A.R.S. §32-2151](https://www.azleg.gov/ars/32/02151.htm)
- Washington: the designated broker "shall be responsible for deposits, disbursements, or transfers of clients' funds" and must keep an audit-trail record system — [WAC 308-124E-105](https://www.law.cornell.edu/regulations/washington/WAC-308-124E-105)
- New Mexico requires a separate property-management trust account and defines commingling, including disbursing trust funds for the broker's personal use — [16.61.23 NMAC](https://www.srca.nm.gov/parts/title16/16.061.0023.html). Colorado flags accounts labelled "trust" that are not real trust accounts — [Colorado DRE, May 2023 **[pre-2024]**](https://dre.colorado.gov/sites/dre/files/documents/Fiduciary%20Account%20Article.pdf)

**Fraud environment**
- AFP 2025 survey (2024 data): 79% of organizations hit by attempted or actual payments fraud. BEC is the top vector (63%). Vendor-imposter fraud rose to 45% (from 34%). Invoice fraud rose to 24% (from 14%). Checks are the most-attacked method (63%). ACH credits were targeted by BEC at 50% of organizations. "More than half of practitioners report that their AP department is most vulnerable to email fraud" — [AFP 2025 report](https://7185359.fs1.hubspotusercontent-na1.net/hubfs/7185359/Research%20Surveys/SURVEYS/2025%20Payments%20Fraud%20and%20Control%20Survey%20Report%20Comprehensive.pdf); [AFP press release, Apr 2025](https://www.financialprofessionals.org/about/learn-more/press-releases/Details/survey-79-percent-of-organizations-were-victims-of-attempted-or-actual-payments-fraud-activity-in-2024)
- FBI IC3 2025: BEC losses were $3.05B on 24,768 complaints. The "Real Estate" category was $275M — [IC3 2025 Annual Report](https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf). BEC losses rose 10% from 2024 ($2.77B) — [Fraud Victim Rights analysis](https://fraudvictimrights.org/wp-content/uploads/Analysis-of-FBIs-2025-Internet-Crime-Report.pdf)
- NACHA risk rules: from **June 19, 2026** (in practice June 22), *all* non-consumer Originators and Third-Party Service Providers must have risk-based processes to identify ACH entries "authorized under False Pretenses." That covers BEC and vendor impersonation, with an annual review. Nacha's own example of an originator control: "change controls regarding payment information and instructions for vendor and payroll payments." Monitoring does not have to happen before processing — [Nacha Fraud Monitoring Phase 1](https://www.nacha.org/rules/risk-management-topics-fraud-monitoring-phase-1); [Phase 2](https://www.nacha.org/rules/risk-management-topics-fraud-monitoring-phase-2). Rules apply to "AP/AR platforms, and other non-bank payment intermediaries" — [Larson & Company, Feb 2026](https://larsco.com/blog/nacha-2026-ach-fraud-rules-what-originators-must-know)

**Standard controls**
- Washington State Auditor guidance: "Require a second person to review the ACH payment file and authorize the release of funds (you can set this up with your bank)." Make the ACH file read-only. Use Positive Pay or reverse Positive Pay for checks — [WA SAO Segregation of Duties guide](https://sao.wa.gov/sites/default/files/2023-05/Segregation-of-Duties-Guide%20%283%29.pdf)
- Bank guidance: "Require dual controls for Wire and ACH transaction approval". Reconcile daily. Segregate the people who issue checks, submit Positive Pay files and decide exceptions — [CRBT fraud prevention](https://crbt.bank/business/treasury-management/additional-resources/fraud-prevention-recommendations)
- PM-specific practice: route bills through the PMS approval workflow with thresholds (example: PM approves under $500, owner authorizes larger). Restrict permissions on trust accounts. Do a monthly three-way trust reconciliation — [Numetix AppFolio best practices, Feb 2026 **[third-party]**](https://www.numetix.ai/resources/appfolio-accounting-best-practices-200-doors)

**How AP agents are given or denied payment authority (2025–2026)**
- Ramp Agents for AP (Oct 2025): code invoices (85% of accounting fields right first time), recommend approvals (90% acceptance on 90,000 recommendations), check 60+ fraud signals "before the bill is created", and "complete card payments" in vendor portals. Approval itself stays a recommendation — [Ramp blog](https://ramp.com/blog/ramp-ap-agents-announcement); [Ramp press release](https://www.prnewswire.com/news-releases/ramp-launches-agents-for-ap-to-automate-accounts-payable-302576975.html)
- BILL AI (Oct 2025 to Jul 2026): the W-9 agent is now fully autonomous, including auto-approval of W-9 data. The Invoice Coding Agent claims 99% extraction accuracy. The Smart Response Agent drafts vendor replies. No BILL agent was described as releasing payments autonomously — [BILL Apr–Jun 2026](https://www.bill.com/blog/new-at-bill-april-june-2026); [BILL launch, Oct 2025](https://www.businesswire.com/news/home/20251028682021/en/BILL-Launches-New-AI-Agents-to-Power-Touchless-Transactions-for-the-Fortune-5-Million). BILL's Mass Payment API now processes up to 2,000 bills per call — [BILL Multi-Entity, Aug 2026](https://www.bill.com/blog/centralized-inbox-bill-multi-entity)
- Microsoft Business Central Payables Agent: creates *draft* purchase invoices. When the agent creates a vendor, the vendor is set to **Blocked = All**, because "vendors and their bank accounts are approved by… human callbacks… In many places, this action is a requirement for a successful audit. The agent itself doesn't provide any capabilities for vendor approvals." It does not post invoices and does not support approval flows — [Microsoft Learn: Payables Agent](https://learn.microsoft.com/en-us/dynamics365/business-central/payables-agent)
- Vic.ai VicPay pays through a Vic.ai funding account, "removing the need for positive pay files", with batch approvals — [Vic.ai, Jun 2025](https://www.vic.ai/news/vic-ai-launches-vicpay-vendor-portal-and-vicagents-accelerating-the-shift-to-autonomous-finance)
- PM-specific AI vendors are explicit about this. Proply: "we never touch your payments". It only reads directories and GL and posts AP invoices, with no access to bank accounts, owner distributions or trust transfers — [Proply](https://www.tryproply.ai/). Zilica: AI drafts bills, "A draft is not in the ledger," and an accountant posts — [Zilica](https://zilica.app/). Komod: "Only a user with the accountant role can approve a posting," with an immutable approval log — [Komod](https://komod.ai/)
- Recommended rollout (secondary commentary on Ramp): start "propose only," require human sign-off for payments until error rates stabilize, validate bank changes out of band, keep a one-click freeze — [AgentsDB, Oct 2025 **[third-party]**](https://agentsdb.com/ap-goes-autonomous-inside-ramps-agents-for-payables)

### Inferences
- Under California-style rules, an AI agent is not a person who can be "specifically authorized in writing" and bonded. Payment release should therefore stay with a named, authorized human in the PMS or bank portal. This is our reading, not legal advice; it should be confirmed with counsel in the prospect's state(s).
- If Nairon's software ever *generates or transmits* ACH files, Nairon could fall under NACHA's definition of a Third-Party Service Provider, with its own fraud-monitoring duties. Staying out of money movement avoids this.
- The highest-risk thing an AP agent touches is the vendor *bank-detail change* request. That flow should always be: detect, flag, block, and require a human callback. The agent should never apply bank-detail changes itself.
- The prospect's management agreements likely set owner-approval thresholds per property. The agent needs those thresholds as data, so it can route bills to the right approver.

### Gaps
- No published state guidance specifically addressing AI or software agents initiating trust-account disbursements.
- No public incident reports of an AI AP agent causing a wrongful payment (useful as a cautionary example, but none found).
- Did not survey all 50 states; the trust rules above are examples, not complete coverage.

---

## 4. Report generation: what AI can do on top of PM accounting data, and what needs an accountant

### Takeaway
AI can pull the PMS data, assemble each owner's packet, draft the cover note and variance commentary, and flag anomalies (duplicates, unusual spend, missing bills, trust diagnostics). Two things must stay with a human: (1) the numbers should be computed by deterministic code, not by the model; (2) the monthly three-way trust reconciliation and final sign-off stay with the accountant or broker, who is legally responsible.

### Cited Findings
- AppFolio Reports API v2 has read-only datasets for the core reports: GL, income statement, cash flow, balance sheet, aged payables, bill detail, trust account balance and detail, and owner 1099s **[third-party]** — [Peter Lohmann report card](https://www.peterlohmann.com/api-grader/reports/appfolio.md)
- Rentvine owner statements are API objects with PDF download, plus 12 trust-health diagnostics (escrow mismatch, reconciliation lapse, negative bank balances) that can be polled — [LaunchEngine](https://launchengine.com/guides/rentvine-api)
- An AppFolio owner-packet automation fetches Owner Statements per owner, has a small model draft a two-paragraph memo, and emails and archives the packet. Its key rule: "Math stays deterministic: totals and deltas are computed in code and provided to the prompt." Going live took one to two weeks, validated with "one full month in draft" — [Rex Automaton, Jun 2026](https://rexautomaton.com/blog/automate-appfolio-owner-statements)
- A monthly owner report should cover occupancy, income vs budget, **variance commentary** (called "the single most-skipped section" and the one owners "value most"), rent roll and delinquency, leasing, maintenance and action items. The recommendation is to comment only on lines past a threshold, and to have a manager review and approve before sending — [Layer3Labs guide, Jul 2026](https://www.layer3labs.io/guides/property-management-reporting)
- AppFolio Realm-X Assistant produces PDF reports and charts from live data. Realm-X is described as a co-pilot: "final approval remains a necessary step" — [AppFolio Realm-X tour](https://www.appfolio.com/product-demos/realm-x-assistant); [BestCRE review, Aug 2026 **[third-party]**](https://bestcre.com/appfolio-review-cre-ai/). AppFolio's Accounting Performer claims to automate 5 of 8 month-end close steps — [AppFolio **[vendor claim]**](https://www.appfolio.com/property-manager/accounting-reporting)
- A staffing vendor argues AI does not reconcile bank accounts, chase missing invoices, or explain a variance to an owner **[vendor with a bias toward selling human VAs]** — [Revaya, Jul 2026](https://www.revaya.com/blog-details/appfolio-realm-x-ai-features-2026-guide)
- Komod (commercial real estate) drafts a seven-section owner report. Every figure links to its source document, and nothing posts to QuickBooks without accountant approval — [Komod](https://komod.ai/)
- Monthly three-way reconciliation is a legal duty in Arizona and Oregon (see section 3). In California the broker remains "ultimately responsible" even when using software — [A.R.S. §32-2151](https://www.azleg.gov/ars/32/02151.htm); [Oregon REA](https://www.oregon.gov/rea/brokerage/cta/Documents/CTA-Brochure.pdf); [CA DRE 2026-10-06](https://dre.ca.gov/Newsroom/DRE_Updates/2026_10_06_Trust_Fund_Records.html)

### Inferences
- The reporting job has a lower risk profile than bill pay (no money moves) and is read-only on most PMSs. That makes it a good *first* deliverable, possibly ahead of bill pay. It works on AppFolio Plus (read-only) without needing Max or Stack approval.
- A clean split of work:
  - **AI:** pull data, check last month vs this month and budget vs actual, write variance notes for lines over a threshold, flag anomalies (duplicate vendor + amount, utility spike vs 12-month average, missing recurring bill, Rentvine diagnostics), assemble and draft the email.
  - **Human:** bank and trust reconciliation sign-off, approving each packet before it goes to owners, answering owner disputes.
- Lines failing reconciliation or diagnostics should block a packet from being sent automatically.

### Gaps
- No independent accuracy data on LLM-written variance commentary for PM owner reports.
- Unknown what report format the prospect's owners currently receive (custom vs PMS-standard owner statement).

---

## 5. Realistic scope and timeline for a 2–4 week pilot

### Takeaway
A 2–4 week pilot can credibly cover: bill intake (one inbox plus scanned mail), extraction and GL/property coding, duplicate and anomaly checks, writing **unapproved draft bills** into the PMS (or a bulk-upload file), and a draft owner-report packet for a subset of properties. All of it runs in shadow mode first. Payment release, vendor bank changes, utility-portal logins at scale, Yardi/Entrata write access and reconciliation sign-off should be left out.

### Cited Findings
- Comparable implementation timelines: Mason's onboarding "Most implementations take 1 to 2 weeks" with a 90-day pilot — [Mason](https://www.thisismason.com/). A Rentvine sync integration goes "live in about 10 days" — [LaunchEngine](https://launchengine.com/guides/rentvine-api). AppFolio owner-packet automation goes live "in one to two weeks once AppFolio access is confirmed" — [Rex Automaton](https://rexautomaton.com/blog/automate-appfolio-owner-statements). IronLedger (PM expenses): "set up in less than 2 weeks" — [IronLedger](https://www.ironledger.ai/)
- A suggested phased AP rollout: weeks 1–4 on one entity, with auto-approve limited to the top 20 vendors that have clean PO coverage, measuring touchless rate and exceptions weekly — [ChatFin, Dec 2025 **[vendor]**](https://chatfin.ai/blog/autonomous-accounts-payable-ai-agent-2026-fast-auditable-touchless/)
- AppFolio validates new extraction models in "shadow-mode… we do not show the predictions to the user, but rather just record them and compare metrics" — [AppFolio engineering, 2022 **[pre-2024]**](https://engineering.appfolio.com/appfolio-engineering/2022/11/11/understanding-invoices-with-document-ai)
- Coding accuracy benchmarks to calibrate expectations: Ramp gets 85% of fields right first time; AppFolio claims 99% on payee/property/amount; BILL claims 99% extraction — [Ramp](https://ramp.com/blog/ramp-ap-agents-announcement); [AppFolio](https://www.appfolio.com/property-manager/accounting-reporting); [BILL](https://www.bill.com/blog/new-at-bill-january-march-2026)
- Buy-vs-build guidance: on AppFolio or Yardi Breeze, the native AP module "is usually the whole answer" for a few hundred invoices a month with a standard chart of accounts. A custom build earns its cost only for non-standard coding, high volume or integration gaps — [SFAI Labs](https://sfailabs.com/guides/anatomy-invoice-processing-automation-property-management-firm)
- PMS write constraints that set the pilot boundary: AppFolio writes need Max or Stack approval; Buildium needs Premium; Rentvine is free and self-serve; Yardi needs a 2-year-old company with 3 Voyager clients (see section 1).

### Inferences
- **A pilot that fits 2–4 weeks**, assuming Rentvine, Buildium Premium, AppFolio Max or a CSV bulk-upload fallback:
  1. **Week 1:** read-only connection (chart of accounts, properties, vendors, 3–6 months of past bills); set up the forwarding inbox and mail scanning; build the recurring-bill calendar from past bills.
  2. **Week 2:** extraction + coding in shadow mode against bills the team is entering by hand anyway; measure field accuracy and duplicate catches.
  3. **Week 3:** write drafts as *unapproved* bills (or a daily bulk-upload file) with the PDF attached; the human approves and pays inside the PMS as today. Add a "missing expected bill" alert.
  4. **Week 4:** draft owner packets for 10–20 properties (deterministic numbers + AI commentary), reviewed by the accountant; report on hours saved, accuracy and exceptions.
- **Leave out of v1:** payment release or scheduling; vendor onboarding and bank-detail changes; utility portal logins (except perhaps 2–3 top utilities as a test); Yardi/Entrata; reconciliation; owner-facing auto-send.
- **Main risks:**
  - The PMS plan tier blocks writes (AppFolio Plus = read-only).
  - AppFolio's native Accounting Performer may already do much of this, so it can look redundant.
  - Overlap with Mason on maintenance invoices.
  - Long tail of formats (multi-bill PDFs, paper, portal-only bills).
  - Duplicate or missed payments causing late fees or shutoffs.
  - Fraud exposure if the agent ever accepts bank-detail changes.
  - Credential custody if portal logins are added.
  - Trust-accounting liability sits with the prospect's broker, so the prospect will expect Nairon to carry E&O/cyber insurance (assumption; not researched).

### Gaps
- No public data on how long AppFolio Stack partner approval takes.
- Prospect specifics are unknown: which PMS and plan, the bill mix by channel, how many owners/properties, and current report format.
- No pricing benchmarks found for PM-specific AI AP tools (Proply, Zilica, LDGR, Topkey) to anchor what Nairon could charge.

---

## 6. Who has built similar agents, and what they learned

### Takeaway
There is already a crowded field of AI AP and bookkeeping tools for property managers (Proply, Zilica, LDGR, Topkey, Sentus, IronLedger, Vergo, Komod, Ledgre), plus AppFolio's and Yardi's own native features. Horizontal AP platforms (Ramp, BILL, Vic.ai, Microsoft) have shipped agents too. The open-source reference projects and the commercial products share the same lessons. Use the LLM only for reading messy documents. Use deterministic code for matching, math and pay/hold decisions. Every money action goes through a human gate with an immutable audit log. Measure "unsafe auto-approvals = 0" rather than raw accuracy.

### Cited Findings

**PM-specific (commercial)**
- **Proply:** AI bookkeeping for property managers. It does invoice/utility auto-fetch via portal login and posts AP invoices to AppFolio or Yardi Breeze. Every posting is reviewed, "fully reversible", and triggers a "root cause analysis" on error — [Proply](https://www.tryproply.ai/)
- **Zilica:** a full PM general ledger. AI drafts bills from email, drafts recurring bills on schedule, and assembles owner reports; accountants approve and post. It is founded by a 20-year PM accounting software veteran — [Zilica](https://zilica.app/)
- **LDGR Systems:** AI-powered property accounting service (AP/AR, utility bills, reconciliation, fraud screening) — [LDGR](https://www.ldgrsystems.com/). **Topkey:** duplicate-bill detection, trust vs operating split, and confidence scores that route low-certainty items to review — [Topkey](https://topkey.io/ai-accounting)
- **IronLedger:** card expenses split by property and uploaded to Rent Manager, Yardi or AppFolio. Claims "20 hours per 100 receipts" saved **[vendor claim]** — [IronLedger](https://www.ironledger.ai/)
- **Vergo:** posts coded bills to Rentvine via the public API — [Vergo](https://www.getvergo.com/integrations/rentvine). **LeapAP:** AP plus payments for Rent Manager — [LeapAP](https://www.leapap.com/integrations/rent-manager-integration). **AvidXchange and LeapAP:** Buildium marketplace AP partners — [Buildium blog, Sep 2025](https://www.buildium.com/blog/property-management-billing-software-automation/)
- **Sentus:** "Collections AI… with human approval gates", OCR'd invoices with automatic GL coding. Public pricing: $1,500/mo base plus $10/door (≤100 doors); $3,500/mo plus $8/door (101–500) — [Sentus Ledger](https://sentus.ai/systems/ledger/)
- One customer said BILL cut bill-pay time from 30 minutes to about 5 minutes per property (80+ properties) **[vendor case study, undated]** — [BILL blog](https://www.bill.com/blog/how-property-management-companies-get-their-financial-houses-order). A Dickson Realty quote says Smart Bill Entry took "hundreds of bills" from "days to hours" — [AppFolio blog, Jan 2026](https://www.appfolio.com/blog/six-hidden-inefficiencies-2026)

**Open source (reference patterns, not production)**
- `invoice-ap-agent`: LLM extraction + deterministic three-way match + human review queue. Its headline metric is "unsafe_auto_approvals = 0", enforced in CI, because "A wrong 'hold' wastes a few minutes; a wrong 'pay' is money out the door" — [GitHub](https://github.com/tahasiddiquii/invoice-ap-agent)
- `ap-verify`: on 200 DocILE validation invoices its critic auto-approves 72%. With a weak second model, "no budget ≤5% is met — the floor is ~40% document error", i.e., selective autonomy is not yet safe without stronger models — [GitHub](https://github.com/Devanshjoshi2804/ap-verify)
- `auditledger`: "The AI never has authority over money." It uses an append-only, hash-chained audit log and a critic agent — [GitHub](https://github.com/jpatel-strategy/auditledger)
- `invoice-to-pay-agent` (LangGraph, Docling): approval interrupt; "this project does not move money" — [GitHub](https://github.com/mshojaei77/invoice-to-pay-agent). `Orchestara`: "LLMs are workers, not decision makers," with a strict state machine — [GitHub](https://github.com/HARSHAVARDHAN-RAJU5/ap-state-orchestara)

**Lessons from the horizontal platforms**
- Ramp: context (contracts, email history, prior bills) is what lifts coding accuracy. The fraud check runs *before* the bill is created — [Ramp press release](https://www.prnewswire.com/news-releases/ramp-launches-agents-for-ap-to-automate-accounts-payable-302576975.html)
- Microsoft: agent-created vendors are blocked until a human approves them; the agent does not post — [Microsoft Learn](https://learn.microsoft.com/en-us/dynamics365/business-central/payables-agent)
- AppFolio: per-customer models for vendor/property (because these differ by company) and shared models for amount/invoice number. Shadow-mode evaluation comes before release — [AppFolio engineering, 2022 **[pre-2024]**](https://engineering.appfolio.com/appfolio-engineering/2022/11/11/understanding-invoices-with-document-ai)
- Practitioner view: building the logic for automatically approving flagged invoices is "not too complicated," but "a lot of the set back is building the trust with stakeholders to allow automation to do this job" — [Reddit thread via sentiment archive **[secondary capture of Reddit]**](https://reddit.sentinel-team.org/posts/1vemhsx/snapshots/2026-08-07T08%3A37%3A01.310392Z)

### Inferences
- The space is crowded. Nairon's credible wedge is to bundle "recurring-bill completeness" (catching missing or late recurring bills before late fees) with owner-report drafting, sold to a PM that already buys AI agents from Nairon. A generic "AI bill entry" offer goes head-to-head with free native features.
- The architecture is well understood. The hard parts are operational: intake coverage, per-company coding rules, and earning the accounting team's trust through shadow-mode metrics.

### Gaps
- No direct r/PropertyManagement or r/Accounting threads were found on this exact workflow; Reddit coverage here is thin and second-hand.
- No published failure post-mortems from PM-specific AI AP startups.
- No independent customer outcome data for Proply, Zilica, LDGR or Topkey.
