# Aimfox: is it credible enough to carry a LinkedIn seat? (2026-09-17)

Why this exists: in `linkedin-outreach-alternatives-2026-09-17.md` Aimfox came second overall and
first among the cheap options. It was set aside on one line, "you cannot build the message sequence
from code", plus a thin operational record. This document tests both claims properly, and tests the
only question that matters: whether the company behind it is real, durable and safe enough to hold
one of our two LinkedIn seats.

Method: vendor legal pages, the shipped API documentation bundle, the help centre and the status
page first. Registry and archive records second (Verisign RDAP, Wayback CDX, HTTP headers). Review
platforms, AppSumo Q&A, Product Hunt and practitioner posts third. Every fact carries a URL and the
date it was read. **"Not found" means we looked and did not find it, not that it does not exist.**
Nothing here required an account, a trial, or a form submission. Scored on the same ten rows as
`swarmhit-reliability-2026-09-17.md` so the three vendors compare. Integration needs come from
`../process/11-linkedin-heyreach.md`.

---

## (a) Verdict, one screen

**Neither seat now. Both plausible later, and sooner than Swarmhit.** Aimfox is a real company with
a real product, and it fails our test for a completely different reason than Swarmhit did. Swarmhit
failed on "does this vendor exist in twelve months". Aimfox passes that test comfortably. It fails
on **fit and on data posture**.

Five facts decide it.

1. **The sequence gap is smaller than we recorded, and now has a named workaround.** Message copy
   lives in first-class **Templates**, and templates are fully API-writable: `POST /templates` and
   `PATCH /templates/:template_id` for `NOTE_TEMPLATE`, `MESSAGE_TEMPLATE` and `INMAIL_TEMPLATE`
   (docs.aimfox.com/api, read 2026-09-17). The help centre states that editing a global template
   reaches "only unscheduled profiles" in a running campaign
   (help.aimfox.com/en/articles/9405982-templates, read 2026-09-17). So **structure is paste-once
   and permanently manual; copy is writable from code.** That is materially better than "blocked".
2. **But Aimfox's own docs say the no-note branch does not run follow-ups.** Verbatim: *"If a
   connection request is sent without a note and the recipient connects, the sequence will
   automatically stop to prevent unnecessary follow-ups."*
   (help.aimfox.com/en/articles/9409015-how-aimfox-campaigns-work, read 2026-09-17). **Four of our
   eight campaigns are the `no-note` variants.** If that sentence is literal, half the design in
   `11-linkedin-heyreach.md` does not exist on this platform. This is the single biggest unknown and
   it is cheap to settle.
3. **There is no DPA, no subprocessor list and no security page, and the privacy policy is dated
   17 January 2023.** `/dpa`, `/gdpr`, `/security`, `/subprocessors`, `/trust`, `/sla` all return
   404 on aimfox.com (direct fetch, 2026-09-17). The privacy policy is visibly recycled from the
   group's Instagram follower-growth product: it talks about followers, "spam, fake, or inactive
   followers" and testimonials, and says servers are "in the USA and Serbia". We would be handing
   over two real LinkedIn logins and the full body text of every prospect reply under a 2023
   document written for a different product. HeyReach's DPA names AES-256-GCM, TLS 1.2+, AWS and a
   15-day backup retention. Swarmhit's DPA at least incorporates the SCCs. Aimfox has neither.
4. **Aimfox asks you not to use LinkedIn manually while campaigns run.** Verbatim: *"Avoid manual
   activities like searching for and interacting with profiles on LinkedIn while Aimfox campaigns
   are running, as these actions can trigger LinkedIn flags."* (same article). Our two seats are
   Luka's and Mahan's real, daily-use accounts. HeyReach makes no such demand. That is an
   operational incompatibility with seats 1 and 2 specifically, and it points at Aimfox being an
   **avatar and rented-seat vendor rather than a founder-seat vendor**.
5. **The IP story has three mutually inconsistent versions and no provider named.** The help centre
   says a **shared pool**: "over 60 countries worldwide, distributed over more than 10.000 IP
   addresses", where you pick a *login location*
   (help.aimfox.com/en/articles/10080153, read 2026-09-17). The `/agency` marketing page says
   "Residential IP addresses". The AppSumo listing says "Dedicated IP address for each LinkedIn
   account" (appsumo.com/products/aimfox/, read 2026-09-17). The words *residential*, *datacenter*
   and *fingerprint* appear **zero times** in the 72-endpoint API documentation bundle. No provider
   is named anywhere. This is the same shape of gap as Swarmhit, except Aimfox at least publishes an
   egress IP to whitelist for bring-your-own proxies (91.143.219.238).

Against that, five things are genuinely good, and are the reason the file stays open.

- **Warm-up is the best documented in this entire category.** Fast (7 days), Medium (14), Slow (30),
  a custom starting goal, per account, and warm-up limits that are independent of the weekly limits.
  Exposed to the API as `warmup.enabled`.
- **Per-seat weekly limits are readable and writable over the API.** `GET`/`PATCH
  /accounts/:account_id/limits`, minimum 1, maximum 1000, vendor recommends 50 to 200. HeyReach's
  are UI-only. We could enforce the week's quota server-side.
- **Webhook retries are documented**, which our earlier note said they were not: 6 attempts at
  1 minute, 5 minutes, 30 minutes, 1 hour, 6 hours, 1 day (docs.aimfox.com webhooks page).
- **The integration surface is the most complete of any vendor we surveyed**: an official n8n
  community node pair (`n8n-nodes-aimfox`, action plus trigger, auto-registering webhooks), a
  Zapier app, an MCP server with OAuth, and documented Smartlead and Clay paths.
- **The company is verifiable in every direction Swarmhit was not.** Named founders with live
  LinkedIn profiles, a named parent company, a named CTO, dated launch posts, 185-ish third-party
  reviews across five platforms, and a #1 Product of the Day.

**The single biggest unknown:** whether a connection request sent **without** a note runs its
follow-up message sequence. Their own documentation says it stops. Four of our eight campaigns
depend on it. Nothing else on this list would matter if that one is confirmed broken.

**What would change the answer.** All three of: the no-note branch confirmed working on a trial;
a signed DPA with a subprocessor list naming the proxy provider and the cloud region; and a flow
confirmed to reference the **global** template id, so `PATCH /templates/:id` pushes a copy revision
to a live campaign without a dashboard visit. Get those three and Aimfox becomes the obvious vendor
for **seats 3 through 10**, at 62% of HeyReach's price with a better limits API. Earliest sensible
re-look: **2027-01**, when the LinkedIn channel needs volume our two founder accounts cannot supply.

**The free win, regardless of vendor.** Aimfox publishes the clearest warm-up ramp in the category
and enforces it server-side. Port the shape into our HeyReach adapter now: start a new or
reactivated seat at 100 per week, hold there for two weeks, ramp to 200 over 30 days, and distribute
sends irregularly across the week rather than evenly. That costs nothing and does not require
switching anything.

---

## (b) Reliability scorecard: Aimfox vs Swarmhit vs HeyReach

Scored 0 to 5 on evidence, not impression. Same ten rows as the Swarmhit report. HeyReach and
Swarmhit figures are carried over unchanged from
`linkedin-outreach-alternatives-2026-09-17.md` and `swarmhit-reliability-2026-09-17.md`.

| # | Row | Aimfox | Evidence | Swarmhit | HeyReach |
|---|---|---|---|---|---|
| 1 | **Entity transparency** | **4** | Full legal entity in the Terms (SocialGrowth LLC FZ, Meydan Grandstand 6th floor, Nad Al Sheba, Dubai) and in the site footer. Parent company named publicly by the CEO himself: *"the company (what is now Constellation, parent company of Aimfox)"*. Founders fully named and live on LinkedIn: Aleksandar Besarović (CEO, co-founder), Nikola Cicmil (CTO, co-founder), Božidar Nikolić (PM). LinkedIn company page exists (`aimfox-official`). Against: no imprint or legal index page; Trustpilot's claimed profile lists the contact country as **United States** while the Terms say UAE and the privacy policy says servers in USA and Serbia; the legal entity is named after the group's *Instagram* product, not this one | **3** | **4** |
| 2 | **Age and track record** | **4** | Wayback holds a LinkedIn-automation landing page at aimfox.com from **2021-10-27**; open beta shipped **2023-08-22** (Constellation's own project page and the PM's launch post); ~3,394 archived URLs under the domain. Parent Constellation trading since 2017 with two prior products. Domain registered 2015-07-10 (RDAP), previously a brand-for-sale parking page in 2017. Caveat: **the API and webhooks are only ~10 months old**, launched the week of 2024-11-20 by the CEO's own account on AppSumo | **1** | **4** |
| 3 | **Funding or revenue signal** | **2** | Bootstrapped, **no funding record found**, no ARR published. Positive signals: three years of trading, paid plans, an agency tier, and a rented-profile product at $129/profile. Negative signal: growth has been partly funded by **lifetime deals on at least two marketplaces** (AppSumo, RocketHub), which is cash now against a permanent support liability, and the AppSumo Q&A shows exactly that liability playing out. Third-party directory claims 9 employees and a $2.5M bootstrapped valuation (adamgtm.com, AI-generated, treat as weak) | **1** | **4** |
| 4 | **Named customers** | **3** | Named testimonials attached to real companies: Marc Gaudett (Head of Partnerships, **Instantly**), Jessica Looney (Enterprise AE, **Chargebee**), Xavier C. (Founder, **OneAway**), Colton (Founder, **Jumper Media**), plus Jay Feldman, Roy Ripper, Dave Menjura, Bryan Seton, Balsa Kosic. A **joint webinar with Instantly** on 2026-01-21 (Besarović and Hans Dekker) and webinars with Morgan J. Ingram and Lead Gen Jay. One unprompted practitioner post naming Aimfox in an agency stack (Belmin Karalija, Nomad Visionaries Group, 2026-02-04). Against: **zero written case studies with numbers**, and the "10,000 outreach experts" figure has nothing behind it | **1** | **4** |
| 5 | **Third-party reviews** | **4** | Roughly **185 dated reviews across five platforms**: G2 4.7 / 37-38, Capterra 4.7 / 21 (90% positive sentiment), Trustpilot 4.5 / 28, AppSumo 4.1 / 59, Product Hunt 41 reviews plus **#1 Product of the Day, #1 of the week, #3 of the month** for 2024-12-17 with 1,309 upvotes. Negatives are readable and dated. Two caveats: an Aimfox employee's public LinkedIn states she *"Led review acquisition strategy across G2, Trustpilot, and Capterra"* and *"Maintained a 4.8 average rating across platforms"*, so the base is solicited; and **Reddit is effectively empty** despite a #1 PH launch | **0** | **4** |
| 6 | **Changelog and release discipline** | **3** | **No changelog** (`/changelog` 404, sitemap empty), **no OpenAPI spec**, no versioning beyond the `/api/v2` path, and **zero occurrences** of *deprecat*, *sunset*, *sandbox* or *idempot* in the 72-endpoint docs bundle. Against that: a public roadmap and ideas board (`aimfoxroadmap.ideas.userback.io`), help articles carrying real dates (Smartlead 2026-01-26, MCP 2026-02-12, Clay 2026-02-26, API 2026-07-24), and a **verifiable delivery record**: 4 of the 5 features promised at the PH launch for Q1 2025 (Sales Navigator, drip, multi-account campaigns, reactions and endorsements) are shipped and documented. Documentation defects are real though: the Clay article cites `/leads/recent` and `/leads/search`, neither of which exists (the API has `/analytics/recent-leads` and `/leads:search`); the webhook body field is `integrations` in prose and `integration` in the example; the limits `id` is a UUID in one response and an integer in the next; and the trial is "7-day" on `/about` and "14-day" on `/pricing` | **1** | **3** |
| 7 | **Status page and incident history** | **2** | `status.aimfox.com` is real and hosted on incident.io, but it monitors only **two components, Website and App. There is no API monitor**, and the API is the thing we would depend on. Window shown is Jun 2026 to Sep 2026 at 100% with **zero incidents ever posted**. Meanwhile two real incidents are documented elsewhere and absent from it: a **30-minute scheduled downtime on 2026-03-02**, acknowledged only in a Trustpilot reply dated 2026-03-09, and a **two-week inbox-sync outage in January 2025** affecting multiple users, visible only in AppSumo Q&A. A 100% number that omits known outages is worse than no page | **3** | **4** |
| 8 | **Security posture** | **1** | **No DPA. No subprocessor list. No security or trust page. No SOC 2, no ISO 27001. No SLA.** All six paths 404. The **privacy policy was last updated 2023-01-17**, three and a half years stale, and is visibly recycled from the group's Instagram follower-growth product. Servers "in the USA and Serbia", **no cloud provider or region named**; the entity is in Dubai and Trustpilot lists the contact country as the US. SCCs "can be provided upon request". Retention capped at 2 years. The Terms require the LinkedIn **username and password**, "securely encrypted according to the latest industry standards" with no algorithm named. AppSumo's listing asserts "GDPR compliant" with nothing behind it. The one thing better than Swarmhit: the privacy policy does name its processors (Chargebee, Stripe, Braintree, PayPal, Apple Pay, Intercom, Customer.io, SendinBlue, GA4, Fullstory, Tapfiliate, Google Ads), which is an implicit subprocessor list Swarmhit never publishes | **2** | **3** |
| 9 | **Safety architecture proof** | **3** | Strongest warm-up documentation in the field (Fast 7 / Medium 14 / Slow 30 days, custom starting goal, per account, independent of weekly limits) and **weekly limits writable over the API**, which HeyReach cannot do. Hard 200/week cap enforced by Aimfox itself, documented cooldown behaviour, deliberately irregular intra-week distribution, a two-week ramp, a **passwordless path** via the "LinkedIn Session Manager" Chrome extension, bring-your-own proxy with a published egress IP, and an `account_logged_out` webhook so a dead seat is detectable. Against: the IP pool is **shared and its type is asserted three different ways** (see verdict point 5), **no per-seat fingerprint statement anywhere**, **no checkpoint API at all**, and the Terms' primary connect path is still username and password | **2** | **3** |
| 10 | **Support** | **3** | Channels: `team@aimfox.com`, `support@aimfox.com`, Intercom live chat in-app and on the docs, Slack onboarding on the Agency plan. Claims "24/7 Support" on `/pricing` and "Phone Support, 24/7 (Live rep), Chat" on Capterra. The record is **observable and mixed**: support staff named positively by individual reviewers across 12+ months (Ksenija, Tamara, Marija), one bug "fixed within an hour" (Capterra, 2025-12-16), the founder personally intervening on a 1-star Trustpilot review (2026-01-28), and a vendor reply on Trustpilot within 9 days. Against: a documented **two-week failure** to resolve the Jan-2025 inbox outage despite daily contact; *"Don't bother waiting for the devs"*; *"actions from support take a long time"* (2026-06-15); **no published response-time target at any tier and no uptime SLA anywhere** | **1** | **3** |
| | **Total** | **29 / 50** | | **15 / 50** | **36 / 50** |

**Read the shape, not the total.** Aimfox and HeyReach are within 7 points and the gap sits almost
entirely in **two rows: security posture (1 vs 3) and status/incident honesty (2 vs 4)**. On rows 1,
2 and 5, company reality and review evidence, they are level. On row 9, safety, Aimfox is ahead on
warm-up and limits and behind on IP proof and checkpoints. That is a very different failure mode
from Swarmhit, which lost 19 of 25 points on rows engineering cannot fix. **Aimfox's deficits are
fixable by the vendor in a quarter: publish a DPA, publish a subprocessor list, monitor the API on
the status page.** Ask for exactly those three things.

---

## 1. The company

| Fact | Value | Source | Read |
|---|---|---|---|
| **Legal entity** | **SocialGrowth LLC FZ**, Meydan Grandstand 6th floor, Meydan Road, Nad Al Sheba, Dubai, U.A.E. Confirmed in the Terms opening line and in the site footer, "© 2026 SocialGrowth LLC FZ" | aimfox.com/terms; aimfox.com/pricing footer | 2026-09-17 |
| **Entity name provenance** | "SocialGrowth" is the group's **Instagram** product, launched 2017-04-05. The LinkedIn tool trades under a legal entity named after a different product. This also explains the recycled privacy policy | constel.co | 2026-09-17 |
| **Parent company** | **Constellation** (constel.co). Stated publicly by the CEO on LinkedIn: *"I started the company (what is now Constellation, parent company of Aimfox) alongside Nikola Cicmil when I was 24 years old"* | linkedin.com/posts/aleksandar-besarovic_..._7300600043760189440 | 2026-09-17 (post 2025-02-26) |
| **Sister products** | **SocialGrowth** (Instagram growth SaaS, launched 2017-04-05, "10.000 Active Users") and **TweakBox** ("the world's largest Sideloading App Store, since 2015", "190M registered users"). All three are platform-terms-adjacent businesses. Group claim: "our products have helped over 80.000 customers" | constel.co | 2026-09-17 |
| **Founders** | **Aleksandar Besarović**, CEO and co-founder, `linkedin.com/in/aleksandar-besarovic`, 9,274 followers. **Nikola Cicmil**, CTO and co-founder. School friends; co-founded Constellation in 2017. Besarović previously EY Fraud Investigation and Dispute Services (2015-2017), Bachelor's in International Law, University of Belgrade, 2014 | theorg.com/org/constellation-2; netokracija.rs 2023-08-25; LinkedIn | 2026-09-17 |
| **Other named staff** | **Božidar Nikolić** (Product Manager, posted the beta launch and authors the Avatars help article), **Igor Cijan** (Product Marketing), **Ksenija Stanković** (Strategic Account Manager, runs the Done-For-You program and review acquisition), **Teodora Kostichevska** (help centre author), **Luka Jovanovic**, **Damjan Martinov** (Product Hunt makers). **Every one of these resolves to a real, findable profile.** Contrast Swarmhit, where 4 of 5 staff were first-name only | producthunt.com/products/aimfox; LinkedIn | 2026-09-17 |
| **Founding and launch timeline** | Constellation founded 2017 (TheOrg: "from September 2017"). Aimfox development began ~2021 (Netokracija, 2023-08-25: "in the previous two years this team focused on developing AimFox"). CEO's own dating: *"Since we started Aimfox in early 2022"* (Product Hunt, 2024-12-17); TheOrg records him as CEO of Aimfox "since June 2022". **Open beta live 2023-08-22.** API and webhooks shipped the week of 2024-11-20. Product Hunt launch 2024-12-17 | Multiple, above | 2026-09-17 |
| **Resolving the 2022-vs-2024 conflict in our earlier note** | Both were partly right and both were incomplete. Work started ~2021, the company was formed around the product in early-to-mid 2022, the public beta was **2023-08-22**, and the mainstream launch was **2024-12-17**. Third-party claims of "launched 2015" (fahimai.com) are the *domain's* registration year and are wrong about the product | RDAP; Wayback; constel.co | 2026-09-17 |
| **Domain age** | `aimfox.com` registered **2015-07-10T04:41:32Z**, expires **2027-07-10**, last changed 2026-06-10, Cloudflare nameservers, clientTransferProhibited. Wayback: an unrelated "Online Engine Service" in 2007, a **Brandroot brand-for-sale parking page in 2017**, and the first LinkedIn-automation landing page on **2021-10-27**. Note the registration currently runs **under a year forward** | rdap.verisign.com; web.archive.org CDX | 2026-09-17 |
| **Headcount** | LinkedIn company page and directories put it around **9 to 10**, distributed across **Serbia and the Philippines**, with Constellation named as the largest talent source. A third-party affiliate blog claims 38 full-time staff; treat that as unverified marketing. **Plan for a team of roughly ten** | linkedin.com/company/aimfox-official; adamgtm.com; fahimai.com | 2026-09-17 |
| **Funding** | **Not found.** No Crunchbase round, no investor, no press release. Presented as bootstrapped and self-funded across every source found | Multiple | 2026-09-17 |
| **Payment processing** | **Chargebee** for subscription management; **Stripe, Braintree, PayPal, Apple Pay** for billing. Corroborated independently by the API docs, whose example responses expose live Chargebee plan objects (`Basic-USD-Monthly`, `Agency-USD-Yearly`, `trial_period: 14`) | aimfox.com/privacy; docs.aimfox.com/api | 2026-09-17 |
| **Pivots or renames** | **None found for Aimfox itself.** No entity change, no rebrand, no governing-law switch. This is the row where Aimfox is unambiguously stronger than Swarmhit, which re-papered its operating entity inside four months | Terms history, archive | 2026-09-17 |

---

## 2. Product maturity

### 2.1 The API surface, counted

Pulled from the shipped documentation bundle (`docs.aimfox.com/assets/index-CQtrsG4p.js`), which
carries the full route definitions, so this is an exact count rather than an estimate.

- **72 documented endpoints across 13 groups**: Seats (2), Workspaces (4), White Label (2),
  Tokens (1), Accounts (5), Analytics (2), Blacklist (7), Campaigns (13), Labels (4), Leads (11),
  Messages (12), Templates (5), Webhooks (4).
- Base `https://api.aimfox.com/api/v2`, `Authorization: Bearer`, **keys do not expire**, **60
  requests per minute across all endpoints**, 429 on exceed.
- **Two key classes, normal and Master.** Mixing them returns a `500`, and the docs say so plainly
  in the introduction. That is honest, and also a design smell.
- **No OpenAPI or JSON spec published.** `/openapi.json`, `/llms.txt`, `/sitemap.xml` and every
  other probe on docs.aimfox.com return the SPA shell. The docs are a single-page app.
- Server signature on the API is `x-powered-by: Express`. The dashboard and the status page are on
  **Vercel**. No cloud region is disclosed anywhere.

**Keyword census across the whole docs bundle** (this is the fastest read on maturity):

| Term | Occurrences |
|---|---|
| `sequence` | **0** |
| `idempot*` | **0** |
| `sandbox` / `test mode` | **0** |
| `deprecat*` / `sunset` | **0** |
| `X-RateLimit` | **0** |
| `HMAC` / `signature` | **0** |
| `residential` / `datacenter` / `fingerprint` | **0** |
| `warmup` | 2 |
| `retry` / `retries` | 12 (all in the webhook retry ladder) |

### 2.2 The two questions we came to answer

**Can campaigns be created and started from code? Yes, fully.**

| Capability | Endpoint | Note |
|---|---|---|
| Create | `POST /campaigns` | Requires `outreach_type` (`connect`, `inmail`, `drip`). Optional `name`, `type`, `uses_connection_note`, `inmail_optimization`, `no_pfp`, `exclude_active_targets`, `exclude_previous_targets` |
| Start / pause | `PATCH /campaigns/:campaign_id` with `{"state":"ACTIVE"}` or `{"state":"PAUSED"}` | Only two states |
| Delete | `DELETE /campaigns/:campaign_id` | **HeyReach has no delete endpoint at all** |
| Update | `PATCH /campaigns/:campaign_id` | Body accepts `name`, `state`, `target_count`, `exclude_active_targets`, `exclude_previous_targets`. **Nothing sequence-shaped** |

Two of those flags are worth naming: **`exclude_active_targets`** and
**`exclude_previous_targets`** are exactly the cross-lane exclusion we currently have to enforce
ourselves before every dispatch. Aimfox does it server-side, per campaign, as a boolean.

**Can the sequence be created or edited from code? No, confirmed a second way.**

The Create Campaign description says it verbatim: *"Note that this request only creates the campaign
itself, the audience, schedule, and connection flows will need to be configured separately through
the Aimfox dashboard."* The `flows` array in the response confirms the shape: a new campaign comes
back with one `PRIMARY_CONNECT` flow named "Connection Flow A" with `flow_message_templates: []`,
and **there is no endpoint anywhere in the 72 that writes to it.** The string `sequence` appears zero
times. This is not an undocumented endpoint waiting to be found, the way `StartCampaign` was on
HeyReach. It is a stated product boundary.

### 2.3 What that actually costs us, and the workaround

This is the section the earlier report got wrong by omission. The gap is real but it splits in two.

| Layer | On Aimfox | Verdict |
|---|---|---|
| **Sequence structure** (step count, delays, note vs no-note, branch wiring, accept-check wait) | Dashboard only. Built once per campaign, by hand | **Paste-once, permanently manual.** `campaign_reconcile.py` loses `set_sequence`. WPL3's reason to exist goes |
| **Message copy** (the approved text of note, message 1, 2, 3) | **Templates are first-class and API-writable.** `POST /templates` with `{name, type, message, ai}`; `PATCH /templates/:template_id` edits `message` in place. Types: `NOTE_TEMPLATE`, `MESSAGE_TEMPLATE`, `INMAIL_TEMPLATE`. InMail templates add `subject` | **Writable from code**, conditionally. See the caveat below |
| **Per-lead personalisation** (`{{outreach_hook}}`) | `POST /campaigns/:id/audience/multiple` with `profiles:[{profile_url, custom_variables:{...}}]`, read back at `GET /campaigns/:id/custom-variables`. Per-profile `failedReason` on rejection (`blocked`, `locked`, `miningFailed`, `noPFP`, `alreadyConnected`, `notLead`, `closed`) | **Clean, and better than HeyReach's opaque failures** |

**The caveat that decides whether the workaround holds.** The help centre says two things that sit
in tension:

- *"Edits made during campaign setup will only affect that specific campaign, ensuring that other
  campaigns using the same template remain unchanged."*
- *"When editing templates during an active campaign, it is recommended to pause the campaign first
  to ensure updates are applied correctly. Changes will not affect profiles already scheduled for
  connection requests; only unscheduled profiles will receive the updated template."*
- *"Creating separate templates with distinct names is also recommended ... to avoid unintended
  global edits."*

Read together: a template edited **from the Templates page** propagates globally to every campaign
using it, reaching unscheduled profiles. A template edited **inside the campaign builder** forks a
campaign-local copy. The API's own template object supports that reading, since it carries
`original_id` and `edited` fields, which is exactly what a copy-on-edit model looks like.

**So the copy pipeline survives, if and only if each flow references the global template id.** The
procedure becomes: `PATCH /campaigns/:id {"state":"PAUSED"}`, `PATCH /templates/:template_id` with
the new copy, `PATCH /campaigns/:id {"state":"ACTIVE"}`. That is fully automatable from
`campaign_reconcile.py`. **This must be proven on a trial before anyone plans on it** (test step 6).

**One structural simplification worth banking.** Aimfox supports **two primary flows per campaign**
as a native split test. Our eight campaigns are four lanes times note / no-note, so on Aimfox they
collapse to **four campaigns with two flows each**. That halves the manual build. The costs: a
target locks to one flow on first committal action and cannot be reassigned, and **a flow cannot be
removed once the campaign has started.**

### 2.4 Webhooks

| Item | Aimfox |
|---|---|
| Management | `GET` / `POST` / `PATCH` / `DELETE /webhooks` |
| Events | **17**: `account_logged_in`, `account_logged_out`, `new_connection`, `view`, `connect`, `accepted`, `inmail`, `message`, `new_reply`, `reply`, `inmail_reply`, `lead_label_added`, `campaign_ended`, `campaign_created`, `campaign_started`, `inbox_event`, `campaign_reply` |
| Reply text | **Yes.** Inbox and reply events carry `sender`, `recipient`, `conversation_urn`, `message_urn` and **`body`** |
| Reply split | `new_reply` = all replies, `reply` = first only, `campaign_reply` = campaign-scoped. Cleaner than HeyReach's two-way split |
| **Retries** | **Documented: 6 attempts, at 1 min, 5 min, 30 min, 1 hour, 6 hours, 1 day.** Our earlier note said "not documented". Correct that |
| Auth | **No HMAC and no signature of any kind.** Instead an optional per-webhook `headers` object, e.g. `{"Authorization": "Bearer 123"}`. Weaker than a signature, stronger than HeyReach's nothing |
| Delivery log | **Not found.** No endpoint to list or replay deliveries. Swarmhit has both |

### 2.5 Official integrations

| Integration | Status | Evidence |
|---|---|---|
| **n8n** | **Official community node pair.** `n8n-nodes-aimfox` installs an **Aimfox** action node and an **Aimfox Trigger** webhook node. The trigger auto-registers and deregisters via `POST /webhooks` when the workflow activates. Credential type "Aimfox API", verified against `/accounts` | help.aimfox.com/en/articles/13859154 |
| **Zapier** | **Official published app**, live on zapier.com with its own integration directory pages | help.aimfox.com/en/articles/10103978; zapier.com/apps/aimfox |
| **MCP server** | **Official, OAuth-based**, with setup articles for Claude, Cursor, Codex and Raycast dated **2026-02-12**. Exposes the API routes as tools (`list_accounts`, `get_account_limits`, `set_account_limits`, and more) | help.aimfox.com/en/articles/13051648 |
| **Clay** | **Not native.** It is Clay's generic HTTP API enrichment pointed at the Aimfox API with a Bearer header. **And the article's example endpoints are wrong**: it cites `/leads/recent` and `/leads/search`, while the API actually has `/analytics/recent-leads` and `/leads:search` | help.aimfox.com/en/articles/13860810, dated 2026-02-26 |
| **Smartlead** | Documented two-way integration, create Aimfox campaigns from Smartlead lists | help.aimfox.com/en/articles/13250592, dated 2026-01-26 |
| **Instantly** | Joint webinar with Instantly on 2026-01-21; integration referenced on the Zapier page | linkedin.com/company/aimfox-official |
| **Rate limits** | 60 req/min, global. **No `X-RateLimit-*` headers documented**, and none returned on an unauthenticated probe | docs.aimfox.com/api |
| **Idempotency** | **Not found.** Zero occurrences in the docs | docs.aimfox.com/api |
| **Sandbox / test mode** | **Not found.** Zero occurrences. There is a 14-day no-card trial, which serves the same purpose for a one-off evaluation | docs.aimfox.com/api; aimfox.com/pricing |

### 2.6 Changelog and status

- **No changelog exists.** `/changelog` 404s, the sitemap is empty, and no release-notes host was
  found. What exists instead is a **public roadmap and ideas board** on Userback
  (`aimfoxroadmap.ideas.userback.io`), linked from the API docs and the MCP help articles.
- **Release cadence is inferable and reasonable.** Dated help articles cluster through 2026:
  Smartlead 2026-01-26, MCP 2026-02-12, Clay 2026-02-26, API 2026-07-24, and several articles
  carrying "Updated this week". At the Product Hunt launch on 2024-12-17 the CEO promised five
  features for Q1 2025. Four are now shipped and documented (Sales Navigator, drip campaigns,
  multi-account campaigns, reactions and endorsements). The fifth, a customisable withdraw window,
  was **not found** in the help centre.
- **The status page is real and inadequate.** `status.aimfox.com`, hosted on incident.io, monitors
  **Website and App only, with no API component**, shows Jun 2026 to Sep 2026 at 100% uptime, and
  has **never posted an incident**. Two real incidents are documented elsewhere: a **30-minute
  scheduled downtime on 2026-03-02** (acknowledged in a Trustpilot reply on 2026-03-09) and a
  **two-week inbox-sync outage in January 2025** (AppSumo Q&A, multiple affected users, vendor
  confirmed: *"Our dev team is working on resolving the inbox-syncing issue"*). Neither appears on
  the status page.

---

## 3. Evidence of real customers

| Source | Figure | Dates and detail | Read |
|---|---|---|---|
| **G2** | **4.7 / 5, 37 to 38 reviews** | 37 per HeyReach's own competitor review (2026-07-07); 38 per enjyn.ai (2026-06-15). **G2 blocks automated fetches**, so this is second-hand and should be confirmed with one manual browser check | 2026-09-17 |
| **Capterra** | **4.7 / 5, 21 reviews.** Sentiment 90% positive, 5% neutral, 5% negative | Vendor listed as "SocialGrowth". Positive examples dated 2025-12-16 and 2025-12-17, both long-tenure users. One 1-star, 2026-06-15, detailed below | 2026-09-17 |
| **Trustpilot** | **4.5 / 5, 28 reviews.** Profile claimed by the company | Reviews run Aug 2025 to Mar 2026, most labelled "Unprompted review". Comparison on the same page: **HeyReach 3.9 / 50**, Expandi 4.4 / 202, Dripify 4.6 / 430. Company contact country listed as **United States** | 2026-09-17 |
| **AppSumo** | **4.1 / 5, 59 reviews.** 60-day money-back guarantee (AppSumo's policy, not the vendor's) | Lifetime deal with 7 tiers. Also sold on **RocketHub**. The Q&A threads are the richest negative source in this file | 2026-09-17 |
| **Product Hunt** | **41 reviews, 1.5K followers, 1,309 upvotes, 230 comments.** **#1 Product of the Day, #1 of the week, #3 of the month** for 2024-12-17 | Hunted by Charlie Patel. Makers listed: Igor Cijan, Aleksandar Besarović, Luka Jovanovic, Božidar Nikolić, Nikola, Damjan Martinov. PH's own review synthesis is balanced: praises interface and support, notes *"one user said the interface was unclear, some features did not work, and support required repeated contact"* | 2026-09-17 |
| **Reddit** | **Effectively nothing.** No substantive thread found. The only community post located is a one-line "Hey Reach or Aimfox" question on Skool (2025-12-21) with no usable answers | Everything else returned is SEO comparison content or competitor blogs | 2026-09-17 |
| **Named testimonials with companies** | Marc Gaudett (Head of Partnerships, **Instantly**), Jessica Looney (Enterprise AE, **Chargebee**), Xavier C. (Founder, **OneAway**), Colton (Founder, **Jumper Media**), Oleg D. (CMO, **Maildoso**), plus Jay Feldman, Roy Ripper, Dave Menjura, Bryan Seton, Balsa Kosic, Charlotte Jackson, Vinod Krisshna | Note that **Chargebee is also Aimfox's own subscription vendor**, which makes that particular logo less independent than it looks | 2026-09-17 |
| **Agency stack mentions** | One unprompted practitioner post: Belmin Karalija naming *"the tools powering our results at Nomad Visionaries Group: Aimfox (Ksenija & Marija) and Extrov..."* (2026-02-04). One Agency-plan Trustpilot review praising Slack-based support (2026-01-23). One SDR-org review, 6 months of use (2025-09-08) | | 2026-09-17 |
| **Case studies** | **None found.** No written case study with numbers, no named contact, no attributed metric anywhere on the site or in the help centre | | 2026-09-17 |
| **Review solicitation** | Aimfox's Strategic Account Manager states publicly on LinkedIn: *"Review & Reputation Management: Led review acquisition strategy across G2, Trustpilot, and Capterra. Maintained a 4.8 average rating across platforms."* **Discount the averages accordingly; the dated negatives are the more informative half** | linkedin.com/in/ksenija-stanković | 2026-09-17 |

### 3.1 The negatives, in full, with dates

These matter more than the averages.

| Date | Source | What was said |
|---|---|---|
| **2024-11-20** | AppSumo review, "Great Tool for Uncovering Connections, But Beware of Account Risks" | *"it unfortunately cost me access to my LinkedIn accounts, as they detected the tool and restricted my access, requiring ID verification."* Later update: *"I was the first one to point out account loss and the team denied it. Now many more are saying what I said ... this tool gets accounts banned."* Vendor reply distinguishes real accounts from unverifiable ones and says *"Aimfox will not get real LinkedIn account banned"* |
| **2024-11-20** | AppSumo review, "Aimfox works as described" | *"Webhook or API integration are missing."* Vendor reply: *"We actually launched Webhooks and API this week."* **This dates the API to the week of 2024-11-20** |
| **2024-12-25** | AppSumo Q&A, "Can I get banned for using this?" | Vendor, on the record and unusually honest: *"there is always a risk when using LinkedIn automation tools that work via login, since they're against official LinkedIn guidelines. When someone tells you they have a 100% secure solution, they're most likely lying to you."* |
| **2025-01-03** | AppSumo Q&A, "Accounts being banned?" | Vendor: *"None of the accounts logged in via Aimfox were banned or suspended indefinitely. They received warning for using LinkedIn automation tools, or were flagged for not being able to use their account for 14-30 days ... these issues will most likely happen to new, previously inactive, or 'shady' (e.g. purchased) accounts."* |
| **2025-01-15** | AppSumo Q&A, "Aimfox no longer working, why is support not helping?" | *"We have not had our Aimfox account properly work for two weeks now. We have been reaching out to support on a daily basis with no updates."* Another user: *"Ever since they added the proxy option and Chrome extension, my account was banned. I only just got it back on the 7th January."* A third: *"I think they should pause their ProductPlan and Appsumo campaigns until they can fix their product!"* |
| **~2024, updated** | Trustpilot UK | RocketHub "Agency" tier described as *"pure bluff ... more like one use, disposable multiple account tier"*, plus setup bugs. Vendor replied at length quoting the RocketHub FAQ |
| **2026-01-27, updated 2026-01-28** | Trustpilot, "Poor first experience" (1 star) | *"The inbox function is terrible, painfully slow to load, crashes constantly, and tag filtering doesn't work ... n8n triggers don't work because n8n is too complex ... Don't bother waiting for the devs ... There's no reminder when the trial ends. I contacted them 6 hours after billing started ... but apparently issuing refunds is too complex for a SaaS company, though they'll happily offer credit."* Edit added: *"The founder has now contacted me and the team is going above and beyond."* **The refund behaviour described matches the Terms exactly** |
| **2026-03-09** | Trustpilot vendor reply | *"It appears you've tried to access your account during the scheduled, 30-minute downtime on Monday, March 2nd."* **The only public record of this incident** |
| **2026-06-15** | Capterra, "Good idea, terrible execution" (1 star) | On the rented-profile product: *"the accounts are very low quality, the UI doesn't let you downgrade yourself when on the black friday offer/renting accounts, the downtime in the accounts being disconnected is very significant and severely impacts results ... Support is fairly quick to respond even if actions from support take a long time."* |

**Pattern.** The restriction reports cluster in **Nov 2024 to Jan 2025**, around the Product Hunt
launch and the introduction of the proxy option and Chrome extension. We found **no comparable
cluster in 2026**. That is either a fixed problem or a quieter user base; the evidence does not
distinguish. The 2026 complaints are about **the rented-avatar product, inbox reliability and
refunds**, not about account bans.

---

## 4. LinkedIn account safety

### 4.1 How seats connect, and what Aimfox holds

**Two paths, and the documentation contradicts itself on whether the password path is mandatory.**

- **Terms of Service:** *"To provide the Service We require the Customer's username and password
  for the social media Account ... The Customer's password is securely encrypted according to the
  latest industry standards."* No algorithm named.
- **Help centre, "Do I need to share my LinkedIn Credentials to use Aimfox?":** *"In short, yes."*
- **But:** the pricing comparison table lists **"Passwordless login"** as a feature on all three
  plans, and the AppSumo launch note describes a **v1.0.0 Chrome extension, "LinkedIn Session
  Manager"**, published on the Chrome Web Store: *"If you're already logged into your LinkedIn
  account, the sync will happen automatically, no password required!"*
- The help centre also says *"Logging in with our Chrome extension always uses your current login
  session."*

**Conclusion: a session-transfer path exists and is the one to use.** But the primary documented
path is still username and password, and the Terms make the password a contractual requirement
including *"It is the sole responsibility of the Customer to provide updated passwords."* **2FA
custody is not mentioned anywhere.** Swarmhit at least documents that it takes the TOTP seed;
Aimfox documents nothing about 2FA in either direction, which is not better, only quieter.

### 4.2 Proxy and IP: the three-way contradiction

| Source | Claim | Read |
|---|---|---|
| Help centre, "Choosing your login location / Global Proxies" | *"We currently offer login locations from over 60 countries worldwide, distributed over more than 10.000 IP addresses."* You choose a **login location**, used for the initial login and all future interactions. Per-account selection. Switchable at any time. **A shared pool, and the word "residential" never appears** | 2026-09-17 |
| Pricing page feature table | *"Local IP addresses. We have over 70 countries in our IP address pool. We guarantee top quality."* **70 countries, not 60** | 2026-09-17 |
| `/agency` marketing page | *"Residential IP addresses. Automated warmup. Auto stick to Interaction limits. Cloud-based & untraceable"* | 2026-09-17 |
| AppSumo listing | *"Dedicated IP address for each LinkedIn account"* and *"Bypass LinkedIn connection request limits"* | 2026-09-17 |
| Product Hunt launch, 2024-12-17 | *"a Proxy network for 60+ countries"* | 2026-09-17 |
| API documentation | The words *residential*, *datacenter*, *proxy* and *fingerprint* appear **zero times** in the entire 72-endpoint bundle | 2026-09-17 |

**No proxy provider is named. No ASN is published. There is no subprocessor list to check it
against.** 10,000 IPs against a claimed 10,000 users is, at best, one each with no headroom, and a
"login location" is not the same thing as a dedicated IP. **Treat "dedicated residential per seat"
as unproven marketing** until an ipinfo lookup on a trial seat says otherwise.

**Bring-your-own proxy is properly documented**, which is the genuinely useful part: *"you can also
connect through your own static or rotating residential/datacenter proxy"*, with a published egress
IP to whitelist, **91.143.219.238**, and a warning that *"Poor-quality proxies may result in failed
logins or account restrictions."* A proxy cannot be deleted while assigned to an active account.

**Per-seat browser fingerprint: not found.** No statement of any kind, anywhere.

### 4.3 Warm-up and limits: the strongest part of the product

This is documented better than anything else in the category, including HeyReach.

| Control | Detail |
|---|---|
| **Warm-up speeds** | **Fast (7 days), Medium (14 days), Slow (30 days)**, per account, toggled from the Accounts tab |
| **Custom starting goal** | *"if your 30-day warmup target is 100 requests per week, but you want to start with 50, simply adjust the current warmup goal"* |
| **Independence** | *"Warmup limits are independent of the regular weekly interaction limits. When warmup is enabled, the system adheres to the warmup limit you configure, not the regular weekly limit"* |
| **Weekly limits, writable** | **`GET` / `PATCH /accounts/:account_id/limits`**, returning `{connect, email_connect, inmail, warmup:{enabled}}`. Minimum 1, maximum 1000, *"we recommend keeping the limit between 50 and 200"*. Separate weekly limits for Connection Requests, Message Requests and InMails |
| **Vendor's hard cap** | *"Aimfox enforces its own weekly outreach limit of 200 profiles per week"* |
| **Recommended ramp** | 100 to 150 per week for new or reactivated accounts for the first few weeks, up to 200 once stable. After a platform warning: drop to 100 to 150 for a couple of weeks, then climb back |
| **Daily pacing** | *"Aimfox automatically calculates safe daily interaction numbers"* and *"distributes actions irregularly throughout the week to avoid robotic patterns"*. *"Early activity may be slower during the first two weeks"* |
| **Audience build delay** | *"audience building may take up to 30 minutes as a preventive measure"*, and a campaign cannot launch until it completes |

**Gap in the limits API:** the `PATCH` body covers `connect` and `inmail`. A **message** limit is
configurable in the dashboard but does not appear in the documented limit object. Confirm on trial.

### 4.4 Checkpoint and disconnection handling

**There is no checkpoint API.** Nothing resembling Swarmhit's best-in-class checkpoint endpoints
exists here. What does exist:

- **Cooldown state is described but not exposed**: *"In scenarios where LinkedIn detects high
  activity or unusual behavior, it may temporarily limit an account's ability to perform actions,
  resulting in lower invite volumes."* No status field, no webhook for it.
- **Disconnection behaviour is documented and is the same failure mode that burned HeyReach users**:
  *"While your account is disconnected, campaigns cannot work. They will remain in the Active state,
  but no interactions will be executed."* On multi-account campaigns: *"An active campaign stays
  active even if some, or all accounts encounter an issue ... In case all accounts have stopped, you
  will see a grey active state."*
- **The mitigation Aimfox has and HeyReach does not**: an **`account_logged_out` webhook**. Our
  daily loop could detect a dead seat in seconds rather than discovering it on a sweep.
- Inactive-account reasons are enumerated: **Disconnected**, **No Seat**, **No LinkedIn Premium**
  (required on every account that sends a connection note).
- Campaigns also **auto-pause when the subscription expires**.

### 4.5 One claim that does not survive its own documentation

The CEO's public positioning, 2025-03-10, on Apollo's LinkedIn account being banned: *"This is one
of the things that makes Aimfox unique. We don't use our user's LinkedIn accounts to scrape data.
Not even for their own campaigns."*

The help centre says otherwise. "LinkedIn Search Limits": *"Aimfox campaigns rely on searching data
from LinkedIn to create your Audience ... The LinkedIn search limit applies to individual LinkedIn
accounts connected to Aimfox."* If audience building consumes the connected account's own LinkedIn
search quota, then the connected account is doing the fetching. **The marketing claim and the
product documentation disagree.** Not disqualifying, and not a small thing either.

### 4.6 One product to refuse outright

**The rented "Avatar" profiles, at $129 per profile per month.** Aimfox's own help centre:
*"These profiles have been created by Aimfox and are not associated to real people."* Fake
identities, sold as a service, purposefully locked to the Aimfox platform so the customer can never
access them directly. The complaint pattern is specific and consistent: low-quality accounts,
distant countries, significant disconnection downtime, no self-serve downgrade (Capterra,
2026-06-15). **Never touch this product.** It is also the most likely explanation for a share of the
2024-2025 restriction reports and for why Aimfox carries more ban chatter than its actual per-seat
safety features would predict.

---

## 5. Operational risk

| Risk | Finding | Source | Read |
|---|---|---|---|
| **Team size** | **Roughly 9 to 10 people**, Serbia and the Philippines, inside a parent company (Constellation) that also runs two other products. Better than a lone-founder risk; still a small team carrying a lifetime-deal support base from two marketplaces | linkedin.com/company/aimfox-official; constel.co | 2026-09-17 |
| **Support channels** | `team@aimfox.com`, `support@aimfox.com`, **Intercom live chat** in the app and on the docs (app_id `qq9we19u`), **Slack onboarding on the Agency plan**. Claims "24/7 Support" on `/pricing` and "Phone Support, 24/7 (Live rep), Chat" on the Capterra listing | aimfox.com/pricing; docs.aimfox.com source; capterra.co.nz | 2026-09-17 |
| **Support SLA** | **None published at any tier.** No response-time target, no uptime commitment, no service credits. The Terms disclaim service levels outright: *"performance varies greatly ... refunds cannot be issued based on Service Level concerns"* | aimfox.com/terms | 2026-09-17 |
| **Support, observed** | **Genuinely mixed and genuinely checkable.** Named staff praised by individual reviewers across 12+ months; one bug *"fixed within an hour"* (Capterra, 2025-12-16); the founder personally intervening on a 1-star review (2026-01-28). Against: two weeks of daily contact with no resolution (AppSumo, 2025-01-15); *"actions from support take a long time"* (2026-06-15) | Above | 2026-09-17 |
| **Pricing** | **Outreach seat $49 per seat per month**, up to 25% off yearly. **Agency from $499 for 20 seats**, plus $20 per extra seat. **Outreach avatar $129 per profile per month**, billed quarterly. API included, no surcharge. **2 seats = $98/mo vs HeyReach's $158. 5 = $245. 10 = $490, though Agency at $499 buys 20** | aimfox.com/pricing | 2026-09-17 |
| **Trial** | **14 days, no credit card, 2-minute setup** on `/pricing`. **7 days** on `/about`. The Chargebee object in the API docs says `trial_period: 14`. Assume 14 and confirm at checkout | aimfox.com/pricing; /about; docs.aimfox.com | 2026-09-17 |
| **Pricing stability** | Capterra still lists a starting price of **US$39.00/month**, against $49 on the site today. One historical price point, direction is upward | capterra.co.nz | 2026-09-17 |
| **Refunds** | **Discretionary at every level, and this is the single most user-hostile document in the file.** *"Refund requests are reviewed on a case-by-case basis. The refund policy as described in the Terms does not serve as a guarantee of any payment reimbursement."* Yearly, quarterly and multi-month plans are **non-refundable**, convertible to **non-refundable credits** at the company's sole discretion. *"refunds cannot be issued based on Service Level concerns."* Refunds for loss of LinkedIn access are *"at the sole discretion of the Company."* A "not as expected" claim has a 30-day window and no obligation. Downtime caused by a disconnected account gets nothing | aimfox.com/terms | 2026-09-17 |
| **Cancellation** | Must cancel **at least 24 hours before the end of the billing cycle**, otherwise the customer is *"obliged to fulfill the last month"*. Pausing the dashboard does not pause billing and no days are credited | aimfox.com/terms | 2026-09-17 |
| **Data location** | **Servers "in the USA and Serbia."** No cloud provider, no region. The dashboard and status page are on Vercel; the API reports `x-powered-by: Express` with nothing else disclosed. Entity is in Dubai, Trustpilot lists the US | aimfox.com/privacy; HTTP headers | 2026-09-17 |
| **Retention** | *"No purpose in this Policy will require Us keeping Your personal information for longer than 2 years."* Nothing specific about LinkedIn session or credential material on disconnection | aimfox.com/privacy | 2026-09-17 |
| **GDPR / DPA** | **No DPA. No GDPR page. No subprocessor page.** All 404. The privacy policy references the EU SCCs but says *"Our Standard Contractual Clauses can be provided upon request."* The AppSumo listing asserts "GDPR compliant" with nothing behind it. **The privacy policy is dated 17 January 2023** and is written for the group's Instagram product | Direct fetch; aimfox.com/privacy | 2026-09-17 |
| **Named processors** | The privacy policy does list them, which is more than Swarmhit publishes: Google Ads, **Tapfiliate**, **Intercom**, **Customer.io**, **SendinBlue**, **GA4**, **Fullstory**, **Chargebee**, **Stripe**, **Braintree**, **PayPal**, **Apple Pay**. **Fullstory is a session-recording tool**, which is worth knowing before anyone types a credential into that dashboard | aimfox.com/privacy | 2026-09-17 |
| **Security certifications** | **None.** No SOC 2, no ISO 27001, no pentest statement, no trust page, no SSO mentioned at any tier | Direct fetch | 2026-09-17 |
| **Audit rights** | **Not found.** There is no DPA in which they could exist | | 2026-09-17 |
| **Uptime commitment** | **None.** *"We cannot guarantee the continuous, uninterrupted, or error-free operability of the services."* | aimfox.com/terms | 2026-09-17 |

### 5.1 Vendor exit: cheap on data, expensive on structure

If we left Aimfox, what would we lose?

**Readable and therefore safe:** campaigns and their state (`GET /campaigns`), audiences and
per-target state (`GET /campaigns/:id/audience`), per-lead detail and custom variables, the full
inbox (`GET /conversations`, `GET /accounts/:id/conversations/:urn`), labels, notes, blacklists,
templates and their message bodies (`GET /templates`), account state and limits, campaign metrics
and `GET /analytics/recent-leads`. **First-degree connections export to CSV with emails included.**
There is also `DELETE /campaigns/:id`, which HeyReach lacks.

**Not readable, and this is the exit cost:** **the flow structure itself.** `GET /campaigns/:id`
returns the `flows` array with ids, names, types and metrics, but the documented response does not
expose the step wiring or the delays. So the thing we had to build by hand is also the thing we
cannot export. If we ever left, we would rebuild eight sequences by hand again at the next vendor.
That is a one-time cost, not an ongoing one, but it is the mirror image of `campaign_reconcile.py`'s
whole value.

**No webhook delivery log and no replay.** If our endpoint is down past the 6-retry ladder (total
window about 31.5 hours), those events are gone. Swarmhit has `GET /webhooks/deliveries` and a
resend endpoint. We would need the daily sweep to reconcile, which we already run.

**The real residual cost is the same as it always is: the IP.** Moving Luka's and Mahan's accounts
changes the login IP LinkedIn sees on both seats at the moment sending starts. Paid once per move,
which is the reason not to move twice.

---

## 6. The two comparisons

### 6.1 Scorecard

See section (b): **Aimfox 29/50, Swarmhit 15/50, HeyReach 36/50.** The Aimfox gap is concentrated in
security posture (1) and status honesty (2), both of which the vendor could close in a quarter, and
neither of which requires engineering from us.

### 6.2 First 48 hours of a one-seat trial

Purpose: settle what public sources cannot. **Cost: $0 and about one engineering day.** The trial is
14 days with no credit card, which is the cheapest evaluation in this entire category.

**Two hard rules, no exceptions.**
1. **Neither Luka's nor Mahan's LinkedIn account touches Aimfox during this trial.** Use a throwaway
   account we are willing to lose. Aimfox's own documentation asks users not to browse or search
   LinkedIn manually while campaigns run, which rules out a founder's daily-driver account for a
   test.
2. **No message reaches a real prospect.** Seed every campaign with our own profiles only.

| # | Step | What to do | PASS | FAIL |
|---|---|---|---|---|
| 1 | **The no-note branch (the veto)** | Build one `connect` campaign with **no connection note** and a 3-step follow-up. Seed it with two of our own profiles. Accept both invites from the target side. Watch for `accepted`, then `message` webhooks | **Message 1 fires on acceptance** and the sequence runs to message 3 | **Nothing fires after `accepted`.** Then half our campaign design does not exist here and the file closes until they change it |
| 2 | Signup and billing | Start the trial. Confirm **14 days, no card**. If a card is demanded, screenshot the Stripe or Chargebee checkout and the statement descriptor | 14 days, no card, descriptor names Aimfox or SocialGrowth | 7 days, a card required, or an unrelated descriptor |
| 3 | Connect a seat | Use the **"LinkedIn Session Manager" Chrome extension**, not the password field. Connect the throwaway account | We never type a LinkedIn password or a 2FA code into Aimfox | The extension path is unavailable, or it still demands a password after install |
| 4 | **The IP test** | On the throwaway account open LinkedIn Settings, Sign in and security, **"Where you're signed in"**. Record the IP and location of the Aimfox session. Look it up on ipinfo.io and IPQualityScore. Repeat on day 2. **Run the identical check on our live HeyReach seat the same hour** | ASN is residential or ISP, country matches the login location we chose, **identical IP on day 1 and day 2**, and at least as good as the HeyReach reading | Datacenter ASN, IP changes between days, or materially worse than HeyReach. Then "dedicated residential" is marketing and should be recorded as such |
| 5 | Limits shape | `GET /accounts/:id/limits`, then `PATCH` it to `{"connect": 40}`. Re-read. Check whether a **message** limit exists in either direction | Both fields round-trip, `warmup.enabled` is present, and we can find the message limit | The message limit is dashboard-only. Then our pacer can only govern invites through the API |
| 6 | **Template linkage (the workaround test)** | Build a flow in the dashboard wired to a **global** template. Note the `template_id` from `GET /templates`. **Without opening the campaign builder**, `PATCH /templates/:id` with new copy. Read `GET /campaigns/:id` and send to a fresh seed lead | The new copy reaches an unscheduled seed lead **without any dashboard visit** | The flow holds a forked copy with its own `original_id`. Then every copy revision is a manual dashboard edit and `campaign_reconcile.py` loses the copy pipeline as well as the structure one |
| 7 | Split-test collapse | Build one campaign with **two primary flows**, note and no-note, and confirm targets distribute across both | 4 campaigns can replace our 8 | Flows do not distribute evenly or cannot be independently measured |
| 8 | Custom variables | `POST /campaigns/:id/audience/multiple` with 5 seed profiles carrying `custom_variables.outreach_hook`, and one deliberately missing it | `GET /campaigns/:id/custom-variables` echoes the variable, the rendered body uses it, and the missing one behaves predictably | The variable is dropped, or a missing value sends a broken message rather than skipping |
| 9 | Accept-check wait | Confirm the equivalent of our `ACCEPT_CHECK_DAYS`. How long does a pending invite stay in the flow before the sequence ends? Is the withdraw window configurable? | A configurable window of 7 days or more | A short fixed window. That silently ends the sequence for late accepters, which is the exact bug we fixed on HeyReach on 2026-09-17 |
| 10 | Webhook auth and retries | `POST /webhooks` with a custom `Authorization` header pointed at the Vercel proxy. Then make the endpoint return 500 for 40 minutes and recover | The header arrives verbatim; retries follow the published 1m / 5m / 30m / 1h / 6h / 1d ladder; recovery resumes without manual re-enable | The header is dropped, retries stop early, or the webhook silently disables |
| 11 | Disconnect detection | Kill the LinkedIn session from LinkedIn's own "Where you're signed in" page | **`account_logged_out` fires within minutes**, and the campaign visibly reports a grey active state | No webhook. Then a dead seat is invisible until the daily sweep, same as HeyReach |
| 12 | Rate limit behaviour | Loop `GET /campaigns` past 60 requests per minute. Record the 429 body and any headers | A clean 429 with a retry hint | A 429 with no header and no reset time, meaning we pace blind |
| 13 | Support, three questions | Email `team@aimfox.com`: (a) **send the DPA and the subprocessor list, and name the proxy provider and whether the IP is dedicated per seat**; (b) does a no-note connection request run its follow-up sequence, since your docs say it stops; (c) why does the status page not monitor the API, and why is the 2026-03-02 downtime not on it | A substantive answer to at least two inside 24 hours. **Question (b) is the tell**: it is trivially answerable and a real team answers it in one line | Generic reply, deflection, or nothing in 48 hours |
| 14 | Export | `GET` every resource and rebuild the campaign offline from JSON alone | Everything except flow structure round-trips | Anything else is dashboard-only |
| 15 | Cancel | Cancel from the dashboard well inside the trial. Screenshot the confirmation | Self-serve, confirmed in writing, no charge | Cancel needs an email, or a charge lands. Given the Terms, this is worth checking properly |

**Decision rule after 48 hours.** **Step 1 is the veto: fail it and stop.** Step 4 is the second
veto: a datacenter or rotating IP and we do not move a real seat, ever. Pass both plus step 6 and at
least ten of the remaining twelve, and Aimfox becomes the recommended vendor for **seats 3 through
10** at the next capacity decision, still not a seat holder today. Anything less and the re-look
moves to 2027-06.

---

## 7. Verdict in full

**Credible enough to carry one production seat now? No. Both later? Yes, probably, and for a
specific job.**

Aimfox is a real company. Three years of product, nine of parent company, named founders with live
profiles, a named CTO, ~185 dated reviews across five platforms, a #1 Product of the Day, an
official n8n node and an MCP server. The question that killed Swarmhit, "will this vendor exist in
twelve months", does not apply here. **Do not carry forward "thin operational record" as the
objection.** It was wrong.

The objection that survives is narrower and sharper.

1. **Fit.** Half our campaign design is note-free connection requests, and Aimfox's own
   documentation says those do not run follow-ups. Until that is disproven on a trial, there is no
   version of this migration that works.
2. **Data posture.** No DPA, no subprocessor list, a 2023 privacy policy written for an Instagram
   product, Fullstory session recording in the stack, and a contractual requirement to hand over a
   LinkedIn password. We would be putting two real identities and every prospect reply through that.
   HeyReach is not a fortress, but it publishes a DPA that names its algorithms and its cloud.
3. **Operational incompatibility with seats 1 and 2.** *"Avoid manual activities like searching for
   and interacting with profiles on LinkedIn while Aimfox campaigns are running."* Luka and Mahan
   use LinkedIn every day. That sentence disqualifies Aimfox for exactly the two seats we have.
4. **The economics have not moved.** Roughly 4 to 5 engineering days, a permanent manual sequence
   build, and reconnecting two seats to a new vendor, to save **$60 a month**. Payback is over a
   year before risk.

**Where Aimfox actually wins, and it is worth saying plainly:** at 5 to 10 seats, on accounts that
are not the founders' daily drivers, with the warm-up and writable weekly limits doing the safety
work, at $490 a month against HeyReach's $790, with server-side cross-campaign exclusion, a
`DELETE`, an `account_logged_out` webhook and an official n8n node. **That is the job to give it,
and that job arrives in Q1 2027, not today.**

### 7.1 How the missing sequence-write API is worked around, specifically

**Answer: paste-once on structure, scripted on copy, conditional on one unverified fact.**

| Our protocol method | On Aimfox | Effort |
|---|---|---|
| `campaigns()` / `campaign(cid)` | `GET /campaigns`, filterable | ~1h |
| `create_campaign(name, config)` | `POST /campaigns`, shell only | ~1h |
| `rename_campaign` / `update_campaign` | `PATCH /campaigns/:id` | ~1h |
| `activate(cid)` | `PATCH /campaigns/:id {"state":"ACTIVE"}`, plus a real `DELETE` | ~30m |
| **`set_sequence(cid, steps)`** | **No endpoint. Structure is built once by hand: 4 campaigns, 2 primary flows each (note / no-note), step counts, delays and branch wiring in the dashboard.** WPL3 is written off | **~half a day once, then permanently manual for any structural change** |
| **`set_copy(cid, step, text)` (new)** | **`PATCH /templates/:template_id`.** Pause campaign, patch the global template, resume. Reaches unscheduled profiles | **~2h, and it keeps the copy-doc pipeline alive.** Conditional on test step 6 |
| `accounts()` | `GET /accounts` with `state`, `premium`, `sales_navigator`, `disabled`, `license` | ~1h |
| per-seat limits | `GET` / `PATCH /accounts/:id/limits`, weekly | **Net gain.** Enforce the week's quota server-side |
| `assign_accounts(cid, emails)` | Multi-account campaigns, worker and search roles | ~3h, semantics differ from HeyReach's flat list |
| `add_lead(cid, lead)` | `POST /campaigns/:id/audience/multiple` with `custom_variables` and per-profile `failedReason` | ~2h, better failure reasons than HeyReach |
| `unsubscribe_lead` | Profile and company blacklists, plus `exclude_previous_targets` | ~2h. **Better than HeyReach, which has no global suppression** |
| `analytics()` | `GET /campaigns/:id/metrics`, `GET /analytics/recent-leads`, `GET /analytics/interactions` | ~2h |
| `verify_webhook` | No HMAC. A custom auth header we set per webhook | ~1h |
| `normalise_event` | 17 events, `body` on replies, documented retries, `account_logged_out` | ~4h |

**Adapter estimate: 2 to 3 engineering days**, unchanged. Plus re-registering webhooks and a
`source=aimfox` branch in `tools/web-uploader/api/webhook.ts` (~2h), planner and cutover wiring
(~1 day), the half-day manual flow build, and the seat reconnection. **Total 4 to 5 working days.**

**The honest bottom line on the workaround: it is "paste-once", not "blocked". But paste-once still
means that on the day Luka rewrites the sequence structure, someone opens a browser.** Copy edits
stay scripted. Structure edits do not. For our operating rhythm, where copy changes weekly and
structure changes rarely, that is a tolerable trade. It is only tolerable if test step 6 passes.

---

## (c) Open questions

1. **Does a connection request sent without a note run its follow-up sequence?** Aimfox's own
   documentation says it stops. Four of our eight campaigns depend on it. Settled by test step 1 and
   by one email to support. **Nothing else on this list matters until this one is answered.**
2. **Does a campaign flow reference the global template id, or a forked copy?** The template object
   carries `original_id` and `edited`, which is what copy-on-edit looks like. This single fact
   decides whether copy revisions ship from `campaign_reconcile.py` or from a browser. Test step 6.
3. **Who supplies the IPs, is the pool residential, and is one IP dedicated per seat?** Three
   published claims contradict each other and none names a provider. No subprocessor list exists to
   check against. Settled by test step 4 or by the vendor publishing a list.
4. **Will they sign a DPA?** There is no DPA, no subprocessor page and no security page. Ask for all
   three in writing before any real account connects. This is the cheapest thing on the list for
   them to fix and the most consequential for us.
5. **Why does the status page not monitor the API?** Two components only, Website and App, 100%
   uptime, zero incidents ever posted, while a 30-minute outage on 2026-03-02 and a two-week outage
   in January 2025 are both documented elsewhere. A status page that omits known outages is
   negative evidence, not neutral.
6. **What is the accept-check wait, and is the withdraw window configurable?** A "customizable
   withdraw window" was promised for Q1 2025 at the Product Hunt launch and **not found** in the
   help centre. This is the exact class of bug we fixed on HeyReach on 2026-09-17.
7. **Is there a weekly message limit in the API, or only in the dashboard?** The documented limit
   object has `connect`, `email_connect` and `inmail`. The dashboard has a Message Requests limit.
   If it is dashboard-only, our pacer can only govern half the sending.
8. **What actually happens at a LinkedIn checkpoint?** Cooldown state is described in prose and
   exposed nowhere. There is no checkpoint API, no status field and no webhook for it.
9. **Are the 2024-2025 restriction reports fixed, or is the user base just quieter?** The cluster
   stops after January 2025 and the 2026 complaints shift to rented avatars, inbox reliability and
   refunds. The evidence does not distinguish between a fix and a smaller signal.
10. **Is the G2 count 37 or 38, and what do the 1 and 2-star G2 reviews say?** G2 blocks automated
    fetches, so our G2 figure is second-hand from a competitor's blog. Worth one manual browser
    check before this file is considered closed.
11. **What is the real trial length?** 14 days on `/pricing`, 7 on `/about`, `trial_period: 14` in
    the Chargebee object exposed by the API docs. Trivial, and a fair proxy for how carefully the
    site is maintained.
12. **Does the API get a version-2-to-3 migration path?** No changelog, no deprecation policy, no
    sunset language, no OpenAPI spec, and an API that is only ten months old. We would be building
    against a moving target with no notice mechanism, exactly as with Swarmhit.
