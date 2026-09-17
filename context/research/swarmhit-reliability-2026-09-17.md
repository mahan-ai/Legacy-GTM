# Swarmhit: is it credible enough to carry a LinkedIn seat? (2026-09-17)

Why this exists: in `linkedin-outreach-alternatives-2026-09-17.md` Swarmhit came third on
capability and first on API design, and was disqualified on age alone. The product looks best on
paper at half HeyReach's price. This document tests the only question that matters: whether the
company behind it is real, durable and safe enough to hold one of our two LinkedIn seats.

Method: vendor legal pages, the public OpenAPI spec, developer docs and the status page's own JSON
first. Registry and archive records second (Verisign RDAP, Wayback CDX, DNS). Review platforms,
Reddit, Product Hunt and practitioner posts third. Every fact carries a URL and the date it was
read. **"Not found" means we looked and did not find it, not that it does not exist.** Nothing in
this document required an account, a trial, or a form submission. Baseline for comparison is the
HeyReach section of `linkedin-outreach-alternatives-2026-09-17.md` and our integration needs in
`../process/11-linkedin-heyreach.md`.

---

## (a) Verdict, one screen

**Neither seat. Not now.** Swarmhit does not get one of the two production LinkedIn accounts, and
it does not get both later on today's evidence. It is worth exactly one thing: a $39 seven-day
trial on a throwaway LinkedIn account, run to the test plan in section 6, because the API really is
the best-designed one in this category and the test costs about a day.

Five facts decide it, and all five are hard rather than impressionistic.

1. **The domain is four and a half months old.** `swarmhit.com` was registered **2026-05-03
   13:42:30Z** and expires **2027-05-03**, a one-year registration, not a multi-year one
   (Verisign RDAP, read 2026-09-17). The Wayback Machine holds exactly **one crawl** of the site,
   on 2026-09-09, and **zero** crawls of `developer.swarmhit.com`.
2. **The operating entity already changed once.** Their own Terms, published 2026-08-09 and
   effective 2026-08-24, open with: *"This version changes the entity that operates Swarmhit and
   the governing law."* The prior entity is not recoverable from any public source, because no
   archive snapshot predates the change. A company that has re-papered who owns the service inside
   its first four months is not a company whose one-year outlook we can read.
3. **We cannot verify who runs it.** The About page names five people; **four are first names
   only** ("Mo" the co-founder, Sarah, Mehdi, Louisa). The one full name, Alexandre Risser, does not
   resolve to any findable LinkedIn profile for a Dubai-based SaaS founder. The only indexed
   "Alexandre Risser" is an AXA insurance agent in Lyon with a twenty-year French insurance and
   recruitment career. There is **no LinkedIn company page** at `linkedin.com/company/swarmhit`
   (404, 2026-09-17). A LinkedIn outreach company with no LinkedIn presence is a finding, not a gap.
4. **There is no independent customer evidence of any kind.** No G2, no Capterra, no Trustpilot, no
   Product Hunt listing, zero Reddit results, no independent YouTube demo, no named case study, no
   testimonial attached to a real person. The single practitioner post found is an **affiliate
   post** carrying a 40%-off code, against a published program paying 20% recurring. The homepage
   logo wall claims Lusha, ZoomInfo and Apify with nothing behind it.
5. **The one safety claim that decides everything is marketing-only.** "Dedicated residential proxy
   per sender" appears on `/pricing`, `/channels/linkedin` and `/about`. The words *residential*,
   *datacenter*, *warm-up* and *fingerprint* appear **zero times** in the 257KB public OpenAPI spec
   and nowhere in the developer docs. No proxy provider is named and no subprocessor list is
   published. Meanwhile the connect flow asks for the LinkedIn **password plus the 2FA
   authenticator seed**, which is more custody than HeyReach takes.

Against that, three things are genuinely good and worth saying plainly, because they are the reason
to run the trial at all: the **limits documentation is the most specific in this entire field** and
is enforced server-side; the **checkpoint API is best-in-class** and nothing else we surveyed has
it; and **exit cost is near zero**, because every state we care about is readable over the API,
including the per-lead step history and the webhook delivery log, plus a `DELETE /campaigns/{id}`
that HeyReach does not have.

**The single biggest unknown:** whether each sender actually gets a dedicated residential IP, and
who supplies it. That one fact decides whether moving a seat to Swarmhit raises or lowers our
restriction risk, it is asserted only in marketing copy, it is absent from the API and the docs, and
there is no subprocessor list to check it against. Everything else is either documented and strong,
or is a slow-burning business risk we could absorb.

**What would change the answer.** Any three of: our own IP test passes on a throwaway seat and the
ASN is residential and stable across days; a published subprocessor list naming the proxy provider;
ten or more independent reviews on G2 or Trustpilot; a dated changelog covering six months; the
founders' identities verifiable on LinkedIn; the operating entity unchanged twelve months from now.
Earliest sensible re-look: **2027-03**.

**The free win, regardless of vendor.** Swarmhit's `/linkedin-safety` page publishes the best
per-action limit and pacing numbers in this category. Port them into our HeyReach adapter today:
8 to 15 minute randomized gaps between writes per sender, 20 invites a day, about 100 a week, under
500 pending invitations, auto-withdraw at 25 days. That costs nothing and does not require
switching anything.

---

## (b) Reliability scorecard: Swarmhit vs HeyReach

Scored 0 to 5 on evidence, not impression. HeyReach figures come from
`linkedin-outreach-alternatives-2026-09-17.md`, which dates and sources each one.

| # | Row | Swarmhit | Evidence | HeyReach | Evidence |
|---|---|---|---|---|---|
| 1 | **Entity transparency** | **3** | Full legal entity, address country and governing law in Terms, Privacy and DPA (SQUAREZONE SOFTWARE PUBLISHING LLC-FZ, Dubai). But the operating entity changed effective 2026-08-24 and the prior one is unrecoverable; 4 of 5 staff are first-name only; the "sister tech agency" with a claimed 30+ engineers is unnamed; no LinkedIn company page | **4** | HeyReach Inc OÜ (Estonia), Skopje office, named founder giving on-record interviews, LinkedIn company page under the `howitzer` slug with 1,519 followers |
| 2 | **Age and track record** | **1** | Domain registered 2026-05-03; earliest content 2026-06-25; one Wayback crawl ever (2026-09-09). Four months and 14 days old today | **4** | Founded 2023 as a pivot from Howitzer (2021); three years of continuous operation |
| 3 | **Funding or revenue signal** | **1** | No funding record found. No revenue figure published. One-year domain registration. No Crunchbase entry found | **4** | Bootstrapped, no outside capital; founder states ~$16M ARR as of 2026-07-08 with ~30% YoY growth and 30+ employees |
| 4 | **Named customers** | **1** | Logo wall claims Vega IT, About Profs, Revenu IA, Lusha, ZoomInfo, Apify, Skott, Trybe. Zero case studies, zero attributed quotes, zero named contacts. Self-reported "hundreds of teams" | **4** | Agency case studies plus a 71-strong G2 reference base |
| 5 | **Third-party reviews** | **0** | No G2, no Capterra, no Trustpilot, no Product Hunt, zero Reddit hits. SaaSHub page exists with zero reviews. Only affiliate posts and recycled AI-directory entries | **4** | G2 4.6/5 across 71 reviews; 2026 G2 Fastest Growing Product; Trustpilot presence with replies to 66% of negative reviews |
| 6 | **Changelog and release discipline** | **1** | No changelog anywhere (`/changelog` 404 on both hosts, absent from the sitemap). OpenAPI `info.version: 1.6.0` with no history. The strings *deprecat*, *sunset*, *sandbox* and *test mode* appear zero times in the spec. No deprecation policy | **3** | Dated API blog posts (e.g. the Campaign API reference, 2026-04-21) and help-centre articles carrying "updated" dates |
| 7 | **Status page and incident history** | **3** | Real page at `status.swarmhit.com` on UptimeRobot. Four monitors (API, App, CDN, Website), all created 2026-08-05; **44 days of data to 2026-09-17 at 100.000% every single day, `latest_downtime: null`, zero status updates**. Caveats: HTTP pings, not functional checks, and only 44 days | **4** | `status.heyreach.io` live, tracked by StatusGator since 2025-03-27, plus a publicly documented 2026-03-25 incident with a written post-mortem |
| 8 | **Security posture** | **2** | DPA is genuine: SCCs Modules Two and Three by reference, Irish law and courts for Clauses 17 and 18, UK IDTA, Swiss, UAE PDPL, 90-day deletion. But Annex II is entirely generic: no cloud provider, no algorithm, no backup retention, no RTO or RPO, no pentest cadence. **No subprocessor list published** (on request only). No SOC 2, no ISO 27001, no trust page. SSO only on the $999 and $2,499 plans | **3** | DPA names AES-256-GCM, PBKDF2-HMAC-SHA512, TLS 1.2+, AWS, daily multi-AZ backups retained 15 days, logs retained 12 months, and candidly lists what it lacks (no SOC 2, no ISO, no pentest schedule, no SSO) |
| 9 | **Safety architecture proof** | **2** | Strongest documented limits in the field, enforced server-side, with a real 429 taxonomy. Best checkpoint API anywhere. But "dedicated residential proxy" and "managed warm-up" appear only in marketing: **zero occurrences of residential, datacenter, warm-up or fingerprint in the 257KB spec**; no provider named; no per-seat fingerprint statement; **connect takes password plus TOTP seed** | **3** | Dedicated static residential proxy per sender documented in the help centre ("a real IP address that never changes, and never shared"), published warm-up ramp, auto-freeze near 100 invites/week. One competitor's contested test claims the IPs are actually datacenter |
| 10 | **Support** | **1** | One shared inbox (`contact@swarmhit.com`) plus an Intercom widget, "read by the team every business day". Email support on the $39 plan, priority on Agency, dedicated success manager and uptime SLA only at $2,499/mo. **No published response-time target below the top plan and no public evidence of actual response times** | **3** | An observable record: users report degradation from roughly 30-minute replies to 24 to 48 hours, plus no-refund and seat-billing complaints. Imperfect, but real and checkable |
| | **Total** | **15 / 50** | | **36 / 50** | |

The shape of the gap is the point. Swarmhit loses almost nothing on **product** and almost
everything on **evidence that the product will still be there**. Rows 2 to 5 and row 10 are 4 out of
25 for Swarmhit against 19 out of 25 for HeyReach, and none of those five rows can be fixed by
engineering. Only time and customers fix them.

---

## 1. The company

| Fact | Value | Source | Read |
|---|---|---|---|
| Domain registration | **2026-05-03 13:42:30Z** | Verisign RDAP `rdap.verisign.com/com/v1/domain/SWARMHIT.COM` | 2026-09-17 |
| Domain expiry | **2027-05-03** (one-year term) | same | 2026-09-17 |
| Domain last changed | 2026-05-06 10:25:15Z | same | 2026-09-17 |
| Nameservers | `edward.ns.cloudflare.com`, `hattie.ns.cloudflare.com` | same | 2026-09-17 |
| Wayback snapshots, `swarmhit.com` | **One crawl, 2026-09-09 13:08 UTC.** Nothing earlier | `web.archive.org/cdx/search/cdx?url=swarmhit.com&matchType=domain` | 2026-09-17 |
| Wayback snapshots, `developer.swarmhit.com` | **Zero** | same CDX API | 2026-09-17 |
| Wayback snapshots, `app.swarmhit.com` | One URL (`/api/v1/health`), 2026-09-09 | same CDX API | 2026-09-17 |
| Legal entity | **SQUAREZONE SOFTWARE PUBLISHING LLC-FZ**, Dubai, UAE | https://www.swarmhit.com/terms §14, /privacy §intro, /dpa §intro | 2026-09-17 |
| Governing law | UAE as applicable in Dubai; exclusive jurisdiction Dubai courts | https://www.swarmhit.com/terms §12 | 2026-09-17 |
| Terms version | "Last updated 9 August 2026. Effective 24 August 2026" | https://www.swarmhit.com/terms | 2026-09-17 |
| **Entity change** | *"This version changes the entity that operates Swarmhit and the governing law, set out in sections 12 and 14. Until the effective date, the previous version continues to apply to existing customers."* | https://www.swarmhit.com/terms preamble | 2026-09-17 |
| Prior entity | **Not found.** No archive snapshot predates 2026-09-09, which is after the 2026-08-24 effective date | Wayback CDX | 2026-09-17 |
| Privacy Policy / DPA / AUP version | All "Version 1.0. Last updated 9 August 2026" | /privacy, /dpa, /acceptable-use | 2026-09-17 |
| Founding narrative | *"Swarmhit started in 2026 inside a small lead-gen agency"* | https://www.swarmhit.com/about | 2026-09-17 |
| Team | 5 people: **Alexandre Risser** (Co-Founder, Dubai), **Mo** (Co-Founder, Bangkok/Algiers), **Sarah** (Support, Algiers), **Mehdi** (Engineer, Paris/Tangier), **Louisa** (Engineer, Limassol). Four are first name only | https://www.swarmhit.com/about | 2026-09-17 |
| Claimed extra capacity | *"engineered alongside our sister tech agency, which puts 30+ engineers behind the product"*. **Agency unnamed** | https://www.swarmhit.com/about | 2026-09-17 |
| LinkedIn company page | **404** at `linkedin.com/company/swarmhit`. No Swarmhit entry in the Exa company index | direct fetch + Exa `category:company` search | 2026-09-17 |
| Founder LinkedIn | **Not found.** The only indexed "Alexandre Risser" is `linkedin.com/in/alexandre-risser-66727317a`: Agent Général AXA, Lyon, France, since Jan 2026; prior roles Bouygues Immobilier, Estella Consulting, MATIS, Hays, Astek. Twenty years in French insurance, consulting and recruitment. **No Swarmhit role, no Dubai location, no SaaS history** | Exa people search + profile fetch | 2026-09-17 |
| Funding | **Not found.** No Crunchbase entry surfaced; crunchbase.com/organization/swarmhit returns 403 to bots. No press, no YC, no Product Hunt, no Indie Hackers, no Hacker News launch found | multiple Exa searches | 2026-09-17 |
| Careers page / job posts | **Not found.** `/careers` 404. No postings surfaced | direct fetch + search | 2026-09-17 |
| GitHub | **Not found.** `github.com/swarmhit` 404. No SDK repos | direct fetch | 2026-09-17 |
| Payments | **Stripe** (two references in the `app.swarmhit.com` page source). Merchant descriptor is not observable without a purchase: **not found** | page source | 2026-09-17 |
| Support tooling | Intercom (5 references in the homepage source) | page source | 2026-09-17 |
| Affiliate platform | PromoteKit (`affiliates.swarmhit.com` CNAMEs to `cname.promotekit.com`) | dig | 2026-09-17 |
| Hosting | Docs on Vercel (`developer.swarmhit.com` CNAME `vercel-dns-017.com`); app behind Cloudflare; email on Google Workspace (`MX smtp.google.com`) | dig | 2026-09-17 |
| Pivot or rename | **Not found.** No evidence of a prior product name. The only rename-shaped event is the entity change above | | 2026-09-17 |

**Conflicting record worth naming.** `promoteproject.com/public/startup/201480/swarmhit` lists the
company as **France**, founded 2026, which contradicts the Dubai entity in the legal pages. That
directory is self-submitted and low reliability, but the two named humans with traceable
geographies (Risser in Dubai per the About page, Mehdi between Paris and Tangier) and a French-first
founder-name pattern make a French operating reality behind a UAE free-zone wrapper plausible. We
cannot resolve it from public sources.

**What this section means.** The legal paperwork is better than most of this category: a real named
entity, a stated jurisdiction, and a GDPR-grade DPA. What is missing is every corroborating signal
that the entity is backed by an identifiable, durable team. Four months of domain age, a mid-life
entity swap, one verifiable name out of five, no company LinkedIn page, no funding record and no job
posts add up to a company we cannot size, date or contact through any channel except one shared
inbox.

---

## 2. Product maturity

### 2.1 The API surface, counted

The public spec is real and complete, and this is the strongest part of the vendor.

| Fact | Value |
|---|---|
| Spec URL | `https://app.swarmhit.com/openapi.yaml` (HTTP 200, `text/yaml`, 257,669 bytes) |
| OpenAPI version | **3.1.0** |
| `info.version` | **1.6.0**, license "Proprietary" |
| Base URL | `https://app.swarmhit.com/api/v1` |
| **Paths** | **79** |
| **Operations** | **107** |
| Auth | `Authorization: Bearer swh_live_...`, per-workspace keys; org keys can act on a child workspace via `X-Swarmhit-Workspace` |
| Public unauthenticated endpoint | `GET /health`. Live response on 2026-09-17: `{"ok":true,"service":"outreach","checks":{"api":"ok","db":"ok"}}` |
| Pagination | `limit` (1 to 100, default 50) and `offset`, with a `paging` object |

Read 2026-09-17 from the spec itself and https://developer.swarmhit.com/.

### 2.2 Gap analysis against our integration needs

Requirements from `../process/11-linkedin-heyreach.md`.

| Our need | Swarmhit | Verdict |
|---|---|---|
| Create a campaign **with its message sequence** from code | `POST /campaigns` carries name, `linkedinAccountIds` sender pool, full `sequence` tree, `schedule` (timezone, activeHours, activeDays), exclusion rules and initial `status` in **one call**. Eleven step types including `invite`, `message`, `inmail`, `voice_note`, `ai_voice_note`, `comment_post`, and the conditions `if_connected` and `if_open_profile`. Branch delays via `branchDelays`. Up to 5 A/B variants per message-bearing step | **Covered, better than HeyReach.** HeyReach needs a separate `UpdateSequence` call |
| Edit one step without replacing the tree | `PATCH /campaigns/{id}/sequence/{stepId}`, preserving wiring, delays and other variants. Stable step ids | **Covered.** Nothing else surveyed has this |
| Add leads by profile URL with per-lead custom variables | `POST /campaigns/{id}/leads` with `leads[{profileUrl, firstName, company, customVariables:{...}}]`, max 1000 per request, upsert plus enroll in one call. Returns `{inserted, skipped}` | **Covered** |
| Fallbacks enforced | Any body using `{{variables}}` must set `fallbackNote` / `fallbackText` / `fallbackSubject`; enforced at activation, not at draft | **Covered, and better than our own pre-flight** |
| Start / pause | `PATCH /campaigns/{id}` with `status`. Plus `DELETE /campaigns/{id}`, which HeyReach lacks | **Covered** |
| List seats | `GET /accounts` returns health, `limits`, `usage`, `paused`/`pausedReason`, `cooldownUntil`, `inmailCredits`, `ssi`, `linkedinPlan`, `isPremium`, `country` | **Covered on read** |
| **Write per-seat limits** | **No `PATCH /accounts/{id}` exists.** There is no update-account operation in the 107. Limits are read-only from code | **GAP.** Same weakness as HeyReach. Aimfox and Salesflow both beat both of them here |
| `limits` / `usage` field shapes | Both typed as bare `object` with **no properties defined**: "Per-day sending caps" and "Today's action tally" | **GAP in the spec.** We cannot build against these without a live read. Test item |
| Per-lead status | `GET /campaigns/{id}/leads/{leadId}` returns progress **including full step `history`**. Statuses: pending, running, done, failed, paused, replied, stopped. Plus `GET /leads/{id}/activity` | **Covered, richer than HeyReach** |
| Per-lead control | `pause`, `resume`, `retry`, `stop`, `DELETE` from campaign, `PATCH` interest | **Covered** |
| Webhooks with reply text | `message.received` carries `data.message.text` verbatim plus `from{firstName,lastName,publicIdentifier,providerId}`, `chatId`, `campaignId`, `campaignLeadId` | **Covered** |
| Webhook signature | **`X-Swarmhit-Signature`, HMAC-SHA256 hex over the raw body**, keyed by the endpoint secret, with a `crypto.timingSafeEqual` example in the docs | **Covered. HeyReach has no signature at all** |
| Webhook dedupe and retries | `X-Swarmhit-Delivery` id, at-least-once. Retries at **4s, 16s, 64s, about 4 min, about 17 min**, up to 6 attempts. Auto-disable after **25 consecutive failures** with a `disabledReason`; re-enable via `PATCH {"enabled": true}`. 8-second ack window | **Covered, best in this category** |
| Webhook delivery log | `GET /webhooks/deliveries`, `GET /webhooks/{id}/deliveries`, `POST /webhooks/deliveries/{id}/resend`, `POST /webhooks/{id}/test` | **Covered. Nothing else surveyed has replay** |
| Inbox | `GET /inbox/chats`, `/chats/{id}`, `/chats/{id}/messages`, `POST` a message, `POST /chats/{id}/read` | **Covered** |
| Sender rotation on one campaign | `linkedinAccountIds` pool per campaign, plus `POST /campaigns/{id}/senders/{accountId}/rebalance` | **Covered** |
| Idempotency | `Idempotency-Key` header on 8 send endpoints, with 409 `idempotency_in_progress` and `idempotency_failed` | **Covered. Nothing else surveyed has this** |

Full event catalog (14 subscribable, plus a non-subscribable `webhook.test`): `message.received`,
`message.sent`, `connection.accepted`, `lead.status_changed`, `lead.imported`, `comment.pending`,
`voice_note.pending`, `campaign.finished`, `account.connected`, `account.connection_failed`,
`account.checkpoint_required`, `account.status_changed`, `account.paused`, `account.resumed`.
https://developer.swarmhit.com/webhooks, read 2026-09-17.

One sharp edge in the webhook design: **there is no secret rotation endpoint.** Their own words: *"to
change a secret, create a new endpoint and delete the old one."* And AI reply classification
(`classifyReplies: true`) **consumes workspace credits** and returns `null` when credits run out, so
`classification.interest` must be treated as unknown rather than neutral when null. Both are
manageable, both would have bitten us silently.

### 2.3 Where product maturity is thin

| Item | Finding | Source |
|---|---|---|
| **Changelog** | **Not found.** `developer.swarmhit.com/changelog` 404, `www.swarmhit.com/changelog` 404, absent from the 28-entry sitemap | direct fetch, 2026-09-17 |
| **Versioning and deprecation policy** | **Not found.** The strings *deprecat*, *sunset*, *breaking change* and *versioning* appear **zero times** in the 257KB spec. The only version markers are the `/v1` path and `info.version: 1.6.0` | spec grep, 2026-09-17 |
| **API-level rate limits** | **Not documented.** The only 429 in the spec is the LinkedIn sender cap. **No `X-RateLimit-*` headers anywhere.** By contrast HeyReach documents 300/min org-wide with `X-RateLimit-*` headers | spec grep, 2026-09-17 |
| **Sandbox or test mode** | **Not found** in the public API. The pricing page lists "2 test accounts included" but only in the Infrastructure column, which is a commercial term on a scoped plan, not a public sandbox | /pricing, spec, 2026-09-17 |
| **SDKs** | **None.** No GitHub org, no published client library | 2026-09-17 |
| **Native integrations** | **None.** No n8n node, no Make app, no Zapier app, no Clay integration. Their own posts (`/blog/n8n-linkedin` 2026-08-07, `/blog/make-com-linkedin` 2026-08-04) tell you to use generic HTTP-request and webhook nodes. Aimfox, by contrast, ships an official n8n node, a Zapier app and a Clay recipe | 2026-09-17 |
| **MCP server** | Real, but the published quick-start is broken. See below | 2026-09-17 |

**A concrete, checkable documentation defect.** `https://www.swarmhit.com/mcp` publishes this
`mcp.json` snippet: `{"mcpServers":{"swarmhit":{"url":"https://mcp.swarmhit.com", ...}}}`. On
2026-09-17 `dig mcp.swarmhit.com` returns **NXDOMAIN**: the host does not exist. The endpoint that
does work, per the OpenAPI description, is `https://app.swarmhit.com/mcp?key=swh_mcp_...`, which
returns 401 without a key. The marketing page's copy-paste config cannot connect. This is small, but
it is the kind of thing a team with a release process catches, and it is the only end-to-end claim
on that page that can be tested without an account.

**A marketing inconsistency, same vendor, same month.** The homepage and `/ai-info` say **"100+
safeguards"**; `/pricing`, `/channels/linkedin` and `/blog/make-com-linkedin` say **"250+
safeguards"**. Neither number is defined anywhere. Treat the safeguard count as unverifiable copy.

### 2.4 Status page and incident history

`status.swarmhit.com` is a real page served by UptimeRobot (`stats.uptimerobot.com`). Its public
JSON (`stats.uptimerobot.com/api/getMonitorList/AJuJfMEjSb`, read 2026-09-17) gives hard numbers:

| Monitor | Created | Days of data | Uptime | Days below 100% |
|---|---|---|---|---|
| Swarmhit API | 2026-08-05 15:02:05 | 44 (2026-08-05 to 2026-09-17) | **100.000%** | 0 |
| Swarmhit App | 2026-08-05 10:19:39 | 44 | **100.000%** | 0 |
| Swarmhit CDN | 2026-08-05 10:20:54 | 44 | **100.000%** | 0 |
| Website | 2026-08-05 09:51:35 | 44 | **100.000%** | 0 |

`statistics.latest_downtime: null`. Zero status updates published, ever.

Read it honestly in both directions. A clean 44-day record is a clean 44-day record, and most
vendors in this category publish nothing at all. But these are **HTTP ping monitors, not functional
checks**: a 200 from `/health` does not prove campaigns are dispatching or webhooks are delivering.
And 44 days is a sample, not a track record. HeyReach's page has been tracked externally by
StatusGator since 2025-03-27, which is a year and a half of independent observation.

The Terms are candid about what this buys: *"We do not commit to a specific uptime percentage or
service credits unless they are agreed with you in a separate written agreement"* (§8). An uptime
SLA is listed only on the $2,499/mo Unlimited plan.

---

## 3. Evidence of real customers

| Channel | Finding | Read |
|---|---|---|
| **G2** | **No listing found.** `g2.com/products/swarmhit/reviews` returns 403 to bots; no Swarmhit page surfaced in any search | 2026-09-17 |
| **Capterra** | **No listing found** | 2026-09-17 |
| **Trustpilot** | **No listing found** | 2026-09-17 |
| **Product Hunt** | **No listing found.** `producthunt.com/products/swarmhit` and `/posts/swarmhit` both **404** | 2026-09-17 |
| **AppSumo** | **No listing found** | 2026-09-17 |
| **SaaSHub** | Page exists at `saashub.com/swarmhit`, **zero reviews**, "We don't have any videos for Swarmhit yet" | 2026-09-17 |
| **Reddit** | **Zero results** for Swarmhit across any subreddit | 2026-09-17 |
| **Independent YouTube** | **None found** | 2026-09-17 |
| **Named case studies** | **None.** Not one on the entire site | 2026-09-17 |
| **Attributed testimonials** | **None.** No quote tied to a named, checkable person | 2026-09-17 |

**The logo wall.** The homepage carries "Trusted by teams at" followed by eight logos. From the page
source `alt` attributes, read 2026-09-17: **Vega IT, About Profs, Revenu IA, Lusha, ZoomInfo, Apify,
Skott, Trybe**. Three of those (Lusha, ZoomInfo, Apify) are large established data companies, and
ZoomInfo is a public company. Nothing on the site substantiates any of them: no case study, no
quote, no named contact, no logo-use attribution. A four-month-old startup displaying ZoomInfo's
logo with no evidence is a credibility cost, not a credibility gain.

**The one practitioner mention, and why it does not count.** A LinkedIn post by **Imad Badreddine**
dated 2026-06-22 ranks Swarmhit first among LinkedIn outreach tools: *"Best value for money and the
first tool I'd recommend for AI-native GTM teams. Built MCP-first from day one."* It closes with
*"Comment 'SWARM' and I'll send you a code for '40% OFF for life' for Swarmhit.com."* Swarmhit runs
a public affiliate program at https://www.swarmhit.com/affiliates (read 2026-09-17): **20% recurring
for 12 months** on pay-as-you-go, **$199 to $479 one-time** on Agency and Unlimited, run on
PromoteKit, explicitly recruiting "LinkedIn creators", "sales influencers" and "newsletter writers".
This is paid placement, not a practitioner review. It is the only such post found.

**Everything else is machine-written directory filler.** `aidirectori.es` (2026-07-28, which names
**Alexandre Risser as the listing owner** and reports **domain rating 10** across **105
directories**), `aiwith.me` (2026-07-30), `nextgentools.me` (2026-07-30), `posteezy.com`
(2026-07-30), `sidehunt.io`, `whatlaunched.today` (2026-08-14), `promoteproject.com`. Several recycle
the same paragraph verbatim. A 105-directory SEO blitz is a marketing operation, not customer
evidence.

**Their own numbers, and the one that cannot be true.** From https://www.swarmhit.com/about, read
2026-09-17: "hundreds of teams", "200+ senders running in a single workspace", "Reply rates on
Swarmhit average 11%", "**99%+ Sender accounts active after six months**", "**Less than 1% of
accounts ever hit a permanent restriction**".

The six-month figure is arithmetically impossible from Swarmhit's own operating history. The domain
was registered **2026-05-03**, four months and fourteen days before today. There has not yet been a
six-month cohort. Either the statistic is borrowed from the founders' prior agency (the About page
says Swarmhit "started in 2026 inside a small lead-gen agency"), or it is invented. Neither reading
is good, and neither is disclosed. **Once one published statistic cannot be true, none of the
others can be relied on**, which removes the 11% reply rate and the sub-1% restriction rate from
evidence and leaves us with nothing but the API.

**Customer count estimate: not derivable.** There is no public signal to estimate from. No review
count, no LinkedIn follower count, no funding round, no job posts, no community, no third-party
traffic figure. The only numbers in existence are the vendor's own, and one of them is impossible.

---

## 4. LinkedIn account safety

This section separates what is **proven in the API and docs** from what is **claimed in marketing**,
because the gap between those two is the whole risk.

### 4.1 Proven: how seats connect, and what Swarmhit holds

From the OpenAPI spec `POST /accounts` description and `POST /accounts/{id}/reconnect`, read
2026-09-17. Three connection methods, and the `connectionMethod` field on the Account resource
enumerates them: `cookie`, `credentials`, `hosted`, `infinite`.

| Method | What Swarmhit takes | Note |
|---|---|---|
| `credentials` | LinkedIn **email and password**, "stored encrypted and never returned" | Interactive: a checkpoint comes back as `status: checkpoint_required` |
| `infinite` | Email, password **and `totpSecret`, the 2FA authenticator setup key** | "the sign-in then completes hands-free, solving a 2FA challenge from the secret". This is the seed, not a one-time code: whoever holds it can generate valid 2FA codes indefinitely |
| `cookie` | A raw **`li_at` session cookie plus the `userAgent`** it came from | "A browser session cannot re-establish itself, so these senders never reconnect on their own" |
| Hosted link | `POST /accounts/hosted-link` sends the person to a Swarmhit-served page so **our product never handles the credential**. Swarmhit still does | `connectedVia: hosted_link` is independent of `connectionMethod` |

**Read that plainly.** The lowest-maintenance path Swarmhit recommends is the one where it holds
Luka's LinkedIn password **and** his 2FA seed. HeyReach at the same tier does not ask for the TOTP
seed. This is the single largest custody escalation in the switch, and it is not disclosed anywhere
in the marketing.

BYO proxy is supported: the connect body accepts a `proxy` object and a two-letter `country`. On
reconnect, "a reconnect keeps the sender's stored proxy unless it sends a new one". A proxy failure
surfaces as error code `proxy-failed` on connect and `proxy_failed` on a checkpoint answer.

### 4.2 Proven, and genuinely best-in-class: checkpoint handling

`GET /accounts/{id}/checkpoint`, `POST /accounts/{id}/checkpoint`, `POST
/accounts/{id}/checkpoint/resend`, plus the `account.checkpoint_required` webhook. Checkpoint types:
**2FA, OTP, IN_APP_VALIDATION, PHONE_REGISTER, CAPTCHA**. The `input` field says what answers it
(`code`, `phone`, `none` for mobile-app approval, `hosted` for a captcha that must be solved on
LinkedIn's own page). `expiresAt` is **five minutes** after LinkedIn asked. There is a
`TRY_ANOTHER_WAY` literal to force LinkedIn to offer a different method, described in the docs as
"the way out of an in-app approval nobody can reach".

Documented failure codes on the connect path include **`checkpoint-restricted`**: *"LinkedIn has
restricted the account; clear it on linkedin.com and connect again."* So the answer to "what happens
on a LinkedIn checkpoint" is documented, event-driven and actionable. Nothing else in our survey
comes close. This is a real engineering artefact and it is hard to fake.

### 4.3 Proven: hard limits, enforced server-side

From https://developer.swarmhit.com/linkedin-safety, read 2026-09-17. Per sender, per day, reset at
UTC midnight. Counted per sender account, not per API key or workspace, and the same counters apply
whether the action runs through REST, MCP or a campaign.

| Action | Default / max cap | Vendor's recommended daily use | Hard rule |
|---|---|---|---|
| Connection request | **25 / 40** | 20 or fewer | Weekly cap about **130/week free senders, 150/week paid**, plus **500 pending maximum**. "stay near 100/week to be safe" |
| Message (1st degree) | 40 / 40 | 40 or fewer | connections only |
| InMail | 2 / 40 | 30 or fewer | open profiles free (about 800/month), else plan credits |
| Profile view | 40 / 40 | 40 or fewer | real and visible to the target |
| Search import | 1000 / 2500 | 1000 or fewer | 2500 on Sales Navigator |

Going over returns `429` with `details: {limit, used, scope, resetAt}` where `scope` is `day`,
`week` or `pending`, plus a separate `inmail_credits` scope with code `inmail_credits_exhausted`.
Reads and withdrawals are uncapped. Their own instruction: *"Never sit in a retry loop on a 429.
Retrying does not free the window and the burst pattern itself endangers the account."*

Required pacing for direct actions, from the same page: **8 to 15 minutes between write actions per
sender, randomized, never a fixed interval**; working hours only in the sender's local timezone,
weekdays; spread across 2 or more sessions; vary the daily total by plus or minus 20%; keep writes
under about 5 to 10 an hour. Hygiene: pre-check with the free `GET`s and skip anyone pending or
connected; withdraw stale invites at 3 to 4 weeks; keep pending under 500; re-inviting after a
withdraw is rejected for about 3 weeks; invitation notes are capped at 300 characters and free
senders cannot send them at all.

**This is the most specific safety documentation of any vendor we surveyed, including HeyReach.**
Port the numbers regardless of what we decide about the vendor.

### 4.4 Claimed only: the proxy and the warm-up

| Claim | Where it appears | Where it does NOT appear |
|---|---|---|
| "Dedicated residential proxy per sender" | `/pricing`, `/channels/linkedin`, `/about`, `/ai-info` | **Zero occurrences of `residential` in the 257KB OpenAPI spec.** Nowhere in the developer docs |
| "Managed warmup" / "auto-warmup" | `/pricing`, `/channels/linkedin`, `/ai-info`, homepage | **Zero occurrences of `warm` in the spec except as a lead-tag example.** No ramp schedule published anywhere. No API field exposes warm-up state |
| "100+ safeguards" / "250+ safeguards monitored 24/7" | Both figures, on different pages, same month | Undefined everywhere. Not a testable claim |
| Per-seat browser fingerprint | **Nowhere.** Never claimed, never documented | |
| Proxy provider / ASN | **Nowhere.** No subprocessor list is published; the DPA says one is "available on request" | |

Compare HeyReach, which documents its proxy model in the help centre in concrete terms ("a real IP
address that never changes, and never shared between two accounts", Growth plan, article dated
2026-02-17) and publishes a warm-up ramp (Week 1 five a day, Week 2 ten, Weeks 3+ fifteen to twenty).
Swarmhit publishes neither. **This is the single unknown that decides the seat question**, and it is
also the one thing a one-seat trial can settle in 48 hours (section 6).

### 4.5 The "never restricted" guarantee: there isn't one

There is no guarantee, no warranty and no restriction-linked refund. The exact wording, read
2026-09-17:

- **Terms §4** (effective 2026-08-24): *"Swarmhit interacts with LinkedIn and other platforms on
  your behalf. Those platforms have their own terms, and you remain responsible for following them.
  **We engineer for safety, but we do not guarantee that an account will never be restricted.**"*
- **Terms §9:** *"provided 'as is' without warranties of any kind beyond those that cannot be
  excluded by law. We do not promise specific reply rates, meeting volumes, or revenue."*
- **Terms §10:** aggregate liability capped at fees paid in the preceding twelve months.
- **Acceptable Use §8:** *"Customer must not treat a configured maximum as a guarantee that the
  activity is lawful or safe for a particular account."* Swarmhit may unilaterally *"reduce volume,
  delay actions, require verification, disable a feature, or suspend access"*.
- **Their own safety blog** (`/blog/is-linkedin-automation-safe`, published 2026-07-31, updated
  2026-08-29): *"LinkedIn's user agreement prohibits automation, every automation tool operates
  against that rule... This applies to every tool in the category, **including ours**. Any vendor
  claiming their tool is 'LinkedIn-approved' is misleading you."*

Credit where due: that is the most honest safety writing of any vendor in this survey, and it is
consistent across the legal pages and the blog. The marketing statistics on `/about` are the only
place where the tone breaks, and that is exactly where the impossible six-month figure sits.

**Reports of restrictions or bans tied to Swarmhit: none found, in either direction.** With four
months of history, zero review presence and zero Reddit footprint, that absence carries no
information. It is not evidence of safety.

### 4.6 One product to refuse outright

"**Managed Swarm Profiles** (pre-warmed senders)" on `/pricing` and "**Campaign Ambassadors**" on
`/use-cases/agencies` are rented LinkedIn accounts, priced on request. Their own Acceptable Use §6
forbids renting connected accounts *"except through a Swarmhit feature or plan that expressly
permits it"*, which is the carve-out for this product. Aimfox's equivalent rented-avatar product
drew the most consistent and specific complaint pattern of any product in our alternatives research:
low-quality accounts from distant countries, significant disconnection downtime, and no self-serve
way off the plan. Whatever we decide about Swarmhit, **stay off rented profiles**.

---

## 5. Operational risk

| Risk | Finding | Source | Read |
|---|---|---|---|
| **Team size** | Five people on the About page, one fully named. Plus an unnamed "sister tech agency" claiming 30+ engineers. No LinkedIn company page and no job posts to corroborate any of it. **Plan for a small team; single-developer risk cannot be ruled out** | /about; LinkedIn 404 | 2026-09-17 |
| **Support channels** | **One shared inbox**, `contact@swarmhit.com`, for "demos, pricing, support, security disclosures, and partnerships", plus an Intercom widget. *"read by the team every business day"* | /contact; page source | 2026-09-17 |
| **Support SLA** | Email support on the $39 plan; "Priority support" on Agency ($999); **dedicated success manager and uptime SLA only on Unlimited ($2,499)**. No published response-time target below that. **No public evidence of actual response times** | /pricing; /terms §8 | 2026-09-17 |
| **Pricing** | $39/sender/mo monthly, $29 annual, 7-day trial, every feature on every plan. Agency $999 (50 senders, $799 annual). Unlimited $2,499 ($1,999 annual). Developer/infrastructure pricing **not published**: "heavily discounted", minimum sender count, graduated by band, "scoped on a call". Custom builds "from $3,000" | /pricing; /ai-info "public plans as of 2026-08-19" | 2026-09-17 |
| **Pricing stability** | Unassessable. Four and a half months of history, one published price list. **Not found:** any prior price point to compare against | | 2026-09-17 |
| **Refunds** | **Terms §5:** *"We do not refund unused time on monthly plans."* Cancellation is self-serve from the dashboard, effective end of period. **AUP §9:** serious violations *"may result in immediate termination without refund"*. The only refund right found is **DPA §6**: object to a new subprocessor, no solution reached, prepaid fees for the unused portion refunded | /terms, /acceptable-use, /dpa | 2026-09-17 |
| **Data location** | **Not specified.** Privacy §10: operates from the UAE and "uses service providers and infrastructure in multiple countries". **No cloud provider named. No region named.** | /privacy §10 | 2026-09-17 |
| **Subprocessors** | **Not published.** DPA §6: "available on request at contact@swarmhit.com or through a designated Swarmhit page". `/subprocessors` returns 404. **This is what blocks verifying the proxy provider** | /dpa §6; direct fetch | 2026-09-17 |
| **Retention** | Customer content retained while the account is active plus a limited post-termination window; active copies deleted within **90 days** of termination; backups through normal cycles. Connected-account auth data "removed or rendered unusable after disconnection... within a commercially reasonable period" | /privacy §11; /dpa §11 | 2026-09-17 |
| **GDPR / DPA** | **Genuine and reasonably complete.** SCCs 2021/914 by reference, Module Two (controller to processor) and Module Three (processor to subprocessor), docking clause, Clause 9 Option 2, **Clause 17 governed by Irish law and Clause 18(b) Irish courts**, UK IDTA, Swiss. UAE PDPL, EU GDPR, UK GDPR, CCPA/CPRA all named. Annex I and II completed | /dpa | 2026-09-17 |
| **Security specifics** | **Annex II is generic.** Named measures: role-based access, authentication controls, "encryption of data in transit and encryption at rest **where appropriate**", environment segregation, logging, secure SDLC, backup and incident response, secrets handling, subprocessor diligence. **No cloud provider, no algorithm, no key length, no backup retention period, no RTO or RPO, no pentest cadence, no certification.** No SOC 2, no ISO 27001, no trust page. SSO only on the two top plans | /dpa Annex II; /pricing | 2026-09-17 |
| **Audit rights** | One audit a year, more after a material incident; customer bears the cost unless a material breach is found | /dpa §10 | 2026-09-17 |
| **Uptime commitment** | **None** below the $2,499 plan. Terms §8: *"We do not commit to a specific uptime percentage or service credits unless they are agreed with you in a separate written agreement."* | /terms §8 | 2026-09-17 |

### 5.1 Vendor disappearance: the exit is cheap, and this is Swarmhit's best argument

If Swarmhit vanished tomorrow, what would we lose? On the API evidence, **nothing but the adapter
and a LinkedIn re-login**. Every piece of state is readable:

- `GET /campaigns` and `GET /campaigns/{id}` return the **full persisted sequence** with stable step
  ids, so our approved copy round-trips out.
- `GET /campaigns/{id}/leads` and `GET /campaigns/{id}/leads/{leadId}` return per-lead progress
  **including the complete step history**.
- `GET /leads/{id}/activity` gives the per-lead activity trail; `GET /leads` and `GET /lists/{id}/leads`
  give the audiences.
- `GET /inbox/chats` plus `/chats/{id}/messages` give every conversation.
- `GET /accounts` gives seat health, limits, usage, cooldowns, InMail credits and SSI.
- `GET /webhooks/deliveries` gives the delivery log, and `POST /webhooks/deliveries/{id}/resend`
  replays anything we missed, which no other vendor here offers.
- `DELETE /campaigns/{id}` and `DELETE /leads/{id}` exist, so cleanup is possible. **HeyReach has
  no delete endpoint at all.**

**There is no UI-only state in the documented surface.** That means the CRM mirror is complete: if
we consume every webhook and poll the per-lead endpoints on the daily sweep, Attio holds the full
picture and a vendor exit costs us the adapter rewrite plus reconnecting two LinkedIn accounts to
whatever comes next. That is a real and unusual strength, and it is the reason the trial is worth
running even though the verdict is no.

The genuine residual exit cost is **not data, it is IP**. Moving Luka's and Mahan's accounts changes
the login IP LinkedIn sees on both seats at the moment sending starts. That cost applies to any
switch, is paid once per move, and is the reason not to move twice.

---

## 6. The two comparisons

### 6.1 Scorecard

See section (b) above: **Swarmhit 15/50, HeyReach 36/50**, with the entire gap sitting in the five
rows engineering cannot fix (age, funding, customers, reviews, support record).

### 6.2 First 48 hours of a one-seat trial

Purpose: settle the unknowns that public sources cannot. Cost: $39 and roughly one engineering day.

**Two hard rules, no exceptions.**
1. **Neither Luka's nor Mahan's LinkedIn account touches Swarmhit during this trial.** Use a
   throwaway LinkedIn account we are willing to lose. The whole point is to test whether the IP is
   safe before a real seat sees it.
2. **No message reaches a real prospect.** Seed the campaign with our own profiles only.

| # | Step | What to do | PASS | FAIL |
|---|---|---|---|---|
| 1 | Checkout | Start the 7-day trial on **monthly** billing, never annual. Screenshot the Stripe checkout and the card statement descriptor | Descriptor names Swarmhit or SQUAREZONE | Descriptor names an unrelated entity, or the annual term is pre-selected |
| 2 | Connect a seat | Use `POST /accounts/hosted-link`, not the password path. Connect the **throwaway** account | Hosted link works end to end and we never type a password or a TOTP seed into Swarmhit | Hosted link unavailable, or it still demands password plus `totpSecret` |
| 3 | **The IP test (the decisive one)** | On the throwaway account, open LinkedIn Settings, Sign in and security, **"Where you're signed in"**. Record the IP and location of the Swarmhit session. Look it up (ipinfo.io and IPQualityScore). Repeat on day 2. **Run the identical check on our live HeyReach seat the same hour** | ASN is residential or ISP, country matches the seat's stated country, **identical IP on day 1 and day 2**, fraud score low, and at least as good as the HeyReach reading | Datacenter ASN, IP changes between days, IP shared with another tenant, or materially worse than HeyReach |
| 4 | Limits shape | `GET /accounts/{id}` and dump `limits` and `usage` verbatim. The spec types both as bare objects with no fields | Concrete named per-action fields we can build a pacer on | Empty, null, or a shape we cannot parse. Then treat the limits API as unusable and note the spec is aspirational |
| 5 | Sequence fidelity | `POST /campaigns` with a real sequence: `li/podcast/L4/Owner/note`, invite with a 280-character note, **`branchDelays` set to a 7-day accept-check wait**, message 1 on accept, message 2 at 3 days, message 3 at 7. Then `GET /campaigns/{id}` | The returned `sequence` is byte-identical in content to what we sent, with stable step ids, and the 7-day wait persisted | Any silent coercion of delays, notes or branches |
| 6 | Custom variables | `POST /campaigns/{id}/leads` with 5 seed profiles carrying `customVariables.outreach_hook`, and one lead deliberately missing it | `GET /campaigns/{id}/leads/{leadId}` echoes the variable, the rendered body uses it, and the missing-value lead gets the `fallbackNote` verbatim | Variable dropped, or the fallback fires on a lead that has the value |
| 7 | Step edit | `PATCH /campaigns/{id}/sequence/{stepId}` to change message 2's copy only | Only that step changes; delays, wiring and other steps untouched; response returns the full persisted campaign | Anything else moves |
| 8 | Webhook signature | `POST /webhooks` with `classifyReplies: true` pointed at the existing Vercel proxy, then `POST /webhooks/{id}/test`. Verify the HMAC in our own code with `timingSafeEqual` over the **raw** body | Signature verifies first try, `X-Swarmhit-Delivery` present and unique | Signature mismatch, or the header is missing |
| 9 | Webhook retries | Make the endpoint return 500 for ten minutes, then recover. Read `GET /webhooks/{id}/deliveries` | Retries follow the published 4s, 16s, 64s, ~4min, ~17min ladder; the log shows the failures; recovery resumes without manual re-enable | Retries stop early, or the endpoint auto-disables well before 25 consecutive failures |
| 10 | Idempotency | Send the same `POST /accounts/{id}/connections` twice with the same `Idempotency-Key` | Exactly one invitation lands; the second returns a documented conflict | Two invitations, or an undocumented error |
| 11 | Undocumented API rate limit | Loop a harmless `GET /campaigns` at 200 requests a minute for two minutes. Record any 429 and any `X-RateLimit-*` header | We learn the real ceiling and can write the pacer | Hard 429 with no header and no `resetAt`, meaning we would be pacing blind |
| 12 | Support | Email `contact@swarmhit.com` with three specific questions: (a) the subprocessor list and the proxy provider and ASN type; (b) whether `mcp.swarmhit.com` is meant to resolve, since it returns NXDOMAIN while `/mcp` publishes it; (c) what entity operated Swarmhit before 2026-08-24 | A substantive, specific answer to at least two of the three **inside 24 hours** | Generic reply, deflection, or nothing inside 48 hours. Question (b) is the tell: it is trivially verifiable and a real team answers it in one line |
| 13 | Export | `GET` every resource and rebuild the campaign state offline from the JSON alone | We can reconstruct sequences, per-lead history and the inbox with no UI | Any state only visible in the dashboard. That would kill the "cheap exit" argument, which is the main reason to consider them |
| 14 | Cancel | Cancel from the dashboard on day 2, well inside the 7-day trial. Screenshot the confirmation | Self-serve, confirmed in writing, no charge | Cancel requires emailing support, or a charge lands |

**Decision rule after 48 hours.** Step 3 is a veto: fail it and stop, regardless of everything else.
Pass step 3 plus at least eleven of the remaining thirteen and Swarmhit becomes a credible **second**
vendor to revisit at the 2027-03 re-look, still not a seat holder today. Anything less and the file
closes.

---

## (c) Open questions

1. **Who provides the proxies, and are they residential and dedicated per seat?** The only claim is
   marketing copy. No subprocessor list, no ASN, nothing in the API or docs. Settled only by test
   step 3, or by the vendor publishing a subprocessor list.
2. **What entity operated Swarmhit before 2026-08-24, and why did it change?** Unrecoverable from
   public sources because no archive snapshot predates the change. Ask directly.
3. **Who are "Mo", Sarah, Mehdi and Louisa, and is the Alexandre Risser on the About page a real,
   findable person?** Four of five staff are first-name only and the fifth does not resolve to a
   matching LinkedIn profile.
4. **What is the unnamed "sister tech agency" with 30+ engineers?** It is the entire basis for the
   claim that this is not a five-person operation.
5. **Where does the "99%+ sender accounts active after six months" figure come from**, given the
   domain is four and a half months old? If it is from the founders' prior agency, that should be
   disclosed. If it is not, nothing published by this vendor is usable as evidence.
6. **Are Lusha, ZoomInfo and Apify actually customers?** Three large data companies on a logo wall
   with no case study, quote or contact behind any of them.
7. **What is the API's own rate limit?** Undocumented, no `X-RateLimit-*` headers anywhere in the
   spec. We would be building a pacer against an unknown ceiling.
8. **What do `limits` and `usage` on the Account resource actually contain?** Typed as bare objects
   with no properties in the spec. We cannot design the seat-capacity logic without a live read.
9. **Is there any release history at all?** `info.version: 1.6.0` with no changelog, no deprecation
   policy and no dated release notes means we would be integrating against a moving target with no
   notice mechanism.
10. **Where is the data hosted?** "Multiple countries" is the entire published answer, and there is
    no subprocessor list to narrow it.
11. **Does support answer below the $2,499 plan, and how fast?** Zero public evidence exists in
    either direction.
12. **Does a real Product Hunt or G2 listing exist that our searches missed?** Both canonical
    Product Hunt slugs 404 and G2 blocks bot fetches, so a null result there is slightly softer than
    the rest. Worth one manual browser check before the file is considered closed.
