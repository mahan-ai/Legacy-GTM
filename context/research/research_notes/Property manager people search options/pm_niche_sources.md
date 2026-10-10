# Niche (non-LinkedIn) sources of named people at small US residential PM companies

Research date: 2026-10-08. Scope: US residential long-term-rental PM firms (11–50 staff mostly). Levels: L4 owner/broker, L3 head of ops/leasing, L2 property/leasing manager, L1 leasing agent.
Method: Exa web research plus hands-on tests against free public files. The tests were read-only pulls of the Texas TREC open-data API and the California DRE daily file. They were matched to our own ICP accounts in `context/research/data/tam-*.csv` (3,283 unique `icp` / `owner_operator` domains). I also probed 40 Texas account homepages. Scratch outputs are in the session scratchpad and were not committed.

Where our ICP accounts sit (local TAM files, 3,283 domains; Nairon analysis of `context/research/data/tam-*.csv`): CA 16.4%, TX 13.2%, FL 7.9%, IL 6.9%, state blank 6.6%, NY 4.1%, WA 4.0%, GA 3.9%, NC 3.5%, CO 3.4%, TN 2.8%, NV 2.6%, PA 2.3%, OH 1.9%. AZ is under 1% of our ICP accounts. It matters less than the brief assumed.

---

## Q1. State real-estate license databases: who must be licensed (incl. leasing agents), and which states give bulk data with firm links and contact fields

### Takeaway
Nearly every big rental state treats third-party leasing and rent collection as brokerage. So every PM firm has a named, licensed broker on file with the state, usually the owner (L4). Licensed leasing staff (L1/L2) show up mainly at single-family/scattered-site firms. On-site apartment leasing staff are usually exempt (TX, FL, NV, OH and UT all carve them out).

Free bulk files that link each person to their firm exist for TX, CA, FL, NY, AZ, OR and OH, and partly for CO and NV. None of the free files carries emails. Texas removed all phone, email and address fields in 2023. Georgia sells a $200 monthly file that does include licensee email. Washington law bars handing out licensee lists for commercial use.

Measured on our accounts: a matched TX or CA firm yields 1 broker or officer (L4) plus a median of 1 licensed salesperson. The mean is 2.7 salespersons in TX and 5.7 in CA, and about 40% of matched firms have zero. Each person comes with a name but no title and no email.

### Cited Findings
**Who must be licensed**
- Most states require a broker license for property management. Exceptions: Idaho, Kansas (residential), Maine, Maryland, Massachusetts and Vermont need none for PM. Montana, Oregon, South Carolina, South Dakota and DC have separate PM licenses — [APM state table](https://allpropertymanagement.com/resources/property-management-laws/); [50StateBrokerage](https://50statebrokerage.com/blog/property-management-license-requirements). The second source names CA, FL, TX, GA, NC, AZ, CO, WA, IL, NY, NJ, VA and NV as the large rental markets that require a broker license.
- **Texas.** A license is required if the manager "shows or leases the property for the owner for which the manager gets paid". It is also required for "any person who controls the acceptance or deposit of rent from a resident of a single-family residential real property unit" — [TREC FAQ](https://www.trec.texas.gov/do-i-need-license-act-site-manager-apartment-complex).
  - On-site apartment managers are exempt. TREC: "No, but this exemption only applies to apartments; managers of condominiums or town homes need to be licensed… 'on-site'… means that you have an office at the apartment complex" — [TREC FAQ](https://www.trec.texas.gov/q-i-have-property-management-company-and-engage-leasing-activity-may-i-have-some-my-unlicensed).
  - TRELA §1101.005(7)–(8) exempts on-site apartment managers and an owner's own employees — [TREC article](https://www.trec.texas.gov/article/can-you-use-unlicensed-individuals-help-your-texas-real-estate-transactions-it-depends).
- **Florida.** §475.011(4) exempts "Any salaried employee of an owner, or of a registered broker for an owner, of an apartment community who works in an onsite rental office of the apartment community in a leasing capacity". Other leasing for others falls under Ch. 475 — [Fla. Stat. 475.011 (2026)](https://www.flsenate.gov/Laws/Statutes/2026/475.011).
- **Illinois** has a separate leasing license. As of April 2026 there were 2,652 active "Licensed Real Estate Residential Leasing Agent" licenses and 113 "Residential Leasing Agent Permit" holders, alongside 13,469 managing brokers and 22,744 brokers — [IDFPR Active License Report Apr 2026](https://idfpr.illinois.gov/content/dam/soi/en/web/idfpr/licenselookup/alr/fy26/2026-04-01-active-license-report.pdf). The IL open-data counts differ (they count by description: 53,160 active brokers, 20,465 active managing brokers) — [data.illinois.gov pzzh-kp68](https://data.illinois.gov/resource/pzzh-kp68.json).
- **Ohio.** Unlicensed staff paid "primarily on a salaried or hourly basis" under a broker's supervision may show units, hand out and receive applications and leases, and collect rent payable to the owner or brokerage. W-2 employees of the owner are exempt too — [Ohio REPL PM guide](https://dam.assets.ohio.gov/image/upload/com.ohio.gov/documents/REPL_PropertyManagement.pdf).
- **Utah** (2023 legislative report): salaried support staff of a licensed PM company need no license; negotiating leases needs a sales-agent license. Nevada needs no license or permit for on-site managers of a single property. Nevada does require a PM permit (24-hour course plus exam) for anyone else doing PM. South Carolina has "property manager" and "property manager-in-charge" licenses — [Utah OPLR report](https://commerce.stage.utah.gov/wp-content/uploads/2024/01/OPLR-Legislative-Inquiry-Report-Property-Management-Licensure-PDF-for-Publication-1-4-2024-1-1.pdf).
- **Arkansas** created a "property management broker" and "property management associate" license (Act 392, 2025) — [AR Act 392](https://webftp.blr.arkansas.gov/Home/FTPDocument?path=ACTS%2F2025R%2FPublic%2FSearchable%2FACT392.pdf). South Dakota defines a "residential rental agent" who must be associated with a broker or property manager — [SD license law](https://dlr.sd.gov/realestate/publications/license%5Flaw%5Fbook.pdf).

**Bulk data by state (access, fields, freshness, terms)**
- **TX (TREC).** Free "High Value Data Sets": trecfile.zip plus a Socrata API at data.texas.gov (dataset s7ft-44qi).
  - Fields: license type, number, full name, status, dates, designated-supervisor flag, county, and the related license (sponsor broker for individuals; officer/designated broker for companies) — [TREC instructions](https://www.trec.texas.gov/public/trec-public-information-files-instructions); [data.texas.gov](https://data.texas.gov/dataset/Broker-and-Sales-Agent-License-Holder-Information/s7ft-44qi).
  - Phone, email and all addresses are "Withheld due to SB510" — [TREC instructions](https://www.trec.texas.gov/public/trec-public-information-files-instructions). SB 510 (88th Leg., effective 2023-09-01) makes a licensee's home address, phone and email confidential. It does not cover name, license number or status — [SB510 bill analysis](https://capitol.texas.gov/tlodocs/88R/analysis/html/SB00510H.htm); [fiscal note](https://capitol.texas.gov/tlodocs/88R/fiscalnotes/html/SB00510S.htm); [Gov't Code 552.11765](https://texas.public.law/statutes/tex.%5Fgov't%5Fcode%5Fsection%5F552.11765).
  - The API rows we pulled were stamped `updated` 2026-10-07. All-status counts: 19,220 Broker Company, 42,681 Broker Individual, 263,929 Sales Agent rows; 188,401 rows are "Active" — [data.texas.gov API](https://data.texas.gov/resource/s7ft-44qi.json) (Nairon query 2026-10-08).
- **TX: our account match** (Nairon analysis on [data.texas.gov](https://data.texas.gov/resource/s7ft-44qi.json)).
  - 404 active broker companies have "PROPERTY MANAGEMENT" in their name. Only 160 of them sponsor any active sales agent: 470 agents in total.
  - We matched 436 TX ICP accounts by distinctive company-name tokens. 137 (31%) matched an active TREC broker company; 90 matched exactly one.
  - Across those 90: median 1 sponsored active sales agent, mean 2.74, 44% have zero, 28% have 3 or more. Every company row also names its designated broker.
- **CA (DRE).** Free "Licensee List ZIP (Updated Daily)" (CurrList.csv). Separate files: Broker Associate List (daily) and New Licensees (weekly) — [DRE data files](https://dre.ca.gov/Licensees/ExamineeLicenseeListDataFiles.html).
  - Fields: name, license number, type (Salesperson / Broker / Officer / Corporation), status, dates, and related license. For a salesperson the related license is the responsible broker; for an officer it is the corporation; for a corporation it is the designated officer. The file also carries a mailing address and county. No phone or email — [RE 776 layout](https://www.dre.ca.gov/files/pdf/forms/re776.pdf).
  - The only use restriction we found is on the examinee list, under Civil Code 1798.61(b) — [DRE data files](https://dre.ca.gov/Licensees/ExamineeLicenseeListDataFiles.html).
  - The file we pulled is dated 2026-10-07: 427,965 rows (288,936 Salesperson; 90,700 Broker; 24,168 Officer; 24,161 Corporation); 23,658 licensed corporations. Licensed salespersons are tied to a Corporation 187,603 times and to an individual Broker 21,802 times. The file has no DBA field and no LLC license type.
- **CA: our account match** (Nairon analysis of [CurrList.zip](https://secure.dre.ca.gov/datafile/CurrList.zip)). Of 539 CA ICP accounts, 192 (36%) matched exactly one licensed corporation; 116 matched more than one. Across the 192: median 1 licensed salesperson, mean 5.73, 37% have zero, 31% have 3 or more. Each corporation also names its designated officer.
- **FL (DBPR).** Free CSV downloads refreshed weekly. Real-estate fields include licensee name, DBA, rank, mailing address, county, license number, status, dates, "Employer's Name" and "Employer's License Number". No email or phone — [DBPR RE public records](https://www2.myfloridalicense.com/real-estate-commission/public-records/); [DBPR readme](https://www2.myfloridalicense.com/sto/documents/readme.pdf). The files are released under Ch. 119 (public records) "through free download" — [DBPR disclaimer](https://www2.myfloridalicense.com/public-records-read-medisclaimer/). A community tool reports 14 regional CSVs of about 185 MB in total — [github dbpr_fl](https://github.com/jeremeybingham/dbpr_fl).
- **NY (DOS).** "Active Real Estate Salespersons and Brokers" on Socrata (yg7h-zjbf). Every individual row carries the business name and business address of the firm they work for — [data.ny.gov](https://data.ny.gov/Economic-Development/Active-Real-Estate-Salespersons-and-Brokers/yg7h-zjbf); [catalog.data.gov](https://catalog.data.gov/dataset/active-real-estate-salespersons-and-brokers).
  - Counts: 76,809 salespersons, 15,994 associate brokers, 9,083 individual brokers, 7,339 corporate brokers, 8,187 LLC brokers, 25,689 principal offices — [data.ny.gov API](https://data.ny.gov/resource/yg7h-zjbf.json) (Nairon query).
  - Freshness: data.gov's catalog says "Dataset Last Updated: July 21, 2026", so the data may be about 2.5 months stale — [catalog.data.gov](https://catalog.data.gov/dataset/active-real-estate-salespersons-and-brokers).
- **AZ (ADRE).** Free on-demand CSV lists: "Individual Licenses", "Entity Licenses" — [ADRE Download Lists](https://services.azre.gov/PdbWeb/List/ViewLists). Entity pages show legal and DBA name, phone, addresses, the designated broker and branch managers. Individual pages show current employer, designated broker and full employment history — [ADRE entity example](https://services.azre.gov/PdbWeb/EntityLicense/ViewEntityLicense/39498); [ADRE individual example](https://services.azre.gov/PdbWeb/IndividualLicense/ViewIndividualLicense/276076). The list endpoints sat behind a Cloudflare challenge when we probed them by script (Nairon test 2026-10-08), so we did not verify the CSV columns.
- **AZ commercial-purpose statute.** A.R.S. 39-121.03 defines commercial purpose to include "the obtaining of names and addresses from public records for the purpose of solicitation". It requires a statement of commercial purpose. Using a record for an undeclared commercial purpose makes the user liable for treble damages — [A.R.S. 39-121.03](https://www.azleg.gov/ars/39/00121-03.htm).
- **CO (DRE).** Free rosters: Active Associate Brokers, Responsible Brokers, Individual Proprietors and Real Estate Companies, "No Fee Required" — [CO DRE rosters](https://apps2.colorado.gov/dre/licensing/Lookup/GenerateRoster.aspx).
  - The open dataset (4zse-6bnw) has name, entity name, city/state/zip, license type, number, dates and status. It has no employing-firm field for individuals, so it cannot link an associate broker to their firm. Rows were updated 2026-10-07 — [data.colorado.gov](https://data.colorado.gov/Regulations/Licensed-Real-Estate-Professionals-in-Colorado/4zse-6bnw) (Nairon API check).
  - The DORA lookup says it "is not designed for web crawling… If you need a mass list… use the Colorado Information Marketplace" — [DORA lookup](https://apps2.colorado.gov/dora/licensing/Lookup/LicenseLookup.aspx).
- **OH.** The old eLicense system retired 2025-10-16. The Division now posts "a daily license database file… at 9 a.m.", and "Broker affiliations are now visible in the new Lookup" — [Ohio notice](https://com.ohio.gov/divisions-and-programs/real-estate-and-professional-licensing/salespersons-and-brokers/guides-and-resources/notice-license-lookup). We did not verify whether the daily file's columns include brokerage affiliation.
- **NV (NRED).** "updates lists of active licensees, registrants, and certificate and permit holders… on a monthly basis" as Excel files (Brokers, Broker-Salespersons and more) — [NRED Active Licensee Lists](https://red.nv.gov/Content/Administration/Active_Licensee_Lists/). The lookup's license types include PM and CAM — [NRED lookup](https://red.prod.secure.nv.gov/Lookup/LicenseLookup.aspx). The page blocked our scripted fetch, so we did not verify the full file list or fields.
- **GA (GREC).** "Current Month's Active AND Inactive Real Estate Licensees File by Download ONLY — $200.00", tab-delimited, paid by mail with a check.
  - Fields include "Licensee E-mail Address", "Company Licensee Associated With", "Licensee Role With Company", the qualifying broker license number and the company address — [GREC order form (updated 4/24/2023)](https://grec.state.ga.us/wp-content/uploads/pdfs/RealEstate/GRECDatabaseOrderForm.pdf).
  - Stale-flag: the form is dated 2023. We did not confirm it is still offered in 2026.
- **WA (DOL).** No free bulk file. Custom data costs "$60 per hour" — [WA DOL data requests](https://dol.wa.gov/about/data-services-requests/business-and-profession-data-requests).
  - RCW 42.56.070(8): agencies "shall not… give, sell or provide access to lists of individuals requested for commercial purposes". The one exception is "professional associations or educational organizations recognized by their professional licensing or examination board" — [RCW 42.56](https://apps.leg.wa.gov/rcw/default.aspx?cite=42.56&full=true).
  - The WA Attorney General holds that the prohibition covers electronic records that can be sorted into lists of names — [AGO opinion](https://www.atg.wa.gov/ago-opinions/listings-taxable-property-lists-names-individuals-requested-commercial-purpose).
- **IL (IDFPR).** The open-data "Professional Licensing" dataset has name, license type and description, status, city, county and dates. It has no sponsoring-broker field, so leasing agents cannot be tied to a firm from it — [data.illinois.gov](https://data.illinois.gov/resource/pzzh-kp68.json) (Nairon API check).
- **NC (NCREC).** Online search for brokers and firms only. We found no bulk download — [NCREC licensees](https://www.ncrec.gov/Licensing/Licensees).
- **TN.** The statute lets the commission "publish a directory of all brokers and affiliate brokers" — [TCA 62-13-317](https://law.justia.com/codes/tennessee/title-62/chapter-13/part-3/section-62-13-317/). Active licenses as of 2025-03-31: 32,834 affiliate brokers, 7,814 brokers, 4,944 firms — [TN TREC newsletter Spring 2025](https://www.tn.gov/content/dam/tn/commerce/documents/regboards/trec/newsletters/Spring-2025.pdf). We found no free bulk file.
- **Commercial resellers** append contacts to license records:
  - CompCurve covers 62 jurisdictions, refreshes monthly and adds "matched email and phone from our people graph". It says about 75% of records file-wide "carry an email or phone". Its sample rows show personal (gmail) and big-brokerage emails. Pricing is by quote only, with a project minimum — [CompCurve GA](https://compcurve.com/coverage/georgia/); [CompCurve pricing](https://compcurve.com/pricing).
  - An Apify actor mirrors the CA DRE register daily and sells it per record — [Apify ca-dre](https://apify.com/j0401/ca-dre/api/openapi).

### Inferences
- **License DBs are strongest at L4 and as an "is this a real PM firm" anchor.** Every licensed PM firm names its designated or qualifying broker or officer. In 11–50-person firms that is usually the owner; sometimes it is a hired broker of record (L3).
- **L1/L2 coverage is real but thin.** It is mostly limited to single-family/scattered-site PM in states without an on-site exemption: TX single-family, FL non-apartment, IL leasing licensees, and CA/AZ/NY generally.
  - Our median of 1 licensed salesperson per matched firm, with about 40% at zero, fits two facts. Apartment-focused accounts use exempt on-site staff. Many firms keep leasing done by unlicensed hourly staff under the broker (OH and UT rules).
  - The license file never says whether a salesperson does leasing, management or home sales. Role must be inferred, or confirmed from the website or LinkedIn.
- **Emails never come from the free files.** Every license name has to go through our existing guess-and-verify email lookup (convention plus verify), which currently succeeds about 36% of the time.
  - Georgia's paid file and reseller appends do include emails, but they are licensee-supplied. Usually that means a personal address (gmail etc.), not the firm-domain work email we want for cold outreach.
- **Lawful posture varies by state:**
  - FL, CA, TX, NY, CO and OR publish free downloads with no solicitation restriction that we found (CA restricts only the examinee list).
  - AZ asks requesters to declare commercial use (treble-damages exposure if they don't). Treat AZ downloads as "declare commercial purpose" if we ever pull them. It is low priority anyway, since AZ is under 1% of our accounts.
  - WA is effectively closed to prospecting lists.
  - TX licensees' contact info is confidential by statute, but names, license numbers and the sponsor relationship are public.

### Gaps
- We did not verify column lists for the AZ CSVs (Cloudflare), the NV monthly Excel files (site blocked scripts), the OH daily file, or the GA file in its 2026 form.
- We found no bulk route for NC or TN, and no way to link firm to individual in the IL and CO open datasets. Per-record lookups may show the employing firm; not verified.
- We did not run the FL account match (DBPR files about 185 MB). It is the third-largest account state and should use the same method: employer name + DBA, then city.
- None of the sources tells us what share of a firm's licensed salespersons are leasing or PM staff versus home-sales agents.

---

## Q2. Property-manager-specific licenses, CAM licenses, and professional designations (and their directories)

### Takeaway
Standalone PM licenses exist only in a few states that matter little to our account mix: MT, OR, SC, SD and DC, plus NV's PM permit and AR's new PM broker license. Oregon's are the easiest to pull, as free rosters. Certification directories are public but name-only and skewed: IREM CPM/ARM toward larger and commercial operators, NAAEI CALP/CAM toward apartment on-site staff. They give no emails and no reliable link to a company domain. FL/GA/NV community-association-manager licenses are HOA, which is out of ICP.

### Cited Findings
- **Separate PM licenses:** Oregon, South Dakota, Montana, DC, plus two in South Carolina ("property manager" and "property manager-in-charge"). Nevada uses a PM permit on top of a broker or salesperson license. Oregon's PM license takes 60 hours of pre-licensing, a 130-question exam and a client trust account. SC property managers "must affiliate with either a property manager-in-charge or a broker-in-charge" — [Utah OPLR report](https://commerce.stage.utah.gov/wp-content/uploads/2024/01/OPLR-Legislative-Inquiry-Report-Property-Management-Licensure-PDF-for-Publication-1-4-2024-1-1.pdf).
- **Oregon** offers free downloadable rosters: "Active Businesses", "Active Individuals", "Recently Licensed Brokers - Principal Brokers and Property Managers" (all "No Fee Required"). Its lookup types include Property Manager and Registered Business Name — [OREA rosters](https://orea.elicense.micropact.com/Lookup/GenerateRoster.aspx); [OREA lookup](https://orea.elicense.micropact.com/Lookup/LicenseLookup.aspx).
- **SC LLR** regulates "brokers, associates, and property managers". Its lookup "is updated nightly" — [SC REC](https://llr.sc.gov/re/); [SC lookup](https://verify.llronline.com/LicLookup/(X(1)S(kek1qfdcqxqplxfvjm2rb4m5))/Rec/Rec.aspx?AspxAutoDetectCookieSupport=1&div=19). Property Manager-in-Charge is a designation filed per office — [SC PMIC](https://llr.sc.gov/re/propmanagerincharge.aspx).
- **Arkansas** Act 392 (2025) creates property management broker and associate licenses. The associate "shall have no supervisory authority" — [AR Act 392](https://webftp.blr.arkansas.gov/Home/FTPDocument?path=ACTS%2F2025R%2FPublic%2FSearchable%2FACT392.pdf).
- **Community-association-manager licenses** (FL CAM, GA CAM, NV CAM, VA CIC manager) cover HOA/condo management — [APM table](https://allpropertymanagement.com/resources/property-management-laws/). HOA is out of our ICP.
- **IREM directory.** Public "Member directory" with filters for CPMs, CPM candidates, ARMs, ACoMs and others. Results list name, city, state, country and membership type. "IREM members can choose to be excluded from this online membership directory." Examples: 247 members found in UT, 187 in MI — [IREM directory UT](https://www.irem.org/about-irem/directory?mapclick=1&DDL_States=UT); [IREM directory MI](https://www.irem.org/about-irem/directory?mapclick=1&DDL_States=MI).
- **NAAEI Public Credential Directory.** Lists holders of NAAEI credentials (CALP, CAM, CAPS, CAMT, etc.) "since 2018 or if earned prior to 2018… maintaining it as Active by 2018". NAAEI "does not guarantee that the listed professionals are in Active standing". Search requires the Country field — [NAAEI directory](https://pace.naahq.org/Public/CredentialedDirectory.aspx).
  - CALP requires "six months of onsite property management experience in a leasing role"; annual renewal costs $75 — [NAA CALP](https://naahq.org/naaei/credentials/calp).
  - NAAEI's separate Faculty Directory does show "Title, Employer, City, State, Phone, Email" — [NAA faculty directory](https://www.naahq.org/find-instructor).
- **NARPM designations** (RMP/MPM/CRMC) appear in the NARPM member directory, covered in Q3.

### Inferences
- **PM-specific licenses add little for our base.** Shares of our 3,283 ICP accounts: OR 0.58%, SC 0.76%, MT 0.03%, SD 0.09%, DC 0.85%; AZ is 0.67% (Nairon analysis of `context/research/data/tam-*.csv`). Oregon's free roster is the only one worth a scripted pull if we expand there.
- **NAAEI credential holders are by definition on-site apartment staff:** CALP = leasing (L1), CAM = community manager (L2), CAPS = regional (L3). This is the exact L1/L2 population the license DBs miss, because of the on-site exemptions. But the directory serves single lookups, and its result fields (employer? email?) are not confirmed. It is a verification aid, not a bulk source.
- **IREM CPM/ARM holders lean toward larger multifamily and commercial operators.** For an 11–50 firm, a hit is usually the owner or a senior manager (L3/L4). We found no email in the results and no domain link.

### Gaps
- We did not verify which fields the NAAEI Credential Directory returns (employer? city?), or how many CALP/CAM holders there are nationwide.
- We found no IREM directory terms of use page, so solicitation terms for IREM are unknown.
- We found no Montana PM license roster or download page.

---

## Q3. Association / member directories: what they list and their terms

### Takeaway
NARPM is the only directory with explicit anti-solicitation, trade-secret and legal-threat language. Exclude it from automation. IREM's public directory is name/city/designation only. Local apartment associations keep directories members-only and bar redistribution. REALTOR/MLS portals such as HAR.com publish public agent profiles with office rosters and phone numbers, and some PM-firm leasing agents appear there. We did not verify HAR's terms.

### Cited Findings
- **NARPM public directory:** "The searchable directories on NARPM.org… may not be copied, altered, or redistributed in any manner. Nor may these directories be used for commercial or solicitation purposes. Individuals or businesses found in violation… may be subject to legal action" — [NARPM find a PM](https://www.narpm.org/find/property-managers/).
- **NARPM members-only directory:** "the material contained in this database is a trade secret… unauthorized use… will subject users to damages plus attorney's fees under the Uniform Trade Secrets Act" — [NARPM member tools](https://www.narpm.org/members/tools/).
- **What NARPM results show:** name, company, city, state; detail pages have address and phone — [NARPM results sample](https://www.narpm.org/find/property-managers?a=managers_by_zip&page=0&pgno=152&resultsperpage=30&submitted=true&xradius=102&xzipcode=). Prior Nairon research counted about 5,529 publicly listed members, owner-skewed — `context/research/prospecting-research.md` (Approach 5).
- **IREM:** public member directory (Q2), with member opt-out — [IREM directory](https://www.irem.org/about-irem/directory?newIND=1).
- **Local apartment associations:**
  - AACSC: "industry directories… reserved for active AACSC members only" and "Users may not copy, distribute… vendor directories… without explicit permission" — [AACSC ToS 2025](https://www.aacsc.org/assets/pdf/AACSC+Terms+of+Service+2025+-+approved/).
  - AAGLA restricts member-only resources to members in good standing — [AAGLA legal](https://members.aagla.org/legal).
  - NMHC's directory sits in a "Member viewable area" — [NMHC directory ToS](https://www.nmhc.org/membership/membership-pages/nmhc-online-membership-directory-terms-of-use/).
  - AAOC's public directory is a Supplier directory, not an owner/manager one — [AAOC](https://www.aaoc.com/news/member-compass-dashboard-directory-and-faqs).
- **HAR.com (Houston REALTORS):** profiles for "28,621 agents in Houston" with company affiliation, phone and a "Send Email" contact form. Office pages link to an "Agent Roster" — [HAR agents](https://www.har.com/Houston/real_estate_agents); [HAR profile example](https://www.har.com/desiree-harrod/agent_desireedav).
  - Some profiles carry PM-relevant badges such as "Texas Residential Leasing Specialist" — [HAR profile](https://www.har.com/rachel-allen/agent_rpallen).
  - One of our TX accounts (primepointepm.com) hosts its required IABS disclosure on HAR (`har.com/mhf/terms/dispBrokerInfo`) — Nairon homepage probe 2026-10-08.

### Inferences
- **Treat NARPM as off-limits for automated or bulk use.** Manual, single lookups to confirm a known owner are lower risk, but the trade-secret clause makes any systematic use a deliberate legal decision for Luka.
- **Apartment associations won't give us lists** without membership, and membership terms bar redistribution.
- **MLS/REALTOR portals (HAR, and likely other regional MLS portals) work like a license DB with phones attached.** They mainly cover licensed leasing agents at single-family PM firms. Emails sit behind contact forms, so they are not directly emailable.

### Gaps
- We did not review HAR.com's terms of use (scraping and commercial use).
- We did not survey other big-market MLS portals (e.g., NTREIS/Dallas, Stellar/FL, CRMLS/CA) for public agent pages.
- We do not know what share of PM-firm leasing agents in Texas are HAR members.

---

## Q4. Listing, marketing and registry sources that name leasing staff

### Takeaway
The biggest new find: Texas requires every licensed broker to link a TREC "Information About Brokerage Services" (IABS) form on its homepage. That form names the designated broker, often a supervisor and sometimes a sales agent, each with license number, firm-domain email and phone. It is also a deterministic join key into the TREC file. It turned up on 22% of the TX account homepages we probed (lower bound).

Listing portals mostly expose leasing phones, not names. Zillow names an agent only on MLS-syndicated single-family listings, and its terms ban automated queries. Secretary of State filings (free bulk in FL) and BBB add owners (L4), not staff. Team pages are already a station in our finder.

### Cited Findings
- **Texas IABS rule.** TREC Rule 531.20(b): "each broker and sales agent must provide a link on its homepage to the IABS Form labeled 'Texas Real Estate Commission Information About Brokerage Services'" — [TREC IABS FAQ](https://www.trec.texas.gov/license-holder-required-provide-party-written-information-relating-agency).
  - The form's contact block covers the sponsoring broker or firm, the designated broker, the licensed supervisor and the sales agent, each with "License No. | Email | Phone" — [IABS 1-2 PDF](https://www.trec.texas.gov/sites/default/files/pdf-forms/IABS%201-2.pdf).
  - The web-linked form "only needs to contain information about the broker, including designated broker if an entity" — [TREC IABS notice](https://www.trec.texas.gov/sites/default/files/pdf-forms/IABS_and_Consumer_Notice.pdf).
- **IABS test on our TX accounts** (Nairon test 2026-10-08, raw-HTML curl of 40 random TX ICP homepages):
  - 37 fetched and 8 (22%) carried an IABS link or mention. JS-rendered sites may hide it, so 22% is a lower bound.
  - **1stclassmgt.com:** firm license 9000858, info@ address, plus 3 named people with license numbers and firm-domain emails — designated broker Trish@, supervisor ashley@, sales agent amber@.
  - **residentialleasing.net:** firm license 9015292 and designated broker Bradley Musick, bmusick@residentialleasing.net.
  - Many non-hits were single-community apartment sites, which have exempt on-site staff.
- **Zillow terms (updated 2025-10-28)** prohibit users from "conduct[ing] automated queries (including screen and database scraping, spiders, robots, crawlers… or any other automated activity with the purpose of obtaining information from the Services)". Copying is allowed only "without the aid of any automated processes" for personal or Pro use — [Zillow Terms](https://www.zillow.com/z/corp/terms/). The terms list HotPads and Trulia under the same terms.
- **Zillow contact fields:**
  - One Apify actor returns `phone`, `leasingContact`, and for single homes `agentName` and `brokerName` "when Zillow lists them"; apartment communities show "the leasing office phone"; about $0.50 per 100 listings — [Apify zillow-rentals-scraper](https://apify.com/benthepythondev/zillow-rentals-scraper).
  - Another actor shows the MLS listing agent's name, license number and broker on a rental listing — [Apify zillow-owner-agent-scraper](https://apify.com/burbn/zillow-owner-agent-scraper/api/openapi).
  - Zillow Rental Manager listings may show "routing phone numbers" that mask the advertiser's number — [Zillow help](https://www.zillow.help/article/managing-your-listings-zd32837812512531).
- **Florida Sunbiz:** free daily and quarterly downloads, via public SFTP credentials posted on the site.
  - The corporate file carries registered agent name and address plus "fields for up to 6 officers" (title codes P/T/C/V/S/D, name, address). The file notes that officer data "may not reflect the most current information" — [Sunbiz data downloads](https://dos.fl.gov/sunbiz/other-services/data-downloads/); [file definitions](https://dos.sunbiz.org/data-definitions/cor.html); [quarterly data](https://dos.fl.gov/sunbiz/other-services/data-downloads/quarterly-data/).
- **OpenCorporates:**
  - Officer search exists (`GET officers/search` with jurisdiction and position filters) — [API reference](http://api.opencorporates.com/documentation/API-Reference).
  - Self-serve plans run from £2,250/yr (£225/mo) to £12,000/yr, with "Up to 500 API calls/mth" at the bottom tier — [OC pricing](https://opencorporates.com/pricing/).
  - Free keys are share-alike (ODbL, attribution) only. Commercial use needs a paid "non-share-alike" key — [OC terms](https://opencorporates.com/terms-of-use-2/).
  - OC warns: "We make no warranty as to… our ownership of the API data… You are responsible for ensuring that your use… is permitted" — [OC self-serve API terms](https://opencorporates.com/legal-information/self-service-api-terms-of-service/).
- **BBB:**
  - Profiles include "Owner and principal contact names" — [Decodo BBB](https://decodo.com/scraping/web/bbb).
  - "The Better Business Bureau does not offer a public API" — [Decodo BBB](https://decodo.com/scraping/web/bbb).
  - Scrapers pull `ownerName`, "the public principal contact the business itself filed with BBB" — [Apify bbb-scraper](https://apify.com/haketa/bbb-scraper/api/openapi).
  - The BBB terms excerpt we retrieved covers user content and PII only. We did not re-verify the anti-scraping clause cited in prior research — [BBB ToS](https://www.bbb.org/terms-of-use).
  - Prior Nairon sampling: 8/8 BBB profiles had owner name plus exact title — `context/research/prospecting-research.md`.
- **Company team pages (our own finder).** Our finder already runs a website station: "the usual team paths… one cheap-model extraction call per account" — `tools/finder/docs/find-path.md`.
  - Across all finder people CSVs to date: 1,136 rows found via LinkedIn only, 289 via website only, 197 via both.
  - The 289 website-only rows split L4 168, L3 57, L1 54, L2 10 — Nairon tally of `tools/finder/runs/*-people.csv`.

### Inferences
- **IABS is the highest-yield emailable non-LinkedIn source we found, but only in Texas.** Where present, it gives 1–3 named people at the account's own domain with work emails: designated broker (L4), supervisor (L3/L2), sometimes a sales agent (L1/L2). It needs no domain matching, since it lives on the firm's own site.
  - Its license number joins straight to TREC, which then lists every licensed agent the firm sponsors. That solves the TX name-matching problem (31% by name alone).
- **Listing portals are a phone source, not a people source**, for apartment-style accounts. For single-family PM, MLS-syndicated rentals name the licensed listing agent (often the leasing agent, L1/L2), but Zillow's terms forbid automated collection. Prefer the license DB or the firm's own site to get the same names.
- **Sunbiz, OpenCorporates and BBB mostly re-find the owner (L4)**, whom LinkedIn and team pages often already surface. Their value is filling the "nobody found" accounts with at least an owner name, plus entity resolution (DBA ↔ legal name ↔ license).
- **Team pages are already stacked.** Their marginal value now comes from better crawling (JS rendering, staff directories, IABS/footer parsing), not from a new source.

### Gaps
- We did not verify whether AppFolio, Buildium or Rentvine hosted listing pages or Apartments.com and Rent.com listings name individual leasing staff. Our expectation (unverified) is office phone only.
- We did not test Google Business Profile or Yelp owner sections in this pass. Prior research covers review-reply signatures at about 30–50%.
- We have no Texas-wide IABS presence rate with JS rendering, and no measure of how often IABS forms name more than the designated broker (2 forms parsed: one named 4 people, one named 1).

---

## Q5. Source scorecard: emailable people added per 11–50-employee account, levels, cost at ~5,000 accounts, domain matching, stack vs replace (ranked per Luka: more emailable people per account first, cost second)

### Takeaway
No niche source replaces LinkedIn. All are stack layers.

Ranked by emailable people added per account:
1. **TX IABS homepage forms.** About 1–3 people with firm-domain emails where present (about 22%+ of TX accounts; TX is 13% of our base).
2. **Team-page and website parsing.** Already in the stack; mostly adds L4/L3.
3. **State license files (TX/CA/FL/NY/AZ/OR) joined to accounts.** About 1 L4 plus a median of 1 licensed agent (mean 3–6) per matched firm. Names only, so they must go through our ~36% email lookup. Biggest value is filling the accounts where LinkedIn found nobody.
4. **SoS officers and BBB.** L4 only.
5. **Certification directories, MLS portals, listing sites.** Low, single-lookup or ToS-blocked.

NARPM is excluded on legal terms.

### Cited Findings
- **Baseline we are stacking onto:** on 150 accounts, LinkedIn/Apify found nobody at 33. A head of ops/leasing was found at only 17% and a leasing/property manager at 11%. About 36% of email lookups succeed — coordinator brief (Nairon finder results, 2026-10).
- **License-DB yield per matched firm (computed above):**
  - TX (90 uniquely matched accounts): designated broker plus median 1 / mean 2.74 sponsored active sales agents; 44% zero, 28% with 3 or more — [data.texas.gov](https://data.texas.gov/resource/s7ft-44qi.json) (Nairon analysis).
  - CA (192 uniquely matched accounts): designated officer plus median 1 / mean 5.73 licensed salespersons; 37% zero, 31% with 3 or more — [DRE CurrList](https://secure.dre.ca.gov/datafile/CurrList.zip) (Nairon analysis).
- **Overlap with LinkedIn** (Nairon analysis on [data.texas.gov](https://data.texas.gov/resource/s7ft-44qi.json) vs `tools/finder/runs/*-people.csv`): 9 TX accounts were both name-matched to TREC and already run through our finder.
  - On the 3 where the finder found nobody (landlordaustin.com, skylinepropertiesinc.com, bernsteinrealty.com), TREC supplied 1, 6 and 38 named licensees.
  - On the other 6, most TREC names were absent from the finder output. Strict first+last matching overstates "new" a little (e.g., "Chris Murphy" vs "CHRISTOPHER M MURPHY").
- **IABS yield:** 8/37 TX homepages; 2 parsed forms gave 4 and 1 named people, all with firm-domain emails (Q4).
- **Website station yield to date:** website-only rows L4 168, L3 57, L1 54, L2 10, vs 1,136 LinkedIn-only rows (Q4).
- **Costs:**
  - TX, CA, FL, NY, CO and OR files: free (Q1).
  - GA file: $200 per monthly download (2023 form) — [GREC form](https://grec.state.ga.us/wp-content/uploads/pdfs/RealEstate/GRECDatabaseOrderForm.pdf).
  - WA: $60/hr, and commercial lists are prohibited — [WA DOL](https://dol.wa.gov/about/data-services-requests/business-and-profession-data-requests); [RCW 42.56](https://apps.leg.wa.gov/rcw/default.aspx?cite=42.56&full=true).
  - FL Sunbiz: free — [Sunbiz](https://dos.fl.gov/sunbiz/other-services/data-downloads/).
  - OpenCorporates: from £2,250/yr — [OC pricing](https://opencorporates.com/pricing/).
  - Zillow scraper actors: about $0.50/100 listings (ToS-prohibited) — [Apify](https://apify.com/benthepythondev/zillow-rentals-scraper).
  - CompCurve email/phone append: quote-only with a project minimum — [CompCurve pricing](https://compcurve.com/pricing).
- **Join keys available per source:**
  - TX: license number in IABS forms, plus `key_name` and county — [TREC](https://www.trec.texas.gov/public/trec-public-information-files-instructions).
  - FL: DBA, employer name and license number, mailing address — [DBPR](https://www2.myfloridalicense.com/real-estate-commission/public-records/).
  - NY: business name plus business address — [data.ny.gov](https://data.ny.gov/Economic-Development/Active-Real-Estate-Salespersons-and-Brokers/yg7h-zjbf).
  - AZ: DBA name plus entity phone — [ADRE entity](https://services.azre.gov/PdbWeb/EntityLicense/ViewEntityLicense/39498).
  - CA: corporate name plus mailing address only; no DBA — [RE 776](https://www.dre.ca.gov/files/pdf/forms/re776.pdf).

**Per-account estimates.** These are inferred from the evidence above. TX/CA matches were not filtered to 11–50 employees.

1. **TX IABS homepage form** (TX only)
   - Accounts covered: about 22–35% of TX accounts. 22% is the raw-HTML lower bound; JS rendering would add some.
   - People per covered account: L4 1; L3/L2 0–1; L1 0–1.
   - Emails: yes, firm-domain, printed on the form.
   - Stack or replace: stack (also a join key to the TREC file).
   - Cost: about $0 (homepage fetch + PDF parse).
2. **Team / website pages (deeper parse)**
   - Accounts covered: already running. Website-only rows so far: L4 168, L3 57, L1 54, L2 10.
   - People per covered account: L4 0.5–1; L3 0.2; L2/L1 about 0.2.
   - Emails: sometimes printed; otherwise via our email lookup.
   - Stack or replace: stack (exists).
   - Cost: about $0 plus model calls.
3. **State license files** (TX, CA, FL, NY, AZ, OR)
   - Accounts covered: name match 31–36% unique today. Join via IABS, DBA, address and phone should go higher.
   - People per covered account: L4 1 (broker/officer); L1/L2 median 1, mean 3–6, role unlabeled.
   - Emails: no. Guess-and-verify at the account domain, ~36% success.
   - Stack or replace: stack. Strongest at accounts where LinkedIn finds nobody.
   - Cost: $0 data; email-verify cost per name.
4. **GA GREC paid file**
   - Accounts covered: GA (3.9% of base).
   - People per covered account: L4 plus licensed staff (role field "Licensee Role With Company").
   - Emails: yes, but licensee-supplied, likely personal.
   - Stack or replace: stack.
   - Cost: $200 per pull.
5. **FL Sunbiz / OpenCorporates officers**
   - Accounts covered: FL entities about 100% have officers or managers; OC elsewhere varies.
   - People per covered account: L4 1–2 (owners/managers).
   - Emails: no.
   - Stack or replace: stack (L4 fill only).
   - Cost: FL free; OC £2,250+/yr.
6. **BBB principal contact**
   - Accounts covered: firms with a BBB profile (prior research: about 70–80% hit rate on profiled firms).
   - People per covered account: L4 1.
   - Emails: rarely.
   - Stack or replace: stack (L4 fill).
   - Cost: scraper costs; ToS risk.
7. **NAAEI / IREM directories**
   - Accounts covered: low, apartment- or commercial-skewed.
   - People per covered account: L1–L3 single lookups.
   - Emails: no.
   - Stack or replace: verification aid only.
   - Cost: $0, manual.
8. **HAR / MLS agent profiles**
   - Accounts covered: TX Houston single-family PM firms.
   - People per covered account: L1/L2 licensed agents with phone.
   - Emails: form only.
   - Stack or replace: stack (phone channel). ToS unverified.
   - Cost: $0.
9. **Zillow / HotPads listings**
   - Accounts covered: single-family listings via MLS only.
   - People per covered account: L1/L2 listing agent name.
   - Emails: no (phone).
   - Stack or replace: do not automate (ToS).
   - Cost: n/a.
10. **NARPM directory**
    - Accounts covered: about 15–25% of PM companies (prior research).
    - People per covered account: L4.
    - Emails: some.
    - Stack or replace: exclude (anti-solicitation/trade-secret ToS).
    - Cost: n/a.

### Inferences
- **For L3 heads and L2 managers specifically, none of these sources reliably labels the role.** Licenses say broker or salesperson, not "Director of Leasing".
  - Best path: license names → classify by website or LinkedIn presence → email lookup.
  - The IABS "Licensed Supervisor" slot is a useful L3/L2 proxy in Texas: the person supervising agents.
- **Highest-leverage, cheapest MVP:**
  1. Texas IABS harvesting on TX accounts (free, emails included).
  2. Then a TX + CA license join (free) to fill the accounts where LinkedIn found nobody.
  3. FL employer-name join next.

  Together these cover about 37% of our ICP accounts (TX 13% + CA 16% + FL 8%). Per the "no new process without Luka" rule, this is a recommendation for Luka to approve, not a build.
- **Expect license-derived names to be L1/L2-heavy at single-family firms and near-zero at apartment operators.** Use the account's sub-niche (single-family vs apartment) to decide whether to run this layer.

### Gaps
- No per-level split of licensed salespersons: their titles are unknown without a second lookup.
- The email-lookup success rate on license-derived names is untested. Many licensees are 1099 agents with personal emails; firm-domain patterns may verify less often than 36%, or more at small firms with simple `first@` patterns.
- We have no statewide IABS rate (JS-rendered) and no FL or NY account-match numbers.
- The LinkedIn overlap sample is tiny (9 TX accounts) and needs a proper run on a full batch before any claim about the uplift.
