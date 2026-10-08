# Pay-per-find email finders: overlap, incremental coverage, waterfall order (research notes, 2026-10-08)

Scope: which 3–4 pay-per-found email finders to add after Nairon's current chain (own convention guess + SMTP verify → Findymail → Prospeo → Anymailfinder) for US residential property-management staff at 11–50-person firms. Extends `context/research/email-finder-quality-evidence-2026-09-11.md`, `email-waterfall-providers-2026-09.md`, `super-waterfall-payg-2026-09-11.md`, `people-finder-bakeoff-2026-09-10.md`.

Conventions in these notes:
- **VENDOR-RUN** = run by a company that sells one of the tools tested. **AGGREGATOR** = run by a company that resells many of them. Nothing found is neutral.
- **Recomputed** = numbers we derived ourselves from OrbiSearch's published per-contact CSV (288 rows, CC BY 4.0). The file reproduces every published aggregate exactly (79.2 / 71.5 / 60.4 / 53.5 / 47.9 / 39.6 / 33.7; union 89.6), so the grid is faithful.
- Our own baseline from the brief: ~51% first-pass find; Prospeo + Anymailfinder recovered 45 of 287 Findymail misses at $0.027 per find. **Arithmetic check: 45/287 = 15.7%, not the 19% stated in the brief.** One of the two numbers needs re-checking against the run file.

## Q1. Independent multi-vendor benchmarks (2025–2026): who ran them, sample, find and bounce per vendor, incremental gain per added vendor

### Takeaway
No neutral benchmark exists. Every large test is either vendor-run (and the vendor ranks itself first) or run by an aggregator that sells the waterfall. Two 2026 tests publish per-contact outcomes. Recomputing OrbiSearch's grid shows a clear pattern. The first 2–3 tools capture almost everything. Tools 4+ add 0–2 points of total coverage. The one tool that still adds a lot after several pattern-type tools is a stored database (Apollo). The same vendor scores 2–3x differently across tests, so only a test on our own residual is decision-grade.

### Cited Findings

**Benchmark inventory**

| Test (date) | Who ran it | Sample | Method | Headline per-vendor results |
|---|---|---|---|---|
| OrbiSearch (run 2026-08-08, updated 08-21) | VENDOR-RUN; OrbiSearch ranks #1 | 288 B2B contacts (NA 95 / EMEA 99 / APAC 94), mostly tech/startup, taken from a competitor's public comparison sheet | Every returned address re-verified live; per-contact CSV published | Verified find: OrbiSearch 79.2%, Apollo 71.5% (raw 78.8%), Icypeas 60.4%, Hunter 53.5%, LeadMagic 47.9%, Prospeo 39.6%, People Data Labs 33.7%. All 7 tools combined: 89.6%. NA ceiling: 91.6% — [OrbiSearch](https://orbisearch.com/research/email-finder-benchmark) |
| Anymail Finder (data 2026-06-19, published 06-23) | VENDOR-RUN; AMF ranks #1 | 5,000 Sales Navigator decision-makers (~2,570 US / 810 UK / 810 FR / 810 DE), small and large firms, juniors excluded; 36% on catch-all domains | 2-of-3 verifier panel (BounceBan, ZeroBounce, MillionVerifier); BounceBan decides catch-all; not a live send | Coverage / false positives / accuracy: FullEnrich 87.1 / 4.0 / 95.7; AMF 86.4 / 0.9 / 98.9; GetProspect 71.2 / 3.0 / 96.0; Findymail 70.9 / 3.3 / 95.6; Dropcontact 69.4 / 5.1 / 93.1; Apollo 68.1 / 6.5 / 91.3; Clearout 60.2 / 15.1 / 79.9; Hunter 57.6 / 9.3 / 86.1; Skrapp 49.4 / 17.5 / 73.8; Icypeas 49.0 / 0.5 / 99.1; Snov 46.1 / 15.2 / 75.3; FindThatLead 45.7 / 23.2 / 66.3; Prospeo 45.2 / 3.7 / 92.5; Voila Norbert 41.3 / 13.5 / 75.4. LeadMagic, Tomba and Clay excluded — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark) |
| Dropcontact (2025, updated Feb 2026) — **this is the N=20k test in our September notes** | VENDOR-RUN; Dropcontact ranks #1 | 20,000 contacts (9,800 US / 9,700 EU / 500 other); input was first name, last name and company **name** only (no domain, no LinkedIn URL) | Real email sent to every found address (hard bounces counted); two-person audit of company→domain matches | "Real" rate = raw − hard bounces − wrong domains. Dropcontact 54.9% (raw 55.9, bounce 0.9, wrong domain 1.0); FullEnrich 48.3 (57.0, 3.6, 11.7); Enrow 40.9 (44.6, 2.3, 5.8); Findymail 39.9 (42.5, 1.1, 5.2); Icypeas 31.6 (33.9, 1.0, 5.8); Anymail Finder 41.3 (raw 55.4; 15.8% hard bounce; 25.4% unusable) — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark) |
| Pin (Mar–May 2026) | AGGREGATOR (recruiting platform; sells multi-provider lookups; no stake in which vendor wins) | 1.3M+ lookups on recruiting candidates | Hit = at least one email of any type; no bounce data | Wiza 55.2%, ContactOut 48.2%, Forager 45.9%, RocketReach 29.8% — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/) |
| Clay work-email data test (2025) | AGGREGATOR (Clay resells all the tested providers) | 1,075 "SMB" contacts (<500 staff) + 3,719 enterprise contacts | Scored on confirmed replies, Instantly verification, and AI checks of name prefix and domain | SMB coverage: LeadMagic 89% (940 top-confidence emails), Findymail 926 of 1,075 (~86%), Prospeo >76%. SMB confidence: Datagma 97.70, Hunter 97.58, Icypeas 97.46, Prospeo 97.03, LeadMagic 96.81, Findymail 96.33, Dropcontact 96.22. Cost per valid email: LeadMagic $0.0133, Icypeas $0.0132, Datagma $0.0263, Prospeo $0.0264 — [Clay](https://www.clay.com/blog/work-emails-by-segment); [method](https://university.clay.com/docs/data-test-work-email-providers) |
| Tomba (Feb 2026) | VENDOR-RUN; Tomba ranks #1 | 2,500 contacts, each searched twice (by domain and by company name), 9 tools | Raw per-tool CSVs published | Tomba 80.3%, Anymailfinder 77.5%, Findymail 75.1%, GetProspect 61.9%, Skrapp 42.8%, Hunter 37.6%, Voila Norbert 36.0%, Snov 20.1%, Prospeo 16.9%. Prospeo found only 22 and Snov only 19 on company-name input, so their low scores are an input-shape artifact — [Tomba GitHub](https://github.com/tomba-io/email-finder-comparison) |
| BounceGuard (May 2026) | VENDOR-RUN (sells verification) | 5,000 B2B contacts, including a 750-contact startup segment | Live SMTP pass rate of returned addresses, catch-all excluded; no coverage figure | Hunter 85.2%, Apollo 76.1%, Snov 72.8%. Startup segment: 71.2 / 58.9 / 54.2 — via [Causo summary](https://hub.causo.ai/guides/email-finder-accuracy-compared-2026) (primary page not fetched) |
| Kevin Y., agency (Oct 2024, **STALE**) | Practitioner | 2,500 SaaS leads at 100–500-staff firms | BounceBan-verified | LeadMagic 84.1%, Findymail 83.6%, Apollo 77.2%, Icypeas 75.3%, Prospeo 69.0%, Datagma 47.8% — [LinkedIn](https://www.linkedin.com/posts/kevin-y-419a91202_i-tested-6-of-the-largest-b2b-email-finding-activity-7251592659562049538-ZgtO) |
| "theclayguy" (Nov 2024, **STALE**) | Practitioner | 250 people at 227 companies | BounceBan double-validation | LeadMagic 191, Findymail 189, Prospeo 109 (97.3% of its finds valid), Icypeas 94; Wiza 205 (Wiza's own validation only) — [LinkedIn](https://www.linkedin.com/posts/theclayguy_i-ran-a-test-and-found-the-best-email-finder-activity-7265718188275810304-iOia) |

**What the 20k Dropcontact test actually measures (a correction to how we cite it)**
- The "effective" rates are not out of 20,000. They are out of the **17,132 contacts (85.7%) where at least one of the 15 tools found an email**. Aeroleads, for example: 8,650 raw / 17,132 = 50.5%; 6,080 usable / 17,132 = 35.5% — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
- The input was company name only, so the "wrong domain" column (5.2–5.8% for Findymail, Enrow and Icypeas; 11.7% for FullEnrich) mostly measures name-to-domain resolution. We send domains, so that error type should be much smaller for us — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
- The page's full ranking table renders without some tool names. Hunter (32.5% real, 11.2% hard bounce) and LeadMagic (22.6% real, 10.6% hard bounce) are taken from a third party's reading of the table — [agentjesse](https://agentjesse.ai/blog/best-email-finder-tools).

**Incremental gain per added vendor (recomputed from the OrbiSearch CSV)**
- Contacts found by exactly one tool: Apollo 13, OrbiSearch 3, Icypeas 1, LeadMagic 1, PDL 1, Hunter 0, Prospeo 0 — recomputed from [OrbiSearch CSV](https://orbisearch.com/research/email-finder-benchmark-2026.csv).
- 94% of Prospeo's valid finds were also found by Apollo, and 92% by OrbiSearch. 98% of Icypeas's and 98% of Hunter's finds were also found by OrbiSearch — recomputed, same CSV.
- Best-first chain over all 7 tools: OrbiSearch 79.2% → +Apollo 88.2 → +LeadMagic 88.9 → +Icypeas 89.2 → +PDL 89.6 → Hunter +0 → Prospeo +0 — recomputed, same CSV.
- Chain starting from Prospeo (in our stack), competitors only, best next tool each step: Prospeo 39.6% → +Apollo 74.0 → +Icypeas 85.1 → +Hunter 87.2 → +LeadMagic 88.2 → +PDL 88.5 — recomputed, same CSV.
- Share of Prospeo's 174 misses each tool recovers: Apollo 57%, Icypeas 51%, Hunter 41%, LeadMagic 38%, PDL 28%. North America only (57 misses): Icypeas 61%, Apollo 58%, PDL 46%, Hunter 42%, LeadMagic 35% — recomputed, same CSV.
- After four tools that work by guessing the pattern and checking the mail server (Prospeo + Icypeas + LeadMagic + Hunter = 80.2%), Apollo still recovers 23 of the 57 remaining (40%) and PDL 5 (9%) — recomputed, same CSV.
- After Prospeo + Icypeas in North America (22 left), Apollo adds 10, PDL 9, Hunter 3, LeadMagic 2. The sample is very small — recomputed, same CSV.
- Accuracy of what each tool returns (valid / returned): LeadMagic 95.8%, Prospeo 95.8%, Icypeas 93.5%, Hunter 93.3%, PDL 93.3%, Apollo 90.7% — recomputed, same CSV.
- On the 629 hardest contacts (found by only 1–3 of the 14 tools): FullEnrich 66%, Anymail Finder 61%, Apollo 29%, GetProspect 16%, Findymail 13%, Dropcontact 12%, Prospeo 9%, Snov 2%, Hunter 2%, others ~1% — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark) (VENDOR-RUN).
- On recruiting candidates where all four ran: best single provider 35.2% → four combined 52.8%. 62.5% of found emails came from only one of the four — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/).

**Incremental-gain claims with no data behind them (treat as opinion)**
- Unify, which sells a waterfall (May 2026): a second provider recovers 15–25% of misses, a third 8–12%, and each source beyond four adds 3–5% — [Unify](https://www.unifygtm.com/explore/waterfall-enrichment-b2b-contact-data).
- A curve attributed to Clay (one provider ~45%, two ~65%, three ~78%, four ~84%; 1–2 points per provider after three) is cited by a third party. We did not find the Clay primary — [suprsonic](https://suprsonic.ai/articles/best-email-finders-and-verifiers-for-ai-agents-2026).
- BetterContact (via SyncGTM): 90% of findable emails surface by the third provider; providers 4–6 add under 2% — [SyncGTM](https://syncgtm.com/blog/best-waterfall-email-finders).
- closed:in (10-step Clay waterfall): the last rung (Dropcontact) "often picks up the final 2–3%"; ~5% of rows exhaust the chain — [closed:in](https://www.closedin.io/resources/clay-waterfall).
- coldoutreachstack, Europe-heavy, 8,500 cleaned rows: LeadMagic 55% → Hunter recovered 1,700 of 3,825 misses (44%) → Prospeo 850 of 2,125 (40%), reaching 85.0%. 80% of found emails survived verification (5,780 usable = 57.8% of the raw 10,000). The counts are suspiciously round and there is no raw data — [coldoutreachstack](https://coldoutreachstack.com/blog/email-waterfall-enrichment-guide/).
- **Excluded as evidence:** b2b-email-finder.com's "Findymail → Apollo → Hunter = 94.2%" says on its own page that "the numbers above are illustrative". A dev.to post repeats the same table — [b2b-email-finder](https://b2b-email-finder.com/blog/waterfall-enrichment-email/); [dev.to](https://dev.to/zackrag/email-finders-in-2026-the-benchmark-gap-nobodys-talking-about-32h5).

**Tests contradict each other on the same vendor**
- Anymail Finder: 86.4% coverage at 0.9% false positives in its own test, but 15.8% hard bounces and 25.4% unusable in Dropcontact's real-send test — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark); contradicted by [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
- Icypeas: 60.4% ([OrbiSearch](https://orbisearch.com/research/email-finder-benchmark)) vs 49.0% ([Anymail Finder](https://anymailfinder.com/email-finder-benchmark)) vs 31.6% ([Dropcontact](https://www.dropcontact.com/email-finder-benchmark)).
- Apollo vs Hunter accuracy order flips between Anymail Finder (91.3 vs 86.1) and BounceGuard (76.1 vs 85.2), because of different definitions of "valid" and different catch-all handling — [Causo](https://hub.causo.ai/guides/email-finder-accuracy-compared-2026).

### Inferences
- The shape is consistent across sources. On tech/B2B lists the 2nd tool recovers roughly 40–57% of what is left, the 3rd 25–50%, and the 4th onward under ~15% (under 2 points of total). Our 2nd + 3rd rungs (Prospeo + Anymailfinder) recovered only ~16% of Findymail's misses. That says our residual is much harder than any benchmark list, or that our three tools overlap heavily, or both. Expect future rungs to recover a smaller share than benchmarks show.
- The input field each tool receives (domain vs company name vs LinkedIn URL) and the verifier's definition of "valid" swing results more than vendor choice does (see the Tomba company-name collapse and the Dropcontact name-only input). Rankings from these tests do not transfer to our list. They only tell us which tools are worth a free-credit test.
- The 15-tool union in Dropcontact's test (85.7% raw) and the 7-tool union in OrbiSearch (89.6% verified) suggest about 10–15% of B2B contacts are unfindable by any finder even on easy lists. Our ceiling is probably lower.

### Gaps
- No benchmark covers property management, real estate, or US firms with 11–50 staff (see Q5).
- Anymail Finder's 5,000-row CSV is CC BY 4.0, but its download link was not reachable by our crawler. It is the only dataset containing Findymail, Prospeo and Anymailfinder together, so it could directly measure what a 4th tool adds over our exact chain. It can be requested at team@anymailfinder.com.
- Tomba's GitHub repo publishes raw exports for Findymail, Prospeo and Anymailfinder on the same 2,500 contacts. Overlap could be computed from it (the schemas differ per tool). We did not do this, for time.
- LeadMagic and Enrow are absent from the per-contact datasets we could compute on (LeadMagic is in OrbiSearch; Enrow is in neither).

## Q2. Overlap and data-sharing: who resells or embeds whom, and who builds independent data

### Takeaway
Finders run on three architectures.
1. **Live pattern + mail-server engines.** They guess the address pattern and check it with the recipient's mail server (an SMTP check): Anymailfinder, Enrow, Icypeas, LeadMagic, Dropcontact, and largely Findymail and Prospeo.
2. **Stored or observed databases.** Addresses already seen somewhere: Apollo, Hunter's web crawl, PDL, RocketReach, ContactOut, Lusha, ZoomInfo.
3. **Aggregators that resell both.** FullEnrich, BetterContact, Clay, ColdIQ, Satellyte, Deepline, Pin, and Instantly's custom flow.

Pattern engines are near-duplicates of each other, and of our own convention-plus-SMTP step, on normal domains. They differ only on catch-all domains (domains that accept mail to any address, so an SMTP check proves nothing). Unique finds come from the databases. Both 2026 per-contact datasets show this.

### Cited Findings
**Aggregators and what they resell**
- FullEnrich queries "20+ premium data providers including Apollo, Lusha, ZoomInfo, Hunter, Datagma, ContactOut, Kaspr, and Dropcontact" — [FullEnrich](https://fullenrich.com/tools/b2b-email-list-providers). Its pricing page counted 20+ sources and its feature table 25+ (checked 2026-07-30). Its $0.055 per work email is "a blended markup" over upstream vendors whose direct prices run ~$0.004–0.01 — [GTM RevOps](https://gtm-revops.com/build-your-own-waterfall-enrichment/).
- BetterContact runs 20+ providers "including RocketReach, Apollo, ContactOut, Hunter, and Prospeo" and verifies through Bouncer — [Real Good GTM](https://www.realgoodgtm.com/best-waterfall-enrichment-tools).
- Apollo itself made waterfall enrichment the default in 2025: it checks its own database, then queries selected third-party sources — [Apollo](https://www.apollo.io/insights/which-platform-finds-the-most-email-patterns). An Apollo find can therefore be a resold third-party find.
- Satellyte runs Icypeas → Findymail → LeadMagic → People Data Labs → Wiza → Prospeo — [Jesse Sam, LinkedIn](https://www.linkedin.com/posts/jessesam_claude-email-waterfall-activity-7465325294862831616-yx_f).
- Deepline's waterfall uses Prospeo, Hunter, Apollo, Icypeas, LeadMagic and Dropcontact — [Deepline](https://deepline.com/blog/best-email-enrichment-tools).
- Pin uses Wiza, ContactOut, Forager and RocketReach — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/).
- ColdIQ routes 40+ providers and "owns no data" — [ColdIQ](https://coldiq.com/blog/best-email-enrichment-apis).

**Pattern + mail-server engines (generate the address and check it live)**
- Anymailfinder: described as a "pattern-and-probe engine" — [SyncGTM](https://syncgtm.com/blog/anymail-finder-review-2026). Another tool maker groups it with tools that "build the candidates and test them against the mail server" — [Mailsfinder](https://mailsfinder.com/blog/best-email-finder-tools) (a competitor).
- Enrow: "We don't resell someone else's database. Enrow finds and verifies contact data in real time" — [Enrow](https://enrow.io/en). It returns only valid or invalid ("deterministic verification, including on catch-all domains") — [Enrow API](https://enrow.io/en/api/email-finder). Dropcontact, a competitor, says it found Enrow results that "appear to originate from pre-existing databases" — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
- Dropcontact: "does not rely on any database. It only uses algorithms and test servers". It does not find merchants, self-employed people or public services — [Dropcontact blog](https://www.dropcontact.com/blog/20-email-finder-tools-2025).
- LeadMagic "queries multiple data sources, cross-references patterns", then runs syntax, domain, MX, SMTP and deliverability checks. It resolves catch-alls to "valid or not found" — [LeadMagic](https://leadmagic.io/product/email-finder). It also has a separate Catch-All Email Finder endpoint — [LeadMagic API guide](https://leadmagic.io/blog/email-finder-api-developers-guide). A third party describes it as "no single static database disclosed" — [Explorium](https://www.explorium.ai/compare/findymail-vs-leadmagic/) (column attribution on that page inferred from layout).
- Icypeas: proprietary catch-all verification on Google Workspace and Microsoft 365; a "billion-plus record database refreshed monthly"; "open-source intelligence only"; no contributor network — [ColdEmailKit](https://coldemailkit.com/tools/icypeas). One reviewer calls it "a verification layer, not a primary finder" with narrow non-catch-all coverage — [GTM Directory](https://thegtmdirectory.com/compare/findymail-vs-icypeas). That is contradicted by OrbiSearch, where Icypeas was the #2 competitor (60.4%; 70.5% in North America) — [OrbiSearch](https://orbisearch.com/research/email-finder-benchmark).
- Findymail: "real-time email discovery from LinkedIn profiles and company websites", plus a proprietary catch-all recovery method — [Explorium](https://www.explorium.ai/compare/findymail-vs-leadmagic/). One tool maker classifies it as "database plus verify" — [Mailsfinder](https://mailsfinder.com/blog/best-email-finder-tools).
- Prospeo "runs its own email-finding infrastructure rather than reselling third-party data" — [Real Good GTM](https://www.realgoodgtm.com/best-waterfall-enrichment-tools). It has a 280M-record database — [ColdIQ](https://coldiq.com/blog/best-email-enrichment-apis) — and claims a 7-day refresh (vendor) — [Prospeo](https://prospeo.io/s/email-enrichment-api).

**Stored or observed databases**
- Hunter crawls 30M+ public web pages a day, uses "only publicly available information, never private or purchased data", and shows the source of each email. Very small companies "naturally have less to find" — [Hunter help](https://help.hunter.io/en/articles/15921145-faqs-about-finding-emails-in-hunter).
- Hunter: 18.7% of ~905,000 company websites mention at least one email address; 49.9% of companies use the {first}@ pattern (from 12M+ addresses analysed) — [Hunter blog](https://hunter.io/blog/how-to-find-someones-email-address/).
- Database sizes: Apollo 230–270M contacts — [Apollo](https://www.apollo.io/insights/which-platform-finds-the-most-email-patterns); RocketReach 700M+ profiles — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/).
- Decay: B2B records decay ~2.1% a month (a D&B figure) — [Kustiq](https://kustiq.com/blog/b2b-email-finder); 25–33% annual turnover of professional addresses (vendor claim) — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
- Dropcontact claims "around 98%" of finders rely on pre-built databases "often purchased from the same third-party providers". It gives no source for this — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).

**Measured overlap**
- See Q1: Apollo holds 13 of the ~19 single-tool finds in OrbiSearch; Prospeo and Hunter hold 0. 94% of Prospeo's finds are also in Apollo — recomputed from [OrbiSearch CSV](https://orbisearch.com/research/email-finder-benchmark-2026.csv).
- On the hardest 629 contacts, single-source tools other than Anymail Finder and Apollo reach at most 16% — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark).
- Recruiting databases barely overlap (62.5% of finds came from one provider only), but their hits are mostly personal addresses. Only 12.8% of ContactOut hits included a work-domain address, 20.2% for Forager, and 13–15% for the others — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/).

**Catch-all resolution changed in 2026**
- On 2026-02-13 Google closed a Calendar API endpoint that "some enrichment solutions were using to validate or invalidate catch-all emails" on Google Workspace (vendor statement) — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark). A security researcher corroborates that Google patched enumeration of valid Workspace users via public calendar links (it now returns 404) — [LinkedIn, 2026-03-03](https://www.linkedin.com/feed/update/urn:li:activity:7434616112337797120).
- ZeroBounce (2026-07-08) now classifies many Microsoft 365 and Google Workspace catch-all addresses as valid or invalid during normal validation. Microsoft 365 catch-all results fell >99.98% in its internal testing (vendor press release) — [ZeroBounce PR](https://www.newswire.ca/news-releases/zerobounce-improves-catch-all-email-validation-for-microsoft-365-google-workspace-and-more-835563893.html).
- Catch-all share differs by sample: 36% of Anymail Finder's benchmark — [Anymail Finder](https://anymailfinder.com/blog/best-email-finder-tools); 66.8% of 211 domains in one vendor's probes — [Kustiq](https://kustiq.com/blog/b2b-email-finder); ~19% of our domains (brief).

### Inferences
- **Our current chain is four copies of architecture 1.** Our convention + SMTP, Findymail, Prospeo and Anymailfinder all work by building the address and checking it with the mail server. On a domain that is not catch-all, the mail server's answer is decisive. Another pattern engine can therefore only add someone whose address is not name-derived (nickname, initials, numbered duplicate) or who uses a different domain. Pattern engines cannot find those. Databases that have observed the real address can.
- **On catch-all domains (~19% of ours), a pattern vendor is worth adding only if its catch-all method differs from Findymail's and Anymailfinder's.** Claims made before February 2026 may be stale if they relied on the Google endpoint. Re-test on our own catch-all residual.
- **FullEnrich and BetterContact mostly resell databases** (Apollo, ZoomInfo, Lusha, ContactOut, RocketReach), which is exactly the class we lack. One aggregator rung may be the only pay-per-found way to buy that class. But their upstream also includes Hunter, Prospeo and Dropcontact, which overlap with what we run, and the markup applies to every find. So it belongs at the end of the chain, not the start.
- **Recruiting-oriented LinkedIn databases** (Wiza, ContactOut, RocketReach, Forager) mostly return personal inboxes. Expect a low yield of work emails for B2B cold email.

### Gaps
- No vendor discloses upstream licensing for Findymail, LeadMagic or Prospeo. Whether they share an upstream (e.g., PDL or a common crawl) is undocumented.
- Which vendors lost catch-all capability after the February 2026 Google patch is not documented anywhere we found.
- Whether Apollo's API returns its own data or a resold waterfall find for a given contact, and whether it charges on a miss, was not verified.

## Q3. Waterfall orders experienced practitioners run in 2025–2026, and why

### Takeaway
The dominant rule is cheapest confident answer first, broadest or most expensive source last. With pay-per-found billing, order changes cost and which provider "owns" each record. It does not change final coverage. Icypeas is the most common first rung. Findymail sits in the middle. Prospeo, Datagma, Wiza and Dropcontact sit late. No practitioner publishes measured per-rung gains beyond rough shares.

### Cited Findings
- Clay (Apr 2026): "The order of a waterfall is a budget decision, not a coverage one." Price per lookup comes first, quality at the confidence threshold second, coverage last ("highest-coverage specialist goes last") — [Clay guide](https://www.clay.com/guides/waterfall-enrichment).
- closed:in (Clay Solutions Partner, May 2026), mixed EU/US B2B: Icypeas (0.5 credit) → LeadMagic (1, "strong on SMB… smaller domains") → Enrow (1, EU) → Kitt (1) → Findymail (2) → Hunter (2) → Prospeo (2, "long-tail domains") → Datagma (2, NL/BE/DE) → Wiza (2, LinkedIn URL) → Dropcontact (2, last 2–3%). About 25% of rows reach the 2-credit tier and ~5% exhaust. The page says both ~92% and ~95% find rate — [closed:in](https://www.closedin.io/resources/clay-waterfall).
- Satellyte (vendor, May 2026): Icypeas → Findymail → LeadMagic → PDL → Wiza → Prospeo, claiming "98%+ coverage" (no data) — [Jesse Sam, LinkedIn](https://www.linkedin.com/posts/jessesam_claude-email-waterfall-activity-7465325294862831616-yx_f).
- coldoutreachstack (Mar 2026), Europe-heavy: LeadMagic → Hunter → Prospeo — [coldoutreachstack](https://coldoutreachstack.com/blog/email-waterfall-enrichment-guide/).
- Clay's segment advice: for SMB, start with high-accuracy, low-cost tools such as Icypeas or LeadMagic; for enterprise, start with database-first providers (Wiza, PDL) and then layer pattern-based tools — [Clay](https://www.clay.com/blog/work-emails-by-segment).
- Datagma (vendor): Tier 1 Dropcontact or Apollo → Tier 2 Hunter or Prospeo → Tier 3 Datagma — [Datagma](https://datagma.com/en/blog/clay-waterfall-providers).
- Deepline's illustrative split (not measured): Icypeas 55% → Prospeo +20 → Hunter +10 → Apollo +5 → LeadMagic +3 → Dropcontact +2 — [Deepline](https://deepline.com/blog/best-email-enrichment-tools).
- OrbiSearch (vendor): put the strongest tool first; "returns fall fast after the first two or three steps". In its calculator example, the best order cut cost by >40% versus the worst — [OrbiSearch](https://orbisearch.com/research/email-finder-benchmark).
- Agency owner Alex Berman (Aug 2026): Apollo for sourcing → Findymail to clean → a niche scraper for segments where Apollo is thin (local, real estate) — [Alex Berman](https://alexberman.com/best-email-finder-software).
- Icypeas (vendor) says LGM, Kanbox, Lemlist and Prosp place it at the top of their waterfalls — [Icypeas](https://www.icypeas.com/blog/anymailfinder-vs-findymail-which-email-finder-to-choose).
- An "accuracy-first" counter-argument says the first rung supplies 70–80% of finds, so its error rate dominates the list. The source is low-credibility (its numbers are self-described as illustrative) — [b2b-email-finder](https://b2b-email-finder.com/blog/waterfall-enrichment-email/).

### Inferences
- With pay-per-found pricing and a post-find SMTP check that sends the contact to the next rung when verification fails (the Deepline pattern), order stops mattering for accuracy on normal domains. It only matters for cost, and for catch-all domains where verification cannot fail. That makes cheapest-first correct for us, with one rule: on catch-all domains, the lowest-false-positive tool should answer first.
- Published orders are tuned for tech and EU lists, which are mostly not catch-all and have high LinkedIn presence. None is evidence for US property-management staff.

### Gaps
- No practitioner publishes per-rung counts on a list like ours. closed:in's "~25% reach the 2-credit tier" is the only real rung-share figure, and it is coarse.

## Q4. Given Findymail → Prospeo → Anymailfinder + convention/SMTP, which 3–4 additions are most likely to add genuinely new verified emails for US 11–50-staff firms, and in what order?

### Takeaway
Choose additions by architecture, not brand. Another pattern engine mostly re-finds what our convention + SMTP step already finds.

Most likely to add new emails:
1. **One different catch-all resolver.** Icypeas, with Enrow as the head-to-head alternative.
2. **One observed-data database.** The Apollo API, or FullEnrich as a pay-per-found wrapper over Apollo, ZoomInfo, Lusha and ContactOut.
3. **Hunter as a cheap public-web / team-page probe.** Low prior from the data.
4. **Optionally a LinkedIn-database rung (Wiza)**, only for people with a public LinkedIn slug. Expect a low work-email yield.

Order: cheapest and lowest-false-positive first, aggregator or LinkedIn rung last.

### Cited Findings (evidence per candidate)
- **Icypeas.**
  - Orbisearch: second-best addition after Prospeo (51% of misses; 61% in North America); 93.5% accuracy on returned addresses — recomputed from [OrbiSearch CSV](https://orbisearch.com/research/email-finder-benchmark-2026.csv).
  - Lowest false positives: 49.0% coverage at 0.5% FP — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark); 31.6% real rate, 1.0% hard bounce — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
  - Clay SMB: 97.46% confidence at $0.0132 per valid email — [Clay](https://www.clay.com/blog/work-emails-by-segment).
  - Price: $0.00416 per email on the annual Hypergrowth plan — [GTM RevOps](https://gtm-revops.com/build-your-own-waterfall-enrichment/); $19 entry for 1,000 credits; not charged on a miss — [ColdIQ](https://coldiq.com/blog/best-email-enrichment-apis). Credits never expire — [Icypeas](https://www.icypeas.com/blog/anymailfinder-vs-findymail-which-email-finder-to-choose).
  - Catch-all on Google Workspace / Microsoft 365 — [ColdEmailKit](https://coldemailkit.com/tools/icypeas).
  - Our September notes flagged it as weak for US Main-Street firms (`email-finder-quality-evidence-2026-09-11.md`).
- **Enrow.**
  - 40.9% real rate, 2.3% hard bounce, 5.8% wrong domain on name-only input — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
  - Valid/invalid only, deterministic on catch-alls — [Enrow API](https://enrow.io/en/api/email-finder).
  - One review site excluded it for "almost no reviews" — [Real Good GTM](https://www.realgoodgtm.com/best-waterfall-enrichment-tools).
  - PAYG $125 per 10,000, never expires (`super-waterfall-payg-2026-09-11.md`).
- **Apollo.**
  - Most unique finds in OrbiSearch (13 of 288). Still recovers 40% of what is left after four pattern-type tools — recomputed from [OrbiSearch CSV](https://orbisearch.com/research/email-finder-benchmark-2026.csv).
  - 29% of the hardest-629 contacts, the best single-source tool after Anymail Finder itself — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark).
  - Weakest accuracy of the major tools: 90.7% (recomputed), 91.3% with 6.5% FP ([Anymail Finder](https://anymailfinder.com/email-finder-benchmark)), 76.1% live-SMTP pass and 58.9% on startups ([Causo/BounceGuard](https://hub.causo.ai/guides/email-finder-accuracy-compared-2026)).
  - Billing is per-seat credits: Basic $49/seat/month annual, 1 credit per email — [Kustiq](https://kustiq.com/blog/b2b-email-finder). It is not pure pay-per-found.
- **FullEnrich.**
  - Highest coverage (87.1%) and 66% of the hardest-629, at 4.0% FP — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark).
  - 48.3% real rate, with 15.3% error including 11.7% wrong domain on name-only input — [Dropcontact](https://www.dropcontact.com/email-finder-benchmark).
  - $0.055 per credit at the 1,000 tier, $0.035 at 100,000 — [LeadOcean](https://leadocean.io/blog/fullenrich-alternatives).
  - Upstream list as in Q2 — [FullEnrich](https://fullenrich.com/tools/b2b-email-list-providers).
- **Hunter.**
  - Zero unique finds in OrbiSearch. Adds 41% of misses on top of Prospeo alone, but only 26% after Prospeo + Icypeas (14% in North America) — recomputed from [OrbiSearch CSV](https://orbisearch.com/research/email-finder-benchmark-2026.csv).
  - 2% of the hardest-629; 9.3% FP — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark); 11.2% hard bounce — [agentjesse reading of Dropcontact](https://agentjesse.ai/blog/best-email-finder-tools).
  - Clay SMB confidence 97.58% — [Clay](https://www.clay.com/blog/work-emails-by-segment).
  - Domain Search returns every public address on a domain with its source — [Hunter](https://hunter.io/domain-search).
- **LeadMagic.**
  - Best SMB coverage in Clay's test (89%) — [Clay](https://www.clay.com/blog/work-emails-by-segment); "strong on SMB" (no data) — [closed:in](https://www.closedin.io/resources/clay-waterfall).
  - But: 1 unique find in OrbiSearch, and only 9% of North American misses after Prospeo + Icypeas — recomputed. 22.6% real rate with 10.6% hard bounce — [agentjesse reading of Dropcontact](https://agentjesse.ai/blog/best-email-finder-tools). Excluded from Anymail Finder's test over billing/access issues — [Anymail Finder](https://anymailfinder.com/email-finder-benchmark).
  - Plans now from $99/month for 5,000 credits — [LeadMagic](https://leadmagic.io/product/email-finder). A July 2026 review still lists $49 for 2,000 — [ColdIQ](https://coldiq.com/blog/best-email-enrichment-apis). Prices conflict; the September notes found no true PAYG.
- **Datagma.** Highest SMB confidence in Clay's test (97.70%) — [Clay](https://www.clay.com/blog/work-emails-by-segment). 47.8% in a 2024 test (stale) — [Kevin Y.](https://www.linkedin.com/posts/kevin-y-419a91202_i-tested-6-of-the-largest-b2b-email-finding-activity-7251592659562049538-ZgtO).
- **People Data Labs.** 33.7% overall but 51.6% in North America; 1 unique find — [OrbiSearch](https://orbisearch.com/research/email-finder-benchmark) and recomputed CSV.
- **Wiza / ContactOut.** Highest recruiting hit rates (55.2% and 48.2%), but only ~13–15% of hits carried a work-domain address — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/). They need a public LinkedIn slug; our roster's Short mode returns hidden profile IDs (`super-waterfall-payg-2026-09-11.md`).
- **Dropcontact.** 54.9% in its own test; 69.4% / 5.1% FP in Anymail Finder's. No database, and it does not find merchants or self-employed people — [Dropcontact blog](https://www.dropcontact.com/blog/20-email-finder-tools-2025). Subscription only (Starter $79 for 500, per the September notes).
- **Pricing drift since our September notes.** Findymail now starts at $99/month for 5,000 finder credits; "comparisons still quoting a $49 tier for 1,000 credits… are out of date" — [Mailsfinder](https://mailsfinder.com/blog/best-email-finder-tools). Wiza Starter is $49/month for 100 emails — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/); our September notes recorded a separate $50 API pack for 2,000.

### Inferences
**Proposed order, cheapest and cleanest first.** Every paid rung continues to the next if our SMTP check fails, and the "accept" rule on catch-all domains is stricter.
- **Rung 0 (free, before any vendor).** If our convention step only tries the one learned pattern, try every common pattern with SMTP before paying anyone. This was open question 3 in `email-waterfall-providers-2026-09.md`. It copies what a 4th pattern vendor would do on non-catch-all domains.
- **Rung 4: Icypeas.** Bake it off against Enrow on our catch-all residual using free credits and keep one. It is the cheapest tool with the lowest false-positive rate. Its value is the catch-all resolution our tools may lack. If both look similar, keep the one with the lower bounce rate on a seed send, because the February 2026 Google patch may have changed who still resolves Workspace catch-alls.
- **Rung 5: Apollo API, or FullEnrich if Apollo's billing is not pay-per-found.** This is the only rung from a different architecture. It is the strongest evidence of unique finds after pattern tools (Apollo +40% of what is left in OrbiSearch, 29% of the hardest contacts). Every return must pass SMTP. On catch-all domains, accept only if a second source agrees.
- **Rung 6: Hunter (Email Finder plus Domain Search on the account's domain).** A low-prior test (zero unique finds on tech lists). Its case is specific to property management: PM firms often publish staff on team pages, and Hunter crawls public pages with sources. Our own team-page scrape may do the same for free; check that before paying.
- **Rung 7 (optional): Wiza.** Only for people whose public LinkedIn slug we hold. It is the most expensive and the work-email yield is likely low.

**Cheapest-first vs highest-yield-first.** For pay-per-found rungs with continue-on-verify-fail, final coverage is the same either way ([Clay](https://www.clay.com/guides/waterfall-enrichment)), so cheapest-first minimizes cost. The exception is catch-all domains. There verification cannot fail, so put the lowest-false-positive provider first (Icypeas and Enrow at ~1% before Apollo or FullEnrich at 4–6.5%).

**Expected yield on the ~240 people with no email (low confidence).**
- On tech lists, rungs 4–7 add about 1–5 points of total coverage ([OrbiSearch](https://orbisearch.com/research/email-finder-benchmark) best-first chain; [Unify](https://www.unifygtm.com/explore/waterfall-enrichment-b2b-contact-data); [closed:in](https://www.closedin.io/resources/clay-waterfall)).
- Our last two rungs recovered ~16% of what was left.
- A planning range of 10–25% of the 240 (about 25–60 emails) is plausible, mostly from the database rung. Measure it before buying anything beyond free credits.

**Leasing agents (~31% find) are the weakest case for databases.** They turn over fast, are junior, and are less often on LinkedIn, so stored records for them are more likely stale. Their residual is more likely shared or role inboxes (e.g., leasing@) than a personal mailbox any finder can supply.

### Gaps
- Whether Apollo's API charges on a miss, and its effective $/found at our volume, was not verified.
- No test anywhere measures any candidate on property-management staff, leasing agents, or US firms with 11–50 staff.
- Enrow has no per-contact overlap data in any public dataset, so its uniqueness against Findymail and Anymailfinder is unknown.
- FullEnrich's US-only and small-firm performance is not published. The only SMB figure (65–75%, US 50–500 staff) has no N (`email-finder-quality-evidence-2026-09-11.md`).

## Q5. Evidence specific to real estate / property management, local SMB, thin-footprint staff — and accuracy/bounce on small businesses

### Takeaway
No email-finder benchmark targets property management or real estate. The little SMB evidence that exists points one way. Stored databases lose coverage and accuracy at small and local firms (14–19-point accuracy drops on a startup segment). Pattern + SMTP checks and first-party website scraping hold up better. Clay's "SMB" test (<500 staff) still shows 96–98% confidence for the top pattern tools.

### Cited Findings
- On a 750-contact startup segment, live-SMTP pass rates fell to Hunter 71.2%, Apollo 58.9%, Snov 54.2% (vs 85.2 / 76.1 / 72.8 on the full 5,000), a 14–19-point drop (VENDOR-RUN by BounceGuard) — [Causo](https://hub.causo.ai/guides/email-finder-accuracy-compared-2026).
- Apollo, Hunter and most standard finders "get progressively worse" for local service businesses and real estate professionals. Scrapers (Google Maps, Zillow agent pages) outperform there — [Alex Berman](https://alexberman.com/best-email-finder-software) (practitioner opinion, no data).
- "Database tools do better on large, well-documented companies, and pattern tools do better on small ones nobody has indexed… If it is founders at 30-person companies, buy method" — [Mailsfinder](https://mailsfinder.com/blog/best-email-finder-tools) (a pattern-tool vendor).
- Hunter: very small companies have less public data; for them Bulk Domain Search works better than matching a named contact — [Hunter help](https://help.hunter.io/en/articles/15921145-faqs-about-finding-emails-in-hunter). Only 18.7% of ~905k company websites list any email — [Hunter blog](https://hunter.io/blog/how-to-find-someones-email-address/).
- Clay's SMB test (<500 staff, described as "tech startups and established manufacturers"): seven providers scored above 96% confidence and LeadMagic reached 89% coverage — [Clay](https://www.clay.com/blog/work-emails-by-segment). This is not local service SMB.
- Anymail Finder on US SMB: 40–55% valid hit rate, and ~30% combined bounce when "Risky" results are used (reviewer aggregate, no N) — [SyncGTM](https://syncgtm.com/blog/anymail-finder-review-2026).
- Apify has a Google Maps actor for property managers and other real-estate types. It crawls homepage, contact, about and team pages for emails, verifies with MX + SMTP, and flags catch-all and role-based addresses. It notes many such sites use contact forms instead of listing emails — [Apify realtor-lead-scraper](https://apify.com/muhammadafzal/realtor-lead-scraper/api/javascript).
- LeadMagic has a real-estate use-case page (property owners) with no coverage numbers (marketing) — [LeadMagic](https://leadmagic.io/use-cases/email-finder-for-real-estate).
- Dropcontact does not find merchants, self-employed people or public services — [Dropcontact blog](https://www.dropcontact.com/blog/20-email-finder-tools-2025).
- Turnover context: 20.6% of US workers have a year or less of tenure (BLS, via Pin); 28% of email lists go bad yearly (ZeroBounce 2025, via Pin) — [Pin](https://www.pin.com/blog/email-finder-vendor-audit/).
- From our September notes: Icypeas flagged weak for US Main-Street firms; BetterContact reported weaker under 20 staff; Tomba drops outside tech and SaaS (`email-finder-quality-evidence-2026-09-11.md`). At 11–50 staff, Apify's email mode returned company-domain addresses for 4 of 119 profiles (`super-waterfall-payg-2026-09-11.md`).

### Inferences
- For small property-management firms, the biggest source of genuinely new addresses may be first-party: staff or team pages on the firm's own site, plus role inboxes. These are what Hunter and the Apify actors index. Running that scrape ourselves before paying Hunter is the MVP test.
- Small PM firms often use {first}@ (49.9% of companies overall, per [Hunter](https://hunter.io/blog/how-to-find-someones-email-address/)). That is exactly what our convention + SMTP step already resolves on normal domains, so paid finders matter mostly on catch-all domains and for non-standard addresses.
- Bounce risk is higher on small-firm finds from stored databases (startup-segment drops above). Every Apollo or FullEnrich find needs our SMTP check, and catch-all finds need a second-source agreement rule.

### Gaps
- No benchmark covers property management, real estate, local service SMBs, or a US 11–50-staff split. Every test above is tech, SaaS or Sales Navigator decision-makers.
- No data on leasing-agent or junior-staff coverage for any finder.
- No Reddit or practitioner thread with measured per-rung gains on SMB or local lists was found (a direct r/coldemail search returned nothing).
- BounceGuard's primary page was not fetched. Its startup-segment numbers come from a secondary summary.
