# Automating monthly per-property financial reports and owner statements at US third-party PM companies (as of Oct 14, 2026)

Source-quality legend used below: **[V]** = vendor's own claim (product page, press release, vendor blog, vendor customer story). **[I]** = independent or third-party (regulator, user review, unaffiliated analyst/blog). **[V-competitor]** = written by a vendor about a rival or about the category it sells into. **[OLD]** = published before 2024 or undated legacy page. Every fact carries its URL.

## 1. PM-software-native: what AppFolio, Buildium, Rentvine, Yardi, Propertyware, Rent Manager, Entrata, DoorLoop generate, schedule and email, and what accountants still do by hand

### Takeaway
Every major PM system already produces the owner statement and the standard packet (income statement, cash flow, balance sheet, rent roll) straight from its trust ledger. Most can batch-send or schedule them to owners and post them to an owner portal. DoorLoop cannot auto-send monthly. Buildium gates scheduling to its upper plans. So the statement itself is not the bottleneck. The manual work sits upstream (reconciliation exceptions, late or miscoded bills, fee and reserve checks before the draw) and downstream (custom formats, data from other systems, commentary, history and trend views the native report engines don't produce).

### Cited Findings
**AppFolio**
- The owner statement is the default report sent each period. An "Owner Packet" can be configured per owner to send automatically with every owner statement, including income statement, cash flow and balance sheet. The packet selections apply every time a packet is sent. [I, AppFolio consultant tutorial, 2026-03] — [APM Help Ep. 2](https://www.apmhelp.com/educational-videos/appfolio-tutorials-ep-2-how-to-enter-a-new-ownership-entity)
- Saved reports can be scheduled under Reporting → Scheduled Reports (PDF/CSV/Excel, recipient, frequency such as monthly) and are then "automatically sent per schedule." [I] — [APM Help Ep. 23](https://www.apmhelp.com/educational-videos/appfolio-tutorials---ep-23-transaction-reports)
- Owner packets go out through a "Send Owner Packets" flow. Users can tick "Make Printed and Emailed owner packets available on the owners portal". Owners log in by email link with no password. [I, consultant PDF, 2026-01] — [Erickson & Assoc. Owners Portal guide](https://ericksonandassoc.com/wp-content/uploads/2026/01/AppFolio%20OwnersPortal%20QuickRefGuide_compressed.pdf); [AppFolio owner portal help](https://www.appfolio.com/help/owner)
- The owner statement can cover one property or a selected set of properties, for any date range. [I] — [Erickson & Assoc. Owner Statement Overview](https://ericksonandassoc.com/wp-content/uploads/2026/01/AppFolio%20OwnerStatement%20Overview_compressed.pdf)
- Report Builder lets users combine and customize base reports. AppFolio's own survey of ~5,000 PM employees found that 38% say they lack the report customization they need, which was the top-cited reporting gap. [V, 2023, OLD] — [AppFolio blog](https://www.appfolio.com/blog/tips-and-tricks-for-customizing-your-appfolio-reports)
- API access depends on plan: Plus = read-only, Max = read/write. [I, integrator citing AppFolio pricing page] — [Rex Automaton](https://rexautomaton.com/blog/appfolio-to-power-bi-integration-automation)
- The AppFolio Reporting API v2 exposes 137 read-only reports, including 34 Financial, 6 Owner and 5 Rent Roll reports. [I, open-source MCP server catalog] — [npm @nightsquawktech/appfolio-mcp-server](https://www.npmjs.com/package/@nightsquawktech/appfolio-mcp-server)

**Buildium**
- The Rental Owner Statement is a cash-basis, "money in / money out" summary by owner. Buildium calls it "the best summary report to give to a rental owner each month." Statement period end dates are configurable. "Available for payment" nets out reserves and tenant liabilities. [V] — [Buildium help: Rental owner statement](https://help.buildium.com/hc/s/article/Rental-owner-statement-1557494407490)
- Owner statements can be scheduled to generate and deliver on a fixed date each month by email, owner portal or both. There are 60+ customizable templates, batch packets for multi-property owners, and EZMail paper at $0.99/page. **Reporting Automation is only on the Growth and Premium plans.** Buildium says setup takes 3–4 weeks including the first cycle, and claims automated reports "reduce report errors by 65%" (no source given). [V, 2026-05] — [Buildium blog](https://www.buildium.com/blog/how-to-set-up-automated-monthly-reports-for-owners/)
- Statements can be emailed at the moment an ACH owner draw is initiated or a check is printed. Buildium's own guide still lists trust reconciliation as the first manual step: "Go through last month's statement line by line." [V, 2025-12] — [Buildium owner distributions blog](https://www.buildium.com/blog/owner-distributions-for-property-managers/)
- The owner draw page can auto-adjust the amount to pay for reserves, unpaid bills and pending incoming ePayments. Buildium "recommend[s] double-checking … by running a Rental Owner Statement before completing an owner draw." [V] — [Buildium help: Rental Owner Draw](https://buildium.my.site.com/HC/s/article/Rental-Owner-Draw)

**Rentvine**
- Statements are created in batches across all portfolios. An "Auto Publish" toggle is off by default, so statements land in a "Review" status before a human clicks Publish. Notification emails go to owners when statements post to the portal. [V] — [Rentvine help: bulk owner statements](https://help.rentvine.com/how-to-send-owner-statements)
- Rentvine's documented monthly cycle puts Pay Owners (step 8) and Send Owner Statements (step 9) before Bank Reconciliation (step 10). [V, 2026-08] — [Rentvine monthly accounting cycle](https://help.rentvine.com/en/articles/16574004-rentvine-pm-monthly-accounting-cycle)
- Reports can be run on demand or scheduled. Statements support multiple reserve categories, unpaid-bill disclosure and attached reports. [V] — [Rentvine dashboards](https://www.rentvine.com/dashboards); [Rentvine owner statements](https://www.rentvine.com/owner-statements)

**Yardi Breeze / Voyager**
- Breeze owner statements are generated "with a few clicks," and reports can be customized by owner or property. Pricing: Breeze from $1/unit/month residential ($100 minimum). Breeze Premier is $1/unit with a $400 minimum. [I, outsourced bookkeeper citing Yardi pricing, retrieved Aug 2026] — [Maxim Liberty Yardi page](https://bookkeeping-services.com/yardi-bookkeeping/)
- Voyager has a Report Scheduler for running owner statements on a fixed schedule, and Yardi Report Designer for custom templates. [V-competitor, US Tech Automations blog, 2026-06] — [ustechautomations.com](https://ustechautomations.com/resources/blog/automate-owner-reporting-yardi-quickbooks-appfolio-2026)

**Propertyware**
- Owner statements can be emailed per owner from the Management or Reports module ("Email/Schedule"). The tool generates one filtered copy per owner. A separate help article covers scheduling monthly owner statement emails. [V] — [Propertyware support](https://support.propertyware.com/s/article/How-to-Email-Owner-Statements)

**Rent Manager**
- 450+ built-in reports, plus Report Writer and Financial Report Writer for custom statements. Professional Services builds custom reports on request. "Report Automation" in Rent Manager Online generates Report Batches on a schedule, emails them to owners, and sends a notification if delivery fails. [V] — [Rent Manager reporting](https://www.rentmanager.com/reporting/); [Report Automation](https://www.rentmanager.com/report-automation/)

**Entrata**
- Entrata is a multifamily operating system. No owner-statement-specific automation was found. Its October 2026 release added an "Executive Budget Summary" PDF export "for ownership and lenders." [V, 2026-10] — [Entrata press](https://www.entrata.com/press/entrata-pro-puts-ai-to-work-without-leaving-the-operating-system)

**DoorLoop**
- Owner statements are generated for all owners at once, with cash or accrual basis and prior-period comparison. **"The Owner Statement report can only be sent manually to the owner each month. There is currently no means of automatically sending the Owner Statement each month."** [V, help center, 2026-08-28] — [DoorLoop help](https://support.doorloop.com/en/articles/8160274-owner-statement-report)
- The owner portal has a toggle to "Show AI generated insights on reports." [V] — [DoorLoop owner portal settings](https://support.doorloop.com/en/articles/8344889-customize-owner-portal-settings)

**What is still done by hand (independent and practitioner evidence)**
- "AppFolio generates owner statements automatically … until something goes wrong. … The statement itself rarely tells you where the error originated. You have to trace it back through the ledger manually." Common causes: prior-period entries posted after the statement ran, duplicate management fees (manual plus automatic), prepaid rent misapplied, and a disbursement that doesn't match the statement because bills were posted after the draw. [I-ish, AppFolio bookkeeping firm] — [appfoliobookkeeping.com](https://www.appfoliobookkeeping.com/blog/appfolio-owner-statements-5-common-errors-and-how-to-fix-them?post_page=1)
- AppFolio "does not enforce separation on its own. It will let a user disburse more than a property holds or pay a company expense from trust cash." Automated draws can create negative property balances unless reserves and payables are checked first. AppFolio "does not perform the detailed year end CAM reconciliation," which is done outside the system. [I, advisory firm, 2026-08] — [Accounting Your Life](https://accountingyourlife.com/platforms/appfolio-property-accounting/)
- When owner statements are "built in Excel" from exports, the process "adds 2 to 4 days to every close." AppFolio close for 300–1,500 units "should be completed in 8 to 10 business days." [I-ish, outsourced firm, 2026-07] — [Analytix](https://www.analytix.com/blog/appfolio-bookkeeping-specialist-guide)
- AppFolio's report builder "answers a question about a property, as of a date." Prior-period aging is only available "if someone saved the export." An owner pack "becomes a stack of [reports], pasted together and reformatted every cycle." [I, Power BI consultancy] — [Easy Power BI Dashboards](https://easypowerbidashboards.com/appfolio-power-bi-dashboard)
- User reviews: "You can't schedule reports to be delivered in excel format for use with Power BI (which you need … because their dashboard/reporting suite is grossly underpowered)" [I, G2, 2024] — [G2 AppFolio reviews](https://www.g2.com/products/appfolio-property-manager/reviews). "Accounting and reporting capabilities … extremely limited" [I, Capterra, quoted by Buildium, 2026-07] — [Buildium's AppFolio review](https://www.buildium.com/blog/appfolio-review/). "Bill payments struggle to default to the correct bank account, and multiple accounts mess up the balance sheet's Cash section" [I, Capterra] — [Capterra AppFolio reviews](https://www.capterra.com/p/92228/AppFolio-Property-Manager/reviews/). "Sending out owner's statements was a tedious task" and "Statements are sparse and unattractive" [I, Capterra, undated/older pages] — [Capterra p.17](https://www.capterra.com/p/92228/AppFolio-Property-Manager/reviews/?page=17); [Capterra p.57](https://www.capterra.com/p/92228/AppFolio-Property-Manager/reviews/?page=57)
- A Buildium user on Capterra (2026 syndication): the bank feed "is not consistent, some charges come through and some does not. Makes extra work and then the auto reconciliation doesn't help." [I, quoted on a startup's page] — [Tieout](https://gotieout.com/index.html)

### Inferences
- The CEO's framing ("accounting must put together monthly reports for each property") overstates the assembly problem on modern PM software. Generating and emailing the standard owner packet is already a scheduled job on AppFolio, Buildium (Growth/Premium), Rentvine, Propertyware and Rent Manager Online. The real labor is making the ledger correct before the job runs, plus anything that goes beyond the native packet.
- The tooling gap is widest for DoorLoop and Buildium's lower plan (no auto-send) and for any firm running more than one PM system or a separate QuickBooks GL.
- Statements are per owner. "Per property" reports are a filter on the same ledger. Consolidating multi-property owners is native in AppFolio, Buildium and Rentvine, so it is not a big blocker.

### Gaps
- Exact plan-tier gating of AppFolio's Scheduled Reports (Core vs Plus) was not confirmed from AppFolio's own docs.
- Yardi Breeze scheduling and auto-email of owner statements was not confirmed from Yardi's own documentation.
- No first-party Entrata owner-statement documentation was found. Entrata targets owner-operators more than fee managers.

## 2. AI features already shipped for reporting and close (AppFolio Realm-X, Yardi Virtuoso, Buildium Lumina, Entrata ELI, others; 2025–2026)

### Takeaway
The four big vendors have all shipped AI into accounting during 2025–2026, but almost entirely in AP (invoice capture and coding) and reconciliation and close checking. AI for reporting exists as anomaly detection, report summaries and connectors to Claude that can "build owner packets." No vendor claims a hands-off owner report with written variance commentary. The deepest close automation (Yardi Month-End Close Agent, AppFolio Accounting Performer) is gated to upper tiers or extra products. Every vendor frames it as surfacing exceptions for human review.

### Cited Findings
**AppFolio Realm-X**
- Accounting Performer was announced June 16, 2026. It "automatically imports and codes invoices, routes them to … approvers, and continuously closes the books by detecting mismatches and surfacing resolutions," plus budgeting forecasts. [V] — [AppFolio newsroom 2026-06-16](https://www.appfolio.com/newsroom/appfolio-deepens-agentic-ai-across-leasing-accounting-and-resident-operations)
- On Sept 29, 2026 it was "now available to customers," automating "bill entry, financial close, and budgeting." "Coming soon, it will add reconciliation, connecting bank data directly to the ledger through AppFolio's partnership with Column." Beta customers saved "an average of 17 hours per month." [V] — [GlobeNewswire 2026-09-29](https://www.globenewswire.com/news-release/2026/09/29/3371181/36405/en/appfolio-introduces-the-new-realm-x-built-in-the-platform-that-already-knows-your-business.html)
- Product page claims: 15 hours/month saved on bill entry alone, "99% accuracy on key field predictions — payee, property, and amount," and "Automates 5 of 8 standard month-end close steps." [V] — [AppFolio accounting page](https://www.appfolio.com/property-manager/accounting-reporting)
- The new Realm-X (Sept 2026) adds Memory, Knowledge Base, Skills, and **Prompt-to-Dashboard / Prompt-to-Flow** on all plans. A Claude connector shipped June 2026. [V] — [Nasdaq/GlobeNewswire](https://www.nasdaq.com/press-release/appfolio-introduces-new-realm-x-built-platform-already-knows-your-business-2026-09-29); [AppFolio–Claude connector](https://www.appfolio.com/newsroom/appfolio-connects-realm-x-to-anthropics-claude-2026)
- Realm-X Assistant's "Deep Data Analysis" ("uncover the exact reason behind your numbers") is in beta and limited to Plus and Max customers. [V, 2026-07] — [AppFolio Summer 2026 update](https://www.appfolio.com/blog/product-update-2026-q2)
- An independent analyst notes these are "vendor-reported, so validate them in a controlled pilot." At ~$35/hr, 17 hrs/month ≈ $595/month. [I, 2026-09] — [The AI Consulting Network](https://www.theaiconsultingnetwork.com/blog/appfolio-realm-x-ai-completion-rates-property-management-cre-2026)
- A Capterra reviewer says AppFolio AI features were gated by minimum portfolio size. [I] — [Capterra](https://www.capterra.com/p/92228/AppFolio-Property-Manager/reviews/)

**Yardi Virtuoso**
- **Month-End Close Agent** "runs 30 reports automatically across your books, AR, AP, bank reconciliations, security deposits, rent roll and GL hygiene, and surfaces issues in plain language with suggested next steps." It requires Voyager 8 plus Procure to Pay. Agents are priced "per-transaction or per-utilization." Agents and connectors are **not available in Breeze/Breeze Premier**; Breeze gets only Virtuoso Assistant and Smart AP. [V] — [Yardi Virtuoso](https://www.yardi.com/virtuoso/)
- The Claude connector (MCP) went live June 16, 2026. Use cases: "budget vs actuals analysis, owner report generation and portfolio performance summaries." There is also AI-powered report building in Voyager. Virtuoso Enterprise was announced Oct 5, 2026. [V] — [Yardi press 2026-10-05](https://www.yardi.com/news/press-releases/yardi-unveils-virtuoso-enterprise/); [Yardi connector press 2026-06-16](https://www.yardi.com/news/press-releases/yardi-adds-virtuoso-connector-for-claude-to-its-ai-platform/)
- Commercial edition: "Share branded owner packages with any formula, pivot table or chart you need, no spreadsheet work required." [V] — [Virtuoso for Commercial](https://www.yardi.com/virtuoso/commercial/)
- Sept 2025 launch claim: "Financial reporting and reconciliation workflows reduced from 20+ hours to under five hours per property." [V] — [Yardi press 2025-09-11](https://www.yardi.com/news/press-releases/yardi-launches-virtuoso-ai-agents-to-deploy-ai-powered-workflows/)

**Buildium Lumina AI**
- Lumina AI is the suite (Accounting Agent, AI Bill Scan, Write with Lumina, etc.). [V, 2025-12] — [Buildium Lumina](https://www.buildium.com/features/ai-property-management-software/)
- AI bank reconciliation "scans the bank statements you upload, auto-matches transactions … and surfaces the exceptions." The AI agent also codes bank feed transactions to property and account and learns from corrections. Buildium claims "AI assembles owner-ready statements … group[s] income and expenses into a clean summary." [V, 2026-09] — [Buildium AI accounting blog](https://www.buildium.com/blog/how-to-use-property-management-accounting-ai/)
- **Detect Accounting Anomalies** (help doc dated 2026-07-20, also exists as a BETA article) scans income statements on a schedule for unusual income and expense variance and gives an "AI Summary of the anomaly" with a GL breakdown. Users "will not be able to download the AI summary details." It analyzes income statement data only. [V] — [Buildium help](https://help.buildium.com/hc/s/article/Detect-Accounting-Anomalies)

**Entrata ELI**
- Entrata Pro launched Sept 15, 2026: ELI Console (Q&A with sources, a daily decision queue), Agent Studio, Analytics, and AI Admin. AI Admin tracks AI costs "for third-party operators, by property and owner." [V] — [Entrata press 2026-09-15](https://www.entrata.com/press/entrata-introduces-entrata-pro-at-summit-2026-giving-new-ai-capability-across-the-entrata-os)
- Invoice Processing auto-posts routine invoices to the GL at roughly 80% first-pass accuracy (up to 90%+). Plaid bank reconciliation integration was slated for early 2026. [V] — [Entrata AP blog 2026-06](https://www.entrata.com/blog/how-invoice-processing-moves-from-arrival-to-gl-without-a-touch); [Entrata accounting blog 2025-10](https://www.entrata.com/blog/elevating-entrata-accounting-whats-new-whats-next)

**Rent Manager (Orion AI)**
- "AI-Powered Report Analysis converts long, data-heavy reports into concise executive summaries." Smart AR/AP Suite covers Bank Sync with AI-assisted reconciliation, Smart Bills and Smart Check Scanning. Orion Audit Trail Analysis shipped in 2026. [V, 2025-11 and 2026-07] — [Rent Manager Orion AI](https://www.rentmanager.com/orion-ai-powering-the-next-generation-of-rent-manager/); [Release notes May–Jul 2026](https://www.rentmanager.com/release-notes-may-july-2026/)

**Rentvine / DoorLoop**
- Rentvine: "AI Match Assistant," bank sync via Plaid, "AI rapid invoicing," and automated diagnostics for escrow mismatches, negative balances and reconciliation lapses. [V] — [Rentvine trust accounting](https://www.rentvine.com/features/trust-accounting)
- DoorLoop: an AI Assistant to "answer questions, process invoices, and create reports," plus AI insights on owner portal reports. [V] — [DoorLoop pricing](https://www.doorloop.com/pricing)

### Inferences
- The industry's AI wedge is AP and the close checklist, not the owner report itself. Report narrative is limited to anomaly summaries (Buildium), report summaries (Rent Manager) and general-purpose LLM connectors (AppFolio and Yardi via Claude).
- Writing owner-specific, publishable commentary is still a human task, or a do-it-yourself task through the Claude connector.
- Gating creates an opening for third parties. Smaller fee managers (Breeze, AppFolio Core, Buildium Essential, DoorLoop) get the least AI close help, and that is where most third-party residential firms sit.

### Gaps
- No vendor publishes an independent audit of the hours-saved claims (17 hrs/month AppFolio; 20+ → under 5 hrs/property Yardi).
- AppFolio Accounting Performer pricing and tier were not found.
- No evidence found that any native AI writes per-owner variance commentary into the owner statement packet.

## 3. Reporting add-ons and BI on top of PM data (Reach Reporting, Fathom, LiveFlow, Agora, Juniper Square, Power BI, etc.)

### Takeaway
There is no dominant "owner-report builder" product for third-party residential PMs. The market is (a) Power BI and warehouse service shops that pull AppFolio, Yardi or Buildium via API or scheduled email exports, (b) general FP&A and reporting tools wired to QuickBooks or Xero rather than to PM systems (Reach, and by inference Fathom and LiveFlow), and (c) investor portals for larger syndicators and funds (Juniper Square, Agora, AppFolio Investment Manager, Yardi Investment Suite). Data access is the main friction. AppFolio API is gated by plan, and Fivetran and Airbyte have no native AppFolio connector.

### Cited Findings
- RentViewer: AppFolio Power BI dashboard packs for $250/month for 5 pre-built dashboards, including a "Third-Party Management" edition. Setup fees and Power BI licenses are extra. It uses the API "available above certain unit thresholds" or scheduled reports exported to a dedicated inbox. [V] — [RentViewer](https://rentviewer.com/appfolio-dashboard)
- Easy Power BI Dashboards: 3–5 business day builds on prepaid hours. Routes are API (plan-gated), scheduled export to SharePoint/OneDrive, or a warehouse. "There is no database to point Power BI at." Its offer includes an owner reporting pack "filtered per owner by row-level security." [V] — [Easy Power BI Dashboards AppFolio](https://easypowerbidashboards.com/appfolio-power-bi-dashboard); [PM page covering Yardi/Buildium/Entrata/RealPage routes](https://easypowerbidashboards.com/power-bi-for-property-management)
- Propexo Connect: a managed AppFolio → Snowflake/BigQuery/Postgres connector. "Neither Fivetran nor Airbyte offers a native AppFolio connector." [V] — [Propexo](https://propexo.com/connect/integrations/appfolio/)
- Bold BI ships an AppFolio REST connector. [V] — [Bold BI docs](https://help.boldbi.com/working-with-data-sources/data-connectors/appfolio/)
- Rex Automaton (custom build): Google Apps Script pulls AppFolio Owner Statements per owner, has AI draft a cover memo, and emails and archives the packet. Go-live takes 1–2 weeks. "Fund-wide financial summaries are not reliably filterable to a single owner." Programmatic report pulls are "gated and must be enabled on your account." [V, 2026-06] — [Rex Automaton](https://rexautomaton.com/blog/automate-appfolio-owner-statements)
- US Tech Automations sells an orchestration layer across Yardi, AppFolio and QuickBooks: normalize, reconcile, flag exceptions, then human approval before sending. It notes many mid-size PMs keep QuickBooks as master GL "because their CPA firms require it." [V; its statistics are unreliable, see Q7] — [ustechautomations.com](https://ustechautomations.com/resources/blog/automate-owner-reporting-yardi-quickbooks-appfolio-2026)
- Reach Reporting: a spreadsheet-style report and dashboard builder for accounting firms. It integrates with accounting software (Xero nightly sync, read-only; QuickBooks) or a CSV trial balance. No PM-system integration found. [V, 2023–2024 pages, OLD-ish; Xero listing 2026] — [Reach customization](https://reachreporting.com/feature-customization); [Reach data integration](https://reachreporting.com/reporting-made-easy); [Xero App Store listing](https://apps.xero.com/us/app/reach-reporting)
- Juniper Square: integrations include Yardi IM. It offers "Headless GPX" via MCP for AI clients (investor tearsheets and similar). [V] — [Juniper Square integrations](https://www.junipersquare.com/platform/apis-and-integrations). Neither Juniper Square nor Agora writes the narrative: "quarterly updates, distribution notices, and fund commentary are still drafted by hand on both platforms." [V-competitor, IR automation vendor, 2026-06] — [NextAutomation](https://nextautomation.us/blog/juniper-square-vs-agora)
- Yardi's argument: investment platforms and property-ops platforms are typically separate, connected by "export files, a shared spreadsheet and a few people," which "costs reconciliation hours every period." [V, 2026-09] — [Yardi blog](https://www.yardi.com/blog/ai-investment-management-data-access/)
- AppFolio Investment Manager offers branded investor statements. [V] — [AppFolio investor reporting](https://www.appfolio.com/investment-manager/investor-reporting)

### Inferences
- For a typical residential third-party PM (single-family and small multifamily, many small owners), BI tools are overkill. Owners want the native statement. BI and add-ons matter for managers serving institutional or commercial owners who require budget-vs-actual, trends and custom formats, and for firms on more than one PM system.
- Getting data out of AppFolio (plan-gated API, email-export workarounds) is itself a recurring service niche. Several small shops exist just to solve it.

### Gaps
- No evidence found of native AppFolio, Buildium or Rentvine integrations for Fathom or LiveFlow (both appear QBO/Xero-centric). Pricing for those two was not researched.
- Agora pricing and its PM-system integrations were not found.

## 4. AI bookkeeping and month-end close tools, PM-vertical and horizontal: what they automate and pricing

### Takeaway
Horizontal AI bookkeeping and close tools (Booke, Digits, Puzzle, Truewind, Numeric, Basis) automate categorization, reconciliation and variance commentary (Numeric, Truewind flux). But they assume one business and one QBO/Xero/ERP ledger, priced per entity. That maps badly onto a PM trust ledger with hundreds of owner sub-ledgers. Docyt's 2026 positioning is hotels and restaurants. No current residential PM product was found. The PM-vertical AI startups cluster in AP (IronLedger, Proply), trust tie-out checking (Tieout), commercial controller work (Komod), or are full replacement PM platforms with their own trust ledger (Sentus, PMPortal.AI, VRTrust and Clearing for short-term rentals). None was found that sits on AppFolio or Buildium and produces the finished owner package with commentary.

### Cited Findings
**Docyt**
- Current pricing is per property per month for hotels. Accounting Suite starts at $299/property/month on annual plans and includes "owner reporting," "management fee accounting," and a "Zero-day close with Closing Agent." Catch-up accounting is $200 per month of books. [V] — [Docyt pricing](https://www.docyt.com/pricing/)
- The Month-End Close Agent "posts accruals, prepaids, payroll and intercompany entries and hands your reviewer a short list." Anomaly agent explains variances "in plain language." [V] — [Docyt AI-native ERP](https://www.docyt.com/products/ai-native-erp/)
- Docyt moved from transaction-band pricing ($299 up to 200 transactions) to per-property pricing in 2026. [I, pricing tracker, re-read 2026-09-29] — [aistatements.com](https://aistatements.com/blog/ai-bookkeeping-software-pricing). Older plans were $299 and $799/month. [V, 2024, OLD] — [Docyt pricing-plans](https://www.docyt.com/pricing-plans/)

**Horizontal AI bookkeeping and close**
- Booke AI: $129 per business per month. It works inside QBO or Xero (categorization, matching, reconciliation prep). [V] — [Booke pricing](https://booke.ai/pricing)
- Digits: $65 / $100 / $250 per business per month (Pro is "coming soon"). It is its own ledger, with AI bookkeeping, reconciliation and a read-only MCP. [V] — [Digits](https://digits.com/product/bookkeeping/); [I] — [accountable.im comparison 2026-09](https://accountable.im/guides/puzzle-vs-digits)
- Puzzle: $30–$360/month, with $171/month for a human-reviewed close (up to $10K monthly expenses). Accrual agreed to acquire Puzzle's accounting-firm business on Sept 2, 2026. [V] — [Puzzle pricing](https://puzzle.io/pricing); [I] — [accountable.im](https://accountable.im/guides/puzzle-vs-digits); [CFOpresso 2026-10](https://cfopresso.com/blog/how-much-does-bookkeeping-cost-for-startups)
- Truewind: reported ~$25,000/year. It claims AI handles 47% of close tasks autonomously, plus flux analysis with AI-generated variance summaries. The reviewer rates it 6.2/10 and notes "its own numbers show AI still handles under half of close tasks." [I, review site, 2026-08] — [MakerStack](https://makerstack.co/reviews/truewind-review/); [Truewind flux docs](https://www.truewind.ai/support/flux-analysis/overview/flux-analysis-overview)
- Numeric: an "AI flux writer takes the first pass at variance commentary." [V] — [Numeric blog 2026-06](https://www.numeric.io/blog/ai-accounting-tools)
- Basis: agents for CPA firms that "analyze variances, draft commentary, and build reporting packs." It reportedly screens out firms under 100 clients, and no pricing is published. [V] — [Basis](https://www.getbasis.ai/solutions/corporate-accounting); [V-competitor] — [Truewind vs Basis](https://www.truewind.ai/blog/truewind-vs-basis-which-fits-your-team)
- A buyer's guide warns about "verification debt": "If [review hours] get close to the hours the tool saved, it has not solved your capacity problem." [V-competitor, Pilot/Meridian, 2026-01] — [Meridian buying guide](https://meridian.pilot.com/buying-guide/basis-alternatives)

**PM- and real-estate-vertical AI startups**
- IronLedger.ai (YC S25): AI agents for property accounting, starting with AP. It claims >99% coding accuracy, plugs into Yardi and AppFolio, serves 50,000+ multifamily units, raised a $2.5M seed, and says it saves "$70K of accounting costs annually." It is expected to expand into "month-end reconciliations and financial reporting." [V via YC page; I-ish via Startuply, 2026-05] — [YC IronLedger](https://www.ycombinator.com/companies/ironledger-ai); [Startuply](https://startuply.vc/article/ironledger-ai-s-ai-agents-are-coding-invoices-for-50-000-rental-units-xe92nj)
- Proply: AI invoice and utility-bill processing pushed into AppFolio and Yardi Breeze. It explicitly leaves "month-end close, financial reporting, and owner relations" to the bookkeeper. [V] — [Proply](https://www.tryproply.ai/)
- Tieout: upload AppFolio or Buildium exports plus the bank statement, and it runs the three-way tie-out with a per-property shortage check, a ranked discrepancy inbox and a signed audit PDF. It is read-only, never posts, and is "not a replacement for your own … reconciliation duty or your CPA's sign-off." [V] — [Tieout](https://gotieout.com/index.html)
- Komod.ai (commercial RE): reads leases, bank statements and invoices, matches payments, computes CAM shares, and "drafts the monthly report your owners sign." The report has seven sections, each figure links to its source, and nothing posts to QuickBooks without approval. [V] — [Komod](https://komod.ai/)
- Sentus Ledger: AI PM platform with a dual trust ledger, real-time owner NOI statements and period-lock close. Pricing from $1,500/month base including 100 doors, plus $10/door, plus $1,000 activation. [V] — [Sentus](https://sentus.ai/systems/ledger/)
- PMPortal.AI: AI-first PMS with trust 3-way reconciliation and 10 server-side reports (Owner Statement, Trust Recon, Tax Packet). [V] — [PMPortal.AI](https://pmportal.ai/)
- Short-term rentals: VRTrust (automatic 3-way reconciliation, custom owner statements, MCP/API) [V] — [VRTrust](https://www.vrplatform.app/). Clearing customer Capehost says "Clearing saves me around 50 hours each month" [V customer story, 2025-07] — [Clearing](https://www.getclearing.co/customer-stories/capehost-short-term-rental-business-saving-50-hours-monthly/). Accountable (YC S22) says "accurate owner statements, and books that close 90% faster" [V] — [YC proptech list](https://www.ycombinator.com/companies/industry/proptech)
- Owner-side (not third-party PM): Ledgre (free AI bookkeeping, Schedule E, rent roll) [V] — [Ledgre](https://ledgre.ai/); Sofia [V] — [Sofia](https://hiresofia.ai/)
- An AI-native PM company (PARES, YC) claims to run "accounting, payroll, and owner reporting" in-house. [V] — [YC proptech list](https://www.ycombinator.com/companies/industry/proptech)

### Inferences
- Per-business pricing (Booke $129, Digits $65–250) is designed for one company's books. A PM trust ledger with 200 owners is one PM-software instance, not 200 QBO files. Horizontal tools therefore mostly fit the management company's own operating books, not the owner statements.
- The open niche is an AI layer that sits on the PM system of record and turns a period's ledger into a reviewed per-owner package. Specifically: reconciliation exceptions explained, fee and reserve checks, a tailored layout, and variance commentary. Pieces exist (Tieout = tie-out check, Rex = packet assembly with AI memo, Proply/IronLedger = AP), but no single product combines them for third-party residential.
- Docyt is a poor fit for residential PM at $299/property/month. It is built for hotels, where a "property" is a business with its own P&L.

### Gaps
- No public pricing found for Truewind (only third-party reports), Numeric, Basis, IronLedger, Proply, Tieout or Komod.
- No current Docyt page describing a residential or third-party property-management offering was found. The prompt's reference to one could not be confirmed for 2026.

## 5. Outsourced PM accounting firms (US and offshore) that produce owner reports: price per door or per property

### Takeaway
PM-specialized outsourced accounting runs about $9–$25 per door per month, falling with scale. Offshore and hourly shops charge $15–$34/hour with $75–$300 monthly minimums. Typical deliverables are owner statements by the ~5th business day and trust reconciliation prepared by about the 10th for the broker's sign-off. Most published figures are from vendors marketing their own service, so treat ranges as indicative.

### Cited Findings
- Market ranges: $14–$25/door at 50–100 doors ($1,200–$2,500/month). $10–$18/door at 100–200 doors. $9–$14/door at 200–500 doors. An in-house PM bookkeeper costs $65K–$90K fully loaded, which is $36–$50/door/month at 150 doors. [V, Numetix, 2025-07] — [Numetix cost guide](https://www.numetix.ai/resources/property-management-accounting-cost-what-you-should-expect-to-pay)
- $9–$25/door/month in 2026: $300–$700/month under 25 units, $600–$1,400 at 25–75 units, $1,200–$2,500 at 75–150 units. "Owner statements and trust reconciliation are often extra" below that range. Owner count drives cost (20 doors for 12 owners = 12 statements). [V, SF Business Solutions, 2026-10] — [SF Business Solutions](https://sfbusinesssolutions.com/guides/property-management-bookkeeping-cost)
- A 220-door portfolio costs $2,500–$4,500/month outsourced ($30K–$54K/yr) vs $72K–$95K in-house. Adding 50 doors adds about $500–$1,000/month. [V, Numetix] — [Numetix comparison](https://www.numetix.ai/resources/outsourced-property-management-accounting-in-house-vs-partner-comparison)
- Numetix's own flat plans are $499 / $999 / $2,499 per month, which it says works out to roughly $1.66 / $1.00 / $0.83 per door at 300 / 1,000 / 3,000 doors. [V, 2026-08] — [Numetix pricing](https://www.numetix.ai/resources/property-management-bookkeeping-cost-per-month). Note: this contradicts its own $9–$25/door market range. Scope likely differs (for example AI-assisted, or narrower).
- OJO Bookkeeping (AppFolio partner): $34/hr ongoing, $45/hr cleanup, $300 monthly minimum, 50+ units. Covers trust recs, owner statements, AP. [V] — [OJO](https://ojobookkeeping.com/appfolio-bookkeeping/)
- Maxim Liberty: $15/hr with a $75/month floor. Works inside AppFolio, Buildium, Yardi, Propertyware, Stessa or Rentvine and prepares owner statement packages per property. [V] — [Maxim Liberty](https://bookkeeping-services.com/property-management-bookkeeping/)
- OutXource: $15/hr ($20 for catch-up), $250 setup, $300/month minimum. Covers bank recs, management fee pull and owner draws. [V] — [OutXource pricing](https://us.outxource.com/pricing/)
- LedgerBPO: a named accountant works inside the client's AppFolio, Buildium or Yardi. Owner statements and distributions by the 5th business day. Trust three-way reconciliation is "prepared for broker sign-off by the 10th." Pricing is a custom flat fee by doors, owners and bank accounts. [V] — [LedgerBPO](https://ledgerbpo.com/services/property-management-accounting/)
- Property Management Back Office claims a close of 2–3 days vs 5–7 and "50–60% on accounting costs vs. local staff." [V, 2026-02] — [PMBO](https://www.propertymanagementbackoffice.com/blog/property-management-month-end-close)
- REA: "30–50% less than hiring in-house." [V] — [REA](https://rea.co/property-management/)

### Inferences
- At a $100/door/month management fee, outsourced accounting at $9–$25/door is 9–25% of revenue. That is the line an AI product would compete against or augment.
- Offshore $15/hr labor sets a low price ceiling for "AI does the same work" pitches. The AI value case is more credible on speed (statements by day 2–3) and accuracy/compliance than on cost alone.

### Gaps
- No independent survey (NARPM or other) of outsourced PM accounting prices was found. All ranges come from firms selling the service.

## 6. What blocks full automation

### Takeaway
Seven blockers recur. (1) State trust-accounting law requires a monthly three-way reconciliation, signed or owned by the licensed broker/PM, so a human sign-off is legally required. (2) Reconciliation exceptions such as timing, mis-dated deposits, inconsistent bank feeds and multi-account cash. (3) Garbage-in: late or miscoded bills, duplicate fees, prepaid misapplication. (4) Gates before the draw: reserves, pending payables, never letting a ledger go negative. (5) Owner-specific formats and variance thresholds written into management agreements or required by agencies and lenders. (6) Commentary that needs operational context the ledger doesn't hold. (7) Data split across the PM system, a separate GL (QBO), banks, investor systems and spreadsheets, plus plan-gated APIs.

### Cited Findings
**Trust-accounting law (human sign-off and monthly cadence)** [I, regulators]
- Oregon OAR 863-025-0028: reconcile each clients' trust account within 30 days of the bank statement date. The single document must contain three components that match: adjusted bank balance, check register/journal, and the sum of all positive owner ledgers. The property manager must "sign and date the reconciliation document, attesting to the accuracy and completeness." — [Oregon rule](https://oregon.public.law/rules/oar_863-025-0028); [Oregon CTA brochure](https://www.oregon.gov/rea/brokerage/cta/Documents/CTA-Brochure.pdf)
- Nevada NAC 645.655: property management trust bank statements must be reconciled within 30 days after receipt. Only positive balances may be summed. A negative ledger "could show a conversion of trust funds." The guide also says "The broker should personally audit the trust accounts monthly." — [Nevada RED guide](https://red.nv.gov/uploadedFiles/rednvgov/Content/Publications/References/Trust-Fund-Accounting-and-Record-Keeping-for-Nevada-Brokers.pdf)
- Arizona statute: "On a monthly basis the broker must complete a three-way reconciliation … and provide an explanation for any variation." Colorado Rule 5.14.C requires a monthly three-way reconciliation report and states "No ledger may ever be allowed to have a negative cash balance." California Reg. 2831.2 requires a monthly reconciliation. Florida 61J2-14.012 also requires a monthly reconciliation. — [American Real Estate Journal, 2026-10-07, quoting rule text](https://americanrealestatejournal.com/guides/property-management-trust-accounting-rules)
- California DRE: a trust fund shortage violates Reg. 2832.1, an overage may be commingling, and "Many real estate licenses have been revoked after a DRE audit disclosed a trust account shortage." — [DRE RE13](https://dre.ca.gov/files/pdf/re13.pdf)
- Nebraska: "The broker is ultimately responsible" even when delegating trust records. — [NREC Trust Account Manual 2021, OLD](https://nrec.nebraska.gov/sites/default/files/doc/Legal/Trust%20Account/TAmanual2021.pdf)
- A blog claims New York requires reconciliation within 15 days. [Unverified; bookkeeping firm blog] — [Steph's Books](https://stephsbooks.com/blog/property-management-accounting-guide)

**Reconciliation exceptions and data quality**
- The most common cause of an out-of-balance reconciliation is a deposit dated at month-end with itemized payments dated the 1st of the next month. Bank adjustments also break the adjusted cash balance. [V, Rentvine help] — [Rentvine reconciliation](https://help.rentvine.com/en/articles/16574862-how-to-complete-a-bank-reconciliation)
- VRTrust's checklist: "Owner statements should never be finalized before bank reconciliation is complete." "If the Trust Balance Reconciliation does not tie, do not proceed to statements." [V, 2026-05] — [VRP help](https://support.vrplatform.app/en/articles/13355663-month-end-checklist-vrtrust)
- The trust account can tie in aggregate while one property is short. Per-property coverage needs a separate check. [V] — [Tieout](https://gotieout.com/index.html)
- A 200+ door PM may have 10–30 bank accounts (operating, trust, security deposit, sometimes per-owner), each reconciled separately. Unmatched items past day 2 are "the single biggest cause" of a long close. [V, Numetix, 2026-02] — [Numetix month-end](https://www.numetix.ai/resources/month-end-close-property-management)
- "5¢ discrepancy in bank account can take hours to resolve." [I, Capterra, OLD ~2019] — [Capterra p.13](https://www.capterra.com/p/92228/AppFolio-Property-Manager/reviews/?page=13)
- Management fee errors: "my PM fee is not correct, so you can not just trust the system … I audit every couple of months … and have to make manual entries." [I, Capterra, older] — [Capterra p.57](https://www.capterra.com/p/92228/AppFolio-Property-Manager/reviews/?page=57)

**Owner-specific formats, thresholds and commentary**
- "Explanation thresholds come from the management agreement, owner policy, lender or program—not a universal ±5%–10% and dollar rule." Accrual completeness must be checked before explaining a variance. "A variance caused by a coding error needs correction, not an operating story." [I, IREM ARM study guide] — [OpenExamPrep](https://open-exam-prep.com/study-guides/irem-arm/budgeting-valuation-analysis/budget-variance-analysis)
- An owner-side advisor recommends writing the variance threshold into the management agreement (example: the greater of $1,000 or 5% of the monthly line). "'Repairs and maintenance over budget $6,200' is not commentary." Real commentary names the cause (for example two rooftop compressor failures) and the plan. [I, 2026-08] — [Keilty](https://www.keilty.com/post/what-should-be-in-monthly-property-management-report-apartment-building)
- Agency example: the PA Housing Finance Agency requires its own prescribed budget format. Any ±10% line variance needs a written explanation, or the budget "will be returned." Quarterly operating reports are also due in PHFA format. [I, regulator manual, 2025] — [PHFA manual](https://www.phfa.org/forms/housing_management/financial_management/financial-reporting-manual-2025-revised-10-2025.pdf)
- Institutional convention: variance commentary for every line over the lesser of 10% or $25K, classified as Timing / Permanent / One-Time with a forward-look. [I, but a public GitHub "skills" pack, not an authoritative standard] — [cre-agent-skills reporting standards](https://github.com/ahacker-1/cre-agent-skills/blob/main/knowledge/asset-management-reporting-standards.md)
- GL categories and occupancy definitions "frequently drift from one property to the next until someone forces consistency." [I-ish, PM company blog, 2026-08] — [Milwaukeepm](https://milwaukeepm.com/blog/property-management-reporting/)

**Data spread and system limits**
- NARPM's benchmark study pulled data from four PM software vendors. "By far the largest challenge was reproducing the same set of data from four different property management software vendors … each vendor's reporting capabilities varied widely." Each participant spent 90–120 minutes on the phone translating their books line by line. [I, NARPM, study period Oct 2016–Sep 2017, OLD] — [NARPM Financial Benchmarks Guide](https://www.narpm.org/indexed/doc4-financialbenchmarksguide-pdf/)
- Many mid-size PMs run QuickBooks as the master GL alongside Yardi or AppFolio, which creates a two-system close. [V-competitor] — [US Tech Automations](https://ustechautomations.com/resources/blog/automate-owner-reporting-yardi-quickbooks-appfolio-2026). PM→QBO integrations "push summary journal entries … not line-item detail." [I-ish] — [Steph's Books](https://stephsbooks.com/blog/property-management-accounting-guide)
- AppFolio API depends on plan. There's no database access. Rate limits are undocumented. The email-export workaround has "no official webhook." [I, integrator] — [Rex Automaton Power BI](https://rexautomaton.com/blog/appfolio-to-power-bi-integration-automation)
- Commercial: CAM and recovery accruals depend on lease terms that must be "abstracted once into a form the accruals can read, instead of re-derived from PDFs every month." [I-ish, consultancy, 2026-08] — [SF AI Labs](https://sfailabs.com/guides/anatomy-month-end-close-at-property-management-firm)
- Tier gating: Buildium Reporting Automation is Growth/Premium only [V] — [Buildium](https://www.buildium.com/blog/how-to-set-up-automated-monthly-reports-for-owners/). Yardi agents need Voyager 8 plus P2P [V] — [Yardi Virtuoso](https://www.yardi.com/virtuoso/). AppFolio deep analysis is Plus/Max beta [V] — [AppFolio](https://www.appfolio.com/blog/product-update-2026-q2)

### Inferences
- Full automation of the owner report is blocked less by technology than by accountability. The law puts a named licensee's signature on the reconciliation, and owners hold the PM responsible for the draw amount. Realistic automation today is "agent prepares, human approves." Every credible vendor (Yardi, AppFolio, Rentvine Auto Publish off, Tieout, Komod, LedgerBPO) is designed around that.
- Commentary is the least automated piece and the one that needs data outside the ledger: work orders, leasing events, vendor quotes, owner history. A PM-native agent with access to maintenance and leasing records has a structural advantage over a pure accounting tool.

### Gaps
- No data found on how often state audits cite PM firms specifically for reconciliation failures (frequency or fines).
- No primary source found for the New York 15-day reconciliation claim.

## 7. Case studies and data on hours per property per month for reporting, and what automation saved

### Takeaway
Hard, independent time-per-property data barely exists. Most numbers are vendor claims or come from content-marketing pages. Some cite surveys that could not be verified and look fabricated (see flags below). The more credible signals: AppFolio says beta customers save 17 hrs/month on bill entry, close and budgeting. A named Buildium customer cut quarterly HOA reconciliation from 2.5–3 days to about half a day. Yardi says 20+ → under 5 hours per property for reporting and reconciliation. Practitioner targets for a well-run close are 5–10 business days, with statements by the 5th–10th.

### Cited Findings
**Vendor-attributed outcomes (named or official)**
- AppFolio Accounting Performer: beta customers average 17 hours/month saved [V, 2026-09] — [GlobeNewswire](https://www.globenewswire.com/news-release/2026/09/29/3371181/36405/en/appfolio-introduces-the-new-realm-x-built-in-the-platform-that-already-knows-your-business.html). 15 hrs/month on bill entry alone; "automates 5 of 8 standard month-end close steps" [V] — [AppFolio](https://www.appfolio.com/property-manager/accounting-reporting)
- Yardi Virtuoso agents: "Financial reporting and reconciliation workflows reduced from 20+ hours to under five hours per property" [V, 2025-09] — [Yardi](https://www.yardi.com/news/press-releases/yardi-launches-virtuoso-ai-agents-to-deploy-ai-powered-workflows/). KETTLER had an 86% decrease in invoice processing time and 48 hours of human processing eliminated with Smart AP [V, 2026-06] — [Yardi](https://www.yardi.com/news/press-releases/yardi-delivers-ai-agents-for-every-multifamily-role-and-workflow/)
- Buildium customer Property Management by Design (Iowa, now 1,350+ doors and 25 associations): quarterly HOA reconciliation went from 2.5–3 days to about half a day (80%+ cut), with a 96% auto-match rate. "The board packet still comes together the same way." [V customer story, 2026-09] — [Buildium](https://www.buildium.com/customer-stories/property-management-by-design/)
- Entrata: for a 50,000-unit portfolio, automated invoice processing returns 3,000+ AP hours a year (about $90K). [V, 2026-06] — [Entrata](https://www.entrata.com/blog/how-invoice-processing-moves-from-arrival-to-gl-without-a-touch)
- Clearing (STR): 50+ hours/month saved, now 15 minutes/day on financial tasks. [V customer story, 2025-07] — [Clearing](https://www.getclearing.co/customer-stories/capehost-short-term-rental-business-saving-50-hours-monthly/)
- Enclave Property Management built 57 Realm-X Flows that completed 25,000+ workflows in 12 months (not accounting-specific). [V via analyst] — [AI Consulting Network](https://www.theaiconsultingnetwork.com/blog/appfolio-realm-x-ai-completion-rates-property-management-cre-2026)
- Adjacent, non-PM: an 80-entity acquirer previously spent 4–8 hrs per branch on month-end close. A Claude-assisted Apps Script automation saves 3–7 hrs per branch per month (≈6,000 hrs/yr, 3 FTEs), and accountants shifted "from manual preparers to reviewers." [V, consultancy case study, 2026-04] — [Eliassen](https://www.eliassen.com/case-studies/ai-driven-month-end-close-process-transformation)

**Benchmarks and estimates (weaker sourcing)**
- "Staff is spending 4–8 hours per property per month building [owner reports] manually" if the system can't generate them. "At 50 properties, that's a full-time employee." [Unsourced, bookkeeping firm blog, 2026-03] — [Steph's Books](https://stephsbooks.com/blog/property-management-accounting-guide)
- Without automation, roughly 1 bookkeeper per 100–150 doors. With automation, 250–350 doors. Owner statement prep 15–25 hrs/month manual vs 3–4 automated. Numetix says this ratio is "consistent with … NARPM's Financial Benchmarks Guide," but the guide's public text does not visibly state such a ratio. [V, unverified attribution] — [Numetix scaling](https://www.numetix.ai/resources/property-management-automation-scaling-500-doors)
- A well-run close takes 2–3 business days, vs 5–7+ for chaotic ones [V, PMBO] — [PMBO](https://www.propertymanagementbackoffice.com/blog/property-management-month-end-close). Or 8–10 business days for a 300–1,500 unit AppFolio shop [I-ish, Analytix] — [Analytix](https://www.analytix.com/blog/appfolio-bookkeeping-specialist-guide). Or 5–10 business days for small commercial firms [I-ish] — [SF AI Labs](https://sfailabs.com/guides/anatomy-month-end-close-at-property-management-firm). These ranges conflict with one another.
- A clean, pre-matched AppFolio bank reconciliation takes 15–30 minutes per account. [I-ish, outsourced firm, 2026-07] — [REA](https://rea.co/appfolio-bank-reconciliation-step-walkthrough-property-managers/)
- NARPM spending benchmark: well-run firms spend 12–16% of gross revenue on accounting and admin overhead. [V, Numetix citing NARPM; not verified in the NARPM PDF] — [Numetix NARPM](https://www.numetix.ai/resources/narpm-financial-standards-property-management-accounting)

**Flagged as unreliable (do not use without verification)**
- US Tech Automations articles cite "NARPM's 2025 operations survey" (28–40 hrs/month reconciliation at 200–500 doors; 6.3% transaction error rate), "NAA's operational efficiency survey" (34 hrs/month at 200+ doors), "IREM data … reduces compliance violations by 72%," and "AppFolio's 2025 workflow analysis" (18–24 hrs/month at 200+ units). No such NARPM, NAA, IREM or AppFolio publications were found, and the precision and style suggest generated content. Its "22 hours → 3 hours" 350-unit case is unnamed. [V, unverified] — [USTA reconciliation](https://ustechautomations.com/resources/blog/property-management-accounting-reconciliation-automation); [USTA how-to](https://ustechautomations.com/resources/blog/property-management-accounting-automation-how-to-2026); [USTA owner reporting](https://ustechautomations.com/resources/blog/automate-owner-reporting-yardi-quickbooks-appfolio-2026)
- Enterprise DNA: "150 properties … 37 hours to under 10 hours." The named example is Australian (PropertyMe/Xero), not US. [V] — [Enterprise DNA](https://enterprisedna.co/resources/blog/real-estate-automate-monthly-reconciliation-reports/)

### Inferences
- A defensible planning number: assembling the standard statement on modern PM software takes minutes per owner. The variable cost is reconciliation exceptions plus review, roughly hours per bank account per month. For owners who require custom packages or commentary, there is an extra block of roughly hours per property per month. Vendor numbers (17 hrs/month per company for AppFolio; 20+ → under 5 per property for Yardi) bracket the range for small vs institutional shops.
- The best evidence for a buyer will be a controlled pilot measuring "verification debt" (review hours after the AI runs), not published claims.

### Gaps
- No independent (non-vendor) time study of hours per property or per owner for owner reporting at US third-party residential PMs was found.
- No NARPM survey data on accounting hours or doors-per-accountant from 2024–2026 was located. The public NARPM Financial Benchmarks Guide uses 2016–2017 data.
- Reddit searches through Exa did not surface usable r/PropertyManagement or r/Accounting threads on this topic. Practitioner sentiment above comes from Capterra and G2 reviews instead.
