# LinkedIn outreach vendors: is there anything better than HeyReach for us? (2026-09-17)

Why this exists: HeyReach blocked our writes today with "no active subscription", and it has no
delete endpoint. Before we build further on it, we checked every credible alternative against the
seven requirements in `../process/11-linkedin-heyreach.md` and `heyreach-api-2026-09-16.md`.

Method: vendor API docs, pricing pages, help centres and changelogs first; G2/Capterra/Trustpilot,
AppSumo, Reddit and funding records second. Every fact carries a URL and the date it was read.
Where a claim comes only from a competitor or affiliate page it is labelled. "Not documented" means
we looked and did not find it.

## Two warnings about the evidence in this category

**1. The comparison-content genre is fabricated.** There is a large body of AI-written
"best LinkedIn automation tool" and "HeyReach alternatives" pages publishing precise-looking
restriction-rate statistics. They contradict each other (Northlight: 40% of accounts on
non-compliant tools restricted in Q1 2026; OneAway: Expandi 0% and HeyReach 8% over 90 days;
warmysender: HeyReach 3 to 5%), none publishes a method, and every one sells a competing product.
One of them, https://www.anybiz.io/blogs/linkedin-automation-what-actually-changed/ (2026-07-23),
states HeyReach "cut its LinkedIn functionality and repositioned around email", which is false and
is contradicted by HeyReach's own blog and by our own live API calls on 2026-09-16. **No ban-rate
percentage in this document comes from that genre.** Same caution on review counts: those pages
quote Expandi at 4.0/95, 4.2/141, 4.7/250 and 4.0/847 reviews.

**2. A share of "LinkedIn API" vendors do not exist.** During discovery, more than a dozen sites
surfaced with polished REST docs, curl examples and comparison tables, that have **zero**
third-party footprint: no G2, no Capterra, no Trustpilot, no Product Hunt, no Crunchbase, no named
founders, and in several cases fabricated citations. Do not evaluate any of these without a live
account test: LinkFetch, crispy.sh, UnAPI, OutX, ConnectSafely.ai, Infonet, ScaliQ, Bavlio,
bereach.ai, abm.dev, WaLead, firsttouch.com. Two borderline cases with real legal entities but no
independent reviews anywhere: **Edges** (edges.run, Edges Labs LLC, Delaware) and **Linked API**
(linkedapi.io, What the Flutter OÜ, Estonia, founded 2024, listed on G2 with zero reviews).

---

## (a) Verdict

**Stay on HeyReach.** Nothing found beats it across all seven requirements, and today's blocker is
not a product defect.

### The top 3

| # | Vendor | Why |
|---|---|---|
| 1 | **HeyReach** (incumbent) | The only vendor that does all five hard things at once: creates a campaign **and writes its message sequence** from code, adds leads by profile URL with per-lead custom fields, rotates several seats on one campaign, runs in the cloud on a dedicated static residential IP per seat, and puts the reply text in the webhook. It is also the only one with real commercial scale behind it: bootstrapped, ~$16M ARR, three years, 71+ G2 reviews. |
| 2 | **Aimfox** | The closest thing to a real challenger and the only one that is genuinely cheaper. Dubai entity like us, $49/seat versus $79, **read and write per-seat limits via API** (`GET`/`PATCH /accounts/:id/limits`), real multi-account sender rotation with worker and search roles, reply body in the webhook, campaign start/pause via `PATCH`. It loses on the one thing that would cost us the most: **you cannot build the message sequence from code**, only in their dashboard. |
| 3 | **Swarmhit** | Best-designed API of anything found: one call creates a campaign with its whole sequence, schedule and sender pool; **HMAC-SHA256-signed webhooks**; idempotency keys on every send; account health and limits on the account resource; public OpenAPI; half HeyReach's price. Disqualified today purely on age: founded 2026, zero G2/Capterra/Trustpilot presence, no independent evidence it will exist in a year. |

Two near-misses worth naming: **Salesflow** has the only read-and-write per-seat limits API besides
Aimfox but **does not document sender rotation across one campaign at all**, which is the specific
thing our design is built on. **Unipile** is the best-engineered vendor in the whole field (SOC 2
Type II, HMAC webhooks, per-account geo-matched proxies, €49/mo for up to 10 accounts) but it is
infrastructure, not a sequencer: no campaign engine, no pacing, no warm-up, no human inbox, and
**connection-accepted events can lag up to 8 hours** because LinkedIn exposes no event and Unipile
polls for it.

### The recommendation

**Stay on HeyReach, pay the subscription, and fix three things in our own design.**

1. **The write block is not a defect.** HeyReach's own Campaign API reference documents
   `403 | No active subscription | Workspace has no active subscription` as the expected error on
   `Create`, `UpdateSettings`, `UpdateSequence`, `UpdateAccounts` and `UpdateSchedule`
   (https://www.heyreach.io/blog/campaign-api, 2026-04-21). It is a billing gate. Paying clears it.
   Switching vendors to escape it would be switching to escape an invoice.
2. **The missing delete endpoint is real but cosmetic for us.** Confirmed by an independent
   integrator's audit: "There is no `delete` / `stop` / `cancel` endpoint... once created, a
   campaign exists forever and can only be paused"
   (https://github.com/bcharleson/heyreach-cli, HEYREACH_API_AUDIT.md, 2026-05-04). We create eight
   campaigns once and then run them. The Smartlead adapter never needed delete either.
3. **Every alternative loses something we already have.** The seven requirements eliminate the field
   in three passes.
   - **R4 (cloud-run with a dedicated residential IP per seat)** removes **Reply.io**, **lemlist**,
     **Linked Helper 2** and **PhantomBuster**. Reply.io and lemlist both run LinkedIn through a
     Chrome extension, and lemlist additionally has **no per-seat LinkedIn IP at all** (its
     "Rotating IPs" feature is email-only). Linked Helper is a desktop app on your own IP.
     PhantomBuster needs us to custody a raw `li_at` cookie per seat. It also removes **La Growth
     Machine**, which claims "100% cloud, no browser extension to detect" on its homepage while its
     own ToS, a 2026 help article and its own API spec all say a desktop widget must be open.
   - **R1 (create or select a campaign, add leads by profile URL with custom variables, start and
     pause)** removes **Dripify** (its lead-upload schema has no field for a per-person hook, and
     campaigns can only be toggled in the UI), **Waalaxy** (four endpoints, no webhooks, no per-lead
     read at all), **Expandi**, **We-Connect**, **Closely**, **Meet Alfred** and **Zopto**.
   - **R3 (rotation across seats on one campaign)** removes **Salesflow** and **Skylead**, both of
     which have genuinely good APIs and neither of which documents LinkedIn sender rotation
     anywhere.

   What survives all seven is **HeyReach, Aimfox, Swarmhit and Prosp**, and on requirement 7
   HeyReach beats the other three by an order of magnitude.
4. **The adapter is already built.** `tools/ingest/heyreach.py` is 2,324 lines with 62 tests,
   committed today. It is larger than the Smartlead adapter (1,895 lines). Roughly 35 files across
   `tools/ingest/` and `tools/planner/` reference HeyReach, including `campaign_reconcile.py`
   (232 references), `events.py` (82), `cutover.py` (68) and `sweep_completed.py` (44).
5. **The real hidden cost of switching is not engineering, it is IP.** HeyReach gives each sender a
   dedicated static residential proxy that never rotates and is never shared
   (https://help.heyreach.io/en/articles/9877960-is-heyreach-safe-to-use, 2026-02-17). Moving Luka's
   and Mahan's accounts to another vendor changes the login IP LinkedIn sees on both seats at the
   exact moment we start sending. That is a fresh location-change signal on day one of the channel,
   for no gain.

### Two design bugs to fix regardless of vendor

These came out of the research and they matter more than the vendor question.

| Problem | Evidence | Fix |
|---|---|---|
| **Our 8 campaigns with both seats on each will starve each other.** HeyReach daily limits are per LinkedIn account, not per campaign, and split proportionally across every campaign that seat is in. "The first launched campaign takes priority, and can sometimes max out all the actions." "We advise running a max of 2 campaigns simultaneously from 1 LinkedIn account." "You can't prioritize specific campaigns." | https://help.heyreach.io/en/articles/9932860-campaign-setup-most-common-mistakes and https://help.heyreach.io/en/articles/9892903-how-to-configure-my-sending-limits (both "updated this week" as of 2026-09-17) | Collapse to at most 2 live campaigns per seat at a time. The planner must own which two are live, not assume all eight draw evenly. |
| **Our sequence's accept-check delay is too short.** Our design is "connection request then message 1 on accept". HeyReach: "Setting the delay time to 1 day is often too short. When a lead accepts after just 1 day, they have already been moved to the left side of the sequence... For optimal results, set the delay to 7-12 days." | https://help.heyreach.io/en/articles/9932860-campaign-setup-most-common-mistakes | Set the `CHECK_IS_CONNECTION` branch delay to 7-12 days in `build_sequence_tree`, not 1. |

---

## (b) Comparison across the seven requirements

**R1** real public API (create or select campaign, add leads by profile URL with custom variables,
start/pause, list seats, read per-lead status) ·
**R2** webhooks for sent / accepted / message sent / reply with text / campaign finished ·
**R3** multi-seat, per-seat daily limits, rotation across seats on one campaign ·
**R4** cloud-run with dedicated residential IP per seat, published limits, warm-up ·
**R5** an inbox our two senders can answer from ·
**R6** sane price at 2 seats now and 5 to 10 later ·
**R7** vendor credibility.

| Vendor | R1 API | R2 Webhooks | R3 Seats + rotation | R4 Safety | R5 Inbox | R6 2 seats/mo | R7 Credibility |
|---|---|---|---|---|---|---|---|
| **HeyReach** | **Yes.** Create + **UpdateSequence** + Start/Pause/Resume, AddLeadsToCampaignV2 by `profileUrl` with `customUserFields`, GetLeadsFromCampaign, li_account/GetAll. 82 endpoints. No delete. Swagger returns a redirect loop, so no machine-readable spec. | **Yes.** 12 events, reply text in `recent_messages[].message`, `campaign_completed`, auto-tag sentiment. **No signature.** | **Yes.** Rotation on one campaign is the core product. Per-seat limits are **UI only, not in the API**, and shared proportionally across campaigns. | **Yes.** Cloud, dedicated static residential proxy per seat on Growth, auto-freeze at ~100 invites/wk and 200 actions/day, published warm-up ramp. | **Yes.** Unibox, multi-seat, readable and replyable via API. | **$158** monthly, **$126** annual | **Strong.** 2023, bootstrapped, ~$16M ARR, G2 4.6/71, status.heyreach.io live. No SOC2/ISO. |
| **Aimfox** | **Almost.** `POST /campaigns` creates it, `PATCH` sets ACTIVE/PAUSED, `DELETE` removes it, `/audience/multiple` adds leads by `profile_url` with `custom_variables`, `GET /accounts` lists seats, per-target `state` and `/analytics/recent-leads`. **But: "the audience, schedule, and connection flows will need to be configured separately through the Aimfox dashboard." No sequence write from code.** | **Yes.** 17 events incl. `connect`, `accepted`, `message`, `new_reply` (**with `body`**), `campaign_ended`. No HMAC; an optional auth header instead. Retries not documented. | **Yes, properly.** Multi-Account Campaigns with worker and search roles, targets lock to a worker on first committal action, workers addable mid-campaign. **`GET`/`PATCH /accounts/:id/limits` reads and writes weekly limits.** | **Yes.** Cloud, local IPs from 70+ countries or BYO, warm-up flag exposed in the limits API, 200/week published cap. | **Yes.** Unibox across seats, fully API-addressable, voice notes and attachments. | **$98** | **Weak-to-moderate.** Dubai (SocialGrowth LLC FZ), ~9-10 staff, founded 2022 or 2024 (conflicting), G2 4.7/37, AppSumo 4.1/59. status.aimfox.com live. **Privacy policy last updated 2023-01-17.** No SOC2. |
| **Swarmhit** | **Yes, best designed.** One-call `POST /campaigns` with sequence + schedule + sender pool, `/campaigns/{id}/leads`, hosted sender connect, account health and limits on the resource, public OpenAPI, idempotency keys. | **Yes, best.** HMAC-SHA256 `X-Swarmhit-Signature`, delivery log, `message.received` plus accept and reply events. | **Yes.** Sender pool per campaign with rotation, per-account caps in the API. | **Yes** (claimed). Cloud, dedicated residential proxy per sender, managed warm-up, "250+ safeguards". | **Yes.** Unibox with AI interest tags, answerable via the same API. | **$78** monthly, **$58** annual | **No track record.** Founded 2026, Dubai LLC-FZ, no G2/Capterra/Trustpilot, no funding record. |
| **Salesflow.io** | **Partial.** Legacy API: list campaigns, `members/Import` by `linkedInUrl` with `customFields[]`, **start** a campaign, `accounts/list`, per-lead status bitfield, webhook CRUD. New API: **`GET`/`PATCH /accounts/{id}/limits`**. **No create campaign, no pause endpoint.** | **Yes.** MEMBER_CONNECTED, REPLY_DETECTED, FOLLOWUP_SENT, INVITATION_WITHDRAWN, TAGGED_AS_LEAD; `Custom1`-`Custom10` round-trip. Reply text arrives as an **HTML transcript blob** you must parse. No campaign-finished. No signing. | **Partial.** Multi-seat, per-seat limits via API. **Sender rotation across one campaign is not documented anywhere.** | **Yes.** 100% cloud, no extension. Dedicated IPs claimed, possibly Agency-plan only. Published per-action delay + jitter table. No warm-up feature. | **Yes.** Unified inbox on all plans. | **$198** (Starter needs 5 seats) | **Moderate.** 2018 London, bootstrapped, ~20-22 staff, G2 4.3/~138. No status page, no SOC2/ISO. |
| **Reply.io** | **Yes, on paper the richest.** Create sequence with typed LinkedIn steps, `POST /v3/contacts` with `linkedInUrl` + `customFields[]`, start/pause, and **`GET /v3/linkedin-accounts` returning live per-action usage plus Fixed/Ranged limits**. Much of v3 is Beta-tagged. | **Yes, best event model.** `linkedin_message_replied` carries `linkedin_message` = raw reply text. Plus `linkedin_reply_categorized` (sentiment), `contact_finished` with reason, seat alerts. Retries 2h then auto-disable. No signing. | **Yes.** `linkedInAccounts[]` on a sequence gives rotation. Per-seat limits configurable via API. | **No.** LinkedIn runs through Reply's **Chrome extension**; their own API doc connects a seat "via browser extension". No proxy feature. No LinkedIn warm-up. | **Yes.** Unified email + LinkedIn inbox, API-exposed. | **$178** annual Multichannel | **Good product, poor billing.** G2 4.6/~1,400, the largest base here. Dominant complaint everywhere: undisclosed 3-month minimum, no self-serve cancel, no refunds. |
| **lemlist** | **Yes, the best of any established vendor.** 143 operations. `POST /campaigns`, `POST /sequences/{id}/steps` with **nine typed LinkedIn step types** plus conditions (`linkedinInviteAccepted`, `linkedinNetworkCheck`), leads with `linkedinUrl` + arbitrary custom fields, start and pause, `GET /team/senders`, `GET /users/{userId}` returning `linkedIn.inviteLimit` and `linkedIn.sendLimit`, LinkedIn-native lead states. **Caveat: two breaking changes shipped in 2026 and the legacy unsubscribe routes sunset 2026-11-01.** | **Yes.** ~76 events incl. `linkedinInviteDone`, `linkedinInviteAccepted`, `linkedinSent`, `linkedinReplied`, `campaignComplete`, `sendLimitReached`. Optional shared `secret` echoed in the body, **not a signature**. **Reply body is not a documented payload field.** | **Yes**, both email round-robin and LinkedIn "RANDOM or DYNAMIC sender campaigns" plus ownership-based Dynamic Senders. **Sharp edge: changing a sender mid-campaign pauses every lead launched before the change, and the campaign still reads Active while sending nothing.** | **No. Two separate failures.** Execution location is **not documented**, and lemlist's own docs tie LinkedIn to the Chrome extension and browser cookies. And there is **no dedicated IP for LinkedIn, confirmed absent**: "Rotating IPs" appears only under email deliverability, and lemlist's own advice is to "avoid frequent device/IP changes", which implies the IP is yours. Ramp-up exists for **invites only**; messages, visits, follows and comments start at full cap on day one. | **Yes.** Unified inbox across email, LinkedIn, SMS, WhatsApp, team-level, API-addressable. | **$218** monthly, **$174** annual (Multichannel $109/user) | **Strong on paper, one severe incident.** 2018, lempire SAS Paris, bootstrapped at 40% EBITDA, ~150-270 staff, G2 4.6/2,094, **SOC 2 Type 2 at trust.lemlist.com**, status page. **But on 2026-04-08 lemlist deleted its own production database and permanently lost ~3 days of customer data.** |
| **Prosp.ai** | **Partial.** One vendor-documented endpoint (`POST /api/v1/leads` with `linkedin_url` + `data`). Start/stop and per-lead stage known only from a community MCP wrapper. **The API reference URL Prosp's own help centre gives developers returns 404.** Auth key travels in the JSON body. | **Partial.** 12 events incl. connection sent/accepted, message sent, reply received. **No campaign-finished. Payload schema undocumented, so reply text unconfirmed.** | **Yes.** Sticky random sender rotation, per-action campaign limits. But 1 Prosp account = 1 LinkedIn profile, so 5 seats means 5 signups. No seat-list endpoint. | **Yes.** Cloud, free dedicated residential proxy per account, published limits, auto-pause on weekly cap. **Account-level cap not enforced across campaigns.** | **Yes.** Multi-account unibox with tags and assignment. | **$165** (incl. 2.9% card fee) | **Weak.** 2023, 8 employees, no G2, no status page, Trustpilot 3.3/13 with refund refusal and double billing. |
| **Expandi** | **Partial.** Per-campaign "reversed webhook" URL accepts `profile_link` + `first_name` + `company_name` + `custom_placeholder`, and can pause/resume a lead. A fuller credentialled API is referenced by Expandi's own blog but **no public reference exists**. No campaign create, no campaign start/pause. | **Yes, rich.** Connection sent, accepted (plus an active-campaign-only variant), message sent, replied, **campaign finished**, contact tagged, **interest status changed** (native sentiment), and capacity signals ("account has no connection requests scheduled"). Registration is UI-only. No signing. | **Closest of the non-rotators.** "Shared Campaigns" **split and dedupe** an audience across accounts in batches every 24h, which is not the same as rotating senders within one campaign. | **Partial, and worse than advertised. Expandi's own docs confirm the per-account IP is DATACENTER, not residential.** Warm-up curve is published (5/day rising to 21/day over 14 days), which is better than most. | **Yes.** | **$198** monthly, **$158** annual | **Good on paper, mixed underneath.** 2019, Netherlands, founder-led, 3,000+ customers. Trustpilot 234 reviews with **18% one-star**. Status page has four lights, no history, copyright 2021. |
| **Unipile** (infrastructure, not a sequencer) | **Partial by design.** Raw LinkedIn actions: send invitation, send message, list/read chats, profiles, search, InMail credits, hosted auth, `PATCH /accounts/{id}` for proxies. **No campaign object, no sequence, no seat-limit model.** | **Partial but well built.** `message.new` carries the **body text**, plus `account.status.*`. **HMAC-SHA256 `unipile-signature: t=,v0=` with a documented verification scheme.** But **`relation.new` (connection accepted) is polled, not pushed, and can fire up to 8 hours late** by Unipile's own admission. | **No campaign concept.** Rotation is whatever your code does. | **Partial.** Fully server-side, automatic fixed per-account geo-matched proxy, 50+ countries, BYO supported. **But: "We don't enforce any limits on our side." No pacing, no warm-up. You build it.** | **No UI.** Chats and messages are API primitives; you build the inbox. | **€49/mo for up to 10 accounts, unlimited API calls** | **Best in the field.** UNIPILE SAS, France, registered 2020-07-10, €1.5M seed from Bpifrance 2023-03-07. **SOC 2 Type II, CASA Tier II, GDPR, EU-only data on Scaleway, annual pentests.** status.unipile.com live. |
| **We-Connect** | **No.** The published sitemap enumerates the whole API: 11 endpoints, **10 reads and one write** (`import-contacts-into-campaign`). No create, no start/pause, no seat listing. "Push via API or Webhook" is listed as **coming soon** in their campaign builder. A separate product, **We-Link** (we-link.ai, $39 for 4,000 calls), claims 70+ endpoints but **its docs render nothing**. | **Partial.** UI-configured, "ten different events", accepted and replied confirmed. **Reply body text not documented. No HMAC. No retries documented.** | **No.** **Multi-sender campaigns is a Scale-plan feature and the Scale plan is marked "Soon".** | **Yes, the best-architected of the cheap tier.** Cloud, **dedicated residential IP from the account holder's home country**, warm-up capping invites at 15/day, randomized actions, and **smart activity monitoring that auto-pauses campaigns when LinkedIn restricts an account and auto-resumes after a week**. | **Yes.** Unified LinkedIn Classic + Sales Nav + Recruiter + email inbox with AI auto-reply. | **$98** annual Growth | **Moderate.** Founded 2018, G2 4.6/83. **No status page, no security or GDPR page, no funding or headcount documented.** One severe unresolved billing complaint (see section c). |
| **Dripify** | **No, on the one field that matters.** Real public API (shipped September 2026) at `api.dripify.com`, `X-Api-Key`, 60/min and 5,000/day, but Dripify's own words are "read-only public API" with one write. That write, `POST /campaigns/{id}/leads`, **always creates a new list** and its schema accepts **exactly one of `linkedinUrl` or `publicId` per lead and nothing else. There is nowhere to put our per-person hook.** Their docs: "enabling/disabling a campaign is not part of the public API in v1 and must be done from the Dripify UI". Gated to Pro ($59 annual) and Advanced. | **Yes, and uniquely good.** Per-campaign triggers for request sent, request accepted, first message sent, **and "After LinkedIn reply is received" carrying a `LinkedIn conversation` property with the full thread, both sides** (added August 2026). Fires on the first reply only unless the lead is resumed. No campaign-finished. No signing, no documented retries, but a webhook is auto-disabled after repeated errors. **Best per-lead observability of any candidate:** `GET /leads/{id}/activity` returns a full timeline with `sequenceEventType` and error codes. | **No.** Per-seat limits in UI with a 1-10 range randomiser. Rotation across one campaign is not documented, and three independent sources confirm its absence. No unified multi-seat inbox. | **Yes** cloud, no extension. A "unique IP from your local region" is claimed on all plans, but **the IP type is not documented anywhere**, which matters because Dripify's own blog says "Residential IPs are safer" than datacenter. Marketed quotas (75/day invites) are **2.5x to 3.75x their own recommended safe limits** (20-30/day). Automated ramp ("Activity Control") is **Advanced-tier only**, and the 7-day trial has **no daily limits at all**. | **No.** Per-seat inbox only from Pro. | **$158** monthly, **$118** annual (Pro) | **The weakest governance in this report. No named legal entity, no registered address, no named founder or CEO anywhere on any Dripify property. No status page. No SOC 2, no ISO, no public DPA, no public sub-processor list.** Their LinkedIn company page renders the name with **Cyrillic homoglyphs** and declares the company type as "Public company", which is false. G2 4.5/286-338, Capterra 4.7/477, Trustpilot 4.6/427. |
| **La Growth Machine** | **Partial.** Real API (`https://apiv2.lagrowthmachine.com/flow`, Bearer or `?apikey=`, 50 calls/10s) with an official n8n node: lead create/update/search/status/logs/conversations, audience list, campaign get/stats/messages, **List Identities**, send LinkedIn message. **No campaign create, no start/pause.** Lead fields are a fixed set with **no arbitrary custom variable**, so our per-person hook has nowhere to go. Pro-tier gated. | **Partial.** Inbox webhooks only: a LinkedIn or email message **sent or received**, carrying the message, conversation, full lead record and last 20 messages. **No connection-sent, no connection-accepted, no campaign-finished.** | **No, conceded by LGM itself.** Their own HeyReach comparison page credits HeyReach with "multi-account rotation" and describes LGM only as "per-identity". Campaign creation picks one identity: "**Repeat these steps for each identity** to scale". Per-identity limits are published and configurable (80 visits / 80 invites / 120 messages per day). **No roles or permissions exist: every member sees every campaign, identity, lead and setting.** | **Contradicts itself in four places.** Marketing says "100% cloud-based, no browser extension to detect". Their **ToS** says the software "may be either installed on the Client's device (computer running Windows or Mac OS)". A 2026-04-02 help article says "**your widget must be open**". Their **own API spec** makes `identityId` conditional on "LinkedIn connected and **widget open**". Proxies are claimed as 5G mobile, 4G mobile and residential on three different pages. | **Yes**, team-level, but **no mobile app and pre-campaign history never syncs**. | ~**€120-300** per identity | **Bootstrapped, profitable, French (B3 SAS), EU-only servers, current DPA.** But: 56 G2 reviews after 7 years, no security page, no SOC 2 or ISO, a status page with a single monitor and **zero incident write-ups ever**, an anti-chargeback clause in the terms, and a 2025-07-22 Trustpilot report alleging **a cross-tenant email leak** where support demanded videos to "prove" the issue. |
| **Skylead** | **Yes, and stronger than expected.** Its API can **create a campaign, activate it, deactivate it, provision a seat and connect a LinkedIn account** end to end, which is more than Expandi or La Growth Machine can do. Public reference docs remain thin. | **Yes.** Event types include contact replies and label added, with a **Global Webhook covering all past, present and future campaigns** so new campaigns need no re-registration. | **No, and this is a clean negative.** A sweep of all 155 public help articles found **zero** references to LinkedIn sender rotation. Campaign Settings names "**the** LinkedIn account" in the singular, while the same page documents multi-sender explicitly **for email**. Per-seat limits are published per action and shared across all that seat's campaigns. | **Yes, confirmed.** Cloud with no extension ever, on the CEO's record and corroborated by the same corpus sweep. Country-matched proxy, BYO supported, **but the proxy type is not documented anywhere** and "dedicated" appears only on the blog. Warm-up is auto-on for 3 weeks with no published curve. | Yes (Smart Inbox, per seat; cross-client Unibox is agency-tier and undocumented) | **$200** ($100/LinkedIn account) | **Capable product, weak governance.** 2019, Belgrade + London entity, bootstrapped, G2 4.5/126 (the healthiest base of the three). **But: no status page, no security page, no SOC 2 or ISO, terms last touched July 2023, "all payments are final", and the DPA link in their own privacy policy returns 404.** |
| **Waalaxy** | **No.** The whole public API is four operations: `GET /integrations/test`, `GET /prospectLists/getProspectLists`, `GET /campaigns/getAll`, `POST /prospects/addProspectFromIntegration` (which does take a rich `customProfile` plus `customVariables[{label,value}]`). No create, no start/pause, no seats, **and no read endpoint for prospects at all, so there is no polling fallback either.** API gated to Advanced (€49) or Business (€69). Their own docs give two different base URLs. | **Barely.** No webhook management API and no event subscription. One UI-configured "Action on Response" that fires on a **reply**, plus a CRM Sync sequence step. **No connection-sent, no accepted, no message-sent, no campaign-finished. Reply body not documented. No signing, no retries.** | **No.** Their own FAQ on moving a campaign between accounts: "No, this is not possible. Everything remains linked to the original account." Per-seat quotas are adjustable **downward only**. | **Cloud since 2026-07-01** (extension removed from the Web Store), with a fixed per-user IP of unspecified type, quota randomisation to 80-100% of max and 2-3 minutes between actions. **But: you must hand Waalaxy your LinkedIn password AND your 2FA TOTP secret key, and there is no automated warm-up at all, only manual advice.** | Yes, but a **€20/seat/mo paid add-on at every tier**, and it cannot detect replies outside a campaign. | ~**€138** (Advanced + Inbox, 2 seats) | **Largest review base in the category** (Trustpilot 4.8/1,282, G2 4.6/530) **but read the terms.** Waalaxy's help centre says both "Waalaxy is 100% undetectable as a tool by LinkedIn" and, on the same page, "**Waalaxy does not comply with LinkedIn's Terms of Service. As a result, we have no leverage to recover a banned account.**" Terms §14 **explicitly disclaim processor status and require you to indemnify Waapi**. No DPA, no sub-processor list, no status page, no SOC 2. |
| **SalesRobot** | **Partial, better than expected.** `POST /api/campaign` creates, start/pause exist, `GET /api/linkedinAccounts` plus `quotasettings`, inbound webhook with `customColumns`. Base host is their backend company's domain, `api.boomtechinc.com`. | **Partial.** Inbound example shows `replyMessage`; **outbound payload schema not published.** Auth is an unguessable UUID in the URL, no HMAC. | Not documented | Not assessed | Yes | **$118-158** ($59-99/account) | Not assessed. API from the $79 Advanced tier per third parties. |
| **PhantomBuster** | **No, as a sequencer.** Phantoms are stateless jobs. Launch/stop a run, fetch output. No campaign object, no seat registry, no seat limits. **Workflows, the objects that do full outreach, cannot be launched via API at all.** | **No.** One event: end of an agent run, with a `resultObject` blob. No per-lead events, no reply event. Polling via `/agents/fetch-output` is good but it is polling. | **No.** Multi-account is capped at 4 and is **scraping Phantoms only**. | **Partial.** Cloud, but **we supply and custody a raw `li_at` session cookie per seat**, and bring our own proxy. | **No.** Inbox Scraper only, no reply UI. | **$56** (unlimited users; execution hours are the constraint) | **Good vendor** (2016 Paris, EU data residency, real status page with public incident history) **but wrong product.** |
| **Linked Helper 2** | **No API at all.** Webhooks in both directions only. Incoming webhook takes a LinkedIn URL plus `cs_*` custom fields (our hook fits). No campaign list, no start/pause, no seats, no per-lead pull. | **Partial.** Webhooks are sequence steps, not an event bus. A "Send replied to Webhook" plug-in gives clean `replied_message_N_text` fields. No campaign-finished. No signing. | **No.** 1 licence = 1 LinkedIn account. Their own FAQ says use exclude lists to keep teammates off the same leads, which is manual dedupe, not rotation. | **No.** Desktop app or a VPS you run. Bring your own proxy. | Per-instance inbox, not unified | **$120** Cloud Pro monthly, **$66** at 12 months | **Actively shipping**, but Trustpilot shows a review-solicitation integrity warning on the vendor profile. |
| **Closely** | **No API exists.** No docs subdomain, no help-centre article, no API row on the pricing page. **Their own blog post titled "Closely API Integration" documents Close.com's endpoints, a different company's product.** | **Minimal.** One webhook URL. Documented triggers are add/remove tag and add/remove note. **Connection accepted, reply received and reply text are all undocumented as events.** | **Not documented.** A Product Hunt reviewer reports the opposite: "we can run only one campaign at a time per LinkedIn account". | **Yes** on paper: cloud, dedicated residential IP per account, warm-up. Limits not published by the vendor. | Yes ("Inbox Hub"), but a reviewer reports **receiving syncs only every 2 hours**. | ~**$127** (Growth, third-party-cited) | **Worst here. Trustpilot 1.5/5 from 76 reviews, 33% one-star.** No status page, no security page, HQ conflicting across four countries. |
| **Meet Alfred** | **No.** An API exists but **publishes no base URL, no paths and no schemas**. Campaign pause/resume and send-message are only reachable through an undocumented internal API authenticated by a **browser session cookie**. | **No outbound webhooks at all.** Polling only. | **No.** ToS forbids more than one LinkedIn profile per account. Limits are global and "randomly allocated" across campaigns with priority to older ones. | **Partial.** Cloud on AWS, but **you type your LinkedIn password into their dashboard and their own docs tell you to disable 2FA.** | Yes | **$198** monthly, **$98** annual (Pro is the API tier) | **Weak.** ~10 staff, half in support, no engineers visible. G2 3.3/33, Capterra 2.8/13 with Customer Service 1.9. Trustpilot's newest review is ~10 months old. |
| **Zopto** | **Dead.** zopto.com 301-redirects to Zeekeo. Self-serve product discontinued. Legacy API docs are still online and point at a console that no longer exists. | No | No | n/a | n/a | $298 (Zeekeo DIY $149/seat, sales-led only) | **Disqualified.** |

Ruled out as the wrong category, with reasons: **Breakcold** (its own docs say it cannot send
LinkedIn connection requests), **Amplemarket** ($600/mo minimum, annual only, no seat listing, no
start/pause), **Octopus CRM** (extension, no API), **LiProspect** (no API, site mid-relaunch),
**Lobstr.io** (scraper, does not send), **Buska** (social listening), **Scrubby** (email
validation), **Hyperise** (image personalization add-on), **Bigly Sales** (voice and SMS),
**Lyne.ai** (icebreaker generation), **Linkedbase** ("API access" claimed on directories, no docs
page exists anywhere), **MirrorProfiles** (account rental, not an outreach tool), **TexAu** and
**Kanbox** (real APIs but workflow-oriented, campaign control unconfirmed).

---

## (c) Per-candidate evidence

### HeyReach (incumbent)

**API.** Base `https://api.heyreach.io/api/public`, header `X-API-KEY`, no OAuth, keys do not
expire. Twelve resource groups, 82 endpoints. Campaign flow: `POST /campaign/Create` (DRAFT), then
`UpdateSettings`, **`UpdateSequence`**, `UpdateAccounts`, `UpdateSchedule`, then `StartCampaign`,
with `Pause` and `Resume`. Leads via `POST /campaign/AddLeadsToCampaignV2` (100 per call,
`accountLeadPairs[]`, `profileUrl` as the identity key, `customUserFields[{name,value}]` referenced
in copy as `{name}`). Also
`PATCH /campaign/UpdateLeadCustomFields/campaigns/{campaignId}/leads/custom-fields`. Per-lead state
via `GetLeadsFromCampaign`, returning `leadCampaignStatus`, `leadConnectionStatus`
(None / ConnectionSent / ConnectionAccepted) and `leadMessageStatus` (None / MessageSent /
MessageReply). Seats via `POST /li_account/GetAll`. Inbox reads **and sends replies**.
Sources: https://www.heyreach.io/blog/campaign-api (2026-04-21, HeyReach's own),
https://documenter.getpostman.com/view/23808049/2sA2xb5F75,
https://help.heyreach.io/en/articles/9879182 (2026-03-04, custom variables),
https://www.swarmhit.com/blog/heyreach-api (2026-08-20, a competitor but the most accurate
third-party teardown found).

**Being the only vendor that can write the sequence from code is the single biggest reason to
stay.** Aimfox, Salesflow, Expandi, Dripify, We-Connect and Closely all require the message
sequence to be built by hand in a dashboard. `campaign_reconcile.py` (WPL3) exists to write eight
approved sequences from the copy doc. No alternative supports that except lemlist and Swarmhit.

**Since our last pass HeyReach also shipped a LinkedIn Account Login API** (2026-07-23): connect by
credentials with 2FA or by cookies, check login status, submit a PIN, reconnect, re-sync, remove an
account with force-remove from active campaigns, update proxy settings, re-login Sales Navigator or
Recruiter. Webhook support for login completion is on the roadmap.
https://www.heyreach.io/blog/linkedin-login-via-api

**The 403 we hit today is documented.** Every write endpoint lists
`403 | No active subscription | Workspace has no active subscription`.

**Known API defects, from an independent integrator's audit** (bcharleson/heyreach-cli,
HEYREACH_API_AUDIT.md, 2026-05-04): no delete/stop/cancel for campaigns; `StartCampaign` is real
but **absent from HeyReach's own published docs**; the Swagger UI at `api.heyreach.io/swagger`
returns an infinite redirect loop so there is no machine-readable OpenAPI spec; `Resume` rejects
DRAFT campaigns with a misleading error; **campaigns silently auto-pause when the lead list is
empty**; the sequence validator's 3-hour minimum `actionDelay` is undocumented.

**Rate limit still unresolved.** HeyReach's Postman "Get Started" page says 60/min; HeyReach's own
blog, Swarmhit, Nango and the community CLI all say 300/min org-wide, and no response carries an
`X-RateLimit-*` header. Keep the adapter at 60.

**Seats and limits.** Per-seat daily limits are configured in the UI ("Configure limits" per action
type). **No limits endpoint in the API.** Limits are per LinkedIn account, shared proportionally
across every campaign that seat is in, with priority to the first-launched campaign and no way to
prioritise. https://help.heyreach.io/en/articles/9892903-how-to-configure-my-sending-limits ·
https://help.heyreach.io/en/articles/9897768-multiple-linkedin-senders-on-one-campaign-sender-rotation ·
https://help.heyreach.io/en/articles/9932860-campaign-setup-most-common-mistakes

**Safety.** Auto-freeze near ~100 invites/week and 200 actions/day, not overridable. Dedicated
static residential proxy per sender on Growth, "a real IP address that never changes, and never
shared between two accounts"; Agency and Unlimited require BYO proxies. Hard cap 200 connection
requests per week per sender. Recommended 25/day warmed, up to 40/day allowed. Warm-up ramp Week 1
5/day, Week 2 10/day, Weeks 3+ 15-20/day.
https://help.heyreach.io/en/articles/9877960-is-heyreach-safe-to-use (2026-02-17) ·
https://help.heyreach.io/en/articles/15128619-how-do-connection-request-limits-work-in-heyreach

**One safety claim is contested.** A competitor (Linked Helper) ran a two-account test in June 2026
and reported the observed HeyReach session IPs were **datacenter** addresses in one /24 with IPQS
fraud scores of 100/100, not residential: https://www.linkedhelper.com/reviews/heyreach-review. That
is a direct competitor and the method is not reproducible from the page, but it is cheap for us to
check on our own two seats, and it tests requirement 4 directly.

**Pricing** (https://www.heyreach.io/pricing and help.heyreach.io/en/articles/14741630, read
2026-09-17). Growth under 10 senders: $79 monthly, $71 quarterly, $63 yearly per sender. Ten or
more: $59 / $53 / $47. Micro Agency 25 senders $999/$899/$799. Agency 50 $1,399/$1,259/$1,119.
Unlimited $2,999/$2,699/$2,399, capped at 300 seats. API, webhooks and the MCP server are included
on every paid plan with no developer tier. There is an early-stage programme for companies under
$250k ARR with fewer than five people that is worth applying for.
**Our numbers: 2 seats = $158/mo monthly, $126/mo annual. 5 seats = $395. 10 seats = $590 monthly,
$470 annual.**

**Credibility.** Founded 2023 as a pivot from Howitzer (2021, ~$461-581k seed from Day One Capital),
Skopje, North Macedonia, trading as HeyReach Inc OÜ (Estonia). **Fully bootstrapped**; the founder
states $16M ARR as of July 2026, ~30% YoY growth, 30+ employees and no outside capital
(https://www.itlogs.com/p/how-one-linkedin-crisis-became-a-catalyst-for-a-16-million-success-story,
2026-07-08). Headcount sources disagree: Tracxn 88 (Jan 2026), Latka 23 (2024). G2 4.6/5 across 71
reviews read 2026-08-10; a 2026 G2 Fastest Growing Product. https://status.heyreach.io is live
(HTTP 200, checked 2026-09-17), monitored by StatusGator since 2025-03-27.

**Security posture, from their own DPA** (https://www.heyreach.io/data-processing-addendum,
effective 2025-11-19). GDPR, UK GDPR, Swiss, CCPA/CPRA and Australian coverage. AES-256-GCM for
credentials, PBKDF2-HMAC-SHA512 password hashing, TLS 1.2+, AWS, daily backups across multiple AZs
retained 15 days, CloudTrail/CloudWatch with SIEM, logs retained 12 months. And, unusually
candidly: **no ISO 27001, no SOC 2, no PCI/HIPAA/NIS2, no SSO or SAML, no dedicated internal
security team, no regular penetration-testing schedule, no committed RTO or RPO, and "not all data
at rest is encrypted, encryption applies to authentication data and sensitive information only".**
MFA optional. That is worse than we would want and better than most of this field, which publishes
nothing. Only Unipile is materially better.

**Incidents.** On 2026-03-25 LinkedIn removed HeyReach's company page and restricted the personal
profiles of its CEO, CTO, CRO and CMO. HeyReach states no customer account or campaign was affected
(https://www.heyreach.io/blog/heyreach-ban, 2026-08-07), and independent write-ups agree it was a
vendor brand takedown. It is still a signal that LinkedIn has moved to infrastructure-level
enforcement.

Recurring complaints on Trustpilot and G2: support degrading from ~30-minute replies to 24-48 hours;
a no-refund policy applied to unused periods; **downgrade and seat-count billing friction**
("I wanted to keep 2 seats but they keep charging me for 4"); a whole sequence lost because progress
is not autosaved; five or six attempts to connect a LinkedIn account; campaigns taking up to two
days to start; the MCP server showing data that does not match the dashboard; sessions expiring
silently so campaigns stop while appearing active. https://www.trustpilot.com/review/heyreach.io
(HeyReach replies to 66% of negative reviews).

**What this means for us:** the seat-count billing complaints are the same surface as today's block.
Get the seat count and billing cycle confirmed in writing before we scale past two.

### Aimfox (the closest challenger)

Operated by **SocialGrowth LLC FZ**, Meydan Grandstand, Nad Al Sheba, Dubai
(https://www.aimfox.com/terms). Same jurisdiction as us, which may matter for a support
relationship.

**API** (https://docs.aimfox.com/api, read 2026-09-17). Base `https://api.aimfox.com/api/v2`,
`Authorization: Bearer`, keys do not expire, 60 req/min. Two key classes (normal and Master);
mixing them returns a confusing 500.

| Capability | Aimfox |
|---|---|
| Create campaign | `POST /campaigns`. **But the docs say plainly: "this request only creates the campaign itself. The audience, schedule, and connection flows will need to be configured separately through the Aimfox dashboard."** |
| Add leads | `POST /campaigns/:id/audience/multiple` with `profiles:[{profile_url, custom_variables:{...}}]`. Returns `profiles`, `failed` and a per-profile `failedReason` (`blocked`, `locked`, `miningFailed`, `noPFP`, `alreadyConnected`, `notLead`, `closed`). Also `GET /campaigns/:id/custom-variables` |
| Start / pause | `PATCH /campaigns/:id` with `{"state": "PAUSED"}`. States ACTIVE and PAUSED. `DELETE /campaigns/:id` exists, which HeyReach lacks |
| List seats | `GET /accounts` with `state`, `premium`, `sales_navigator`, `disabled`, `license` |
| **Seat limits** | **`GET /accounts/:id/limits` returns `{connect, email_connect, inmail, warmup:{enabled}}`; `PATCH` the same path writes weekly limits, min 1 max 1000, vendor recommends 50 to 200.** This is better than HeyReach, where limits are UI-only |
| Per-lead status | `GET /campaigns/:id/audience` per-target `state`; `GET /analytics/recent-leads` with `transition` values such as `"accepted"`; `GET /campaigns/:id/metrics` for aggregates |
| Inbox | Full messaging API: conversations, send, voice notes, file upload, react, edit, delete |
| Extras | Templates, labels, notes, lead search with facets, blacklists, white-label client token generation, MCP server, Zapier app, Clay recipe, official n8n node |

**Webhooks.** Managed via `GET/POST/PATCH/DELETE /api/v2/webhooks`. Seventeen events:
`account_logged_in`, `account_logged_out`, `new_connection`, `view`, `connect`, `accepted`,
`inmail`, `message`, `new_reply`, `reply`, `inmail_reply`, `lead_label_added`, `campaign_ended`,
`campaign_created`, `campaign_started`, `inbox_event`, `campaign_reply`. Inbox and reply events
include `sender`, `recipient`, `conversation_urn`, `message_urn` and **`body`**, so reply text is
delivered. `new_reply` catches all replies, `reply` only the first, `campaign_reply` is
campaign-scoped, which is a cleaner split than HeyReach's `message_reply_received` versus
`every_message_reply_received`. **No HMAC**; instead an optional Authentication Header (Basic or
custom Bearer) set per webhook. Retries not documented.
https://help.aimfox.com/en/articles/13859154 · https://help.aimfox.com/en/articles/10183889

**Sender rotation is genuine** and better specified than most. "Multi-Account Campaigns": select
several LinkedIn accounts, Aimfox auto-assigns targets in batches. Roles are **worker accounts**
(send) and a **search account** (sources targets only). A target locks to a worker once a committal
action fires. Workers can be added or removed mid-campaign; a removed worker's in-flight targets go
to Cancelled and its unassigned ones are reassigned. The campaign stays active even if some accounts
disconnect. Not supported for inbound campaigns. All workers need a seat, and connection notes
require LinkedIn Premium on every account.
https://help.aimfox.com/en/articles/11993135

**Safety.** Cloud, not an extension for sending (an extension exists for session management).
"Local IP addresses" from a pool of 70+ countries plus BYO IPs, with geo-based selection. Warm-up
per account, exposed as `warmup.enabled` in the limits API. Published cap of 200/week connection
requests and 200/week messages on the seat plan. The Aimfox team's own public position is honest:
*"there is always a risk when using LinkedIn automation tools that work via login, since they're
against official LinkedIn guidelines. When someone tells you they have a 100% secure solution,
they're most likely lying to you."* (AppSumo Q&A, 2024-12-25).

**Pricing** (https://aimfox.com/pricing, read 2026-09-17). Outreach seat **$49/seat/mo**, up to 25%
off yearly, 14-day trial with no card. Outreach avatar (a rented LinkedIn profile) $129/profile/mo
billed quarterly. Agency from $499 for 20 seats, +$20 per extra seat.
**2 seats = $98/mo. 5 seats = $245. 10 seats = $490, though Agency at $499 buys 20, so 10+ should be
negotiated.** API included with no surcharge.

**Why it is not the recommendation.**

- **No sequence write from code.** This is the decisive one. `campaign_reconcile.py` exists
  specifically to write eight approved sequences from the copy doc. On Aimfox that becomes eight
  manual dashboard builds, and every copy revision is a manual edit.
- **Thin operational record.** ~9-10 staff in Serbia and the Philippines. Founding year conflicts
  between 2022 and 2024 across third-party sources. **Privacy policy last updated 2023-01-17**,
  stating servers in the USA and Serbia. No SOC 2, no GDPR compliance page. G2 4.7/37, Capterra
  4.7/21, AppSumo 4.1/59. status.aimfox.com is live and shows 100% uptime June to September 2026.
- **Documented restriction and outage complaints.** AppSumo 2024-11-20: a reviewer lost access to
  LinkedIn accounts and later updated to *"I was the first one to point out account loss and the
  team denied it. Now many more are saying what I said... this tool gets accounts banned."* AppSumo
  2025-01-15: **two weeks of broken inbox syncing**, multiple users affected, with one reporting a
  ban after Aimfox added the proxy option and Chrome extension. Capterra 1-2 star, 2026: rented
  avatar accounts described as low quality, from distant countries, with significant disconnection
  downtime, and no way to self-downgrade off a Black Friday rental offer. **Skip the rented avatar
  product entirely**; the complaint pattern there is consistent and specific.
- **Their ToS requires handing over LinkedIn username and password**, disclaims all warranties, and
  says refunds will not be issued for service-level concerns, only credits or extensions.

**Bottom line on Aimfox:** if the sequence-writing gap did not exist, this would be a genuinely hard
call at 62% of HeyReach's price with a better limits API. It does exist, and the vendor is roughly
a tenth of HeyReach's size with a 2023-dated privacy policy.

### Swarmhit (best API, no track record)

API at `https://app.swarmhit.com/api/v1`, `Authorization: Bearer swh_live_...`, per-workspace keys,
public OpenAPI spec, docs at https://developer.swarmhit.com/.

- `POST /accounts` or `POST /accounts/hosted-link` to connect a sender without touching credentials
- `POST /campaigns` carries **the whole thing in one call**: sequence, branching, delays, schedule,
  sender pool, lead-exclusion rules
- `POST /campaigns/{id}/leads` and `POST /lead-imports` (async job from a search URL)
- the account resource exposes **health, daily limits, cooldowns and pause state**
- `POST /webhooks` with **HMAC-SHA256 `X-Swarmhit-Signature`** and a debuggable delivery log
- **`Idempotency-Key` on every send endpoint**, so retries never double-send
- documented error semantics: 409 already-pending invitation, 422 action LinkedIn could not
  complete, 429 sender rate limit
- an MCP server, and an inbox readable and answerable through the same API

Pricing (https://www.swarmhit.com/ai-info, "public plans as of 2026-08-19"): **$39/sender/month
monthly, $29 annual**, every feature on every plan, 7-day trial. Agency $999/mo for 50 senders with
white-label and SSO. Unlimited $2,499/mo. Developer pricing is not published, scoped on a call.
**2 seats = $78/mo, half of HeyReach.** Safety claims: dedicated residential proxy per sender,
managed warm-up, randomised timing, business-hour windows, per-account caps, "250+ safeguards
monitored 24/7" (unverifiable). Their ToS is honest: "We engineer for safety, but we do not
guarantee that an account will never be restricted."

**Why it is not the recommendation.** https://www.swarmhit.com/about: "Swarmhit started in 2026
inside a small lead-gen agency." Five co-founders. Legal entity SQUAREZONE SOFTWARE PUBLISHING
LLC-FZ, Dubai. **No G2 listing. No Capterra. A SaaSHub page with zero reviews. No Trustpilot. No
funding record.** The only third-party mentions are auto-generated AI-tool-directory entries. What
it does have is a very large SEO content operation, which is a marketing machine, not evidence of
durability. Betting two LinkedIn accounts on a company that may be twelve months old is the wrong
trade when the incumbent already works.

### Unipile (the best-engineered vendor here, and the wrong layer)

If we ever decide to own the LinkedIn execution layer rather than rent it, this is the vendor.

**API.** `https://api.unipile.com` v2 (v1 runs on per-tenant DSNs), `X-API-KEY`, official Node and
Python SDKs, `llms.txt` published. LinkedIn endpoints: send invitation
(`POST /v2/{account_id}/users/me/relation-requests`), list/cancel invitations sent, accept or
decline received, start a chat (with `linkedin[inmail]=true` and
`linkedin[api]=classic|sales_navigator|recruiter`), `POST /chats/{id}/messages`, list chats, list
chat messages, attachments, attendees, sync history, retrieve and edit profiles, list relations,
endorse a skill, posts and comments, LinkedIn search, InMail credit balance, and separate Recruiter
and Sales Navigator inboxes.

**Hosted auth** (`POST /api/v1/hosted/accounts/link`) returns a one-time URL and posts a callback of
`{status: "CREATION_SUCCESS"|"RECONNECTED", account_id, name}` to your `notify_url`, with `name`
carrying your own internal user id. Credential and cookie auth both supported, with `solvecheckpoint`
and `resendcheckpoint` for 2FA. https://developer.unipile.com/docs/hosted-auth

**Proxies.** A proxy is **automatically assigned and fixed per account** for LinkedIn, and requests
never leave Unipile's server IPs. Default is a proxy near the user's own IP; override with a
`country` (ISO 3166-1 alpha-2) or a specific `ip`, across 50+ countries. BYO proxy supported with a
documented precedence order, and a failing custom proxy flips the account to Service Interruption
and fires `account.status.errored` with `reason: "proxy"`.
https://developer.unipile.com/v2.0/docs/proxys. **Caveat:** the claim that these are *residential*
proxies appears on a marketing page (https://www.unipile.com/developer-protection/, 2026-01-14), not
in the developer docs, which do not specify residential versus datacenter.

**Webhooks are the best in this field.** `POST /v2/webhooks/endpoints`, with a documented event
enum covering account lifecycle, `message.new`, `message.update`, receipts, reactions, chat events,
tracking, and `relation.new`. **Signature: `unipile-signature: t=<unix>,v0=<hex>`, HMAC-SHA256 over
`${timestamp}.${rawBody}`, per-endpoint secret, with a constant-time comparison example and a
timestamp-age check in the docs.** `message.new` carries the body text plus `message_id`, `chat_id`,
`sender{attendee_id, attendee_name, attendee_provider_id, attendee_profile_url}`, `attendees[]`,
`attachments[]` and `account_info.feature`. Messages missed during a disconnection are replayed on
reconnect.

**The decisive limitation, from Unipile's own docs:** *"LinkedIn exposes no event"* for an accepted
invitation, so Unipile **polls the relation list at randomized intervals and `relation.new` can fire
up to 8 hours after acceptance.** Their documented workaround is that if the invite carried a note,
acceptance creates a chat containing that note, so `message.new` fires in real time instead.
https://developer.unipile.com/docs/detecting-accepted-invitations. For our sequence, where message 1
fires on accept, an 8-hour lag is survivable but it is a real behaviour change.

**No pacing, no warm-up, no inbox.** Unipile's own words: *"We don't enforce any limits on our side,
so you'll have the exact same limit as in the LinkedIn UI."* Pre-emptive rate limiting is marked
"Coming Soon" on their marketing page. Their documented disconnection triggers are worth reading
regardless of vendor: *"Excessive, repetitive, or non-randomized requests to sensitive endpoints
(such as fetching profiles or list of relations every day at same hour) may trigger automation
warnings"*; too many rejected calls without stopping the sequence; an incorrect `user_agent` on
cookie auth disconnecting the user's own browser session; a slow proxy.
https://developer.unipile.com/docs/account-lifecycle. Their published LinkedIn limits: paid and
active account 80 to 100 invitations/day and ~200/week with a note up to 300 chars; free account ~5
invitations with note per month; free InMails to open profiles capped at 800/month.

**Pricing** (https://www.unipile.com/pricing-api/, read 2026-09-17). **€49/mo total for up to 10
linked accounts**, then €5.00/account 11-50, €4.00 51-200, down to €3.00 at 5,001+. **Unlimited API
calls on every tier, no per-message or per-call fee.** Post-paid on the peak number of simultaneously
linked accounts. 7-day trial up to 10 accounts. Note that 1 LinkedIn + 1 email + 1 WhatsApp for one
person counts as 3 accounts. **2 seats = €49. 10 seats = €49.**

**Credibility, the best in this report.** UNIPILE SAS, SIREN 885 265 595, Riorges, France,
registered 2020-07-10 (French government register). Founders Julien Crepieux and Arnaud Hartmann.
**€1.5M seed on 2023-03-07 led by Bpifrance** plus ~25 angels. 9 to 14 employees depending on
source. **SOC 2 Type II certified, CASA Tier II, GDPR data processor, all data in France on
Scaleway with no transfers outside the EU, AES-256-GCM at rest, TLS 1.3, mandatory internal MFA,
annual third-party pentests, DPA on request** (https://www.unipile.com/security-compliance/,
2026-01-21). status.unipile.com is live with **per-provider monitors including LinkedIn V1 and V2
separately**. Their ToS position is unusually candid: *"For LinkedIn, WhatsApp and Instagram, Unipile
operates through reverse engineering. Unipile acts as an independent technical intermediary... not
affiliated with, endorsed by, or sponsored by LinkedIn."*

**Why it is not the recommendation.** We would build the sequencer, the pacing, the warm-up, the
retry logic, the account-health monitoring and the human inbox ourselves, and absorb the 8-hour
accept lag. Our two senders need somewhere to answer replies; Unipile does not have one. For a
two-person GTM team that is months of work to save $109/month.

### Salesflow.io

Two separate APIs. The legacy one (v1.17, https://salesflow.io/api/docs and
https://intercom.help/salesflow/en/articles/8685487-salesflow-api-documentation dated 2026-05-05)
uses a **query-string token**, not a header, split across `https://app.salesflow.io/api/` and
`https://mvc.salesflow.io/api/`. It lists campaigns, imports a lead by `linkedInUrl` with a
`customFields` array, **starts** a campaign (`POST campaigns/start`, 409 for already-running), lists
seats (`GET accounts/list`), reads per-lead status as a bitfield (`MEMBER_INVITATION_SENT=2`,
`MEMBER_CONNECTED=4`, `MEMBER_ERROR=1024`) with `updatedFromDate` delta filters, and **creates,
attaches and detaches webhooks from code**. There is **no pause endpoint** and no campaign create.

The new public API (`https://api.salesflow.io/public/api/v1`,
https://salesflow.apidocumentation.com/) carries the capability almost nobody else has:

```
GET   /api/v1/accounts/{accountId}/limits    # current caps + today's remaining, per action
PATCH /api/v1/accounts/{accountId}/limits    # update caps, applied immediately
```

Documented defaults per account: invitations 15/day, with note 15, follow-ups 20, open InMails 20,
profile views 20, withdraw 40, react on post 100, endorse 100, visit profile 100. A cap hit returns
429 with `Retry-After` as a datetime; the pacing floor returns 429 with `Retry-After` in seconds.
Lowering a limit below today's usage pauses that action. An `ignoreLimits` flag disables enforcement
entirely. Published pacing with numbers: invitation 10s + 0-10s jitter, with note 20s + 0-10,
follow-up 20s + 0-10, InMail 20s + 0-10, profile view 20s + 0-10, withdraw 1s + 0-10.

Webhooks are `runOn` codes: 1 MEMBER_CONNECTED, 2 REPLY_DETECTED, 4 FOLLOWUP_SENT,
7 INVITATION_WITHDRAWN, 11 TAGGED_AS_LEAD. Payload carries `Custom1` through `Custom10`, so our
per-person hook round-trips. **But the reply body arrives inside `MemberActionsFormatted`, an HTML
transcript of the whole conversation**, which we would have to parse. No campaign-finished event,
no signing, no documented retry policy.

**The disqualifier: sender rotation across a single campaign is not documented anywhere.** Every API
object is scoped to a single `accountId` and campaigns belong to one LinkedIn account. That is
exactly what HeyReach is built around and what our 8-campaign design assumes.

Pricing (https://salesflow.io/pricing, read 2026-09-17): Basic $99/seat 1+, Starter $70/seat 5+,
Pro $39.95/seat 20+, Agency $29.98/seat 50+, Enterprise $24.99/seat 100+. Six months -15%, twelve
-30%. **2 seats = $198/mo** (Starter needs five). 10 seats = $700/mo. The live pricing page says API
access is on all plans; their homepage labels Pro as "API + whitelabel"; a third-party page says
Agency only. Resolve on a call.

Credibility: founded 2018 in London (Growthlead from 2014), founder Besnik Vrellaku, **bootstrapped
with zero outside funding**, ~$3.3M revenue by June 2024, 20 to 22 employees, G2 4.3/~138. No status
page, no SOC 2 or ISO. Actively shipping: changelog at v1.17, a separate modern API product,
help-centre articles updated May 2026. Their own support doc acknowledges what their marketing
denies: disconnect "Error 05: Your account has been restricted by LinkedIn"
(https://intercom.help/salesflow/en/articles/5695906-my-account-is-disconnected-what-shall-i-do,
2026-05-12) against a homepage claiming "near 0% ban rate". One verified 2023 billing complaint:
"I cancelled the service and for 3 months they continued to debit my account until I fought them on
it" (https://www.softwareadvice.ie/software/262529/salesflow).

### Reply.io (best seat API, wrong execution model)

Everything about Reply's v3 API is what we would want. `POST /v3/sequences` creates a sequence with
typed LinkedIn steps (`connect`, `message`, `inMail`, `viewProfile`, `voiceMessage`,
`likeRecentPosts`, `followProfile`) each with `delayInMinutes`, `executionMode` and A/B `variants[]`.
`POST /v3/contacts` accepts a `linkedInUrl` with `customFields[{key,value}]`. Start and pause are
one call each. `GET /v3/linkedin-accounts` returns, per seat, today's usage counters for every
action type plus a `limits` object with `limitsMode: Fixed|Ranged` and `rangeMin`/`rangeMax`. A
sequence carries `linkedInAccounts[]`, giving genuine multi-seat rotation. Webhooks are the best
event model found: `linkedin_message_replied` carries `linkedin_message`, documented as the raw
reply text; `linkedin_reply_categorized` gives sentiment buckets; `contact_finished` carries a
reason enum; `linkedin_account_alerts` fires on the weekly connection-request cap. Retries for two
hours then auto-disable, with a failure log. Scoped API keys, OpenAPI 3.1, an official MCP server.
https://docs.reply.io/api-reference/introduction · https://docs.reply.io/webhook-event-payloads

**And it runs LinkedIn through a Chrome extension.** Reply's own API reference for
`POST /v3/linkedin-accounts/connection-link` says it "creates a new connection link for connecting a
LinkedIn account **via browser extension**". Their own 2020 launch post describes the extension
opening the prospect's profile and pasting the message
(https://reply.io/advanced-linkedin-integration-and-more-reply-updates/). Neutral third parties
agree the browser has to stay open: https://therevopsreport.com/tools/reply-io (2026-01-30),
https://weezly.com/gtm-tools/reply-io. No dedicated proxy is documented anywhere on reply.io, and
there is no LinkedIn warm-up. For two seats in Dubai sending unattended to US prospects, that is the
wrong architecture.

Second problem: billing. The most repeated complaint across Trustpilot, G2, Capterra and Reddit is
an undisclosed three-month minimum, no self-serve cancellation and no refunds, with one double-charge
resolved only by bank intervention (https://techreviewer.co/products/reply-io, 2026-07-16). Pricing:
Multichannel $89/user/mo annual with one LinkedIn account per user included, extra LinkedIn accounts
$69/mo each. **2 seats = $178/mo.** Credibility is otherwise the strongest in the field: G2 4.6
across ~1,400 reviews with heavy 2025-2026 recency, ~79-100 employees, status.reply.io, a published
DPA.

### lemlist (best API of any established vendor, no LinkedIn IP, and a data-loss incident)

The API is genuinely excellent: one call to create a campaign, typed LinkedIn steps including a
`conditional` keyed on `linkedinInviteAccepted` with `within`/`waitUntil` semantics, delays in days
0-1500, arbitrary custom fields on a lead, `POST /campaigns/{id}/start` and `/pause`,
`GET /team/senders`, **`GET /users/{userId}` returning `linkedIn.inviteLimit` and
`linkedIn.sendLimit`**, LinkedIn-native per-lead states (`linkedinInviteDone`,
`linkedinInviteAccepted`, `linkedinReplied`), `POST /campaigns/{id}/senders` to assign several
senders with a channel check, 40+ webhook events, and an inbox you can read and reply through.
https://developer.lemlist.com/

**Correction to an earlier read: lemlist does have LinkedIn sender rotation.** Its docs reference
"RANDOM or DYNAMIC sender campaigns", a per-step sender, and ownership-based Dynamic Senders routing
by Contact owner, Lead importer or a custom field
(https://help.lemlist.com/en/articles/8263428-use-inbox-rotation-for-campaigns, 2026-07-14;
http://help.lemlist.com/en/articles/14633606-how-to-use-dynamic-senders-in-a-campaign). One sharp
edge: changing a sender mid-campaign **pauses every lead launched before the change**, and the known
failure mode is a campaign that reads Active while sending nothing
(https://help.lemlist.com/en/articles/8154375-change-the-sender-for-a-campaign, 2026-07-14).

**Four things rule it out anyway.**

1. **No dedicated IP for LinkedIn, confirmed absent.** lemlist's pricing feature table lists
   "Rotating IPs" only under email Deliverability, never under LinkedIn, and no help page mentions a
   per-LinkedIn-account IP or proxy. Their own guidance, "avoid frequent device/IP changes", implies
   the IP is yours
   (https://help.lemlist.com/en/articles/8514157-linkedin-connection-requests-limits-best-practices-avoiding-restrictions).
   That is a direct miss on requirement 4, independent of the extension question.
2. **Execution location is not documented, and what is documented points at the extension.**
   "lemAgent runs LinkedIn and enrichment actions **through the extension**. Without it, these
   actions cannot execute" (https://help.lemlist.com/en/articles/15564975); "The extension relies on
   your **browser cookies**" (https://help.lemlist.com/en/articles/4452748, 2026-04-22); re-auth goes
   "through the Chrome extension" (https://help.lemlist.com/en/articles/12856275, 2026-05-19).
3. **Ramp-up covers invites only.** lemlist's own caveat: "Only invites ramp up automatically in
   lemlist. Messages, profile visits, follows, and comments all start at their full daily cap on day
   one, which is exactly when a LinkedIn account is most fragile"
   (https://help.lemlist.com/en/articles/13673146, 2026-08-03).
4. **On 2026-04-08 lemlist deleted its own production database and permanently lost roughly three
   days of customer data.** From lemlist's own customer impact report: "While upgrading our backup
   infrastructure, a command was accidentally executed on the wrong server, which **deleted the
   production database**. Because we were mid-migration between two backup systems, our most recent
   backups weren't usable, which forced us to restore from April 6th... **we were unable to recover
   data created after April 5 at 11:59 PM CEST**." Roughly 20 hours of outage, three days of
   customer data unrecoverable. They published an honest report and issued credits, which is the
   right response, but this is a backup-discipline failure rather than bad luck, and the SOC 2 Type
   2 audit period is not published so we cannot tell whether it covers April 2026.

Also worth knowing before building on it: lemlist shipped **two breaking API changes in 2026**
(the `emailsUnsubscribed` webhook stopped firing for contact unsubscribes on 2026-03-30) and the
legacy `/unsubscribes` routes **stop working on 2026-11-01**. Multichannel is $109/user/mo, $87
annual, so **2 seats = $218/mo monthly, $174 annual**, the most expensive option here. Other gaps:
the reply body is not a documented webhook field, and the `secret` is a shared token echoed verbatim
in the payload, not a signature.

### Expandi

Expandi's outbound webhook catalogue is better than HeyReach's for our purposes: connection request
sent, connection accepted (with a separate active-campaign-only variant), message sent, contact
replied, contact replied to campaign message, **campaign finished**, contact tagged, **contact
interest status changed** (native sentiment), and two capacity signals our planner would like,
"LinkedIn account has no connection requests scheduled" and "no messages scheduled". Webhooks can be
scoped to all campaigns or one, with immediate or delayed delivery and a payload history tab.
https://help.expandi.io/en/articles/5405651-webhook-events

The inbound side is a "reversed webhook": every campaign has a unique URL, and you POST
`{profile_link, first_name, last_name, company_name, job_title, custom_placeholder}` to it. Auth is
the secret inside the URL. It also pauses and resumes a lead.
https://expandi.io/blog/webhook-vs-api/ (2024-06-27) ·
https://expandi.io/blog/clay-expandi-integration/ (2026-05-13)

What is missing: **campaign create, campaign start and campaign pause.** The campaign must already
exist and be activated in the UI before the inbound URL works, and campaigns using "Signals" block
webhook lead import entirely
(https://help.expandi.io/en/articles/5391492-how-does-the-campaign-builder-work). Expandi's own blog
says a fuller API exists "requiring API credentials" but **no public reference page was found**.
Webhook registration appears to be UI-only.

**Two findings that cut against Expandi's core marketing claim.**

- **The per-account IP is datacenter, confirmed in Expandi's own documentation**, not the
  residential IP the category assumes it sells. For a vendor whose whole pitch is "dedicated IP per
  account", that is the most important single fact about it.
- **Expandi has no true sender rotation either.** What it has is "Shared Campaigns", which **split
  and dedupe** an audience across several accounts in batches every 24 hours. That distributes work
  but does not rotate senders within one campaign the way HeyReach does.

Credit where due: Expandi publishes a real warm-up curve (5/day rising to 21/day over 14 days),
which is more than most. Pricing $99/seat/mo, $79 annual, 7-day trial. Founded 2019 in the
Netherlands, 3,000+ customers. Trustpilot carries 234 reviews with **18% one-star**, and the worst
dated incidents are a ban with 1,400 connections lost (2026-06-12) and a cancel-loop double charge
(2026-02-28). Its status page has four lights, no history, and a 2021 copyright.

### We-Connect.io

The best-architected of the cheap tier and the wrong shape for us.

**Safety is genuinely good.** Cloud on all plans, explicitly not an extension. **Dedicated
residential IP from the account holder's home country** (https://we-connect.io/llms.txt). Warm-up
caps invites at 15/day while trust builds. "Randomize Daily Actions" toggle. And a feature nobody
else has: **smart activity monitoring that pauses an account's campaigns immediately when LinkedIn
restricts it, emails you, and auto-resumes after a week**, plus automatic pending-invite withdrawal.
$49/seat/mo annual, so **2 seats = $98/mo**. G2 4.6/83, founded 2018. Unified inbox across LinkedIn
Classic, Sales Navigator, Recruiter and email with AI auto-reply.

**The API is a reporting layer, not a control plane.** Their published sitemap
(apidoc.we-connect.io/sitemap.xml, fetched 2026-09-17) enumerates the entire surface: eleven
endpoints, ten reads and exactly one write. No campaign create, no start, no pause, no seat listing,
no per-lead state machine. Custom-variable support on `import-contacts-into-campaign` is
undocumented. Inside their campaign builder, the audience source "Push via API or Webhook" is listed
as **coming soon**, not live (https://support.we-connect.io/en/articles/15291486). Webhook reply
body text, HMAC and retries are all undocumented. **And multi-sender campaigns is a Scale-plan
feature with the Scale plan marked "Soon" on the live pricing page**, so sender rotation does not
ship yet. The API tier is also contradictory: their integrations page says "API access is available
on all plans", their pricing page says the Agency plan is for teams "who require... API access".

A separate product, **We-Link** (we-link.ai), claims 70+ REST endpoints with geo-matched proxies and
an MCP server at $39 for 4,000 calls, but **its documentation at apidocs.we-link.ai rendered no
content at all** and its base URL and auth scheme are undocumented.

No status page (`status.we-connect.io` does not resolve, checked 2026-09-17), no security or GDPR
page, no funding or headcount documented. The most serious single complaint across this entire
report sits on their G2 profile: *"We-Connect did some weird 'V2' migration, therefore I can no
longer access my account. I am trying to reach out to them for month now but I am unable to cancel
my subscription. They keep on charging me 100 USD each month. There is no customer support email."*
A GetApp reviewer reports an agency-specific defect: one client's LinkedIn security verification
freezes the entire dashboard, blocking visibility into every other client.

### Closely

**Rule out.** There is no public Closely developer API: no docs subdomain, no help-centre API
article, no API row on the pricing page. The webhook surface covers adding and removing tags and
notes, not outreach events; connection accepted, reply received and reply text are all undocumented
(https://help.closelyhq.com/en/articles/7470856-webhooks-integration, updated 2025-03-11).

Then there is this. Closely publishes
https://blog.closelyhq.com/closely-api-integration-building-custom-solutions-for-enterprise/
(2025-12-19) describing "the Closely API" with the endpoints `POST /api/v1/data/search/`,
`POST /api/v1/lead/`, `POST /api/v1/contact/`, `POST /api/v1/webhook/`,
`POST /api/v1/activity/note/` and a 60 requests/minute limit. **Those are Close.com's endpoints, a
different company, a sales CRM, documented at `https://api.close.com/api/v1`**
(https://developer.close.com/api/overview). That blog post appears to be AI-generated content
describing another company's product, published on the vendor's own domain. Treat it as a signal
about the vendor's content standards.

**Trustpilot 1.5 out of 5 from 76 reviews, 33% one-star**
(https://www.trustpilot.com/review/closelyhq.com). In fairness the page contains at least one review
that is clearly about an unrelated company, so the score is partially polluted. The billing
complaints, however, are consistent and from multiple distinct reviewers: $1,800 charged for an
annual renewal with a refund refused an hour later; **cancellation requiring 15 to 25 days notice
before renewal**, not surfaced during onboarding; a refund unresolved for 15 days; and *"Tried to
cancel my subscription after the tool got multiple LinkedIn accounts restricted and further usage
was too unsafe. I didn't hear anything from support anymore and my subscription didn't get cancelled
yet, after 1 month."* No status page, no security page, HQ listed variously as Ukraine, Cyprus,
Denver and San Francisco across four sources. Counter-evidence for balance: G2 is 4.6 across 196
reviews, and https://salesdorado.com/en/sdr-tools/review-closely/ (2025-12-12) reported zero bans
among its users.

### PhantomBuster (as a building block)

Clean, stable, cheap and the wrong shape. `POST /agents/launch` with a `bonusArgument`,
`GET /agents/fetch-output` for incremental reads, `GET /containers/fetch-result-object` for the
structured result. Unlimited workspace users on every plan, up to 100 connected LinkedIn accounts,
$56/mo annual. EU-built with EU data residency and the best status transparency in the field
(https://status.phantombuster.com with 90 days of history and public incident write-ups).

But there is no campaign object; the one webhook fires at the end of a run with a result blob and no
per-lead events; there is no seat registry or limits API; **multi-account is capped at four and is
scraping Phantoms only, no outreach Phantom supports it**; and **Workflows, the objects that
actually run full outreach, cannot be launched via API at all**, confirmed twice in PhantomBuster's
own support docs. Above all, **we would supply and custody a raw `li_at` session cookie per seat**,
which is a full account bearer token, and their disclosure says support staff may access it.

To their credit they publish the most honest safety analysis in the category: ten months of
disconnect data, a "slide and spike" pattern correlating a median +120% volume surge with higher
disconnection, and the flat statement "there are no guaranteed safe numbers... you are responsible
for how you use LinkedIn".
https://phantombuster.com/blog/linkedin-automation/is-phantombuster-safe-for-linkedin-automation-prospecting/
(2026-01-16)

### Prosp.ai

Right shape, wrong maturity. Cloud-native, a free dedicated residential proxy per connected account,
**sticky-per-lead sender rotation** ("once a sender is assigned to a lead... the sender remains fixed
for that lead"), per-action campaign limits, a genuine multi-account unibox, and twelve webhook
events covering every LinkedIn transition except campaign-finished.
https://prosp.ai/ · https://help.prosp.ai/en/articles/10351544-daily-sending-limit-recommendations

Against that: eight employees, no G2 profile, no status page, **the API reference URL Prosp's own
help centre gives developers returns 404**, only one endpoint is vendor-documented, the API key
travels in the JSON body of every request, there is no seat-listing endpoint, and the account-level
daily cap **is not enforced across campaigns** ("three campaigns each set to 20 requests/day means
your account will try to send 60/day, and that is where accounts get restricted"). Trustpilot is
3.3/5 on 13 reviews with charges after cancellation and a refund refusal that contradicts the
then-published policy. One complaint is directly relevant to us: **"when I used their proxies my
account logged in to Hong Kong while I live in Dubai... I did one more automation and my account got
blocked."** https://www.trustpilot.com/review/www.prosp.ai

Pricing $79.99/account/mo for 1-5, $59.99 for 6-30, $39.99 for 31+, billed every 28 days, plus a
2.9% card processing fee, non-refundable.

### The rest, briefly

- **Zopto is dead.** `zopto.com/pricing` now serves a Zeekeo-branded page; the legacy API docs are
  still online and point at a console behind the redirect. Verified by direct fetch on 2026-09-17,
  and corroborated by https://www.revenueflow.com/blog/zopto (2026-08-24) and
  https://www.joinvalley.co/blog/zopto-is-now-zeekeo (2026-08-31). The Zeekeo LinkedIn page lists a
  talent source as *"Republix, this company has ceased operations"*, which was Zopto's acquirer.
- **Meet Alfred** publishes no API base URL or endpoint paths; campaign control lives on an
  undocumented internal API authenticated by a browser cookie; it asks for your LinkedIn password
  and **its own docs tell you to disable 2FA**
  (https://help.meetalfred.com/en/articles/3321051-connect-your-linkedin-profile-to-meet-alfred,
  2026-07-02); ~10 staff with no engineers visible on LinkedIn; G2 3.3/33 and Capterra 2.8/13 with
  Customer Service at 1.9; Trustpilot's newest review is ~10 months old on a 921-review profile, so
  review velocity has collapsed. A Trustpilot reviewer on 2025-10-06 reports **12 days of Step 3
  campaign messages not sending**, unresolved, with support having stopped responding.
- **Linked Helper 2** has no API. It is a desktop app you run on your machine or a VPS with your own
  proxies. The incoming webhook (`externalId` plus `cs_*` custom fields, regex-validated) and the
  reply-text plug-in (`replied_message_N_text`) are surprisingly good, and at $66/seat/mo on a
  12-month Cloud Pro term it is the cheapest thing here, but a desktop process is not a backend.
  Trustpilot displays an integrity warning on their profile: *"May use unsupported invitation
  methods... This can lead to bias and compromise the reliability of reviews."*
- **Waalaxy went 100% cloud on 2026-07-01** and removed its extension from the Chrome Web Store, so
  the usual architecture objection no longer applies. It fails on everything else: four API
  endpoints, no webhook management, no connection or message events, **no read endpoint for
  prospects at all** so there is not even a polling fallback, and no rotation ("this is not
  possible. Everything remains linked to the original account"). It also requires you to hand over
  **your LinkedIn password and your 2FA TOTP secret key**
  (https://intercom.help/waalaxy/en/articles/12830900-linkedin-connection-infinite-login,
  2026-07-08), has no automated warm-up at all, and its Terms §14 **explicitly disclaim processor
  status** and require you to indemnify Waapi. Their help centre simultaneously claims "Waalaxy is
  100% undetectable as a tool by LinkedIn" and admits "Waalaxy does not comply with LinkedIn's Terms
  of Service. As a result, we have no leverage to recover a banned account"
  (https://intercom.help/waalaxy/en/articles/6420681, 2026-07-08).
- **Skylead is better than we first assessed on two counts and worse on two others.** It is
  **confirmed cloud with no extension ever** (CEO on the record, plus zero mentions of "extension"
  or "Chrome" across all 155 public help articles), and its API can **create, activate, deactivate,
  provision a seat and connect a LinkedIn account**, which is more than Expandi or La Growth Machine
  manage. But a sweep of the same 155 articles found **zero** LinkedIn sender rotation, while the
  same Campaign Settings page documents multi-sender explicitly for email, so the omission is
  deliberate. And the governance is poor: no status page, no security page, no SOC 2 or ISO, terms
  last touched July 2023, "all payments are final", and **the DPA link in Skylead's own privacy
  policy returns 404**. https://help.skylead.io/hc/en-us/articles/28798097274385-Campaign-Settings
- **La Growth Machine cannot create, start or pause a campaign**, its lead object has a fixed field
  set with **no arbitrary custom variable for our per-person hook**, and its only webhook is an
  inbox event on a message sent or received, so there is no connection-accepted and no
  campaign-finished signal. It also **concedes the rotation gap in its own HeyReach comparison
  page**, crediting HeyReach with "multi-account rotation" and describing itself only as
  "per-identity". The bigger problem is that LGM contradicts itself in four places on whether a
  **desktop widget** is required: the homepage says "100% cloud-based, no browser extension to
  detect", while the ToS says the software "may be either installed on the Client's device
  (computer running Windows or Mac OS)", a 2026-04-02 help article says "your widget must be open",
  and LGM's own API spec makes `identityId` conditional on "LinkedIn connected and widget open".
  Its proxies are described as 5G mobile, 4G mobile and residential on three different pages. There
  are **no roles or permissions** at all, so every teammate sees every campaign, identity and lead.
  https://documenter.getpostman.com/view/32966764/2sBXqFM2Vv ·
  https://lagrowthmachine.com/heyreach-vs-la-growth-machine/ (2026-04-15)
- **Dripify has the best per-lead observability of any candidate and the worst governance.**
  `GET /leads/{id}/activity` returns a full event timeline with `sequenceEventType` and error codes,
  and its "After LinkedIn reply is received" webhook carries the whole conversation, both sides.
  But its lead-upload schema accepts **only a LinkedIn URL or public ID, with nowhere to put a
  per-person hook**, campaigns can only be toggled in the UI, and there is no rotation and no
  unified multi-seat inbox. Its marketed quotas (75 invites/day) run 2.5x to 3.75x above its own
  recommended safe limits (20-30/day), the automated ramp is Advanced-tier only, and **the 7-day
  trial has no daily limits at all**. On credibility: **no named legal entity, no registered
  address, no named founder or CEO anywhere, no status page, no SOC 2, no public DPA and no public
  sub-processor list**, with a LinkedIn company page that renders the name in Cyrillic homoglyphs
  and falsely declares the company type "Public company". There is no jurisdiction on record against
  which a contract could be enforced. https://api.dripify.com/
- **SalesRobot** deserves a second look if Aimfox's sequence gap ever becomes acceptable: it
  documents `POST /api/campaign` to create, start and pause, `GET /api/linkedinAccounts` with
  `quotasettings`, and an inbound webhook with `customColumns`. Its outbound webhook payload schema
  is unpublished, its API host is its parent company's domain (`api.boomtechinc.com`), and sender
  rotation is not documented. $59 to $99 per LinkedIn account per month.

### One thing that is true of every candidate

LinkedIn's User Agreement section 8.2 prohibits "software, devices, scripts, robots or any other
means... to scrape or copy the Services" and "bots or other unauthorized automated methods to
access the Services, add or download contacts, send or redirect messages". LinkedIn's own help page
on prohibited software says members using such tools "risk having their accounts restricted or shut
down" and that the tools "may become non-operational without notice".
https://www.linkedin.com/legal/user-agreement · https://www.linkedin.com/help/linkedin/answer/a1341387

There is no approved outreach automation partner. The Marketing API covers ads and page publishing
only. So requirement 7's "how they handle LinkedIn's terms" has the same factual answer for every
vendor here, and the only real differentiator is candour.

On that axis: **Unipile, PhantomBuster, Aimfox and Waalaxy are the most honest.** Unipile states
plainly that it operates through reverse engineering and is not affiliated with LinkedIn. Aimfox's
team says publicly that anyone claiming a 100% secure solution "is most likely lying to you".
Waalaxy writes it down in the help centre: "Waalaxy does not comply with LinkedIn's Terms of
Service. As a result, we have no leverage to recover a banned account" (though it also claims to be
"100% undetectable" two paragraphs away, so the candour is inconsistent rather than principled).

**HeyReach is middling**, claiming to adhere "to every LinkedIn rule to the letter" while also
publishing a post that states "LinkedIn's User Agreement explicitly bans software that automates
connecting, messaging, liking and commenting, there is no approved outreach automation tool, ours
included".

**Dripify is the least honest of the whole field.** Its terms carry only a trademark disclaimer and
never acknowledge that automation breaches LinkedIn's User Agreement, while its marketing says
outreach is "completely safe to use" and that Dripify "helps you reduce this risks to the zero". Its
own post-sale help centre then says the platform "may issue warnings, temporary restrictions, or
even permanent bans". **Meet Alfred, Salesflow, Skylead, We-Connect and Prosp are close behind**,
claiming "near 0% ban rate", "undetectable", and "always within LinkedIn's terms of service".

A vendor that claims compliance is a vendor that will not have a plan when LinkedIn acts.

**And LinkedIn is acting at the vendor level, repeatedly.** LinkedIn deleted La Growth Machine's
company page and many employee profiles on 2025-03-13, after doing the same to Seamless and Apollo;
LGM's own CEO wrote on 2025-04-15 that he had been "restricted multiple times on LinkedIn for what
La Growth Machine does"; LinkedIn removed HeyReach's company page and its four executives' profiles
on 2026-03-25; and on 2026-03-24 two independent practitioners listed an enforcement wave hitting
Apollo, Lemlist, La Growth Machine, Amplemarket **and HeyReach** together. None of these is a
customer-account event, and no vendor switch avoids the pattern. It is the category, not the vendor.

---

## (d) Switching cost for our stack

Baseline: the Smartlead adapter took one day (`WP11: SmartleadProvider (whole SendingProvider
surface), fixtures, 33 tests` on 2026-09-15, plus fixes on 09-16). `smartlead.py` is 1,895 lines.
`heyreach.py` is **2,324 lines with 62 tests**, committed today.

### If we moved to Aimfox (the strongest alternative)

| Protocol method | Aimfox | Effort |
|---|---|---|
| `campaign(cid)` / `campaigns()` | `GET /campaigns`, filterable | Clean, ~1h |
| `create_campaign(name, config)` | `POST /campaigns` creates the shell only | ~1h, but see `set_sequence` |
| `rename_campaign` / `update_campaign` | `PATCH /campaigns/:id` | Clean, ~1h |
| `activate(cid)` | `PATCH /campaigns/:id` `{"state":"ACTIVE"}` | Clean, ~30m. Also gives us the `DELETE` HeyReach lacks |
| **`set_sequence(cid, steps)`** | **No endpoint. "connection flows will need to be configured separately through the Aimfox dashboard."** | **This kills `campaign_reconcile.py`'s whole reason to exist.** Eight sequences become manual builds; every copy revision becomes a manual edit. WPL3 is written off |
| `accounts()` | `GET /accounts` with license and state | Clean, ~1h |
| per-seat limits | `GET`/`PATCH /accounts/:id/limits`, weekly | **Net gain.** We could enforce the week's quota server-side |
| `assign_accounts(cid, emails)` | Multi-Account Campaigns with worker and search roles | ~3h. Semantics differ from HeyReach's flat `campaignAccountIds` |
| `add_lead(cid, lead)` | `POST /campaigns/:id/audience/multiple` with `custom_variables` and a per-profile `failedReason` | Clean, ~2h. The structured failure reasons are better than HeyReach's |
| `campaigns_holding` / `pause_lead` | Not documented; `DELETE` from audience exists | ~3h, with gaps |
| `unsubscribe_lead` | Blacklist profiles and companies | ~2h. **Better than HeyReach, which has no global suppression** |
| `analytics()` | `GET /campaigns/:id/metrics` and `/analytics/recent-leads` | ~2h |
| `verify_webhook` | No HMAC; an optional auth header we set | ~1h, better than HeyReach's nothing |
| `normalise_event` | 17 events, `body` on reply events, `campaign_ended` | **~4h.** Cleaner mapping than HeyReach's, since `new_reply` vs `reply` vs `campaign_reply` is an explicit three-way split |

**Adapter estimate: 2 to 3 engineering days.** Plus:

| Also required | Cost |
|---|---|
| Re-register webhooks and add a `source=aimfox` branch in `tools/web-uploader/api/webhook.ts` | ~2h |
| **Build 8 sequences by hand in the Aimfox dashboard from the approved copy doc** | ~half a day, and permanently manual thereafter |
| Reconnect both LinkedIn seats to a new vendor | **The real cost. New login IP on both seats on day one of the channel.** Not billable in hours |
| Discard `heyreach.py` (2,324 lines, 62 tests, shipped today) and its fixtures | Sunk |
| Planner, `cutover.py` (68 refs), `sweep_completed.py` (44 refs), `fleet.py`, `reasons.py` channel wiring | ~1 day |

**Total: roughly 4 to 5 working days plus a permanent manual step and a seat-reconnection risk, to
save $60/month at two seats and $100/month at ten.** The payback on 4 days of engineering at
$60/month is over a year, and that is before the risk.

### If we moved to Salesflow

Worse. The same base cost, plus three design breaks instead of one: no campaign create, no campaign
pause (our daily loop's kill switch), and **no sender rotation**, which turns our 8-campaigns-with-
both-seats model into 16 campaigns. The reply text arrives as an HTML transcript blob needing a
parser and its own tests. **Estimate 5 to 6 working days.**

### If we stay on HeyReach

| Work | Cost |
|---|---|
| Pay the subscription so writes stop returning 403 | Zero engineering |
| Widen the 9 existing webhooks from `campaignIds: [502268]` to an empty array (all campaigns), and add `LEAD_AUTO_TAGGED_POSITIVE` / `_NEGATIVE`, which `events.handle_heyreach` already branches on but which are not registered | ~1h, via `POST /webhooks/CreateWebhook` and `PATCH /webhooks/UpdateWebhook` |
| Remove the `MESSAGE_REPLY_RECEIVED` webhook, which duplicates `EVERY_MESSAGE_REPLY_RECEIVED` and which `HEYREACH_IGNORED` exists to discard | ~15m |
| Change the accept-check branch delay from 1 day to 7-12 in `build_sequence_tree` | ~1h including tests |
| Cap live campaigns per seat at 2, and teach the planner to rotate which two are live | ~half a day, and it is a real planner change |
| Verify the seat IPs are actually residential, given the contested claim in section (c) | ~30m, one manual check per seat |
| Add a `403 no active subscription` branch to `_request` so the adapter fails loudly with the billing reason rather than a generic error | ~30m |

**Total: about one day, most of it work we should do anyway.**

---

## (e) Open questions only a trial would settle

1. **Does `li_account/GetAll` return our seats once the subscription is active?** Yesterday it
   returned `{"totalCount":0,"items":[]}` while seat `210622` was still attributed as the sender on a
   campaign and in the inbox with `authIsValid: true`. If that is the same 403-family billing gate,
   paying fixes it and `HeyReachProvider.accounts()` is fine. If it is not, `active_pool()` computes
   zero usable seats and nothing else in the adapter matters. **Check this first.** Cross-check in
   the LinkedIn Accounts panel in the UI, not only via the API.
2. **Is the IP HeyReach assigns each of our two seats actually residential?** A competitor's June
   2026 test found datacenter addresses in a single /24. Log into each seat, open LinkedIn Settings
   and Privacy, read the login-location entry, and run the IP through a reputation check. Thirty
   minutes, and it tests requirement 4 directly.
3. **What is HeyReach's real rate limit for our key?** Their own docs say 60/min in one place and
   300/min in another, and no response carries an `X-RateLimit-*` header. Push a controlled burst on
   a throwaway campaign until a 429 appears, and pin the adapter's throttle to the answer.
4. **Does `AddLeadsToCampaignV2` accept leads into a DRAFT campaign, or only an ACTIVE one?** One
   third-party endpoint audit says it "requires ACTIVE campaign status". Our pre-flight order is
   "push then StartCampaign". If leads can only be added after activation, the whole dispatch
   sequence inverts.
5. **How do per-seat daily limits actually divide across 8 campaigns in practice?** HeyReach
   documents proportional sharing with priority to the first-launched campaign and no way to
   prioritise. Run the 10-request pilot across two campaigns on one seat and read the per-campaign
   delivery counts. That number decides whether the 8-campaign design survives.
6. **Do the `lead_auto_tagged_positive` / `_negative` webhooks fire as events distinct from
   `LEAD_TAG_UPDATED`?** Register both, trigger an auto-tag on a test lead, and see what arrives.
   `events.py` has live branches for them today that may never fire.
7. **Does a campaign silently auto-pause when its lead list empties?** The independent audit says
   yes. If so, our daily loop needs to detect and resume, because `campaign_completed` will not fire
   and the campaign will read as running while sending nothing.
8. **What exactly are we billed for, and how does a downgrade behave?** The most specific recurring
   HeyReach complaint is seat-count billing after a downgrade. Get the seat count, the billing cycle
   and the downgrade behaviour confirmed in writing before we go past two seats.
9. **Aimfox only, if we revisit it:** confirm on a trial whether the campaign sequence really cannot
   be written via API, since their docs say so but the API surface is otherwise complete. If a
   sequence endpoint exists and is merely undocumented (as `StartCampaign` is on HeyReach), Aimfox
   becomes a serious contender at 62% of the price with a better limits API.
10. **Salesflow only, if we revisit it:** get the OpenAPI spec for `api.salesflow.io`. The
    "Campaign Management (SaaS)" group exists in the sidebar but its endpoint paths render
    client-side and could not be read. If it contains campaign create, campaign pause and any form
    of sender rotation, Salesflow moves from near miss to contender.
11. **Unipile only, if we ever decide to own the execution layer:** measure the real lag on
    `relation.new`. Their docs say up to 8 hours. If in practice it is under an hour, or if the
    note-in-invite workaround reliably fires `message.new` on acceptance, the gap between
    infrastructure and a sequencer narrows a lot.
12. **Skylead only:** their API can create, activate, deactivate, provision a seat and connect a
    LinkedIn account, which is a better control plane than most of this field. The only thing
    stopping it being a contender is rotation, and the evidence for its absence is a corpus-wide
    negative rather than a vendor statement. Ask them directly: can two LinkedIn accounts send
    inside one campaign? If the answer is yes and merely undocumented, Skylead re-enters the
    shortlist, subject to fixing their 404'd DPA link.

### Three questions worth putting to any vendor in writing, including HeyReach

These came out of the research and apply across the board.

1. **Can multiple LinkedIn accounts send inside one campaign?** Aimfox, HeyReach, lemlist and
   Swarmhit answer yes. Expandi, Salesflow, Skylead, La Growth Machine, Waalaxy, Dripify,
   We-Connect, Closely, Linked Helper and Meet Alfred all answer no. Get it in writing so nobody
   builds on the wrong assumption.
2. **Is the IP dedicated per seat, and is it residential, datacenter or mobile?** Expandi has
   already answered, and the answer is datacenter. Skylead, Waalaxy, Dripify and Closely do not say.
   HeyReach says residential and a competitor's test disputes it. This is cheap to verify yourself.
3. **Send the DPA, the uptime SLA and the incident history.** Skylead's DPA link 404s. Dripify and
   We-Connect publish neither a DPA nor a sub-processor list. La Growth Machine has never published
   an incident write-up. Expandi's status page has been frozen since 2021. Only Unipile and lemlist
   clear this bar, and lemlist cleared it by publishing an honest report on destroying its own
   production database.
