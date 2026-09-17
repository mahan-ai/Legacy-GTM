# Unipile: is it a credible foundation to own our LinkedIn channel? (2026-09-17)

Why this exists: in `linkedin-outreach-alternatives-2026-09-17.md` Unipile was called "the best-engineered
vendor in the whole field and the wrong layer" and set aside in one paragraph. It is infrastructure, not a
sequencer, so it raises two questions at once, and the second one is really a question about us:

1. Is the company credible and safe enough to hold a LinkedIn seat at all?
2. What would we have to build on top of it to replace HeyReach, and is that build worth it?

Method: the vendor's own developer docs (ReadMe, every page carrying a machine-readable `updatedAt`), the
public status page and its incident write-ups, the npm registry and the GitHub org, Verisign RDAP and the
Wayback CDX API first. French company registers and dated press second. Review platforms, Reddit and
practitioner posts third. Every fact carries a URL and the date it was read. **"Not found" means we looked
and did not find it, not that it does not exist.** Nothing here required an account, a trial, or a form
submission. Baselines for comparison are `swarmhit-reliability-2026-09-17.md` (same ten scorecard rows,
same 0 to 5 scale) and `../process/11-linkedin-heyreach.md` plus `tools/ingest/provider.py` for what our
sending layer actually expects.

---

## (a) Verdict, one screen

**Credible vendor. Wrong purchase today. Right purchase later, and probably not by us.**

Unipile is the only vendor in this entire survey whose company we could not find a serious problem with.
Six years old, two named founders photographed in the French business press, a real seed round from the
French public investment bank, SOC 2 Type II, hosting in France, **a published sub-processor table naming
all five of its proxy suppliers**, which nobody else in this category does, a status page that publishes its
own hardware failures with root causes, and developer documentation more honest about its own failure modes
than any vendor we have read. On the ten-row scorecard it scores **36 out of 50**, exactly level with
HeyReach and against Swarmhit's 15.

It still does not get a seat this quarter. Five facts decide it.

1. **There is no product here, only primitives.** Unipile has no campaign, no sequence, no step, no delay,
   no enrollment, no lead, no pacing, no warm-up, no inbox and no scheduler. It has send-an-invitation,
   send-a-message, fetch-a-profile, list-relations and a webhook. Everything in
   `../process/11-linkedin-heyreach.md` between "the planner picks a person" and "a reply lands in Attio"
   would become code we own and operate.
2. **That build is 15 to 22 engineering days, not one.** The HeyReach adapter took a day because HeyReach
   owned the campaign engine. Section 6 costs the pieces line by line. A stripped-down version with no
   inbox UI is 8 to 11 days. Neither number includes the permanent maintenance tax.
3. **Their webhooks will lose events, by design.** V2 gives the endpoint **5 seconds to acknowledge and
   retries exactly twice, at 2 seconds and 12 seconds** (developer.unipile.com/v2.0/docs/configure-a-webhook,
   updated 2026-09-14). V1 was better, 5 retries and a 30-second window, but has no signature. Compare
   Swarmhit's 6 attempts over 17 minutes with a replayable delivery log. Any Lambda cold start or Vercel
   blip longer than 14 seconds and the event is gone forever. We would have to build a polling reconciler
   regardless, which is more of the build, not less.
4. **Their marketing pages contradict their own documentation in four places.** `/linkedin-api/` promises
   "Real-time Webhooks. Instant notifications for messages, **invitation acceptances**, and supported
   events. **No polling required**", while the developer docs say the opposite in plain words: *"this
   webhook is not real-time... We poll the relation list at random intervals... the webhook event may be
   triggered up to 8 hours after the connection is accepted."* `/developer-protection/` sells "Smart Rate
   Limiting" as **Coming Soon** while the v2 docs say it shipped. `/security-compliance/` says "no data
   transfers outside the EU" while the privacy policy names a US and a Singapore sub-processor on SCCs. And
   the customer counter went from "3000+" to "**6000+**" in three months while the cohort line on the same
   page still says 3,000. None of these is fatal. Together they mean **believe the docs and the privacy
   policy, never the landing pages**, which is a real tax on evaluating this vendor.
5. **V2 is still beta and V1 is the one we would not want.** Their own migration page, updated 2026-08-25:
   *"We expect to release V2 Beta to production in summer 2026."* Summer 2026 has ended. Everything that
   makes Unipile attractive to us, HMAC webhook signatures, server-side rate limiting, caching, scoped
   keys, test environments, is **v2 only**. V1 has none of it and runs each customer on a named single
   server (API-1 through API-51) whose disk and RAM failures are published as individual incidents.

Against that, five things are genuinely excellent and are the reason this file ends in "later" rather than
"never": the **economics** (49 euros a month for up to 10 connected accounts against HeyReach's $590 at ten
seats, unchanged for 22 months and recently cut); the **security and compliance posture**, which is the best
in this field by a distance; **the published sub-processor table naming Oxylabs, Decodo, Bright Data,
Webshare and Infatica as the proxy suppliers**, which is a disclosure no competitor makes and which moves
the residential question from assertion to strong corroboration; the **checkpoint and account-status
model**, which is as good as Swarmhit's and is operated by a real company; and the **honesty of the
documentation**, which tells you in writing that provider connectivity is a dynamic dependency you must
design around.

**The single biggest unknown:** **not whether the proxies are residential, which the sub-processor table now
mostly answers, but which product tier a LinkedIn seat actually lands on.** All five named vendors sell
datacenter, static-ISP and rotating-residential pools side by side. A static ISP IP that never changes is
what HeyReach sells and what we want. A rotating residential exit shared with strangers is a different risk
profile on the same supplier list. No ASN, no tier and no per-provider allocation is published anywhere, and
one hour on a throwaway account settles it (section 7, step 3).

**What would change the answer.** Any three of: V2 leaves beta; webhook retries get a real ladder and an
API-readable delivery log; our own IP test on a throwaway seat returns a stable ISP-class ASN across days;
someone at Unipile starts answering GitHub issues again; the Python SDK ships to PyPI with releases; a
second funding round or a published ARR. Earliest sensible re-look: **2027-Q1**, or immediately if HeyReach
does something that forces our hand.

**The free wins, regardless of vendor.** Three things in Unipile's docs are worth copying into our HeyReach
adapter today and cost nothing: their disconnection-cause list is the best diagnostic checklist in the
category and names the exact patterns that get accounts flagged (*"Excessive, repetitive, or non-randomized
requests to sensitive endpoints, such as fetching profiles or list of relations every day at same hour"*);
their guidance that a profile fetch is a real, visible profile visit and should be budgeted at roughly 100
a day per seat; and their instruction never to poll the relations list at a fixed hour. A fourth win costs
one email: **ask HeyReach for its sub-processor list and its proxy supplier**, now that we know a vendor in
this category can publish one.

---

## (b) Reliability scorecard: Unipile vs Swarmhit vs HeyReach

Same ten rows and the same 0 to 5 scale as `swarmhit-reliability-2026-09-17.md`. Scored on evidence, not
impression. HeyReach and Swarmhit figures are carried over from their own files, which date and source each
one.

| # | Row | Unipile | Evidence | Swarmhit | HeyReach |
|---|---|---|---|---|---|
| 1 | **Entity transparency** | **5** | UNIPILE SAS, SIREN 885 265 595, Riorges (Loire), France. Two founders named, photographed and interviewed on the record in French business press: **Julien Crépieux** (CEO) and **Arnaud Hartmann** (CTO), both majority shareholders. The CTO signs the developer changelog under his own name. French law, EU jurisdiction, no entity changes found | 3 | 4 |
| 2 | **Age and track record** | **5** | Company launched **July 2020**; `unipile.com` registered **2020-11-17**; npm SDK first published **2023-10-09**; developer docs archived in the Wayback Machine since at least **2024-06-18**. Six years of continuous operation, three of them with a public API | 1 | 4 |
| 3 | **Funding or revenue signal** | **3** | **€1.5M seed announced 2023-03-07** (Bpifrance, ~25 business angels for ~€800k, plus a bank pool of BNP Paribas, CIC, Caisse d'Épargne and Banque Populaire), on top of ~**€450k** of Bpifrance innovation funding in 2020. **But: no round in three and a half years, no published ARR, and 5 to 7 staff at the time of the raise.** See section 1 for the register figures | 1 | 4 |
| 4 | **Named customers** | **3** | Self-reported "**3,000+ clients**" and "**4000+ Companies**" on the same pricing page, which cannot both be the same number. Section 3 lists what is independently checkable | 1 | 4 |
| 5 | **Third-party reviews** | **2** | See section 3. Developer infrastructure is a category with almost no review-site presence, so a thin result here is less damning than it was for Swarmhit, but it is still thin | 0 | 4 |
| 6 | **Changelog and release discipline** | **3** | A real changelog exists with **7 dated entries from 2024-03-06 to 2026-06-29**, roughly one every four to six months, every one titled "Last months update", and **two consecutive entries carry byte-identical bodies**. Against that: every documentation page exposes a machine-readable `updatedAt` and many are days old, the v1 API carries an explicit **no-deprecation commitment**, and `@unipile/sdk` shipped **v2.48.0 on 2026-09-16**. But **V2 is still beta past its own stated ship date** | 1 | 3 |
| 7 | **Status page and incident history** | **4** | `status.unipile.com` on openstatus.dev with **per-provider monitors** (LinkedIn, WhatsApp, Instagram, Google, Microsoft, Telegram, IMAP) split from **per-component monitors** for V1 and V2 separately. **Thirteen incidents published between 2026-05-28 and 2026-08-20**, with named root causes: Scaleway disk failure, RAM failure, RAID resync, a PAR2 datacenter network incident linked to Scaleway's own incident page. This is real transparency, and it also shows the architecture (section 2.4) | 3 | 4 |
| 8 | **Security posture** | **4** | **SOC 2 Type II**, compliance effective **2025-10-19** by their own statement; **CASA Tier II**; GDPR processor; primary hosting on **Scaleway in France**; AES-256-GCM at rest via Scaleway Key Manager, TLS 1.3, RSA-OAEP 2048/3072/4096, mandatory internal MFA, least privilege, background checks, code review with protected branches, **annual third-party pentests**. And, uniquely in this field, a **fully public sub-processor table naming every proxy vendor** (section 4.6). Held to 4, not 5, because the report, DPA, pentest summary and whitepaper are **all request-gated**, no trust portal exists, the auditor is never named, and three separate self-contradictions sit in the compliance and legal pages themselves (sections 4.6 and 5.2) | 2 | 3 |
| 9 | **Safety architecture proof** | **4** | **Proven:** an automatic fixed proxy per account, **mandatory for LinkedIn and impossible to remove**, with a documented precedence order, country matching and an `account.status.errored` / `reason: proxy` event on failure; **the five proxy suppliers named in public** (Oxylabs, Decodo, Bright Data, Webshare, Infatica), four of which are primarily residential networks; **v2 rate limiting enforced by Unipile before the request reaches LinkedIn**, three levels, `x-ratelimit-*` and `retry-after` headers, a two-family 429 taxonomy; a complete checkpoint API; the most candid disconnection-cause list in the category; and practitioner reports of seats staying healthy (section 3.5). **Not proven:** no ASN and no proxy product tier anywhere, so static-ISP versus rotating-residential is unknown; **no warm-up of any kind exists**; and the marketing contradicts the docs on both accept latency and whether the rate limiter has shipped | 2 | 3 |
| 10 | **Support** | **3** | Live chat (Crisp on v1, Intercom on v2) is consistently praised, and a **"Call with Founders"** is listed as included on the €49 plan, which is a real and unusual offer. Against it: **no SLA** (*"SLA commitments and warranties are not included in our standard offering"*), a paying customer on the record saying *"the support is very very slow"*, and **22 months with no maintainer reply on the Node SDK's open issues** (section 5.1) | 1 | 3 |
| | **Total** | **36 / 50** | | **15 / 50** | **36 / 50** |

Read the shape, not the total. Unipile and HeyReach tie at 36, from opposite directions, and the tie is
almost mathematically clean.

- **Unipile wins rows 1, 2, 8 and 9 by a combined 4 points**: the rows that say *this company exists, will
  still exist, will not leak your data, and can prove how it protects the accounts.*
- **HeyReach wins rows 3, 4 and 5 by a combined 4 points**: the rows that say *other people pay for this,
  in volume, and say publicly that it works.*
- They tie on rows 6, 7 and 10 (release discipline, status page, support).

Swarmhit's 15 came from losing every one of those rows at once. Unipile's 36 comes from being genuinely
better than the incumbent at half of them.

**The scorecard deliberately does not score the thing that actually decides this: HeyReach sells a finished
sequencer and Unipile sells parts.** That is section 6, and it is worth 15 to 22 engineering days.

---

## 1. The company

| Fact | Value | Source | Read |
|---|---|---|---|
| Legal entity | **UNIPILE SAS**, SIREN **885 265 595** | French register, corroborated across press | 2026-09-17 |
| Registered location | **Riorges (Loire)**, near Roanne, about 80 km from Lyon, France | https://www.usine-digitale.fr/article/unipile-leve-1-5-million-d-euros-pour-centraliser-les-differents-canaux-de-communication-des-entreprises.N2108946 (2023-03-08); https://www.brefeco.com/actualite/logiciels-services-numeriques/unipile-realise-sa-premiere-levee-de-fonds (2023-03-07) | 2026-09-17 |
| Company launched | **July 2020**. *"Lancée en juillet 2020, soutenue par le réseau Entreprendre Loire et lauréate 2021"* | https://mesinfos.fr/auvergne-rhone-alpes/riorges-unipile-realise-une-levee-de-fonds-de-15-million-deuros-121791.html (2023-03-07) | 2026-09-17 |
| Founders | **Julien Crépieux**, CEO, commercial and marketing, 42 at the time of the raise; **Arnaud Hartmann**, CTO, technical, 31. Both remain **majority shareholders** after the seed | https://www.brefeco.com/actualite/logiciels-services-numeriques/unipile-realise-sa-premiere-levee-de-fonds (2023-03-07); https://www.lejournaldesentreprises.com/breve/lediteur-roannais-unipile-leve-15-million-deuros-2056453 (2023-03-07, with founder photo) | 2026-09-17 |
| Founder visible in the product | The developer changelog's seven entries are **all authored by "Arnaud Hartmann"** | https://developer.unipile.com/changelog | 2026-09-17 |
| Domain registration | **2020-11-17 09:49:16Z**, registrar **OVH**, nameservers `dns113.ovh.net` / `ns113.ovh.net` | Verisign RDAP `rdap.verisign.com/com/v1/domain/UNIPILE.COM` | 2026-09-17 |
| Domain expiry | **2026-11-17**, two months out, on a one-year renewal cadence. Not a red flag on a six-year-old domain, but it is not a multi-year commitment either | same | 2026-09-17 |
| Domain history caveat | `unipile.com` has Wayback crawls back to **2003-04-02**, from a previous unrelated owner. The current registration dates from 2020 | `web.archive.org/cdx/search/cdx?url=unipile.com&matchType=domain` | 2026-09-17 |
| Archive depth | **9,554 archived URLs** across the domain; `developer.unipile.com` archived since at least **2024-06-18** | same CDX API | 2026-09-17 |
| Seed round | **€1.5M announced 2023-03-07.** Breakdown from the local business press: ~**€800k of equity from ~25 business angels**, the remainder from **Bpifrance loans and a bank pool of BNP Paribas, CIC, Caisse d'Épargne and Banque Populaire** | https://www.brefeco.com/actualite/logiciels-services-numeriques/unipile-realise-sa-premiere-levee-de-fonds (2023-03-07) | 2026-09-17 |
| Earlier funding | ~**€450,000** in 2020 from founder equity plus a Bpifrance innovation fund and a Crédit Agricole loan | same | 2026-09-17 |
| International aggregation | CB Insights records one round, **Seed, $1.58M, 2023-03-07, Bpifrance plus undisclosed angels** | https://www.cbinsights.com/company/unipile/financials | 2026-09-17 |
| Press corroboration | https://tech.eu/2023/03/07/multi-channel-messenger-unipile-piles-on-1-5-million/ (2023-03-07): *"raised €1.5 million in a first funding round... intends to use the capital to recruit 12 new staff members over the next 6 months"* | tech.eu | 2026-09-17 |
| Headcount at the raise | **7 salaried staff** per Le Journal des Entreprises; **5** per ESSOR Loire the same week. Plans stated for ~10 more hires in 2023 | both cited above | 2026-09-17 |
| Stated 2023 plan | 100,000 users by end of 2023; a San Francisco office by 2025; profitability ahead of a Series A | usine-digitale, brefeco, both 2023-03 | 2026-09-17 |
| Funding since | **Not found.** No Series A, no acquisition, no second round surfaced in any source after 2023-03-07 | multiple searches | 2026-09-17 |
| Hosting and stack | Web on **OVH** (`109.234.161.105`), production API on **Scaleway** (`api.unipile.com` resolves to `51.159.84.199`, a Scaleway range), docs on **ReadMe**, status page on **openstatus.dev** via Vercel, mail on OVH | `dig`, page sources | 2026-09-17 |

**What this section means.** This is the least ambiguous company record of any vendor in this survey. A real
French SAS with a public SIREN, two founders whose names, ages, roles and equity positions were printed in
four independent regional and national outlets on the same day, a state-backed seed round, and six years of
continuous domain and archive history. Compare Swarmhit: four months old, four of five staff first-name
only, one verifiable name that resolves to an insurance agent in Lyon.

The one soft spot is row 3. The last capital event was three and a half years ago, the 2023 plan named
targets (100,000 users, a San Francisco office by 2025, a Series A) that we cannot verify were met, and the
company was 5 to 7 people when it raised. It is very likely still a small team. That is not a disqualifier
for infrastructure we would pay 49 euros a month for. It is a disqualifier for anything we would build a
20-day system on top of without a second source.

---

## 2. Product maturity

### 2.1 Two APIs, and only one of them is the one we want

This is the single most important structural fact about Unipile today and it is easy to miss.

| | **V1** | **V2** |
|---|---|---|
| Status | Production. *"Unipile V1 is not deprecated. We will continue maintaining V1 for a long time; there is no deprecation date. Of course, new features will only be added to V2."* | **Beta.** *"We expect to release V2 Beta to production in summer 2026."* (page updated 2026-08-25; summer 2026 has ended) |
| Base URL | `https://{YOUR_DSN}/api/v1`, a **per-tenant host and non-standard port**, e.g. `https://api9.unipile.com:13111`. A `?port=` query parameter exists for environments that block custom ports | `https://api.unipile.com/v2`, one shared host |
| Webhook signature | **None.** Only an optional shared-secret header you set yourself (`Unipile-Auth: yoursecretkey`) | **HMAC-SHA256** `unipile-signature: t=,v0=` over `${timestamp}.${rawBody}`, per-endpoint secret, with a `timingSafeEqual` example and a timestamp-age check |
| Webhook retries | **5 retry attempts**, incremental delay, **30-second** ack window | **2 retry attempts, at 2s and 12s**, **5-second** ack window |
| Unipile-side rate limiting | **None.** *"We don't enforce any limits on our side, so you'll have the exact same limit in the LinkedIn UI"* | **Three levels** (per-method, per-sensitive-method, per-account), enforced before the request reaches LinkedIn, configurable in the dashboard, with `x-ratelimit-*` and `retry-after` headers |
| Caching | Not documented | Built-in GET cache; **cached responses do not count toward rate limits** |
| Other v2-only | Organizations with members and roles, environments, test accounts, webhook debugging in the dashboard, scoped API keys for multi-tenant, 2FA on the dashboard | |

Sources: https://developer.unipile.com/v2.0/docs/migration-from-v1 (updated 2026-08-25),
https://developer.unipile.com/docs/api-usage (2026-02-27),
https://developer.unipile.com/v2.0/reference/api-usage (2026-09-16),
https://developer.unipile.com/docs/webhooks-2 (2025-08-31),
https://developer.unipile.com/v2.0/docs/configure-a-webhook (2026-09-14),
https://developer.unipile.com/v2.0/docs/rate-limits (2026-06-24),
https://developer.unipile.com/docs/provider-limits-and-restrictions (2026-08-28). All read 2026-09-17.

**The consequence for us.** Every property that makes Unipile safe to build a sender on is v2, and v2 is
beta. Building on v1 means no webhook signature, no server-side limiter, and a single named server per
tenant. Building on v2 means building on a beta API that has already slipped its own ship date, and whose
webhook delivery is materially weaker than v1's. That is not a blocker, it is a reason to wait one or two
quarters and let it land.

### 2.2 LinkedIn coverage, against what our sequence needs

Requirements from `../process/11-linkedin-heyreach.md` §2 and the Protocol in `tools/ingest/provider.py`.

| Our need | Unipile | Verdict |
|---|---|---|
| Connect a seat without us custodying a password | **Hosted Auth**: one API call returns a temporary link, the user authenticates on a Unipile-served page, a `notify_url` callback carries our own internal user id back. Custom Auth also supported (credentials or `li_at` cookie plus `user_agent`) | **Covered, and the cleanest in this survey.** Unipile never asks for a TOTP seed, which Swarmhit and Waalaxy both do |
| 2FA and checkpoints | Checkpoint types **2FA, OTP, IN_APP_VALIDATION, CAPTCHA, PHONE_REGISTER**, each returned with a 202 and an `account_id`; solve by POST; `TRY_ANOTHER_WAY` forces LinkedIn to offer a different method; resend endpoint; **5-minute** intent window | **Covered. Equal to Swarmhit's, which was the best we had found** |
| Send a connection request with a ≤280-character note | `POST /v2/{account_id}/users/me/relation-requests` with `user_id` and optional `message`. **But `user_id` must be the internal `ACoAAA...` provider id, not the public profile URL**, so every invite needs a preceding `GET /users/{public_identifier}` | **Covered, at two calls per invite.** See the pacing consequence below |
| Send a message on accept | `POST` a message into a chat, or start a new chat | **Covered** |
| InMail | Start a chat with `linkedin[inmail]=true`; InMail credit balance endpoint; free InMails to open profiles capped by LinkedIn at ~800/month | **Covered** |
| Profile view | `GET` a profile **is** a real, visible profile visit. Recommended ceiling ~**100 per account per day** | **Covered** |
| List relations, list invitations sent, withdraw an invitation | All present (`getuserrelations`, `getrelationrequestslist`, `cancelrelationrequest`) | **Covered** |
| Detect an accept | **The weak point.** See 2.3 | **Partial** |
| Per-account rate limits, readable and writable | v2 only, and **configured in the dashboard, not by API**. No `PATCH /accounts/{id}/limits` equivalent found | **Partial.** Same weakness as HeyReach; Aimfox and Salesflow still beat everyone here |
| Campaign, sequence, step, delay, enrollment, lead | **None of these exist.** There is no campaign object in the API | **GAP by design. This is the whole of section 6** |
| Sender rotation across one campaign | No campaign, so no rotation. Whatever our code does | **GAP by design** |
| Inbox a human can answer from | Chats and messages are API primitives. **There is no UI** | **GAP by design** |
| Webhook with reply text | `message.new` carries the full Message object including body | **Covered** |
| Webhook signature | v2: HMAC-SHA256, documented properly | **Covered on v2, absent on v1** |
| Webhook retries and a delivery log | **2 retries at 2s and 12s.** Delivery logs exist in the **dashboard** ("Webhook Conversations"), not as an API you can replay from | **Weak. Swarmhit's replayable delivery log is strictly better** |
| Idempotency keys | **Not found.** No `Idempotency-Key` header documented anywhere in v1 or v2 | **GAP.** We own at-most-once sending |
| Normalised error taxonomy | Real and good: RFC 7807 shape with `type`, `title`, `detail`, `req_id`, and a two-family taxonomy separating `api/*` (Unipile stopped it) from `provider/*` (LinkedIn stopped it). 30 documented types including `api/account_restricted`, `api/inactive_subscription`, `api/proxy_error`, `api/proxy_timeout`, `api/proxy_auth_error`, `provider/invalid_checkpoint_code`, `provider/too_many_requests` | **Covered, better than HeyReach** |
| Account health events | `account.status.running / disconnected / errored / degraded / partial`, `account.locked` / `unlocked`, `account.add`, `account.reconnect`, `account.remove`, `account.initial_sync.*`. A LinkedIn account models **Classic, Sales Navigator and Recruiter as separate products** with independent statuses | **Covered, best in this survey** |
| Escape hatch | `Perform a Request to any LinkedIn API Endpoint` ("allows advanced users to implement any LinkedIn feature that is not yet supported by our platform") | **Covered. Nothing else here has this** |

Full v2 webhook event catalogue, 39 types: the account lifecycle above, `email.*` (7), `message.new`,
`message.update`, `message.delete`, `chat.update`, `chat.delete`, `message.receipt.read`,
`message.receipt.delivery`, `message.reaction.new`, `calendar.*` (6), `tracking.click`, `tracking.open`,
**`relation.new`**, `follower.new`.
https://developer.unipile.com/v2.0/reference/event-types-1 (updated 2026-08-27, read 2026-09-17).

**The two-call invite has a real pacing consequence.** Our LinkedIn design runs at 40 connection requests
per seat per day (`11-linkedin-heyreach.md` §4). On Unipile each of those 40 requires a profile fetch first,
to convert the public identifier in our finder data into the `ACoAAA...` provider id. Unipile's own
recommended ceiling for profile fetches is about 100 a day per account, so 40 invites consumes 40% of that
budget before any other read. It fits, with room. It also means every prospect gets a real profile visit
from the seat shortly before the invite lands, which is arguably a feature rather than a cost. But the
pacer has to model two budgets, not one.

### 2.3 Detecting an accept: the thing our sequence is built on

Our sequence is connection request, then message 1 **on accept**, then message 2 at three days, then
message 3 at seven. Accept detection is load-bearing. Unipile documents three methods and is unusually
blunt about all of them.

1. **`relation.new` webhook.** Unipile's own words, https://developer.unipile.com/docs/detecting-accepted-invitations
   (read 2026-09-17): *"Please note that this webhook is not real-time, as LinkedIn does not support
   real-time events for this action. **We poll the relation list at random intervals to avoid any
   suspicious activity. As a result, the webhook event may be triggered up to 8 hours after the connection
   is accepted.**"*
2. **`message.new`, real-time, note-carrying invites only.** If the invitation carried a note, accepting it
   creates a chat containing that note, so `message.new` fires immediately. Caveat in their docs: a
   recipient can reply to the invitation *without* accepting it, and a chat is still created, so you must
   verify the relation level with a profile fetch.
3. **Periodic check.** Diff `getrelationrequestslist?type=sent` or `getuserrelations` against our own record
   of sent invitations, *"only few times by day with random delay, not at fixed time"*.

Two further findings on this page. The **v2 version of the same guide** (updated 2026-06-15) drops the
webhook method entirely and offers only the real-time and periodic methods, even though `relation.new` is
still listed in the v2 event catalogue (updated 2026-08-27). Whether v2 polls on the same interval is
**not found**. And the marketing page https://www.unipile.com/linkedin-api/ says the exact opposite of the
docs: *"Real-time Webhooks. Instant notifications for messages, **invitation acceptances**, and supported
events. **No polling required.**"*

**What this costs us.** Four of our eight campaigns are the `note` variants and would get real-time accept
detection. The four `no-note` variants would run on an up-to-8-hour lag, or on our own polling. Our sequence
already waits seven days on the accept check (`ACCEPT_CHECK_DAYS`, fixed 2026-09-17), so an 8-hour lag is
survivable. It is not free: it changes "message 1 lands within the hour of acceptance" into "message 1 lands
some time the same day", and it puts a polling reconciler on our critical path.

### 2.4 The architecture the status page reveals

`status.unipile.com` is powered by openstatus.dev and publishes both per-provider and per-component
monitors. Reading its incident history is the most informative thing available about how Unipile is built.

**Every incident published between 2026-05-28 and 2026-09-17**, read 2026-09-17 from
https://status.unipile.com/events:

| Date | Incident | Root cause as published | Duration |
|---|---|---|---|
| 2026-05-28 | API-25 unavailable | *"a hardware issue with the server's RAM"*, faulty hardware replaced | ~3h |
| 2026-06-11 | Instagram Realtime down | Instagram changed its interface; *"modifications introduced on their side are fairly significant"* | ~14h |
| 2026-06-12 | API-8 unavailable | *"a hardware issue with the server's disk"* | ~2h |
| 2026-06-14 | API-8 again | *"further issues were identified on the affected server"* | ~3h |
| 2026-06-20 | API-46 unavailable | *"a hardware issue with the server's disk"* | ~1h |
| 2026-06-22 | **Network incident, Scaleway PAR2**, naming **26 affected API clusters** (API-1, 3, 4, 8, 9, 10, 11, 13, 15, 17, 19, 23, 25, 26, 28, 30, 32, 34, 36, 38, 40, 42, 45, 47, 49, 51), linked to Scaleway's own incident page | Upstream datacenter network failure | ~11 min to restore, longer to verify |
| 2026-06-22 | API-8, third time | *"Scaleway performed an unplanned maintenance operation... waiting for the RAID array to fully resynchronize"* | ~5h |
| 2026-07-21 | Service degradation, Dashboard / Account / API / Hosted Auth | *"an issue within our hosting provider's high-availability database infrastructure"*, Scaleway incident linked | ~2.5h |
| 2026-07-29 | WhatsApp V2 major outage | WhatsApp-side change after an overnight disruption | ~1h |
| 2026-07-30 | Performance degradation | *"performance degradation affecting parts of our infrastructure starting around 06:00 UTC"* | most of a day |
| 2026-08-03 | V2 Google account authentication | (listed, no write-up) | n/a |
| 2026-08-09 to 08-17 | **LinkedIn Classic Search, partial impact, eight days** | LinkedIn changed Classic Search and rolled it out gradually; Unipile rebuilt the integration on V1 then V2 | **8 days** |
| 2026-08-17 | WhatsApp account authentication unavailable | *"an outage affecting an external dependency"* | ~3h |
| 2026-08-20 | API-4 unavailable | *"a hardware failure"* | ~1h |

Current 45-day rolling uptime on the same page, read 2026-09-17: **LinkedIn 100%** (with eight days marked
degraded for the Classic Search incident), **V2 API 99.871%**, **V1 API 100%**, **V1 Dashboard 99.992%**,
**Website 98.682%**, WhatsApp 99.883%. No incident has been published since 2026-08-20, a clean four weeks.

Four conclusions, and they matter more than the uptime percentages.

1. **V1 puts each customer on one named bare-metal server.** API-4, API-8, API-25, API-46 are individual
   machines whose disks and RAM fail, and when one fails only that slice of customers goes down. Five of the
   thirteen incidents are single-server hardware failures in twelve weeks. A RAID resync is on the recovery
   path. This is not a redundant cloud architecture, it is a fleet of servers, and which one you land on
   decides your uptime. V2's single `api.unipile.com` appears to be a different and better arrangement.
2. **The LinkedIn integration is reverse-engineered and it breaks.** The eight-day Classic Search incident
   is the clearest evidence in this file of what "reverse engineering" costs. It also produced two
   **permanent** capability regressions, published by Unipile: *"The `limit` parameter is now automatically
   limited to a maximum of 10 results per page. The total count is no longer available."* We do not use
   LinkedIn search (our leads come from the finder), so this particular break would not have touched us. The
   next one might.
3. **The transparency is real and is a positive signal.** Naming your own hosting provider's failures,
   linking to their incident page, publishing a RAID resync, and admitting *"We fully understand the impact
   that this prolonged interruption has had on your production environments"* is not what a vendor with
   something to hide does. Compare Swarmhit's status page: 44 days, 100.000% every day, zero updates ever.
4. **The marketed number does not match the measured one.** `/developer-protection/` and `/pricing-api/`
   both claim **"99.9% Platform Uptime over the last 24 months"** and the former adds **"99.9% Uptime SLA
   Guaranteed"**. The status page's own current V2 API figure is **99.871%** and the Website is **98.682%**.
   Both read the same day.

### 2.5 Docs and SDKs

| Item | Finding | Source | Read |
|---|---|---|---|
| Documentation platform | ReadMe, with **`llms.txt` indexes for both v1 and v2** and a `.md` version of every page. Every page carries a machine-readable `updatedAt`. This is genuinely excellent for agent-driven work | https://developer.unipile.com/llms.txt, https://developer.unipile.com/v2.0/llms.txt | 2026-09-17 |
| Doc freshness | Sampled `updatedAt` values: `api-usage` (v2 reference) **2026-09-16**, `configure-a-webhook` **2026-09-14**, `event-types-1` **2026-08-27**, `provider-limits-and-restrictions` **2026-08-28**, `migration-from-v1` **2026-08-25**, `status-lifecycle` **2026-08-18**, `rate-limits` **2026-06-24** | page frontmatter | 2026-09-17 |
| **Node SDK, v1** | `unipile-node-sdk`, **36 versions**, first published **2023-10-09**, **last published 2025-05-21 (v1.9.3)**, so **16 months stale**. **222,138 downloads in the 30 days to 2026-09-11**, which is substantial real usage. GitHub repo `unipile/unipile-node-sdk`, 48 stars, 13 open issues, last push 2026-08-03 | registry.npmjs.org, api.github.com | 2026-09-17 |
| **Node SDK, v2** | `@unipile/sdk`, **v2.48.0 published 2026-09-16**, the day before this file. **12,336 downloads in the same 30 days.** Actively shipped | registry.npmjs.org | 2026-09-17 |
| **Python SDK** | **Exists, but is not released.** `github.com/unipile/unipile-python`, created **2026-02-05**, last push **2026-09-15**, **0 stars, 50 open issues, no tags, no releases, no licence**. Its own README: *"This SDK is only for **Unipile API v2 (BETA)**"* and *"The package is **not published on PyPI yet**. Install it directly from GitHub."* It is **OpenAPI-generator output** (`authors = team@openapitools.org`, `.openapi-generator` directory). `pypi.org/pypi/unipile` returns 404 | github.com, pypi.org | 2026-09-17 |
| PHP SDK | `unipile/unipile-php-sdk`, 5 stars, **last push 2023-10-17**. Effectively abandoned | api.github.com | 2026-09-17 |
| Public OpenAPI spec | **Not public.** The schema is served at `https://{YOUR_DSN}/api-json` and `/api-yaml`, which requires an account. Swarmhit publishes its 257KB spec unauthenticated; Unipile does not | https://developer.unipile.com/docs/api-usage | 2026-09-17 |
| Third-party ecosystem on npm | `n8n-nodes-unipile-api` (2026-03-31), `n8n-nodes-unipile` (2026-04-23), `@closiqode/mcp-server-unipile` (2025-04-13), `@prodforcode/unipile-core` and `@prodforcode/unipile-nestjs` (2026-05-24), `@sixb/connector-unipile` (2026-08-27), `@brainhours/relay-core` (2026-08-21). **Seven independent packages from six unrelated publishers**, which is real third-party adoption | registry.npmjs.org search | 2026-09-17 |
| First-party integrations | Official **MCP server**, **n8n** guides with importable example workflows, **Make.com** and **Zapier** guides | https://developer.unipile.com/docs/dev-tools, /docs/mcp, /docs/n8n | 2026-09-17 |

**Two checkable documentation defects.** First, the v2 API Usage reference, updated **2026-09-16**, contains
the sentence *"**Resend** uses standard HTTP codes to indicate the success or failure of your requests"*. That
is a copy-paste from a different company's documentation, sitting in the reference page that was edited the
day before this file was written. Second, the v2 error table references a page called "Account linking
limitations" for the `api/account_restricted` and `api/already_exists` errors; that page is **not in either
`llms.txt` index and returns the ReadMe not-found shell** at both
`/v2.0/docs/account-linking-limitations` and `/docs/account-linking-limitations`. Both are small. Both are
the kind of thing a team with a release checklist catches.

**For our stack specifically:** we are Python. The Python SDK is generated, unreleased, beta-only and
carrying 50 open issues. We would write raw HTTP, exactly as `tools/ingest/heyreach.py` already does, and
that is fine. But "official Node and Python SDKs" is not an accurate description of what is available to us
today.

---

## 3. Evidence of real customers and practitioners

### 3.1 The logo wall, and the two customers anyone can actually verify

The homepage and `/pricing-api/` carry a logo wall. From the page-source `alt` attributes and image
filenames, read 2026-09-17, it names exactly seven companies:

**Lemlist, Reply.io, Relevance AI, Recruit CRM, Valley, Artisan, Salesforge.**

Two of those seven are **independently confirmed by the customer's own legal disclosure**, which is the
strongest evidence available anywhere in this survey and which no other vendor in it can produce:

| Customer | Their own words | Source |
|---|---|---|
| **Workforce Cloud Tech, Inc. (Recruit CRM)** | *"The LinkedIn Messages feature in Recruit CRM is powered by Unipile"*, from Recruit CRM's published sub-processor list | https://sub-processors.com/subprocessor/unipile |
| **Pin** (pin.com) | Unipile named as a sub-processor, activity: *"Provides access to LinkedIn's API services"* | same |

The other five (Lemlist, Reply.io, Relevance AI, Valley, Artisan, Salesforge) are **vendor-claimed only**.
No first-party confirmation from any of them was found. Note that Lemlist and Reply.io are both vendors we
evaluated and rejected in `linkedin-outreach-alternatives-2026-09-17.md`, which, if the logos are accurate,
means two established sequencers run their LinkedIn layer on Unipile. That is a meaningful signal, and it
is unconfirmed.

**Case studies: not found.** The full `page-sitemap.xml` (~370 URLs across nine languages) contains no
`/customers/`, `/case-studies/` or `/testimonials/` page. Unipile's own LinkedIn API FAQ answers "Are there
case studies of successful implementations?" by linking to generic use-case marketing pages naming nobody.

**Attributed testimonials with a checkable person and company: not found, and there is a trap here.** The
homepage `alt` attributes contain person names (Sarah Mitchell, Michael Park, Emily Chen and others). These
are **not testimonials**. They are fictional contacts inside mock product-UI illustrations, backed by stock
avatar files (`unipile-profile-avatar-12.jpg`). Do not read them as customers.

**The vendor states outright that it will not name customers.** Their own managed answer on SaaSHub, read
2026-09-17: *"We collaborate with publishers who connect tens of thousands of accounts through our API,
but due to confidentiality agreements, their identities are not disclosed."*
https://www.saashub.com/unipile

### 3.2 The customer counter, and why it is not evidence

Your brief cited "3,000+ clients" and "4000+ Companies" on the pricing page. As of today the headline says
**6000+**. Traced through Wayback snapshots of `/pricing-api/`:

| Snapshot | Headline claim |
|---|---|
| 2023-09-24 | no count |
| 2024-03-01 | 100+ Companies |
| 2024-11-11 | 1000+ Companies |
| 2025-04-27 | 1000+ Companies |
| 2025-11-10 | 2000+ Companies |
| 2026-02-08 | 2000+ Companies |
| 2026-06-08 | 3000+ Companies, and "3,000+ clients" |
| **2026-09-09 and live today** | **6000+ Companies**, and **still** "Aggregated cohort data across 3,000+ clients" on the same page |

The headline doubled in three months while the cohort-data line beside it did not move. The homepage says
"Trusted by 6,000+ SaaS Platforms". **Two mutually contradictory numbers on one page means the counter is a
marketing figure, not a measured metric, and neither number should be used as evidence.** This is a
softer version of the Swarmhit problem (an arithmetically impossible six-month retention statistic) but it
is the same class of error, and it is worth saying plainly about an otherwise credible vendor.

### 3.3 Third-party reviews

| Platform | Listing | Rating and count | Note |
|---|---|---|---|
| **G2** | Yes | **4.2 / 5 from 14 reviews** ("Serving customers since 2020") | The G2 product description is the **legacy desktop unified-inbox app**, not the API. `g2.com/products/unipile/reviews` returns 403 to bots; the seller page rendered |
| **Product Hunt** | Yes | **5 / 5 from 1 review**, 177 followers, 195 upvotes | https://www.producthunt.com/products/linkedin-api, launched 2024-05-30, status "Claimed". The single review is from a one-review account and reads, in full, *"Des personnes de confiance."* |
| **SaaSHub** | Yes | **0 reviews** | Vendor-managed Q&A only |
| **FeaturedCustomers** | Yes | 3 testimonials, 0 case studies, 0 videos | All three are first-name-plus-initial individuals about the **old desktop app** ("Pierre P., Owner"). Its "4.8/5.0 (362)" figure is FeaturedCustomers' internal reference score, not 362 reviews |
| **Capterra** | **Blocked, not confirmed absent** | | Cloudflare 403 to every fetch method tried; no Capterra URL surfaced in any search |
| **Trustpilot** | **Blocked, not confirmed absent** | | AWS WAF 403; no Trustpilot URL surfaced in any search |
| **TrustRadius, AppSumo, Gartner Peer Insights** | **Not found** | | |

Supporting signal: subscribed.fyi aggregates "Reviews from G2, Capterra, Trustpilot" for Unipile and
populates **only the G2 row**, which is weak evidence that the other two listings do not exist.

**The honest reading: the entire public review base is roughly 15 to 17 reviews, and most of them describe a
discontinued desktop product, not the API.** That is a bad number in absolute terms and a normal number for
developer infrastructure, which is a category where buyers do not leave G2 reviews. It is materially less
damning than Swarmhit's zero, and materially worse than HeyReach's 71. Score it 2 and do not over-read it
in either direction.

### 3.4 The developer ecosystem, which is the real usage signal

For an infrastructure vendor, downloads and third-party packages are better evidence than reviews.

| Signal | Value | Read |
|---|---|---|
| `unipile-node-sdk` (v1) downloads | **222,138 in the 30 days to 2026-09-11** | registry.npmjs.org, 2026-09-17 |
| `@unipile/sdk` (v2) downloads | **12,336 in the same window**, latest **v2.48.0 published 2026-09-16** | same |
| npm packages matching "unipile" | **24**, from at least six unrelated third-party publishers | npm search, 2026-09-17 |
| GitHub repos matching "unipile" | **81**. Top third-party: `honeybluesky/mcp-unipile` (16 stars) | GitHub search, 2026-09-17 |
| Third-party integrations | `n8n-nodes-unipile-api` (2026-03), `n8n-nodes-unipile` (2026-04), `@closiqode/mcp-server-unipile`, `@prodforcode/unipile-nestjs` and `-core`, `@sixb/connector-unipile`, `@floomhq/signaldash`, `@klutometis/linkedin-mcp` | npm, 2026-09-17 |
| **Official n8n integration** | **Not found.** `n8n.io/integrations/unipile/` returns **404**. The n8n nodes are community-published | 2026-09-17 |
| Official Make, Clay or Lindy integration pages | **Not found** | 2026-09-17 |

222,000 downloads a month of the v1 SDK is not a vanity metric a small vendor can manufacture. Read
alongside two GDPR-confirmed customers and 24 independent npm packages, the picture is a real, working,
moderately-used developer product with a marketing team that inflates the headline number.

### 3.5 Practitioner evidence and restriction reports

This is where Unipile separates itself from Swarmhit most sharply. Swarmhit had **zero** Reddit results.
Unipile has roughly **100 submissions and 300 comments** mentioning it across 2024-01 to 2026-09,
concentrated in r/n8n and r/gtmengineering, retrieved via the PullPush archive API because Reddit blocks
direct fetches. Read 2026-09-17.

**What is absent is also informative.** `hn.algolia.com` returns **zero exact matches for "unipile", ever**.
No Show HN, no thread, no comment. dev.to returns an empty result set. Medium blocks crawling, so
unverifiable rather than absent.

**Positive, first-hand:**

| Date | Where | Quote |
|---|---|---|
| 2026-08-25 | r/n8n | *"I went down this rabbit hole. **If you have revenue, stay with Unipile. I did. It's well worth the $55/mo. Nothing comes close.**"* |
| 2026-08-24 | r/n8n | *"for the full trifecta (connection requests + DMs + acceptance webhooks), **Unipile is still the least painful option I've found**... any alternative will trade feature coverage for stability."* |
| 2026-06-18 | r/n8n | *"For my LinkedIn Outreach project I had used UNIPILE. **It's the best and stable.**"* |
| 2026-04-26 | r/automation | *"I use unipile w/ custom coded guardrails, limits, and randomized delays... **beats any linkedin automation saas out there**... Downside is that **you're in charge of everything**, so if you do sloppy work you can fuck it up pretty badly (get banned/warning)."* |

That last quote is the entire thesis of this document, written by a stranger.

**Negative, first-hand:**

| Date | Where | Quote |
|---|---|---|
| **2025-12-05** | r/n8n | *"I am paying $55 per month for Unipile. **The support is very very slow** but overall it gets the job done."* (Same user who in August 2026 said "stay with Unipile") |
| 2026-07-29 | r/devsarg | *"En mi empresa usamos Unipile y **es un dolor de huevos**"* ("it's a pain in the ass"), in a comparison against Meta's official WhatsApp API |
| 2026-03-31 | r/n8n_ai_agents | *"**their API can be inconsistent with LinkedIn's rate limiting signals**, so build in delays between connection requests regardless of what the API lets through"* |
| 2026-03-30 | same thread | *"**watch out for Unipile's rate limits. I had sequences break** when a surge of automation flooded the API"* |
| 2026-06-04 | r/linkedinautomation | *"**Unipile: Technically exactly what I need**... However, **it is just too expensive for an early-stage project**"* |
| 2026-02-24 | r/hubspot | *"Unipile has no frontend. **It's a proxy api service.** They offer endpoints, documentation and some implementation patterns"* |
| 2025-10-23 | r/n8n | A developer stuck on `404 api/resource_not_found` because of the per-tenant DSN: *"**I'm not sure if I'm using the right base URL (DSN)** or if something changed in their API."* The only reply came from another user. **No Unipile staff replied** |

**Restriction and ban reports: no first-hand account of a LinkedIn ban caused by Unipile exists in the
public record.** That is a stronger statement than it was for Swarmhit, because here there is a real corpus
to search.

| Date | Report |
|---|---|
| 2025-08-16 | r/n8n: *"I'm using unipile, but **it's the linkedin accounts themselves that keep getting restricted**"*. The only recurring-restriction report found, and it attributes cause to the accounts, not the vendor |
| 2025-05-25 | r/linkedin, a thread literally titled "Anyone violated LinkedIn TOS using Unipile?": the only answer is a restriction caused by **editing a profile location**, cleared in 4 to 5 days after an ID check. **The thread then ran 16 months with people asking for ban stories and nobody supplying one** |
| 2026-09-01 | r/gtmengineering: *"**sometimes Unipile ask for a re-authentication** and Claude could enter in a loop"*, the reconnection-loop failure mode |
| 2026-05-20 | r/linkedinautomation: an operator whose account *"immediately caught a restriction when we resumed sends"* after three weeks quiet, describing their own pacing as the control |

**Counter-evidence, seats staying healthy:**

| Date | Report |
|---|---|
| 2026-06-13 | r/SaaS, a SaaS operator at ~$75k MRR: *"We use a third-party API called unipile.com, and **no users have been banned so far.**"* |
| 2026-05-09 | r/gtmengineering: *"**I have literally never been kicked out on Unipile.**"* Plus the best one-line summary of the safety model we have read: *"Tools that only handle cookies are a timebomb... **2FA/OTP is what gets you in. Proxy/session handling underneath are what keep you in.**"* |
| 2025-11-27 | r/n8n: *"**I sent over 12000 connection request 540 accepted not ban**. Daily 15 connection request."* Note the same poster wrongly believes Unipile uses the official LinkedIn API |
| 2026-06-18 | r/n8n: *"I'm also using Unipile. **So far so good. Never got any issue.** I'm using CEO's acc"* |

**The practitioner consensus on mechanism**, stated independently by several people: *"it's less about which
provider you use and more about what the connection looks like to LinkedIn. **Unipile and the rest work by
holding a session on your account, so from LinkedIn's side it's your account making requests.** The things
that get flagged are volume and pattern, or **a datacentre IP in a different country** than your usual
logins"* (r/n8n, 2026-08-08).

### 3.6 The one serious competitor teardown

Most comparison content in this category is AI-generated filler (see the warning at the top of
`linkedin-outreach-alternatives-2026-09-17.md`). One is not, and it makes an argument worth carrying
forward even though it comes from a direct competitor.

**https://linkedapi.io/vs/unipile** ("Facts verified July 23, 2026", read 2026-09-17), written by Linked API,
a competing vendor:

> *"Its reverse-engineered integration constructs requests to LinkedIn's private backend interface... **if
> LinkedIn changes a private endpoint before a reverse-engineered client adapts, the client can keep sending
> an outdated request shape that the current frontend no longer produces, a potentially distinctive
> server-side signal.** The timing follows LinkedIn's release schedule, not a change in your integration."*

That is the theoretical version of what the status page shows empirically: LinkedIn changed Classic Search
on 2026-08-09 and Unipile's clients were sending the old shape for up to eight days. It is a competitor's
argument, it is unproven as a ban mechanism, and it is the most intelligent criticism of this vendor class
that anyone has written down. It applies equally to HeyReach, Swarmhit and every other vendor here.

Other teardowns worth one line each: **Nango** (2026-06-02, also a competitor) correctly notes *"there is no
self-hosting, and the end user authenticates on Unipile's domain, **so credentials live with Unipile**"*.
**Swarmhit's** Unipile review (2026-08-30, also a competitor) surfaces the single most useful API-era G2
complaint found anywhere: *"a 2026 reviewer who praised the live support also reported that **missing
request logs made it hard to diagnose why connected accounts were getting disconnected**"*. And
factchecktool.com carries a lone 2025-04-10 review: *"Great product. One small hinge is **this product needs
to develop the reliability on their webhooks**."* Three independent sources, one theme.

---

## 4. LinkedIn account safety

### 4.1 Proven: the proxy model, and what happens if we bring none

From https://developer.unipile.com/v2.0/docs/proxys and https://developer.unipile.com/docs/connect-accounts,
read 2026-09-17.

- **A proxy is assigned automatically and is mandatory for LinkedIn.** Automatic protection is enabled for
  exactly three providers: **LinkedIn, WhatsApp, Instagram**. Their words: *"You cannot remove the proxy
  entirely if automatic protection is required for the provider."* So the answer to "what happens if we
  bring none" is: nothing bad, we get one, and we cannot opt out.
- **It is fixed per account, not rotating.** Docs: *"Unipile automatically assigns **fixed** proxies to
  accounts."* The dashboard shows it as `Auto [COUNTRY]`.
- **Country selection has a documented precedence order.** Hosted Auth: user's choice (if we allow the
  override), then a country inferred from an IP we supply, then a country we set explicitly, then the
  user's own IP. Default is *"a proxy located in a country near the user's IP"*.
- **The failure mode is explicit.** *"If no country can be determined, Unipile will assign the best available
  proxy at that moment, **which may come from any region**."* And on a custom proxy failure: the account
  switches to Service Interruption and `account.status.errored` fires with `reason: proxy`. Unipile retries
  until the proxy works.
- **Bring-your-own is supported** with the same precedence order, and can be swapped via the Update Account
  endpoint. Automatic proxy settings **cannot** be changed while an account is disconnected or paused.

### 4.2 Proven: rate limiting, on v2 only

https://developer.unipile.com/v2.0/docs/rate-limits, updated 2026-06-24, read 2026-09-17.

*"Unipile enforces its own rate limiting at the Methods API level. Requests that exceed the allowed
threshold are **rejected by Unipile before they are sent to the provider**."* Three levels can apply at
once: per-method, per-sensitive-method (*"e.g. sending messages, invitations"*), and per-account. Rolling
fixed windows. Limits are per account, so one seat hitting a limit does not affect the other. Cached GET
responses do not count. Defaults are Unipile's recommended values and they *"track provider rate limit
changes and update our recommended defaults"*. We can raise them, with the stated trade-off that we then
accept `provider/too_many_requests` responses which carry no reliable retry time.

This is a real, well-designed limiter and it is the single largest gap between v1 and v2. On v1 there is
none: *"We don't enforce any limits on our side, so you'll have the exact same limit as in the LinkedIn UI."*

The corresponding marketing page still sells it as unshipped. `/developer-protection/`, read 2026-09-17,
carries a **"Smart Rate Limiting"** heading tagged **"Coming Soon"** and two FAQ answers that open *"This feature is
coming soon."* The docs and the marketing disagree, in the direction of the marketing being behind.

### 4.3 Proven: LinkedIn's own limits, as Unipile states them

https://developer.unipile.com/docs/provider-limits-and-restrictions (updated 2026-08-28) and
https://developer.unipile.com/v2.0/docs/linkedin-manage-invitations (updated 2026-06-15), read 2026-09-17.

| Action | Paid, active LinkedIn account | Free account |
|---|---|---|
| Connection requests | **80 to 100 per day, ~200 per week** (v1 page); **200 to 250 per week** (v2 page) | ~150/week without a note; only **5 per month with a custom message** |
| Invitation note length | Up to **300 characters** | 200 characters |
| Profile retrieval (a real, visible profile visit) | **~100 per account per day** (recommendation, not enforced on v1) | |
| Search results | 1,000 profiles per query standard, 2,500 on Sales Navigator or Recruiter; recommended daily total the same | |
| Free InMail to open profiles | LinkedIn caps at **~800 per month per account**, and may still require credits | |
| Over-limit signal | LinkedIn returns **422 `cannot_resend_yet`**; on v2, a Unipile `429 api/too_many_requests` with `retry-after` arrives first | |

Their pacing guidance, quoted because it is the most useful paragraph in the file:

> *"To emulate human behavior, it's important to space out all calls rather than chaining them at regular
> intervals. Use random values and distribute them across multiple launches during working hours."*
>
> *"For new or inactive accounts, start with low quantities and increase gradually. Accounts with fewer than
> ~150 connections or recently created accounts may experience delivery issues with invitations... Fake
> accounts are well-detected by LinkedIn, even without automation. We strongly recommend using only real
> accounts."*

And from their outreach-sequence guide (https://developer.unipile.com/docs/how-to-create-outreach-sequence,
updated 2025-08-31): *"It's advisable to distribute the invitations on working days, sending **30 to 50
invitations daily at random intervals**"*, and *"Manage concurrent sequences carefully; if a user initiates
two sequences simultaneously, you should pause the first one or adjust the numbers."* That last sentence is
the same trap `11-linkedin-heyreach.md` already flags for HeyReach, stated by a second vendor.

**Our rate of 40 invites per seat per day sits inside every one of these numbers.**

### 4.4 Proven: the disconnection-cause list, which is the best in this survey

https://developer.unipile.com/docs/account-lifecycle, read 2026-09-17. For LinkedIn specifically, Unipile
lists these causes of a `CREDENTIALS` disconnection:

- The session expires after **one year**.
- The user logs out, changes credentials with token revocation, or activates 2FA.
- *"**Excessive, repetitive, or non-randomized requests to sensitive endpoints (such as fetching profiles or
  list of relations every day at same hour) may trigger automation warnings and result in the account being
  disconnected.**"*
- *"Too many request with reject code (`invalid_attendee`, `insufficient_credit`..) (**you need to handle
  error code and stop/adapt sequence**)"*.
- Cookie auth: the user logging out in their browser; **providing an incorrect `user_agent`, which
  disconnects the user's own browser session too**.
- *"Your proxy is too slow or down for extended period."*

There is no equivalent list anywhere in HeyReach's or Aimfox's documentation. It should be read as an
operational checklist regardless of which vendor we use.

### 4.5 Proven: the account and checkpoint model

Three connection statuses per **product** (`running`, `disconnected`, `errored`), five aggregate statuses
per **account** (adding `partial` and `degraded`), and a separate `is_locked` boolean for Unipile-side API
access. A LinkedIn account is modelled as up to three products (Classic, Sales Navigator, Recruiter) with
independent statuses, which no other vendor here does.
https://developer.unipile.com/v2.0/docs/status-lifecycle, updated 2026-08-18.

Checkpoints on connect: **2FA, OTP, IN_APP_VALIDATION, CAPTCHA, PHONE_REGISTER**, returned with HTTP 202
and an `account_id`. Solve by POST with a code. `IN_APP_VALIDATION` is handled either by a long-polling GET
that resolves when the status flips, or by the account-status webhook. `code: "TRY_ANOTHER_WAY"` forces
LinkedIn to offer a different method, which is the documented escape from an in-app approval nobody can
reach. A resend endpoint exists. The authentication intent lasts **5 minutes**.
https://developer.unipile.com/docs/linkedin, updated 2026-04-28.

This is equal to the checkpoint API we called best-in-class on Swarmhit, and here it belongs to a
six-year-old SOC 2 Type II company rather than a four-month-old one.

### 4.6 The proxy suppliers, named: the best disclosure in this entire survey

**Unipile publishes a complete sub-processor table in its privacy policy, and it names every proxy vendor.**
No other LinkedIn vendor we have researched, including HeyReach, publishes this. Swarmhit's list is "on
request" and its `/subprocessors` page 404s. This single table does more to settle the proxy question than
anything else available without an account.

From https://www.unipile.com/privacy-policy/, **last updated 2026-09-07**, read 2026-09-17:

| Sub-processor | Activity | Country of establishment | Data location | Transfer safeguard |
|---|---|---|---|---|
| **SCALEWAY SAS** | Cloud hosting and infrastructure | France | France (EU) | intra-EEA |
| **OXYLABS UAB** | **Network proxy services** | Lithuania | European Union | intra-EEA |
| **DECODO UAB** (formerly Smartproxy) | **Network proxy services** | Lithuania | European Union | intra-EEA |
| **BRIGHT DATA LTD** | **Network proxy services** | Israel | Israel / EU | EC adequacy decision |
| **WEBSHARE SOFTWARE COMPANY** | **Network proxy services** | United States | **United States** | SCCs Module 3 plus a transfer impact assessment |
| **INFATICA PTE. LTD.** | **Network proxy services** | Singapore | **Singapore / EU** | SCCs Module 3 plus a transfer impact assessment |
| CRISP IM SAS | Customer support platform (V1) | France | France (EU) | intra-EEA |
| INTERCOM R&D UNLIMITED COMPANY | Customer support platform (V2) | Ireland | United States / EU (Dublin) | EU-US DPF, UK Extension, Swiss, and/or SCCs Module 3 |

**What this tells us, and what it still does not.**

- **Five named proxy vendors.** Oxylabs, Decodo, Bright Data and Infatica are all primarily **residential
  proxy networks**; Bright Data is the largest in the world. Webshare sells both datacenter and residential
  pools. So the marketing claim "we use residential proxies" moves from unsupported assertion to
  **strongly corroborated**, which is a genuine upgrade on where we left Swarmhit.
- **It does not say which vendor serves LinkedIn, or which product tier.** Every one of these five sells
  datacenter, ISP/static-residential and rotating-residential products side by side. Naming Bright Data
  tells us nothing about whether our seat gets a static ISP IP or a peer-to-peer residential exit. **The
  ASN and the product tier remain not found, and the IP test in section 7 is still the only way to settle
  it.**
- **It contradicts the security page's headline claim.** `/security-compliance/` says *"No transfers outside
  EU, Full GDPR compliance"* and *"All data is hosted exclusively in France."* The privacy policy, updated
  the same month, names a **United States** sub-processor with US data location and a **Singapore** one,
  both on Standard Contractual Clauses. The mitigation is real and stated: *"Proxy providers only route
  network connections. Message content is encrypted in transit and is not decrypted, accessed or stored by
  the proxy providers"*, and network metadata is *"processed transiently in memory... not retained after
  transmission."* But **the blanket "no transfers outside the EU" on the compliance page is not accurate as
  written**, and if EU-only data residency ever becomes a real requirement for us, this is the sentence to
  check.
- **Operationally it also means the proxy layer is multi-vendor**, which explains the documented fallback
  behaviour: *"If the currently selected proxy has issues, we'll try to find another one from the same
  country. If none is available, Unipile will assign the best available proxy at that moment, which may
  come from any region."*

### 4.7 Still not proven: the IP tier, and the total absence of warm-up

| Claim | Where it appears | Where it does NOT appear |
|---|---|---|
| "We use **residential** proxies" | One FAQ answer on https://www.unipile.com/developer-protection/ (FAQ 04), read 2026-09-17. **Corroborated but not confirmed** by the sub-processor table in 4.6 | **Nowhere in the developer documentation.** Every developer page says only "proxy". **No ASN and no product tier anywhere**, so static-ISP versus rotating-residential is still unknown |
| "Automatic IP **Rotation**" | Same marketing page | Contradicted on the same page (*"We assign **fixed** IP to each account"*) and in the docs (*"assigns **fixed** proxies"*). The docs are the credible version |
| "Identity Masking... 100% anonymous... Providers never know you're using Unipile" | Same marketing page | No technical statement anywhere about browser fingerprints, TLS fingerprints or per-seat device profiles |
| **Warm-up** | **Nowhere.** No warm-up feature, no ramp schedule, no API field, no marketing claim | Their advice is manual: *"start with low quantities and increase gradually"* |
| "99.9% Uptime SLA Guaranteed" | `/developer-protection/` | No SLA document found; see section 5 |

The marketing page's proxy mockup displays illustrative IPs (`142.251.xx.xxx` New York, `51.140.xx.xxx`
London, `89.163.xx.xxx` Frankfurt). Those prefixes belong to Google, Microsoft Azure and a German
datacenter operator respectively. **This is a design mockup, not a statement about real proxy allocation,
and it should not be treated as evidence either way.** It is worth one sentence only because it is the
closest thing to a concrete IP that Unipile publishes.

**The absence of warm-up is the sharper finding.** HeyReach publishes a ramp (week 1 five a day, week 2
ten, weeks 3+ fifteen to twenty) and auto-freezes near 100 invites a week. Swarmhit claims a managed
warm-up. Unipile has nothing, and does not pretend to. On Unipile, the ramp is a table in our own database.

### 4.8 Their stated position on risk

Unipile's own developer documentation, https://developer.unipile.com/v2.0/docs/fundamentals, section
"Building on third-party providers", read 2026-09-17, is the most honest statement of the deal in this
entire survey:

> *"Provider integrations do not all rely on stable, public APIs. Some interfaces are private, undocumented,
> partially documented, or subject to change without notice. In those cases, Unipile may receive no advance
> notice of a change and may not have a dedicated provider support channel for the integration."*
>
> *"As a result, temporary disconnections, service interruptions, failed API Methods, and pauses in
> provider-derived realtime events are **expected failure modes**."*
>
> *"This transfers connector maintenance to Unipile; it **does not make the underlying third-party dependency
> infallible** or eliminate temporary interruptions from the system."*
>
> *"Your application must: listen for `account.status.*` webhooks... **pause workflows that depend on an
> unavailable account or product and resume them when connectivity returns**... prompt the account owner to
> reconnect when authentication is required."*

That last bullet is not a disclaimer. It is a work item, and it is in section 6.

Their ToS position and their public statements about LinkedIn's terms are in section 5.

---

## 5. Operational risk

### 5.1 Support: excellent synchronously, effectively dead asynchronously

| Channel | Evidence | Read |
|---|---|---|
| **Live chat in the dashboard** | Crisp on V1, Intercom on V2, both named in the sub-processor table. Every status-page incident notice routes users to *"the dashboard support chat"*. Consistently the most-praised thing about the vendor in reviews | 2026-09-17 |
| **Email** | `start@unipile.com` | 2026-09-17 |
| **Public Slack community** | A live join link in the site footer | 2026-09-17 |
| **"Call with Founders"** | Listed as included on **every plan**, including the €49 minimum: *"Secure a meeting with our founders to align on technical and product strategy"* | 2026-09-17 |
| Claimed | *"24/7 Global Support with high-performance API"* on three separate marketing pages | 2026-09-17 |
| **Published SLA** | **None.** Terms of Use §8: *"**SLA commitments and warranties are not included in our standard offering.** However, with a custom pricing plan and a dedicated agreement, Unipile can provide SLA guarantees."* The "99.9% Uptime SLA Guaranteed" on `/developer-protection/` is a marketing claim with no contract behind it | 2026-09-17 |

**The hard number on asynchronous support, and it is bad.** `github.com/unipile/unipile-node-sdk`, read
2026-09-17: **6 open issues, all from external developers, and 5 of the 6 have never received any reply.**

| Issue | Opened | Age | Maintainer reply |
|---|---|---|---|
| #18 `users.getProfile` serialises `linkedin_sections` incorrectly | 2025-11-09 | 10 months | **none** |
| #17 `TypeSystemDuplicateTypeKind` on `EncodedQueryCursor` | 2025-09-15 | 12 months | **none** |
| #16 `UnsuccessfulRequestError` does not expose `body.{status,type}` | 2025-07-08 | 14 months | **none** |
| #15 `connectLinkedinWithCookie` does not expose the `ip` field | 2025-06-02 | 15 months | **none** |
| #14 Send and receive messages as a LinkedIn page | 2025-01-13 | 20 months | **none** |
| #13 Expose types on the root SDK declaration | 2024-11-05 | 22 months | only a user asking *"Any updates?"*, never answered |

**The last maintainer response on any issue in that repository was 2024-11-05**, roughly 22 months ago.
Responsiveness used to be good (fixes shipped on issues #3 and #4 in 2024) and dropped off sharply. Also
open and untouched: six pull requests, including **`#25 fix: address SAST security vulnerabilities`, opened
by a Unipile employee on 2026-08-03 and still open with zero comments six weeks later**, plus five
Dependabot PRs sitting since 2026-05-12.

**And a correction to section 2.5.** The "50 open issues" on `unipile/unipile-python` are not issues. They
are **47 auto-generated `unipile[bot]` "regenerate python sdk" pull requests piling up unmerged since
2026-05-12**, up to api 2.48.0 on 2026-09-15, while the parallel `unipile/unipile-node` repo has every
equivalent bot PR closed or merged. Zero human issues, zero stars. **Read that as: the Python SDK repo is
being generated and abandoned in favour of the Node one.** If we went ahead, we would write raw HTTP, and
that is now a recommendation rather than a preference.

**The honest summary:** the live chat is real and good, the founder call is a genuine small-customer perk,
and **there is no functioning asynchronous or public support channel at all**. Twenty-two months of silent
GitHub issues, a sixteen-month-unanswered Reddit thread, and a paying customer on the record with *"the
support is very very slow"*. If we build on this, the dashboard chat is the only channel, and nothing
stands behind it contractually.

### 5.2 The legal position, and what it transfers to us

Terms of Use at **https://www.unipile.com/terms-of-use/** (note: not `/terms-of-service/`). No visible
last-updated date in the body; the embedded schema.org metadata gives `datePublished` **2021-02-01** and
`dateModified` **2026-02-25**. Read 2026-09-17.

- **They reverse-engineer LinkedIn and say so.** Pricing FAQ: *"For Email and Calendar... Unipile uses
  official APIs. For Telegram, we also rely on its official API. **For LinkedIn, WhatsApp and Instagram,
  Unipile operates through reverse engineering.** Unipile acts as an independent technical intermediary."*
  LinkedIn API FAQ: *"**No. Unipile is not affiliated with, endorsed by, or sponsored by LinkedIn.**"*
- **§6 makes a LinkedIn ToS violation a breach of *their* contract.** Prohibited: *"**Using Unipile's
  services in a way that violates third-party Terms of Service, especially those of connected messaging,
  email, or social platforms**"*, and separately *"Reverse-engineering, decompiling, disassembling"* Unipile
  itself. Unipile reverse-engineers LinkedIn, forbids us from reverse-engineering Unipile, and makes
  violating LinkedIn's terms our breach of their agreement.
- **§8 is as-is with no warranty and pushes provider change onto us.** *"These providers may modify their
  systems, impose new restrictions, or introduce technical changes without prior notice... **Unipile cannot
  be held liable for any direct or indirect consequences arising from such discrepancies. It is the sole
  responsibility of the software editor or API integrator to implement appropriate safeguards**, including
  implementing fail-safes to prevent automated cascading actions triggered by potentially incorrect data."*
- **§5 has a non-payment clause worth knowing.** *"If full payment is not received within **15 days**...
  Unipile reserves the right to **suspend all services**... and **delete all related data, including
  connected accounts, historical logs, and stored information, without prior notice.** If payment remains
  outstanding after 30 days, Unipile will **permanently delete all data**."* At €49 a month that is unlikely
  to bite, but it is a sharper clause than anything in HeyReach's or Swarmhit's terms.
- **The marketing contradicts the legal pages, again.** `/how-linkedin-api-pricing-works/` carries a
  comparison row reading *"Compliance: LinkedIn API Classic requires LinkedIn approval / **Unipile API: no
  LinkedIn restrictions**"* under the heading *"**Bypass LinkedIn API Limitations**"*, while the LinkedIn
  API FAQ says *"**customers are responsible for configuring their use of the service in a way that is
  appropriate for their use case and aligned with applicable third-party terms.**"* Both true statements
  about who carries the risk cannot be right.

Compare Swarmhit, whose blog states plainly that *"LinkedIn's user agreement prohibits automation... This
applies to every tool in the category, including ours."* Unipile's **developer documentation** is at least
that honest (section 4.8). Its **marketing pages** are not. Weigh the docs, not the landing pages.

### 5.3 Compliance artefacts: what is public and what is gated

| Artefact | Status |
|---|---|
| **Sub-processor list** | **Public, no gate, and it names the proxy vendors.** The only one in this field. See 4.6 |
| **Status page with real incident write-ups** | **Public.** See 2.4 |
| **DPA** | **Gated.** *"DPA available upon request"*, via a form |
| **SOC 2 Type II report** | **Gated.** Certification asserted; the pricing FAQ gives a date, *"The SOC 2 certification audit is completed, with **official compliance confirmation effective October 19, 2025**"*. **No attestation letter, no auditor name and no report period is public anywhere** |
| **Security whitepaper, pentest summary** | **Gated.** Pentests *"performed annually by independent third-party security firms"*, **firm unnamed, no date** |
| **Public trust centre** | **Not found.** No Vanta, Drata or SafeBase portal. `trust.unipile.com` does not resolve. `security.unipile.com` returns 200 but serves an empty SPA shell for an unrelated product called "Bastion, Cybersecurity", with `/trust` and `/documents` both 404 |
| **CASA Tier II** | Asserted on the security page, no certificate published |

**Three self-contradictions sit inside the compliance and legal pages themselves**, and they are the reason
row 8 scores 4 and not 5.

1. `/security-compliance/` says *"no data transfers outside the European Union"*; the privacy policy of
   2026-09-07 names a United States and a Singapore sub-processor on Standard Contractual Clauses (4.6).
2. `/security-compliance/` says hosting is *"exclusively on Scaleway datacenters in France"*; the legal
   notice lists hosting as **"O2SWITCH / OVH / SCALEWAY"**. Almost certainly the WordPress marketing site
   versus the platform, but the two pages do not say so.
3. The privacy policy contradicts itself within one section: *"Unipile does not store or access any end-user
   data managed by client systems"*, two sentences before *"**Unipile stores the content of messages and
   account settings for connected accounts on its system.**"* Terms of Use §7 agrees with the second
   version: *"we may access and store data such as **message history, contacts, message exchange metadata,
   token, account meta data**."*

None of these three is disqualifying. All three are the kind of drift you get when marketing pages and legal
pages are maintained by different people at a fourteen-person company. It is worth knowing which document
to believe: **the developer docs and the privacy policy are accurate; the marketing pages are not.**

### 5.4 Pricing

https://www.unipile.com/pricing-api/, read 2026-09-17.

| Linked accounts | Price |
|---|---|
| Up to 10 | **€49.00 / month total** ($55.00) |
| 11 to 50 | €5.00 / account / month ($5.50) |
| 51 to 200 | €4.00 / account / month ($5.00) |
| 201 to 1,000 | €4.00 / account / month ($4.50) |
| 1,001 to 5,000 | €3.50 / account / month |
| 5,000+ | €3.00 / account / month |

- **One linked account = one linked identity.** One LinkedIn profile is 1. One email address is 1. Gmail or
  Outlook counts email plus calendar as a single billed account.
- **Unlimited API calls and unlimited requests on every tier.** No per-message, per-call or per-seat fee.
- **Post-paid**, invoiced at the end of each 30-day period, billed on the **peak number of simultaneously
  linked accounts** in that period.
- **7-day free trial, up to 10 accounts, no credit card.**
- Every tier includes full API access, live chat support, and a **"Call with Founders"**.

**Our numbers: 2 seats = €49/mo. 5 seats = €49/mo. 10 seats = €49/mo. 11 seats = €55/mo.**

Against HeyReach at $158/mo for 2 seats and $590/mo for 10 (`linkedin-outreach-alternatives-2026-09-17.md`),
Unipile at ten seats is **roughly a tenth of the price**. At two seats it saves about $100 a month. At ten
seats it saves about **$535 a month, or $6,400 a year**.

Put that against the build. A 20-day build at any sane internal rate does not pay back at two seats. At ten
seats it pays back inside a year, and keeps paying. **The economic case for Unipile is a function of seat
count, and it only turns on somewhere north of five seats.**

**Pricing stability is excellent, and it is one of the strongest facts in this file.** Traced through
Wayback snapshots of `/pricing-api/`, read 2026-09-17:

| Snapshot | Model | Entry price |
|---|---|---|
| 2023-09-24 | Sandbox free plus pay-as-you-go | from **$4** per account/month |
| 2024-03-01 | same shape | from **$5** per account/month |
| 2024-11-11 | **the current tiered ladder introduced** | **€49** base (up to 10), then €5.00 / €4.50 / €4.00 / €3.50 / €3.00 |
| 2025-04-27, 2025-11-10, 2026-02-08, 2026-06-08 | identical | identical |
| **2026-09-09 and today** | identical except **51 to 200 cut from €4.50 to €4.00** | €49 base |

One increase in late 2023 before the API business matured, then **22 months unchanged from November 2024 to
today**, and the only movement in that window is a **price cut**. Swarmhit has one price list and four
months of history. HeyReach's own customers complain about seat-count billing friction. This is the best
pricing record of the three.

**Three live inconsistencies on the pricing pages**, worth knowing only if we ever have to argue a bill:
the `/pricing-api/` tier table says 51 to 200 costs €4.00 while the worked example lower on the same page
still computes at €4.50; the homepage FAQ still publishes the old €4.50 ladder; and the endpoint count is
"500+" on the homepage and "~150 unified endpoints" on `/developper-rest-api/`.

**One billing mechanic to flag.** Billing is on the **peak number of simultaneously linked accounts** in
each 30-day period, and *"all accounts appear on your dashboard home regardless of their current status"*.
A disconnected-but-not-deleted account still counts toward peak. At our scale that is noise (we sit inside
the €49 floor either way) but it is the kind of thing that bites an agency.

### 5.5 Vendor exit and lock-in

Cheap, with one caveat.

- **What Unipile holds that we would lose:** nothing we would not already have. There is no campaign, no
  sequence and no lead in Unipile, because there is no campaign, sequence or lead **object** in Unipile. All
  of that would live in our own database from day one. That is the flip side of the build cost: the state
  model is ours, so exit is free.
- **What we would have to re-fetch:** message history, which is readable via chats and messages endpoints,
  and relation lists.
- **The real exit cost is the same as every other switch: IP.** Moving Luka's and Mahan's accounts changes
  the login IP LinkedIn sees on both seats at the moment sending starts. Paid once per move. It is the
  reason not to move twice, and the reason a Unipile trial must run on a throwaway account.
- **The build itself is the lock-in.** Fifteen to twenty days of sequencer code is an asset if we ever move
  to a third vendor (the sequencer stays, only the send calls change) and a liability if we decide in six
  months that we did not want to own a sequencer after all.

---

## 6. The build we would own on top of Unipile

This is the section that decides the question, so it is costed line by line rather than estimated in one
number.

### 6.1 What HeyReach gives us today that Unipile does not

Reading `tools/ingest/provider.py`'s `SendingProvider` Protocol against the Unipile API surface:

| Protocol method | HeyReach | Unipile | Who owns it after a switch |
|---|---|---|---|
| `campaign` / `campaigns` | Vendor object | **No campaign object exists** | Us |
| `create_campaign` | `POST /campaign/Create` | none | Us |
| `rename_campaign` / `update_campaign` | vendor | none | Us |
| `activate` | `StartCampaign` | none | Us |
| `set_sequence` | `UpdateSequence`, a real sequence tree | **none** | Us |
| `accounts` | `li_account/GetAll` | `GET accounts`, with product-level status | **Unipile** |
| `assign_accounts` | vendor sender pool | none | Us |
| `add_lead` | `AddLeadsToCampaignV2` | **none** | Us |
| `campaigns_holding` | vendor | none | Us |
| `pause_lead` / `unsubscribe_lead` | vendor | none | Us |
| `analytics` | vendor | none | Us |
| `lead_cap` | vendor plan cap | n/a | Us |
| `verify_webhook` | **no signature at all** | **HMAC-SHA256 on v2** | Unipile (an upgrade) |
| `normalise_event` | 12 events | `message.new`, `relation.new`, `account.status.*` | Shared |

Eleven of fourteen Protocol methods become our own code backed by our own store. That is the honest shape
of this switch. The adapter is not the work; **the campaign engine behind the adapter is the work**.

### 6.2 The work packages, costed

Assumptions: one engineer; our existing `tools/ingest` conventions (frozen dataclasses, our own status
vocabulary, after-semantics on delays, a smoke ledger, a real test file); Python, raw HTTP, no SDK; our
existing Vercel-proxy-to-Lambda webhook path reused; Attio as the CRM mirror, as today.

| # | Package | What it is | Days |
|---|---|---|---|
| 1 | **Campaign and sequence store** | Persist the eight campaigns, their sequence trees, variants, fallbacks and per-campaign schedule in our own store. `campaign_reconcile.py` writes to it instead of to HeyReach. The `Campaign` / `Step` / `Variant` shapes already exist in `provider.py`, so this is persistence and validation, not design | **2** |
| 2 | **Enrollment state machine** | Per person per campaign: queued → invite_sent → accepted → msg1 → msg2 → msg3 → completed, plus replied, stopped, failed and the 7-day accept-check branch. Durable, resumable, idempotent transitions | **2.5** |
| 3 | **Pacer and scheduler** | The piece that does not exist anywhere in our stack today. Per-seat daily quota, working-hours window in the seat's timezone, weekdays only, randomised 8 to 15 minute gaps, ±20% daily variance, a **second budget for profile fetches**, and slot generation stored in the database. `daily-loop.js` is a batch operator, not a minute-level worker, so this needs a real scheduled runner | **3** |
| 4 | **Accept detection and reconciliation** | `relation.new` webhook, plus `message.new` inference for the four note-carrying campaigns, plus a randomised few-times-a-day diff of `relation-requests?type=sent` against our own sent record for the four no-note campaigns. Must tolerate the 8-hour lag | **1.5** |
| 5 | **Send layer: retry, idempotency, error taxonomy** | An outbox with a unique key per (campaign, person, step) giving at-most-once sending, since **Unipile documents no idempotency key**. Handle the two-family 429 taxonomy, `retry-after`, `provider/unprocessable_entity`, `provider/insufficient_permissions`, and the rule from their docs that repeated reject codes get an account disconnected | **1.5** |
| 6 | **Webhook ingress hardening** | HMAC `unipile-signature` verification over the raw body with a timestamp-age check, dedupe on `event.id`, and an **ack inside 5 seconds** with all real work deferred, because there are only two retries at 2s and 12s. Plus the polling reconciler that exists precisely because those retries are weak | **1** |
| 7 | **Inbox for two senders** | Unipile has no UI. Minimum viable is a thread list and a reply box in `tools/web-uploader` hitting chats and messages endpoints, with unread state. Anything nicer costs more | **2.5** |
| 8 | **Attio state model** | Mostly exists in `events.py`. New work: synthesising an `invite_sent` activity ourselves (no webhook tells us, we know because we sent it), mapping `relation.new` to accepted, per-step message-sent rows, and keeping `linkedin_activities` correct | **1** |
| 9 | **Seat health, reconnect and alerting** | Consume `account.status.*` and `account.locked`, pause every enrollment on a disconnected seat and resume on reconnect (their docs require exactly this), generate a hosted reconnect link, alert to Slack | **1** |
| 10 | **`UnipileProvider` adapter** | A facade over packages 1 to 9 that satisfies the `SendingProvider` Protocol, so `dispatch.py`, `preflight.py`, `cutover.py` and `sweep_completed.py` do not change shape | **1.5** |
| 11 | **Tests and smoke** | Our standard. `test_heyreach.py` is 2,130 lines and 68 tests for an adapter that owned far less logic. A sequencer needs more, not less | **2.5** |
| | **Total, parity with today** | | **20 days** |

**A stripped-down first version**, which is what we would actually build: drop the inbox UI (package 7,
replies answered in the LinkedIn app, threads mirrored to Attio for the record), drop InMail, run one lane
rather than eight, and accept polling-only accept detection. That is **packages 1, 2, 3, 4 (reduced), 5, 6,
8, 10 and a lighter 11**, about **11 days**.

**Call it 15 to 22 engineering days for parity, 8 to 11 for a credible MVP.**

**And then the tax.** LinkedIn broke Unipile's Classic Search for eight days in August. Unipile fixed it,
which is the point of paying them. But everything above the send call, pacing, accept detection, state,
retries, is ours forever, and the failure modes Unipile documents (disconnections, checkpoint loops, proxy
failures, provider 429s) become our on-call. Budget **one to two days a month** of ongoing ownership. The
HeyReach adapter costs us close to zero, because HeyReach's support team owns those failures.

### 6.3 The comparison that actually matters

| | HeyReach today | Unipile |
|---|---|---|
| Engineering to get here | **1 day** (adapter), already spent | **15 to 22 days** |
| Monthly cost, 2 seats | $158 | €49 |
| Monthly cost, 10 seats | $590 | €49 |
| Who owns pacing, sequences, accept detection, retries, inbox | HeyReach | **Us** |
| Who owns the vendor relationship when a seat gets restricted | HeyReach support | **Us** |
| Webhook signature | none | **HMAC-SHA256** (v2) |
| Webhook delivery guarantee | untested | **2 retries in 14 seconds** |
| SOC 2 | no | **Type II** |
| Data residency | AWS, unspecified region | **France only, Scaleway** |
| Break-even on the build | n/a | **~5 to 6 seats and rising** |

---

## 7. First 48 hours, if we test it

Purpose: settle the unknowns public sources cannot. Cost: €0 on the 7-day free trial (no card required),
plus roughly one engineering day. This is a **read-only feasibility test**, not the build.

**Two hard rules, no exceptions.**
1. **Neither Luka's nor Mahan's LinkedIn account touches Unipile during this test.** A throwaway account we
   are willing to lose. The whole point is to learn whether the IP is safe before a real seat sees it.
2. **No message reaches a real prospect.** Seed with our own profiles only.

| # | Step | What to do | PASS | FAIL |
|---|---|---|---|---|
| 1 | Pick the API version | Sign up and record **which version a new account lands on**, v1 or v2, and whether a v2 account is still labelled beta | We can start on v2 | New accounts still default to v1, in which case the signature and the limiter are both unavailable and the file closes until v2 ships |
| 2 | Connect a seat | Hosted Auth only. Connect the **throwaway** account. Time the whole flow | We never type a LinkedIn password or a TOTP seed into Unipile | Hosted Auth demands credentials |
| 3 | **The IP test (the decisive one)** | On the throwaway account open LinkedIn Settings, Sign in and security, **"Where you're signed in"**. Record the IP and location of the Unipile session. Look it up (ipinfo.io and IPQualityScore). Repeat on day 2. **Run the identical check on our live HeyReach seat the same hour** | ASN is residential or ISP, country matches, **identical IP on day 1 and day 2**, low fraud score, and at least as good as the HeyReach reading | Datacenter ASN, IP changes between days, IP shared, or materially worse than HeyReach. **This is a veto** |
| 4 | Rate limiter reality | Read the **Rate Limits** tab in the dashboard and dump the actual default values and windows per LinkedIn method. The docs never publish the numbers | Concrete per-method defaults we can build a pacer against, and `x-ratelimit-*` headers present on a live response | Empty, or headers absent, in which case v2's limiter is aspirational and we pace blind |
| 5 | **Accept-lag measurement** | Send an invitation **without a note** from the throwaway account to a second account we control. Accept it at a recorded time. Measure the wall-clock delay until `relation.new` arrives. Repeat three times at different hours | Median lag well under the documented 8 hours, and consistent | Lag at or beyond 8 hours, or no `relation.new` at all on v2, which would make the four no-note campaigns polling-only |
| 6 | Note-invite real-time path | Send an invitation **with a 280-character note**, accept it, and measure the delay until `message.new` | Seconds, as documented | Minutes or worse, which collapses the advantage of the note variants |
| 7 | Webhook signature | Register an endpoint pointed at the existing Vercel proxy. Verify the HMAC in our own Python with a constant-time compare over the **raw** body | Verifies first try, and the timestamp-age check works | Mismatch, or the header is absent on v2 |
| 8 | **Webhook retry reality** | Return 500 for 60 seconds, then recover. Record exactly how many attempts arrive and when | Retries match the published 2s and 12s ladder, and we can see the failures in the dashboard log | More than 3 total attempts (good news, the docs undersell) or fewer (worse than documented). Either way we learn the real number our reconciler must cover |
| 9 | The two-call invite | Fetch a profile by public identifier, confirm the `ACoAAA...` provider id round-trips into a relation request, and confirm the profile fetch shows up as a **profile view** on the target account | Both work; profile-view side effect confirmed | The conversion fails for any URL shape our finder produces |
| 10 | Duplicate send | Send the same relation request twice with no idempotency key | The second returns a documented conflict, not a second invitation | Two invitations land, confirming we must own dedupe entirely |
| 11 | Seat disconnect drill | Log the throwaway account out of LinkedIn in a browser, then confirm `account.status.disconnected` fires and that a hosted reconnect link restores it without a new `account_id` | Event fires within minutes; reconnect preserves the id | Silent failure, or a new account id, which would break every foreign key in our store |
| 12 | Support | Ask three specific questions in the dashboard chat: (a) are the automatic LinkedIn proxies residential or datacenter, and who supplies them; (b) when will V2 leave beta, given the page still says summer 2026; (c) can you send the subprocessor list and the SOC 2 report. Take the "Call with Founders" if offered | Substantive answers to at least two inside 24 hours | Deflection or silence. Question (a) is the tell |
| 13 | Export | Pull chats, messages, relations and invitations for the throwaway account and rebuild the conversation state offline from the JSON alone | Complete | Anything only visible in the dashboard |
| 14 | Cancel | Cancel inside the 7-day trial and screenshot the confirmation | Self-serve, no charge | Requires emailing support, or a charge lands |

**Decision rule after 48 hours.** Step 3 is a veto. Step 5 sets the design: a median accept lag under an
hour makes the no-note campaigns viable on webhooks alone and cuts package 4 roughly in half; anything near
8 hours means the polling reconciler is mandatory. Pass step 3 plus eleven of the remaining thirteen and
Unipile becomes a genuine option **for the moment we are at five or more seats, or the moment HeyReach
becomes untenable**. It does not become today's move regardless, because nothing in the test shortens the
build.

---

## (c) Open questions

1. **Which proxy vendor and which product tier does a LinkedIn seat actually get?** The sub-processor table
   names five suppliers (Oxylabs, Decodo, Bright Data, Webshare, Infatica) and says nothing about which one
   serves LinkedIn, or whether the pool is datacenter, static-ISP or rotating-residential. All five sell all
   three. **Settled only by test step 3.** This is the biggest remaining unknown in the file.
2. **When does V2 leave beta?** Their own page says summer 2026, and summer 2026 has ended. Every feature
   that makes Unipile safe for us is v2-only.
3. **Is `relation.new` on v2 still polled, and on what interval?** The 8-hour figure is stated only on the
   v1 page. The v2 guide omits the webhook method entirely while the v2 event catalogue still lists the
   event. Unresolvable from public sources.
4. **What are the actual default rate-limit values per LinkedIn method?** The docs describe the mechanism in
   detail and publish no numbers, pointing instead to a dashboard we cannot see.
5. **Are the v2 webhook retries really only 2 attempts at 2s and 12s?** If so, Unipile's delivery guarantee
   is the weakest of any vendor surveyed, and a polling reconciler is not optional.
6. **Why is there no idempotency key?** A send API with no idempotency primitive is unusual for a vendor
   otherwise this careful.
7. **How large is the team in 2026?** Five to seven at the March 2023 raise, with a stated plan to hire ten
   to twelve. No current headcount found.
8. **Was there ever a second funding round, and what is the revenue picture?** Nothing after 2023-03-07.
   For a company we would build twenty days of infrastructure against, that is the material commercial gap.
9. **Why has nobody at Unipile answered a GitHub issue since 2024-11-05?** Five of six open issues on the
   Node SDK have never received a reply, and a Unipile employee's own security-fix PR has sat open with zero
   comments since 2026-08-03. Either engineering has moved entirely off GitHub, or the team is stretched.
   Both readings matter to anyone depending on them.
10. **What does the SOC 2 Type II report actually scope, and who audited it?** Compliance is stated as
    effective **2025-10-19**, but the auditor's name, the report period and the attestation letter are
    **not found** in any public source, and there is no trust portal.
11. **Does the "Call with Founders" survive at our size?** It is listed as included on every plan, including
    the €49 minimum. That is either a genuine differentiator for a small customer or a sales-call offer.
12. **Are Lemlist and Reply.io really Unipile customers?** Both appear on the logo wall. Neither confirms it
    anywhere first-party. If true, two established sequencers we already evaluated run their LinkedIn layer
    on this vendor, which would be the strongest third-party validation available.
13. **Would we actually want to own a sequencer?** The honest question underneath all of this. Section 6
    prices it; only Luka can decide whether owning the LinkedIn execution layer is a thing Nairon wants to
    be in the business of at two seats.
