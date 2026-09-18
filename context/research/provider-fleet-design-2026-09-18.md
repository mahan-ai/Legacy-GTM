# Provider fleet design: Google Workspace vs Microsoft 365 as cold-outbound senders (2026-09-18)

Extends `email-deliverability-playbook-2026-09-17.md` with the **provider-specific** half it left
out. The playbook answers "what makes mail land"; this answers "how many mailboxes, on which
platform, per domain, at what rate, and how to split the next $250". Sizing it revises:
`../process/13-email-capacity-ramp.md`.

**Method.** Public sources only, fetched via Exa on 2026-09-18. Provider documentation is quoted
where it exists. Where only vendors publish a number, the vendor is named and the number is
labelled a vendor claim, because vendors sell the answer. Where nobody publishes anything, this
says **no evidence found**.

**Confidence.** high = provider-published, or two independent non-vendor sources. medium = one
credible source, or consistent vendor consensus with a plausible mechanism. low = single vendor
claim, user-contributed content, or inference.

---

## Summary and recommendation

1. **Google reputation is domain-scoped; Microsoft's sending-side enforcement is tenant-scoped.** Google publishes per-domain SPF/DKIM quotas and keys Postmaster domain reputation to the DKIM/SPF domain. Microsoft publishes per-user and per-organization thresholds plus a tenant-wide external-recipient limit. Blast radius differs; fleet shape should too.
2. **InboxKit caps both platforms at 5 mailboxes per domain and forbids mixing platforms on a domain.** "More inboxes per domain for Outlook" is not purchasable on its M365 SKU. Single-platform domains are forced, not chosen.
3. **The CEO's instinct is half-right.** Lower per-inbox rate on Microsoft is well-supported. Higher density is real at other vendors (25-100/domain) and at InboxKit's *Azure* SKU (100/domain), but not its M365 SKU.
4. **Provider affinity is real and consistently measured — but only by vendors.** Four independent vendor datasets show same-platform sends landing 5-18 points better. No provider documents it.
5. **The pilot's failing cell (Microsoft → Gmail) is the cell ESP matching is meant to avoid** — but Smartlead's ESP matching is a *preference*: its own doc says surplus non-matching mailboxes get used anyway.
6. **Microsoft's 2,000/day per-mailbox external recipient limit was cancelled** on 2026-01-06. The playbook and ramp doc both still cite it as live.
7. **Microsoft needs a longer warm-up than Google, not the same 14 days.** Vendor consensus: Google 14-16, Microsoft 17-21. Recommend Google 14, Microsoft 21.
8. **Recommended design:** 5 mailboxes/domain both platforms; Google 10 sends/mailbox/day (50/domain), Microsoft 5 (25/domain); warm-up 14 days Google, 21 Microsoft; every domain single-platform.
9. **Recommended batch 1 (~$229 of $250): 6 Google domains (30 mailboxes) + 3 Microsoft domains (15).** Day-15 sends/day 150 (Google only — Microsoft still warming); day-29 steady 375/day. A 50/50 split at identical cost gives 350/day and 5 more hand-OAuth logins.
10. **Our Microsoft tenant is in South India, contradicting the US-IP provisioning InboxKit sells.** It is the most plausible single cause of the pilot spam result, and it is the vendor's to fix. Raise before batch 2.

---

## 1. Google Workspace as a cold-outbound sender in 2026

### 1.1 Mailboxes per domain, and why reputation is domain-based

**Google publishes that sending quotas are domain-scoped and IP quotas are shared:** *"DKIM and
SPF quotas are specific to your domain. If you hit that limit, other domains that send from the
same IP may not be affected. The IP address quota is shared for all senders that use that IP
address."* (source: https://support.google.com/a/answer/81126, undated) — **high**

**Postmaster keys domain reputation to the authenticating domain:** *"The Domain Reputation
dashboard only displays messages sent from the exact domain used for DKIM and SPF
authentication."* (source: https://support.google.com/mail/answer/14668346, undated) — **high**

**Consequence.** We sit on Google's shared outbound IPs, so IP reputation is neither ours to move
nor ours to damage in isolation. The only reputation surface we own is the sending domain, which
makes mailboxes-per-domain a reputation-concentration decision, not a technical limit.

**InboxKit's hard cap is 5:** *"Maximum 5 mailboxes per domain for GOOGLE and MICROSOFT. Maximum
100 per domain for AZURE."* (source: https://docs.inboxkit.com/buy-mailboxes-18118371e0,
undated) — **high**. Its *recommendation* contradicts itself across three pages: *"1–5 mailboxes
per domain"* (https://help.inboxkit.com/en/articles/37-your-top-questions-answered, undated);
*"2-3 is the safe maximum"* (https://www.inboxkit.com/learn/email-infrastructure-setup-guide,
undated); *"3-5 mailboxes per domain (never more than 5)"*
(https://www.inboxkit.com/learn/agency-workflows-guide, undated) — **medium**

**The number that reconciles the vendors is the domain-day total, not the mailbox count.** Every
vendor's implied figure lands between 40 and 120/domain/day: InboxKit *"Each domain handles ~50
emails/day safely"* (setup guide, undated); ScaledMail 2 × 20 = 40; Infraforge 3 × 30 = 90;
MailDeck *"Sends/day/domain | ~100"*. **5 mailboxes × 10 sends = 50/domain/day is at or below
all of them.** — **medium**

### 1.2 Campaign sends per mailbox per day, warm-up, and what vendors publish

**No Google document contains a cold-email volume or warm-up recommendation.** The sending-limits
page and sender guidelines were read in full on 2026-09-18; neither uses "cold email", "warm-up"
or "outreach". Every number below is vendor-published.
(sources: https://support.google.com/a/answer/166852 and https://support.google.com/mail/answer/81126,
undated) — **high** (as a statement about absence)

| Vendor | Google mailboxes/domain | Google sends/mailbox/day | Google warm-up | Source (all undated unless dated) |
|---|---|---|---|---|
| InboxKit | cap 5; rec. 1-5 / 2-3 / 3-5 | 30-40 sweet spot, 40 safe max; 20-30 start | 14-16 days | docs.inboxkit.com/buy-mailboxes-18118371e0; inboxkit.com/learn/* |
| MailDeck (833.9K inboxes) | 5 | 18-22 | 15-25 days | maildeck.co/blog/microsoft-365-vs-google-workspace-cold-email |
| ScaledMail | 2 | 15-25 | 21-30 days | scaledmail.com/blogs/google-workspace-vs-microsoft-365, 2026-07-13 |
| Maildoso | ~5 (6 domains / 30 boxes) | **15** — *"many mailboxes, low volume each"* | none built in | maildoso.ai/blog/alternatives/mailforge, 2026-07-13 |
| Infraforge | 2-3 | ≤30 (warm-up ≤20/day) | ramp | help.salesforge.ai/en/articles/10333587 |
| Mailforge (SMTP) | start 1-2, add gradually | 30-70; 200-300 after 4-6 wks | 4-6 weeks | mailforge.ai/blog/high-volume-email-multi-workspace-setup-guide |
| Zapmail | 1 domain per workspace | ~15-25 (per Maildoso) | none built in | maildoso.ai/blog/alternatives/mailforge, 2026-07-13 |
| Superwave | not published | ≤5,000/day per domain | not published | realgoodgtm.com/best-cold-email-infrastructure-tools, 2026-06-22 |
| LiteMail | 1 domain per workspace | ~25 implied | pre-warmed option | litemail.ai |
| Smartlead | n/a | Gmail 50, *"Google's recommended limit"*; 50-75 warmed | 14-day floor | api.smartlead.ai/core/email-accounts; /guides/campaign-setup |

**Smartlead's "Google's recommended limit" of 50 is not Google's** — Google publishes no such
figure (§1.2 opening). Treat the attribution as marketing. — **high**

**Hypertide, Premium Inboxes and Mission Inbox publish no per-domain or per-mailbox numbers that
Exa could retrieve — no evidence found.** Hypertide is listed at ~$3/mailbox/month with a
ten-slot minimum; Premium Inboxes as a real Google/Microsoft reseller including warm-up
(source: https://www.realgoodgtm.com/best-cold-email-infrastructure-tools, 2026-06-22) — **low**

**Our 10/mailbox/day is below every figure in the table.** Correct side to be on for a first
fleet; unchanged from the current plan. **14 days is defensible as the Google warm-up floor** and
matches Smartlead's own gate (*"Only link accounts that have been warmed up for at least 14
days"*, https://api.smartlead.ai/guides/campaign-setup, undated) — **high**

### 1.3 Google's bulk-sender thresholds

- **5,000/day, per primary domain, personal Gmail only:** *"A bulk sender is any email sender that
  sends close to 5,000 messages or more to personal Gmail accounts within a 24-hour period.
  Messages sent from the same primary domain count toward the 5,000 limit."*
  (source: https://support.google.com/mail/answer/14229414, undated) — **high**
- **Spam rate:** *"Keep spam rates reported in Postmaster Tools below 0.10% and avoid ever
  reaching a spam rate of 0.30% or higher."*
  (source: https://support.google.com/mail/answer/81126, undated) — **high**
- **0.30% has teeth beyond filtering:** *"Beginning June 2024, bulk senders with a user-reported
  spam rate greater than 0.3% will be ineligible for mitigation"*, restored only *"when their
  spam rates remain below 0.3% for 7 consecutive days."*
  (source: https://support.google.com/mail/answer/14229414, undated) — **high**
- **Does not apply to our main audience:** the guidelines cover personal Gmail, not Workspace
  recipients (same source) — **high**

At 50 sends/domain/day we are at **1% of the bulk threshold**, so the bulk regime is a planning
ceiling, not an operating constraint. Unchanged from the playbook.

### 1.4 New-account and trial sending limits

(source for all: https://support.google.com/a/answer/166852, undated) — **high**

| Limit | Paid Workspace | Trial |
|---|---|---|
| Messages/day per user | 2,000 (1,500 mail merge) | **500** |
| Total recipients/day | 10,000 | lower |
| **External recipients/day** | **3,000** | lower |
| Unique recipients/day | 3,000 total, 2,000 external | **500 external** |
| Recipients/message via SMTP (POP/IMAP) | **100** | 100 |

**The trial trap:** *"your account sending limits automatically increase when your domain has
cumulatively paid at least $100 USD... It can take up to 75 days after meeting this payment
threshold for account sending limits to increase."* — **high**

**"New paid account" ramp figures are vendor-invented.** InboxKit publishes *"New account limit |
500/day first 2-4 weeks"* and, elsewhere, *"New account (first 24h) | 150-500 emails"* under a
column header reading **"Observed"** — self-labelled as undocumented
(sources: https://www.inboxkit.com/learn/email-sending-limits-google-microsoft and
/learn/email-sending-volume-limits-guide, undated) — **low**. Google documents a reduced limit
only for *trials*. **Action: confirm with InboxKit that our mailboxes are paid subscriptions past
the $100/75-day threshold.**

### 1.5 What triggers Workspace suspension for outbound

All Google-published, all **high**:

| Trigger | Consequence | Source |
|---|---|---|
| Exceed a sending limit | *"users can't send new messages for up to 24 hours... After the suspension period, sending limits are reset"* | support.google.com/a/answer/166852 |
| Send spam (user) | *"User accounts that send spam might be permanently restricted from sending email."* | same |
| Send spam (domain-wide) | *"If the problem is domain-wide, we reserve the right to suspend the entire account and deny administrator access to all the Google Workspace services."* | knowledge.workspace.google.com/admin/gmail/spam-and-abuse-policy-in-gmail |
| ToS breach | *"Such accounts are unrecoverable; they can't be restored by a Google administrator or Google Workspace support."* | support.google.com/a/answer/1110339 |
| Relay spam | *"After 24 hours, if a Gmail account is still sending spam, the account is suspended."* | knowledge.workspace.google.com/admin/gmail/smtp-relay-spam-policy-in-gmail |

**This is routine automation, not theory:** the Admin alert center ships alerts named *"User
suspended for spamming"*, *"User suspended for spamming through relay"* and *"Account suspension
warning"*
(source: https://knowledge.workspace.google.com/admin/security/recommended-actions-take-action-in-response-to-alerts,
undated) — **high**

**The domain-wide clause is the one that matters.** A spam problem on one sending domain can cost
admin access to that whole Workspace — capped at 5 mailboxes if InboxKit runs one tenant per
domain, uncapped if not (§2.5).

**Codes to parse in Smartlead bounce logs**
(source: https://knowledge.workspace.google.com/admin/support/troubleshooting/gmail-smtp-errors-and-codes,
undated) — **high**: `421 4.7.0` low IP reputation · `4.7.28` quota exceeded (DKIM/SPF/IP) ·
`550 5.4.5` daily limit · `550 5.7.1` unsolicited / IP suspended · `550 5.7.28` unusual
unsolicited rate · `550 5.7.0` relay account suspended for abuse · `550-5.7.1` IPv6 guidelines.

---

## 2. Microsoft 365 as a cold-outbound sender in 2026

### 2.1 Is outbound reputation tenant/IP-pool based rather than domain based?

**Partly, and the distinction sets the fleet shape. Microsoft's *enforcement* is user- and
tenant-scoped; its outbound IPs are shared service-wide; but its own bulk advice is
domain-level.** (all from
https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-protection-about, undated) — **high**

- Shared IPs: *"Even if one customer intentionally or unintentionally sends spam from their
  organization, that action can degrade the reputation of the whole service and can affect email
  delivery for other customers."*
- Two enforcement levels: *"when they exceed an undisclosed limit, the account is blocked from
  sending email. **There are different thresholds for individual users and the entire
  organization.**"* Plus: *"We don't advertise the exact limits so spammers can't game the system."*
- Domain-level advice: *"Avoid using addresses in your primary email domain... as senders for bulk
  email... Consider using a custom subdomain exclusively for bulk email."*
- And the framing that matters: *"using Microsoft 365 to send bulk email isn't a supported use of
  the service, and is permitted only on a 'best-effort' basis."*

**Reading it correctly.** Microsoft will not "burn a domain" the way Google will — its published
levers are *block this user* and *block this organization*. Receiver-side, EOP still scores the
sending domain (its subdomain advice only makes sense if it does). **So the unit of catastrophic
risk is the tenant, and the unit of gradual reputation is still the domain.** If one InboxKit
domain equals one tenant those units coincide and blast radius is 5 mailboxes; if not, a
tenant-level action takes out every Microsoft mailbox we own. **This is the most important
unverified assumption in the plan — §2.5.**

### 2.2 Mailboxes per domain and sends per mailbox per day

| Source | Microsoft mailboxes/domain | Sends/mailbox/day | Warm-up | Source |
|---|---|---|---|---|
| **InboxKit (M365)** | **cap 5** (same as Google) | 30-50 — *"the practical limit is the same"* | **17-21 days** | docs.inboxkit.com/buy-mailboxes-18118371e0; inboxkit.com/learn/email-sending-limits-google-microsoft; /learn/best-email-infrastructure-2026 |
| **InboxKit (Azure SKU)** | **up to 100** | **~2 cold + 5 warm-up = 7** | not stated | help.inboxkit.com/en/articles/3 |
| MailDeck (Outlook Premium) | 100 | 8-10 | 3-5 days | maildeck.co/blog/microsoft-365-vs-google-workspace-cold-email |
| MailDeck (Outlook Normal) | 100 | 3-5 | 5-7 days | same |
| ScaledMail | up to 25 | 5-10 | 30-45 days | scaledmail.com/blogs/..., 2026-07-13 |
| FirstSales | not published | 20-40 | not published | firstsales.io/blog/google-workspace-vs-microsoft-365-cold-email/, 2026-06-14 |
| Inframail | unlimited, 1 dedicated US IP | not published | shared pool | realgoodgtm.com/..., 2026-06-22 |
| Smartlead | n/a | Outlook 50, *"Microsoft's recommended limit"* | 14-day floor | api.smartlead.ai/core/email-accounts |

(All undated unless dated.)

**The CEO's hypothesis, tested.** "More inboxes per domain, less sending per inbox" is exactly
what MailDeck (100 × 3-10), ScaledMail (25 × 5-10) and **InboxKit's own Azure SKU (100 × ~2)**
publish — direction well-supported, **medium**. But **InboxKit's M365 SKU caps at 5, identical to
Google, and InboxKit explicitly says the per-mailbox rate is the same on both platforms** — **high**.

**So on the product we bought, the density half is not purchasable; the rate half is.** Three
independent vendors put Microsoft's safe per-inbox rate at roughly half Google's. Recommend
**Microsoft 5 vs Google 10** — **medium**.

**If density becomes the goal, the instrument is InboxKit's Azure SKU:** $30/domain, up to 100
mailboxes, *"about 350 emails per day"* from 50 mailboxes on one domain
(sources: https://help.inboxkit.com/en/articles/3 and https://www.inboxkit.com/pricing, undated).
Different reputation profile (Azure, not a real M365 tenant), out of scope for this batch, but it
is the honest answer to "how do I get more inboxes per domain".

**Microsoft publishes no cold-email volume, density or warm-up guidance at all.** — **high**

### 2.3 Exchange Online sending limits

Provider-published, **high**
(source: https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-sending-limits-troubleshoot,
undated):

| Limit | Value |
|---|---|
| Recipient rate limit | **10,000 recipients/day** per mailbox, 24h sliding window — *"hard limits enforced at the service level and can't be increased"* |
| Message rate limit | **30 messages/minute** — *"Excess submissions are throttled and carried over"* |
| Recipient limit per message | 500 default, configurable 1-1,000 |
| Outbound spam policy | external 0-10,000/**hour**; daily total 0-10,000; admin-configurable |

**TERRL (tenant-level):** *"the maximum number of external recipients a tenant in good standing
can send to per day (24-hour sliding window)."* Formula `500 × (non-trial email licences^0.7) +
9500`; published samples 1 licence = 10,000, 10 = 12,006. **New-tenant ramp: <31 days = 10% of
quota, 31-60 days = 25%, >60 days = 100%.** Trial tenants 500/day. NDRs `550 5.7.233` (non-trial)
/ `550 5.7.232` (trial). *"Is there any type of notification or alert I'll get when my outbound
email volume exceeds my quota? No, not at this time."* Breach blocks **all** tenant users from
external sending.
(source: https://techcommunity.microsoft.com/blog/exchange/introducing-exchange-online-tenant-outbound-email-limits/4372797,
2025-02-24, **updated 2026-08-13**) — **high**

**Live change:** *"Update Aug 13, 2026: ... we are updating how the Tenant External Recipient
Rate Limit (TERRL) quota is calculated for certain tenants. These changes will begin rolling out
starting September 14, 2026."* Detail unpublished beyond an EDU-licence formula. — **medium**

**Our TERRL maths.** One tenant per domain × 5 licences → `500 × 5^0.7 + 9500` ≈ **10,050/day** at
100%, ≈ **1,005/day** in the first 31 days. We send 25/domain/day — **we clear the throttled
day-one floor by ~40×.** TERRL does not constrain this design, but it would constrain a
single-tenant design far less comfortably, and it forbids trial tenants. — **high**

**The 2,000/day per-mailbox External Recipient Rate Limit is CANCELLED.** The originating post now
reads: *"01/06/2026 Important update... The implementation of this limit has now been CANCELLED
and will not go into effect. This blog post is left for historical purposes only."*
(source: https://techcommunity.microsoft.com/blog/exchange/exchange-online-to-introduce-external-recipient-rate-limit/4114733,
2024-04-15, updated 2026-01-06). The cancellation post: *"being canceled indefinitely at this
time"*, and *"The Recipient Rate Limit and the Tenant-level External Recipient Rate Limit...
remain unchanged"*
(source: https://techcommunity.microsoft.com/blog/exchange/exchange-online-canceling-the-mailbox-external-recipient-rate-limit/4483498,
2026-01-06). Independently confirmed by BleepingComputer (2026-01-06), The Register (2026-01-07)
and Tony Redmond (2026-01-08). — **high**

### 2.4 How a tenant gets "restricted from sending email", and how far it spreads

**Per-user:** *"The user is restricted from sending email, but they can still receive email. The
user is added to the Restricted entities page in the Microsoft Defender portal."* Symptoms: NDR
**5.1.8**, alert *"User restricted from sending email"*. Unblock is manual (Defender portal or
`Remove-BlockedSenderAddress`); *"all restrictions should be removed from the user within one
hour... no longer than 24 hours."* Default outbound-spam-policy action is *"Restrict the user from
sending mail until the following day"*.
(sources: https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-restore-restricted-users,
/outbound-spam-sending-limits-troubleshoot, /outbound-spam-policies-configure, all undated) — **high**

**Three ways it spreads tenant-wide:**
1. **TERRL:** *"All tenant users sending to external recipients are blocked."* — **high**
2. **The organization-level spam threshold** (§2.1) — **high**
3. **`550 5.7.705 Access denied, tenant has exceeded threshold`** — *"a Tenant-Level Block
   (blocking your entire organization's IP/Pool), not a specific User-Level Block. The 'Restricted
   entities' page in Defender only shows individual users"*, clearable only by a Microsoft support
   case. This is a Microsoft Q&A answer — **user-contributed content on a Microsoft domain, not
   product documentation**
   (source: https://learn.microsoft.com/en-my/answers/questions/5827509/outgoing-email-blocked-due-to-5-7-705-error-messag,
   undated) — **low**, but operationally critical because it has no self-service remedy.

### 2.5 Is one InboxKit domain one tenant?

**No InboxKit document says so for Microsoft 365. Unresolved, and it decides blast radius.** — **low**

Documented facts that point that way: *"All mailboxes on a given domain must use the same
platform"* and each domain has its own **admin mailbox** — *"If the domain has had its admin
mailbox cancelled and has no active admin, new mailboxes cannot be added"*
(https://docs.inboxkit.com/buy-mailboxes-18118371e0, undated) — **high**; *"Domains are
workspace-specific and cannot be shared across multiple workspaces"*
(https://help.inboxkit.com/en/articles/37-your-top-questions-answered, undated) — **high**;
InboxKit sells *"complete admin control over each domain"* (https://www.inboxkit.com/, undated);
and Azure is priced per tenant at domain granularity — *"Azure Domain | $30/domain"* / *"Up to 100
mailboxes per tenant"* (https://www.inboxkit.com/pricing, undated) — **medium**

**Action: ask InboxKit — "is each Microsoft 365 domain its own tenant?"** If tenants are shared,
the Microsoft arm is one `5.7.705` from total loss and stays small regardless of placement.

### 2.6 The high-risk delivery pool and new tenants

**There is no documented new-tenant high-risk-pool probation. No evidence found.** The documented
triggers are content- and DNS-based, not age-based (all from
https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-high-risk-delivery-pool-about,
undated) — **high**:

- *"all outbound messages from Microsoft 365 datacenter servers that are determined to be spam are
  sent through the high-risk delivery pool"*
- *"Messages where the source email domain has no A record and no MX record defined in public DNS
  are always routed through the high-risk delivery pool, regardless of their spam or sending limit
  disposition."*
- *"Delivery to the intended recipients isn't guaranteed, because many email organizations don't
  accept messages from the high risk delivery pool."*
- The relay pool is separate and unpublished: *"not part of published SPF record for Microsoft 365."*
- **It is checkable:** *"use Message trace and look for the `OutboundIpPoolName` property."*

**The documented tenant-age mechanism is TERRL's 10/25/100% ramp (§2.3) — a volume quota, not a
reputation penalty.** Anyone describing "new tenant probation pool" is conflating the two. Our
domains already carry a proxied A record and 301 (playbook §2), so we clear the no-A-record trap.
**If InboxKit gives admin access, run a Message trace on the pilot message and read
`OutboundIpPoolName`** — one field settles normal-pool vs high-risk-pool, which no seed test can.

### 2.7 Does the South India region affect placement, or is it just an IP-pool question?

**It is an IP-pool question, and the pool is real, published, and not US.**

**Our pilot's outbound address `2a01:111:f403:c409::2` sits inside Microsoft's published Exchange
Online outbound range `2a01:111:f403::/48`**, listed against endpoint IDs 9 and 10
(`*.protection.outlook.com`, `*.mail.protection.outlook.com`, TCP 25)
(source: https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges?view=o365-worldwide,
undated) — **high**. So the pilot left via a *published* Microsoft pool, not the unpublished relay
pool. Normal vs high-risk is only knowable from `OutboundIpPoolName`.

**Microsoft publishes no tenant-region-to-outbound-IP mapping.** The best evidence is a Microsoft
Q&A thread where a user tested it: a Korea-created account sent via
`mail-koreacentralazolkn190100000.outbound.protection.outlook.com` with `KORP` in the Message-ID
**even through a US VPN**, while a US-created account sent from a Korean network used
`mail-co1nam11olkn20808...`. Conclusion: *"Regardless of the network IP address from which the
email was sent, email is processed in the MS data center associated with the IP range used when
the account was created."*
(source: https://learn.microsoft.com/en-us/answers/questions/4659938/how-does-microsoft-outlook-determine-which-smtp-se,
undated) — **low** (user-contributed), but it matches our `PROD.OUTLOOK.COM INDP287`, where `IND`
occupies the same position as `KORP`/`NAM`. **Inference, not documentation: the tenant's creation
region fixes the outbound pool, and ours is Indian.** — **low**

**Does region move placement? Only vendors measure it — and the vendor with skin in the game is
InboxKit.** Its own page: *"the US-based IPs achieved 12-18% higher inbox placement rates on
average. The difference was most pronounced with Microsoft Outlook (which tends to be more
geographically sensitive) and least pronounced with Gmail."* Its table: US 87% inbox / 4% spam /
12-day warm-up vs *"Asia (India, Singapore) 65% / 18% / 19 days"*. **And: *"Microsoft 365 accounts
at $2.50/mo are similarly provisioned on US/North American infrastructure."***
(source: https://www.inboxkit.com/learn/us-ip-benefits-guide, undated) — **low** as a measurement,
**high** as a statement of what InboxKit sells.

**This is a product-delivery discrepancy, not just a research finding.** Third parties allege the
practice is industry-wide: *"Multiple top providers... are sending their clients' emails from
Indian-based Azure IPs. Not US servers."*
(source: https://www.linkedin.com/posts/lucasgleite_i-debated-posting-this-because-i-know-its-activity-7447745377308463105-DMoI,
2026-04-08) — **low**, competitive claim. Maildoso says the same of Zapmail: *"Some users report
accounts with Indian IPs instead of US ones, which is a risk factor for campaigns targeting the US
market."* (source: https://maildoso.ai/blog/alternatives/mailforge, 2026-07-13) — **low**

**Verdict: region is the most plausible single explanation for the pilot result, it is actionable
with the vendor rather than in our configuration, and it should be raised before batch 2.** — **medium**
as a hypothesis, not a finding.

**One mechanism the region makes worse, and it is Google-published.** Microsoft delivered to Gmail
over **IPv6**, and Gmail's IPv6 path is stricter: Google publishes a dedicated rejection,
*"550-5.7.1: Message does not meet IPv6 sending guidelines regarding PTR records and
authentication"*, and requires *"The same hostname must also have an A (for IPv4) or AAAA (for
IPv6) record that resolves to the same public IP address used by the sending server."*
(source: https://support.google.com/mail/answer/81126, undated) — **high**. We were *accepted*
with SPF/DKIM/DMARC passing, so we met the IPv6 rules — the message was filtered on reputation,
not authentication. But the reputation Gmail judged was that of a shared Microsoft IPv6 pool in an
EMEA-numbered block we cannot influence. — **medium**

### 2.8 SMTP AUTH basic authentication: the real dates as of 2026-09-18

**Current official timeline, verbatim** (source:
https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835,
2026-01-27, updated 2026-01-29) — **high**:

> *"Now to December 2026: SMTP AUTH Basic Authentication behavior remains unchanged. End of
> December 2026: SMTP AUTH Basic Authentication will be disabled by default for existing tenants.
> Administrators will still be able to enable it if needed. New tenants created after December
> 2026: SMTP AUTH Basic Authentication will be unavailable by default. OAuth will be the supported
> authentication method. Second half of 2027: Microsoft will announce the final removal date."*

Microsoft's Learn page now redirects planners to that post
(https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/deprecation-of-basic-authentication-exchange-online,
undated); the superseded post carries *"Update 1/27/2026: We have revised the timeline"* over its
March-1/April-30 2026 dates (techcommunity.microsoft.com/.../4114750). Restated by Tony Redmond
(2026-01-29), the Message Center archive (mc.merill.net/message/MC786329, upd. 2026-01-27),
AdminSignal (2026-05-08) and SMTP2GO (2026-06-15). — **high**

**What this means for us:** basic auth on `smtp.office365.com:587` works today and through
December 2026 where Authenticated SMTP is enabled — **matching our 2026-09-17 observation**. Our
tenants exist now, so they are **"existing tenants"**: the default flips off at end of December
2026 but **an admin can re-enable it — and the admin is InboxKit, not us.** Post-cutoff error is
`550 5.7.30`. Only Client Submission is affected; IP-based connector relay is not. High Volume
Email keeps basic auth *"until September 2028"* but is **internal recipients only**, so useless
for cold outbound
(source: https://www.tiagoscarvalho.com/exchange-online/smtp-basic-auth-migration, 2026-03-31) — **medium**.
**Blogs citing March/April 2026, or "deprecated in 2025" (litemail.ai), are stale.** — **high**

### 2.9 The OAuth requirement for sequencers

- Exchange Online has no IMAP basic auth, so Smartlead's Outlook path is OAuth: *"Bulk uploading
  Outlook accounts is currently unavailable because Outlook requires authentication via OAuth for
  each connection."* (source: https://helpcenter.smartlead.ai/en/articles/207, undated) — **high**
- **Per-mailbox admin prerequisite:** the tenant admin must enable **Authenticated SMTP and IMAP**
  for that user, then wait ~20-30 minutes for propagation, before OAuth connect succeeds (same) — **high**
- No bulk endpoint on the Smartlead side either: `POST /email-accounts/save` takes one account per
  request (sources: https://api.smartlead.ai/api-reference/email-accounts/add-smtp,
  https://helpcenter.smartlead.ai/en/articles/125, undated) — **high**
- **Cost of the Microsoft arm, quantified.** 15 Microsoft mailboxes = 15 admin toggles + 15
  propagation waits + 15 interactive logins that `tools/ingest/fleet.py` cannot drive (its own
  note: *"OAuth mailboxes are connected by hand in the Smartlead UI, never by this code"*). Budget
  **~1.5-2 hours per 15 Microsoft mailboxes**, versus one `fleet connect --csv --apply` run for
  any number of Google mailboxes. — **high** (mechanism), **medium** (our time estimate)

**Vendor summary for Microsoft:** consolidated in §2.2. The headline — **InboxKit alone among the
vendors surveyed treats Microsoft and Google identically** (same cap, same rate, same $3, differing
only in warm-up). Every other vendor selling both differentiates them, all in the same direction:
**Microsoft lower per inbox, higher per domain.** — **medium**

---

## 3. Provider affinity, and what the sequencers do about it

### 3.1 Is there evidence same-platform sends land better?

**Yes, consistently, from four independent vendor datasets. No provider documents it, and no
independent (non-mailbox-vendor) test was found.**

| Publisher | Sample | Finding | Source / date |
|---|---|---|---|
| LiteMail | same pre-warmed pool, identical warm-up/DNS/sequence, split GWS vs MS365 to identical lists (n not published) | gmail.com: GWS **96.2%** vs MS365 88.4%. Workspace: 94.8% vs 89.1%. Outlook.com: 82.3% vs **91.7%**. Corporate Exchange: 71.4% vs **89.3%**. Yahoo/other: tie | litemail.ai/blog/cold-email-inbox-google-vs-microsoft-2026, undated |
| Winnr (via Leadyra) | 500+ accounts | GWS→Gmail 94-96%; MS365→Gmail 85-88%; MS365→Outlook 92-95%; GWS→Outlook 84-87%. Overall GWS 87-92%, MS365 84-89% | leadyra.com/google-workspace-vs-microsoft-365-vs-smtp-which-delivers-better, 2026-08-18 |
| MailDeck | 833.9K+ inboxes, 1,200+ domains, Q3 2026 | Outlook Premium 15-20% below Google on identical lists, Normal 20-25%. Named 12,000-contact client split evenly: Google 94% primary vs Outlook Premium 78%; *"On Microsoft-heavy recipient domains Outlook Premium narrowed the gap to 8 points"* | maildeck.co/blog/microsoft-365-vs-google-workspace-cold-email, undated |
| InboxKit | not published | Gmail: Google 85-92% vs Microsoft 78-85%. Outlook: Google 75-82% vs Microsoft **82-90%** | inboxkit.com/learn/google-workspace-vs-microsoft-365-email, undated |

**Confidence: medium.** Unanimous direction across four vendors with different business models,
plus a plausible mechanism. The magnitudes are not credible to two significant figures — each
vendor sells the mailboxes it is grading, LiteMail publishes no sample size, and none publishes
methodology beyond a sentence.

**Contradicting voice, recorded.** One practitioner review claims the opposite: *"Deliverability:
Outlook beats Gmail... My open rates on Outlook accounts average 45-55%. On Gmail accounts running
similar campaigns: 25-35%"* (source: https://automatewithroman.com/blog/instantly-ai-review-2026,
2026-04-15) — **low**. Open-rate-based, which the playbook already rules out (Apple MPP, pixel
blocking), and a single operator. Note it; do not weight it.

### 3.2 Do vendors recommend matching sender platform to recipient ESP? Unanimously yes.

InboxKit: 70/30 Google/Microsoft default, 80/20 Gmail-heavy, **50/50 for "mostly Outlook
recipients (enterprise, finance, legal)"** (inboxkit.com/learn/google-workspace-vs-microsoft-365-email,
undated). LiteMail: 60/40 general US B2B, 70/30 startup/tech, **40/60 enterprise corporate**
(litemail.ai/blog/..., undated). ScaledMail: *"Most serious cold email operations run both in a
60/40 mix"* (2026-07-13). Octave: match sender mix to prospect ESP distribution; *"Highly mixed
enterprise targets: even split with emphasis on Microsoft 365"* (octavehq.com, 2026-02-25).
MailDeck: *"Google for the top 20% of premium and C-suite segments, Outlook for the 50%
high-volume bulk layer"* (undated). — **low** individually, **medium** as consensus

**The recipient mix that decides it — and the two estimates are inverted.** InboxKit puts
Gmail/Workspace at 45-55% and Microsoft at 30-40% of US B2B recipients
(inboxkit.com/learn/email-infrastructure-us, undated); LiteMail reverses it — *"approximately
45-50% Microsoft-hosted (Outlook, Exchange) versus 35-40% Google-hosted"* (undated). — **low**

**We do not have to estimate this.** US property-management firms' MX records are already in our
data path, and the playbook asserts the audience is *"mostly Microsoft 365 business tenants"*.
**Measuring the MX split of Attio's Available companies is a one-off query that replaces both
vendor guesses and should gate the batch-2 mix.** — **high** (it is our own data)

### 3.3 Smartlead's ESP matching: what it actually does

**The API field is documented.** `enable_ai_esp_matching` (boolean) on
`POST /campaigns/{campaign_id}/settings`: *"AI ESP matching (intelligently pair leads with optimal
email accounts)"*; *"Matches leads with appropriate sender accounts; Considers lead's email
provider; Optimizes for deliverability; Balances account usage."* It also appears in the campaign
read model. (sources: https://api.smartlead.ai/api-reference/campaigns/update-settings,
https://helpcenter.smartlead.ai/en/articles/125, undated) — **high**

**But the help article makes clear it is a preference, not a rule — the most important caveat in
this document.** Verbatim (source:
https://helpcenter.smartlead.ai/en/articles/72-understanding-esp-matching-in-smartlead, undated) — **high**:

> *"Sending Allocation: ... the 2 Gmail accounts will be matched with 2 Gmail leads, and the other
> 8 Outlook accounts will also be used to send emails to Gmail leads."*
>
> *"Prioritization: If there are 50 Gmail leads and 50 Outlook leads... the 8 Outlook accounts will
> be allocated to 8 Outlook leads. This prioritization will continue until the Outlook leads
> finish, after which those 8 Outlook accounts will be used to send emails to the remaining Gmail
> leads."*

**Smartlead will send Microsoft mailboxes to Gmail leads whenever the Microsoft-lead queue runs
dry.** It prioritises matches; it does not forbid mismatches, and it has **no "do not send" rule**.
Enabling it does *not* protect us from the cell the pilot failed.

**Instantly is stricter on both counts.** It *waits*: *"If a lead uses Outlook and you have at
least one Outlook sending account, the system waits to send from the matched account"*, and it
supports **ESP Routing** with *"Do Not Send"* — *"prevent sending from a specific ESP to
Microsoft."* Published caveats: *"ESP Matching may reduce your sending volume, as the campaign will
wait for a matched account"*; *"you need at least one sending account that matches the lead's
provider"*; *"if one Gmail account matches 80% of your leads, that account handles all matched
sends"*; *"Will ESP Matching affect my daily sending limits? It can."*
(sources: https://help.instantly.ai/en/articles/7044069-email-service-providers-matching,
2026-07-07; https://help.instantly.ai/en/articles/6222396-campaign-options, 2026-07-08;
https://instantly.ai/blog/esp-matching/, 2025-11-19) — **high**

**Caveats common to both:** matching is inert with a single-platform pool — *"provider matching is
not useful for us. It only matters if we have a mix of providers"*
(semanticmastery.com, 2025-08-22) — **high**; it needs depth — *"aim for at least 3-5 accounts per
provider"* (octavehq.com, 2026-02-25) — **low**; and it is weakest exactly where our audience lives
— *"For corporate domains using custom email solutions, the matching may be less precise"* (same) — **low**

**Engineering consequence.** Smartlead cannot express "Microsoft mailboxes only ever write to
Microsoft-hosted recipients". Our dispatcher can: `tools/ingest/fleet.py` already owns pool
selection and per-mailbox caps. **Given the pilot result, that hard rule must live in our
dispatcher, with Smartlead's ESP matching left on as a belt-and-braces preference.** Playbook
checklist item 50 overstates what the setting does and needs correcting.

---

## 4. Placement-test evidence, 2025-2026

### 4.1 The one dataset not published by a mailbox vendor: Validity

**Validity 2026 Email Deliverability Benchmark Report**, seed-based, aggregated across its customer
base (source: https://www.validity.com/wp-content/uploads/2026/03/2026-Benchmark-Report.pdf, March
2026) — **high** for the numbers, with the caveat that it measures *marketing* mail, not cold
outbound:

- Global average inbox placement 2025: **87.2%** (+3.7% YoY). Yahoo 87.3%.
- *"Microsoft remains the toughest MBP to send to (for now!) with a 77.4 inbox placement rate."*
  Breakdown **Inbox 77.4% / Spam 15.1% / Missing 7.5%**.
- B2B got worse: *"average inbox placement rates at hosting platforms declined by 1.3 percent... at
  filtering companies... dipped by 5.8 percent"*, and *"most businesses use a hosting platform and
  a corporate spam filter, leaving B2B senders to face a 'double whammy'."*
- *"Office 365 and Google Apps dominate the hosting platform landscape, with over 95 percent of
  market share between them."*
- Forward-looking, and it cuts against us at Gmail: *"Senders who see lower engagement will become
  less visible in Gmail inboxes... likely that overall Gmail deliverability will decline."*
- Method: customer seed lists across hundreds of MBPs; self-selected sample, non-consenting senders
  excluded.

**Validity measures receiving-side difficulty, not sending-side platform choice** — it never
compares a Google sender with a Microsoft sender. But **77.4% is the realistic ceiling to plan
against at Microsoft, not 95%.**

### 4.2 Sender-side comparisons

The four datasets in §3.1 are the entire evidence base, and every one is published by a company
selling mailboxes on both platforms. **Direction established, magnitudes marketing.** — **medium** / **low**

### 4.3 Warmy: the only 2026 study of interventions on live M365 mailboxes

(source: https://www.warmy.io/blog/email-deliverability/outlook-seed-list-ms365-report/,
2026-06-19; "thousands of MS365 mailboxes", n not published) — **low** on magnitudes, **medium** on shape:

| Sender tier | Before | After placement checkers | After warm-up |
|---|---|---|---|
| Below 40% | 20% | 66% (+46) | 65% (+45) |
| 40-70% | 57% | 75% (+18) | 80% (+23) |
| Above 70% | 94% | 91% (**-3**) | 95% (+1) |

30-day warm-up curves: below-40% tier 5% → 92%; 40-70% 53% → 82%; above-70% 92% → 94%. Aggregate
moved only 84% → 86%.

Three things to carry forward: (a) **warm-up's measurable benefit is concentrated in broken
senders; healthy senders gain 1-2 points** — the first quantitative evidence either way, and it
argues for warm-up as rehabilitation more than preparation; (b) Warmy's own guidance matches ours —
*"a new domain usually needs about two weeks of controlled ramp-up... a domain recovering from
prior Outlook suppression often needs three to four weeks or more"*; (c) the visibility gap —
*"Smart Network Data Services (SNDS), covers only consumer Outlook.com and Hotmail mail, not
Microsoft 365 business tenants"* — **high**

### 4.4 Third-party aggregates, for range only

SenderReputation.org (2026-04-19): Gmail consumer 87-95%, Workspace 90-96%, Outlook.com 75-80%,
M365 78-85%; *"Microsoft Outlook consistently shows the lowest inbox placement rates."* — **low**
(no method). InboxStack (2026-05-29): Outlook/M365 *"50-77%"*; *"New or recently created sending
domains (30-percentage-point placement penalty vs. mature domains)"*; and the caveat that matters
for our seed tests — *"For corporate Microsoft 365 domains with gateway filtering (Proofpoint,
Mimecast, Barracuda): Standard seed tests won't capture these environments, which is why B2B
senders often see lower real-world Outlook placement than seed tests predict."* — **low**, but
mechanically sound and consistent with the playbook's position on seed scores.

**Getlead (2026-08-13)** is the only source offering a first-party *reply-based* method — 383,368
addresses verified, 34,973 tracked sends: *"Replies per thousand delivered is the honest
comparison."* Worked example: a 2,000-message campaign with 18 replies splitting 16 from 900 Gmail
recipients and 2 from 1,100 Microsoft ones — *"turns an apparent copy problem into a Microsoft
placement problem."* Framing: *"Gmail leans heavily on engagement... Microsoft leans more on
complaints and infrastructure signals including IP reputation."* — **medium** for the method,
**low** for the numbers. **Adopt the method.**

---

## 5. Provider-specific warm-up and daily-cap rules that sequencers and vendors publish

**Smartlead.** Warm-up fields `warmup_enabled`, `total_warmup_per_day`, `daily_rampup`,
`reply_rate_percentage`, `warmup_min_count`/`warmup_max_count`; published example
`max_email_per_day: 20, daily_rampup: 2, reply_rate_percentage: 30`. Per-provider daily limits in
its own table: New SMTP 20-30 · Warmed SMTP 50-100 · **Gmail 50 · Outlook 50** · Enterprise 100+ —
**with no per-provider difference at all**, and the Google/Microsoft attributions are false (§1.2).
Warm-up floor: *"Only link accounts that have been warmed up for at least 14 days."* Schedule
guidance `min_time_btw_emails` 5-12 min, `max_new_leads_per_day` **20-50 per account**.
**Nothing in Smartlead's documentation differentiates warm-up by platform.** SmartDelivery
placement testing reports *"provider comparison across Gmail, Outlook, and SMTP"* — **use that
breakdown, it is the per-platform view we need and it is already in the API.**
(sources: https://api.smartlead.ai/core/email-accounts, /guides/campaign-setup,
https://helpcenter.smartlead.ai/en/articles/125, all undated) — **high**. Smartlead's own pages
still contradict each other on warm-up length and volume (14 vs 21-30 vs 30 vs 21-42 days; day-1 5
vs 25-50; peak 40 vs 150) — catalogued in playbook §6.4, unchanged as of 2026-09-18.

**Instantly.** Provider matching / ESP routing as §3.3. Deliverability checklist: *"Sending from
multiple mailboxes, with modest volume per inbox"*, *"Bounce rate below 2%"*, plain-text first
email, no links, open tracking off, *"Provider matching turned on where possible"*
(source: https://help.instantly.ai/en/articles/16034903-deliverability-guide, 2026-07-23) — **high**.
**Instantly publishes no numeric per-inbox cap and no Google-vs-Outlook difference in any page
retrieved — no evidence found.** Its guidance is qualitative.

**InboxKit.** Warm-up *"Smart volume ramping from 2 to 40 emails/day"*, isolated per mailbox —
*"Each mailbox warms up independently on an isolated schedule"* — sold as a **$3/mailbox/month
add-on** (https://www.inboxkit.com/, /learn/inboxkit-pricing, undated) — **high**. **The only
explicit per-platform warm-up split any vendor publishes: Google 14-16 days, Microsoft 17-21**
(/learn/best-email-infrastructure-2026, undated) — **medium**. Per-platform *rate*: explicitly the
same — *"Microsoft 365 has a higher daily limit (10,000 vs 2,000) but for email the practical limit
is the same: 30-50/day per mailbox"* (/learn/email-sending-limits-google-microsoft, undated) — **high**.
Start sending *"after 14-21 days of warmup"* (/learn/inboxkit-pricing, undated) — **high**. Pricing
for the record: $2.50-$3.50/mailbox by plan and cycle, *"there is no Microsoft premium"*, Azure
$30/domain, warm-up $3/mailbox/mo (https://www.inboxkit.com/pricing, undated) — **high**; our $3
is consistent. **Never run InboxKit's warm-up alongside Smartlead's** — already in the plan, and
the double-volume mechanism is InboxKit's own warning.

---

## 6. Fleet-design recommendation, in numbers

### 6.1 The design

| Parameter | Google Workspace | Microsoft 365 | Why |
|---|---|---|---|
| Mailboxes per domain | **5** | **5** | InboxKit's hard cap; 5 × 10 = 50/domain/day is InboxKit's own "~50/day safely" and below every vendor's implied domain-day figure |
| Campaign sends/mailbox/day (steady) | **10** | **5** | Google 10 is below all ten vendor figures (§1.2); Microsoft at half reflects three vendors' independent 2:1 ratio, Validity's 77.4%, and the pilot |
| Sends per domain per day | **50** | **25** | |
| Warm-up before the pool admits it | **14 days** | **21 days** | Smartlead's documented floor is 14; InboxKit publishes Microsoft 17-21; Warmy's M365 curve is still climbing at day 30 |
| Entry rate on joining the pool | 5/day, +2 every 3 days → 10 | 2/day, +1 every 3 days → 5 | matches the existing plan's 3-5 |
| Single-platform domains | **Yes** | **Yes** | **Not a choice — InboxKit forbids mixing** |
| Warm-up engine | Smartlead only | Smartlead only | never both; saves $3/mailbox/mo |
| Connection | app password via `fleet connect --csv --apply` | **per-mailbox OAuth by hand** | no IMAP basic auth; no bulk Outlook path in Smartlead |

**Why single-platform domains would be right even if InboxKit allowed mixing.** A mixed domain
shares one DKIM/SPF reputation between two platforms, so a Microsoft problem would drag that
domain's Google mailboxes down — and Google reputation is exactly what is domain-scoped (§1.1).
Mixing also makes the 4-cell measurement in §6.4 unreadable, because placement can no longer be
attributed to a platform. — **medium**

### 6.2 Splitting the first $250

Unit costs: domain $10.46 one-off; mailbox $3/month. A full 5-mailbox domain = **$25.46 in month 1**.

| | A — 70/30 (recommended) | B — 50/50 | C — 100% Google |
|---|---|---|---|
| Google domains × mailboxes | 6 × 5 = **30** | 5 × 5 = **25** | 9 × 5 = **45** |
| Microsoft domains × mailboxes | 3 × 5 = **15** | 4 × 5 = **20** | 0 |
| Domains / mailboxes | 9 / 45 | 9 / 45 | 9 / 45 |
| **Batch-1 outlay** ($94.14 domains + $135 mailboxes) | **$229.14** | **$229.14** | **$229.14** |
| Hand-OAuth logins | **15** | 20 | **0** |
| **Sends/day on day 15** | **150** | **125** | **225** |
| Sends/day on day 22 (Microsoft joins) | 300 | 290 | 405 |
| **Sends/day at steady state (day 29+)** | **375** | **350** | **450** |
| Microsoft mailboxes available to ESP matching | 15 | 20 | 0 |

**B is "50/50" as closely as the 5-per-domain cap allows** (25/20 = 56/44 by mailbox). A true 50/50
at 10 domains costs $254.60, over budget.

**Day 15 is a Google-only number in every column** — the direct consequence of a 21-day Microsoft
warm-up. **So the split decision is not about day-15 throughput at all**; it is about steady state,
hand-labour, and whether we buy a measured Microsoft arm now or later.

### 6.3 Recommendation: A — 6 Google domains + 3 Microsoft domains

1. **Highest-volume mixed option at identical cost** — 375/day vs 350/day, because Google's
   per-mailbox rate is double Microsoft's, so every mailbox moved to Microsoft costs 5 sends/day.
2. **Keeps a real Microsoft arm.** 15 mailboxes across 3 domains clears the "3-5 accounts per
   provider" floor ESP matching needs and avoids Instantly's documented failure mode where one
   matched account bottlenecks most leads.
3. **Caps hand-OAuth at 15 logins (~1.5-2 hours)** rather than 20, and each of those 15 is a
   mailbox we have a measurement reason to want.
4. **Does not bet the batch on an unmeasured platform after a failed pilot.** The pilot showed
   Microsoft → Gmail in SPAM with SPF, DKIM and DMARC passing and Microsoft's own SCL at 1. Until
   §6.4 reports, Microsoft is a hypothesis; 15 mailboxes is the right size for a hypothesis.
5. **C (100% Google) is tempting and should be rejected for one reason:** our audience is
   Microsoft-hosted, the affinity evidence is unanimous in direction, and C leaves no matched path
   to it and no way to ever measure one. C becomes right only if §6.4 shows the Microsoft arm
   cannot be fixed.
6. **Do not read the pilot as disqualifying Microsoft.** The failing cell is the one we will route
   away from; the cell we need — Microsoft → Microsoft 365 business — is the one every vendor
   dataset says Microsoft wins, and the pilot never tested it.

**Batch 2 (~$250 in two weeks): hold it and let §6.4 spend it.** Default if all four cells look
normal: another 6 Google + 3 Microsoft → 18 domains / 90 mailboxes / ~750 a day steady.
Decision rules:
- **M→M365 within 10 points of G→M365 and M→Gmail recovered:** go 5 Google + 4 Microsoft, raise
  Microsoft's rate from 5 to 7.
- **M→M365 fine but M→Gmail still spam:** repeat 6 + 3, hold Microsoft at 5/day, enforce
  Microsoft-to-Microsoft-only in the dispatcher (§3.3). Most likely outcome.
- **M→M365 also weak and InboxKit will not move us off the Indian region:** go 9 Google + 0
  Microsoft; re-open Microsoft only with a US-region tenant.
- **Either arm below 80% seed placement, or bounces above 3%:** buy nothing, fix first.

### 6.4 What to measure in the first week of warm-up

The measurement must be a **2 × 2 of sender platform against recipient platform** — the only shape
that separates a platform problem from a region problem from a domain-age problem. Twice a week,
same copy, same hour, one mailbox per domain:

| | → Gmail (personal) | → Microsoft 365 business tenant |
|---|---|---|
| **From Google Workspace** | pilot: INBOX | **never tested — test it** |
| **From Microsoft 365** | pilot: **SPAM**, SPF/DKIM/DMARC pass, SCL 1 | **never tested — this cell decides the Microsoft arm** |

Add a Google Workspace business recipient as a fifth seed; LiteMail's data separates gmail.com
(96.2%) from Workspace (94.8%) and ours will too.

Alongside, week 1:

1. **Smartlead warm-up health per mailbox, split by platform.** Highest-frequency signal we have,
   and free. Expect Google to stabilise by day 10-12 and Microsoft to still be climbing at day 14 —
   that is the documented pattern, not a fault.
2. **Bounce and deferral codes by platform.** Google: `421 4.7.0`, `4.7.28`, `550 5.7.1`,
   `550 5.7.28`, `550-5.7.1`. Microsoft: `5.1.8`, `550 5.7.233`, `550 5.7.705`, `550 5.7.515`.
   **Any `5.1.8` or `5.7.705` in week 1 is an emergency, not a metric.**
3. **`OutboundIpPoolName` from a Microsoft message trace**, if InboxKit's admin access permits.
   One field, settles normal vs high-risk pool. Highest information-per-minute item here.
4. **The outbound IP of every Microsoft send, from received headers.** Confirm it stays inside
   `2a01:111:f403::/48` and watch for movement. Same for Google.
5. **Google Postmaster domain reputation and spam rate per domain.** Expect blank at 50/day —
   **record the blank rather than reading it as a pass.**
6. **Our audience's actual MX split**, from Attio's Available companies (§3.2). One query; converts
   the batch-2 split from vendor-guess to arithmetic.
7. **Reply rate per thousand delivered, split by recipient MX family** (§4.4). The only placement
   proxy that survives tracking being off.

**The decision rule, written before the data arrives so it cannot be rationalised after:** batch
2's Microsoft share is set by M→M365 placement relative to G→M365. Within 10 points: grow
Microsoft. 10-25 points behind: hold at 3 domains, route Microsoft to Microsoft-hosted leads only.
More than 25 points behind, or any `5.1.8`/`5.7.705`: stop buying Microsoft and escalate the region
question to InboxKit.

---

## Claims table

| Claim | Source | Date | Confidence |
|---|---|---|---|
| Google's SPF/DKIM quotas are per-domain; IP quotas are shared across all senders on that IP | support.google.com/a/answer/81126 | undated | high |
| Postmaster domain reputation keys on the exact DKIM/SPF authenticating domain | support.google.com/mail/answer/14668346 | undated | high |
| Bulk sender = ~5,000+ msgs/24h to personal Gmail, counted per primary domain | support.google.com/mail/answer/14229414 | undated | high |
| Spam rate: below 0.10% target, never reach 0.30%; above 0.3% = no mitigation until 7 clean days | support.google.com/mail/answer/81126 and /14229414 | undated | high |
| Gmail sender rules do not apply to Google Workspace recipients | support.google.com/mail/answer/14229414 | undated | high |
| Workspace: 2,000 msgs/day/user paid, 500 trial; 3,000 external recipients/day; 100 recipients/msg over SMTP | support.google.com/a/answer/166852 | undated | high |
| Trial limits lift only after $100 cumulative payment, up to 75 days later | support.google.com/a/answer/166852 | undated | high |
| Exceeding a Google limit blocks sending up to 24h; spam can permanently restrict sending | support.google.com/a/answer/166852 | undated | high |
| Domain-wide spam can suspend the entire Workspace and revoke admin access | knowledge.workspace.google.com/admin/gmail/spam-and-abuse-policy-in-gmail | undated | high |
| ToS-breach suspensions are unrecoverable, even by Google support | support.google.com/a/answer/1110339 | undated | high |
| Gmail's IPv6 path has its own rejection (550-5.7.1) and requires PTR + matching AAAA | support.google.com/mail/answer/81126 | undated | high |
| Google publishes no cold-email volume, warm-up or mailbox-per-domain guidance | support.google.com/a/answer/166852 + /mail/answer/81126 | undated | high |
| Exchange Online: 10,000 recipients/day/mailbox and 30 msgs/min, both non-increasable | learn.microsoft.com/.../outbound-spam-sending-limits-troubleshoot | undated | high |
| TERRL = 500 × (licences^0.7) + 9,500; new-tenant ramp 10% (<31d) / 25% (31-60d) / 100% (>60d); no alert | techcommunity.microsoft.com/.../4372797 | 2025-02-24, upd. 2026-08-13 | high |
| TERRL breach blocks **all** tenant users from external sending (550 5.7.233) | techcommunity.microsoft.com/.../4372797 + Learn troubleshoot page | undated | high |
| TERRL quota calculation changes rolling out from 2026-09-14 for "certain tenants" | techcommunity.microsoft.com/.../4372797 | upd. 2026-08-13 | medium |
| **The 2,000/day per-mailbox External Recipient Rate Limit is cancelled indefinitely** | techcommunity.microsoft.com/.../4483498 and /4114733 | 2026-01-06 | high |
| Microsoft applies undisclosed spam thresholds "for individual users and the entire organization" | learn.microsoft.com/.../outbound-spam-protection-about | undated | high |
| Microsoft advises segregating bulk mail onto a dedicated subdomain (domain-level reputation) | learn.microsoft.com/.../outbound-spam-protection-about | undated | high |
| Bulk email is "not a supported use" of Exchange Online, permitted "best-effort" only | learn.microsoft.com/.../outbound-spam-protection-about | undated | high |
| Restricted user: NDR 5.1.8, Restricted entities page, unblock within 1h (max 24h) | learn.microsoft.com/.../outbound-spam-restore-restricted-users | undated | high |
| 550 5.7.705 is a tenant-level block invisible on the Restricted entities page, needs a support case | learn.microsoft.com Q&A 5827509 | undated | low |
| High-risk pool triggers are spam verdict and missing A+MX records — **not tenant age** | learn.microsoft.com/.../outbound-spam-high-risk-delivery-pool-about | undated | high |
| Outbound pool used is readable via Message trace `OutboundIpPoolName` | learn.microsoft.com/.../outbound-spam-high-risk-delivery-pool-about | undated | high |
| 2a01:111:f403::/48 is a published M365 outbound range (IDs 9, 10); our pilot IP is inside it | learn.microsoft.com/.../urls-and-ip-address-ranges | undated | high |
| Tenant creation region, not client network, determines the outbound datacenter/IP | learn.microsoft.com Q&A 4659938 | undated | low |
| Asian IPs place ~22 points below US IPs to US recipients; effect strongest at Microsoft | inboxkit.com/learn/us-ip-benefits-guide | undated | low |
| **InboxKit markets US/North American provisioning for its Microsoft 365 mailboxes** | inboxkit.com/learn/us-ip-benefits-guide | undated | high |
| SMTP AUTH basic auth: unchanged to Dec 2026; off by default end of Dec 2026 (admin re-enable); unavailable for new tenants after; final date announced H2 2027 | techcommunity.microsoft.com/.../4489835 | 2026-01-27 | high |
| The March 1 / April 30 2026 SMTP AUTH dates were superseded | techcommunity.microsoft.com/.../4114750 | upd. 2026-01-27 | high |
| Post-cutoff error 550 5.7.30; HVE keeps basic auth to Sept 2028 but is internal-only | tiagoscarvalho.com/exchange-online/smtp-basic-auth-migration | 2026-03-31 | medium |
| Smartlead has no bulk Outlook connect — OAuth required per connection | helpcenter.smartlead.ai/en/articles/207 | undated | high |
| M365 OAuth needs per-user "Authenticated SMTP and IMAP" enabled + 20-30 min propagation | helpcenter.smartlead.ai/en/articles/207 | undated | high |
| **InboxKit caps Google and Microsoft at 5 mailboxes/domain; Azure at 100** | docs.inboxkit.com/buy-mailboxes-18118371e0 | undated | high |
| **InboxKit forbids mixing platforms on one domain** | docs.inboxkit.com/buy-mailboxes-18118371e0 | undated | high |
| InboxKit: Google warms in 14-16 days, Microsoft in 17-21 | inboxkit.com/learn/best-email-infrastructure-2026 | undated | medium |
| InboxKit: per-mailbox practical rate is the same on both platforms (30-50/day) | inboxkit.com/learn/email-sending-limits-google-microsoft | undated | high |
| InboxKit: "Each domain handles ~50 emails/day safely" | inboxkit.com/learn/email-infrastructure-setup-guide | undated | medium |
| InboxKit Azure SKU: 100 mailboxes/domain at ~2 cold + 5 warm-up each, $30/domain | help.inboxkit.com/en/articles/3 + inboxkit.com/pricing | undated | high |
| InboxKit warm-up ramps 2 → 40/day, isolated per mailbox, $3/mailbox/mo | inboxkit.com + /learn/inboxkit-pricing | undated | high |
| Smartlead `enable_ai_esp_matching` pairs leads to accounts by provider | api.smartlead.ai/api-reference/campaigns/update-settings | undated | high |
| **Smartlead ESP matching is a preference: surplus non-matching mailboxes are used anyway** | helpcenter.smartlead.ai/en/articles/72 | undated | high |
| Instantly provider matching waits for a matched account and supports "Do Not Send" routing | help.instantly.ai/en/articles/7044069 | 2026-07-07 | high |
| Instantly: ESP matching can reduce sending volume and may not reach the daily limit | help.instantly.ai/en/articles/7044069 | 2026-07-07 | high |
| ESP matching is inert with a single-platform sender pool | semanticmastery.com/instantly-cold-email-success-without-provider-matching/ | 2025-08-22 | high |
| Smartlead's "Gmail 50 / Outlook 50" is attributed to Google and Microsoft, who publish no such figure | api.smartlead.ai/core/email-accounts | undated | high |
| Smartlead's warm-up floor for campaign linkage is 14 days; no per-platform difference published | api.smartlead.ai/guides/campaign-setup | undated | high |
| Validity: Microsoft inbox placement 77.4% (spam 15.1%, missing 7.5%); global average 87.2% | validity.com 2026 Benchmark Report | March 2026 | high |
| Validity: B2B placement fell 1.3pts at hosting platforms, 5.8pts at filtering companies | validity.com 2026 Benchmark Report | March 2026 | high |
| Validity predicts Gmail placement will decline through 2026 as engagement weighting rises | validity.com 2026 Benchmark Report | March 2026 | medium |
| LiteMail split test: GWS→Gmail 96.2% vs MS365 88.4%; MS365→corporate Exchange 89.3% vs GWS 71.4% | litemail.ai/blog/cold-email-inbox-google-vs-microsoft-2026 | undated | low |
| Winnr (500+ accounts): GWS→Gmail 94-96%, MS365→Gmail 85-88%, MS365→Outlook 92-95%, GWS→Outlook 84-87% | leadyra.com/google-workspace-vs-microsoft-365-vs-smtp-which-delivers-better | 2026-08-18 | low |
| MailDeck (833.9K inboxes): Outlook 15-25% below Google on identical lists; gap narrows to 8pts on Microsoft-heavy domains | maildeck.co/blog/microsoft-365-vs-google-workspace-cold-email | undated | low |
| MailDeck spec: Google 18-22/inbox/day at 5/domain; Outlook Premium 8-10 at 100/domain | maildeck.co/blog/... | undated | low |
| ScaledMail: Google 2/domain at 15-25 sends; Microsoft up to 25/domain at 5-10; M365 warm-up 30-45 days | scaledmail.com/blogs/google-workspace-vs-microsoft-365 | 2026-07-13 | low |
| Maildoso recommends 15 cold sends/mailbox/day — "many mailboxes, low volume each" | maildoso.ai/blog/alternatives/mailforge | 2026-07-13 | low |
| Infraforge: 2-3 mailboxes/domain, ≤30 cold sends/mailbox/day, ≤20 warm-up/day | help.salesforge.ai/en/articles/10333587 | undated | low |
| Warmy: warm-up moved below-40% M365 senders 5% → 92% over 30 days; above-70% gained 1-2pts | warmy.io/blog/.../outlook-seed-list-ms365-report/ | 2026-06-19 | low |
| SNDS covers only consumer Outlook.com/Hotmail, not Microsoft 365 business tenants | warmy.io/blog/.../outlook-seed-list-ms365-report/ | 2026-06-19 | high |
| Outlook.com high-volume rule: 5,000+/day to consumer Microsoft domains needs SPF+DKIM+DMARC; 550 5.7.515 from 2025-05-05 | support.microsoft.com "Fix NDR 550 5.7.515"; techcommunity.microsoft.com/.../4399730; postmaster.outlook.com/policies.aspx | 2025 | high |
| Once a domain crosses the high-volume threshold, the requirement persists below it | learn.microsoft.com Q&A 5877426 | undated | low |
| Seed tests systematically over-predict placement at gateway-filtered corporate M365 domains | inboxstack.com/blog/inbox-placement-rates-by-esp | 2026-05-29 | low |
| US B2B recipient ESP mix (the two vendor estimates are inverted) | inboxkit.com/learn/email-infrastructure-us vs litemail.ai/blog/... | undated | low |
| Hypertide, Premium Inboxes, Mission Inbox publish no per-domain or per-mailbox numbers | realgoodgtm.com/best-cold-email-infrastructure-tools | 2026-06-22 | no evidence found |
| Instantly publishes no numeric per-inbox cap and no Google-vs-Outlook difference | help.instantly.ai/en/articles/16034903-deliverability-guide | 2026-07-23 | no evidence found |
| No documented new-tenant high-risk-pool probation period | learn.microsoft.com/.../outbound-spam-high-risk-delivery-pool-about | undated | no evidence found |
| Whether one InboxKit domain = one Microsoft 365 tenant | InboxKit docs/help, searched 2026-09-18 | — | no evidence found |
| Any independent (non-mailbox-vendor) test of Google-sender vs Microsoft-sender placement | searched 2026-09-18 | — | no evidence found |

---

## Where sources disagree

1. **Trial-tenant TERRL: 500 or 5,000 external recipients/day.** The Exchange Team blog says 500
   (techcommunity.microsoft.com/.../4372797, upd. 2026-08-13); the current Learn page says
   *"Trial organizations have a default limit of 5,000 external recipients per day"* (undated);
   BleepingComputer reports 5,000 (2026-01-06). Both are Microsoft. Moot for us — we must not be on
   trial tenants either way — but **plan against 500 and add "are these paid, non-trial tenants?"
   to the InboxKit questions.**

2. **Mailboxes per domain: InboxKit contradicts itself three ways** — hard cap 5 (API), 1-5 (FAQ),
   *"2-3 is the safe maximum"* (setup guide), 3-5 (agency guide). **We hold the domain-day total
   (50) constant at 5 × 10, more conservative per domain than their own 3 × 30-40 = 90-120.** A
   vendor that cannot keep its recommendation stable across four pages is not one to defer to.

3. **Whether Microsoft's per-inbox rate should differ from Google's.** InboxKit says no explicitly;
   MailDeck (8-10 vs 18-22), ScaledMail (5-10 vs 15-25) and InboxKit's own Azure SKU (~2/day) say
   yes, roughly 2:1. **We side with the majority and with the pilot.** Note the vendor with the
   weakest incentive to differentiate — InboxKit charges $3 for both — is the one claiming parity.

4. **Google warm-up length: 14 to 30 days.** Smartlead's API says 14 minimum, its blog 30, its
   deliverability guide 21-42; InboxKit 14-16; MailDeck 15-25; ScaledMail 21-30. **14 for Google,
   with the 28-day pre-send window from the existing ramp still in front of it.**

5. **Microsoft warm-up length: 17-45 days, or 3-7.** InboxKit (17-21) and ScaledMail (30-45) say
   Microsoft warms *slower*; MailDeck says dramatically faster (3-7 days, because *"Outlook Premium
   inboxes... inherit Microsoft's established IP reputation"*) — and sells Outlook at $0.30-0.40 an
   inbox. **Side with the slower figure: our pilot's Microsoft mailbox failed on day 0, which is
   evidence against inherited reputation.**

6. **Which platform is better in the abstract.** MailDeck, InboxKit, LiteMail and Winnr put Google
   ahead overall while agreeing Microsoft wins at Microsoft recipients; one practitioner review
   claims the reverse on open-rate evidence the playbook disqualifies. **No real conflict once you
   split by recipient — the aggregate question is the wrong question, and every source that splits
   agrees.**

7. **US B2B recipient ESP mix.** InboxKit: Google 45-55%, Microsoft 30-40%. LiteMail: Microsoft
   45-50%, Google 35-40%. Exactly inverted. **Neither is usable — measure our own MX split (§6.4
   item 6).**

8. **Does warm-up help?** The playbook found no provider-published or independently measured
   evidence and recorded Google's enforcement against warm-up vendors. Warmy now supplies the first
   quantitative dataset, and it partly agrees with the sceptics: healthy senders gain 1-2 points,
   broken ones 45-87. **Warm-up is better-evidenced as rehabilitation than as preparation. Keep it
   — it is free and the ramp depends on it — but stop expecting it to be what makes new mailboxes
   land.**

9. **SMTP AUTH deadline.** litemail.ai says *"Microsoft deprecated SMTP Basic Authentication in
   2025"*; several blogs still cite March/April 2026. Microsoft's 2026-01-27 post supersedes all of
   them. **Plan against end-of-December 2026 (off by default, re-enableable) and an H2-2027
   announcement.**

---

## Changes to the current plan

Against `../process/13-email-capacity-ramp.md` and the playbook's checklist.

| # | Change | From → To | Reason and source |
|---|---|---|---|
| 1 | Mailboxes per domain | 4 → **5** | InboxKit's cap is 5; a domain costs $10.46 plus a reputation surface, and the 5th mailbox at 10 sends/day keeps the domain-day total at 50 — InboxKit's own safe figure (inboxkit.com/learn/email-infrastructure-setup-guide, undated). M3AAWG's anti-snowshoe position also favours fewer, longer-held domains (playbook §1.10). Fleet target falls from 33 domains to ~26 for the same mailbox count |
| 2 | Per-mailbox rate becomes provider-specific | 10 both → **Google 10, Microsoft 5** | Three vendors independently put Microsoft at ~half Google's safe rate (maildeck.co, undated; scaledmail.com, 2026-07-13; InboxKit's Azure SKU at ~2/day, help.inboxkit.com/en/articles/3). Validity puts Microsoft placement at 77.4% vs 87.2% global (March 2026). Our 2026-09-17 pilot put a Microsoft send in SPAM with full authentication passing |
| 3 | Warm-up becomes provider-specific | 14 days both → **Google 14, Microsoft 21** | InboxKit publishes Google 14-16 vs Microsoft 17-21 (inboxkit.com/learn/best-email-infrastructure-2026, undated); Warmy's M365 curve still climbs at day 30 (2026-06-19). `fleet.smartlead_pool`'s `days_in_warmup >= 14` gate needs a per-platform variant |
| 4 | Remove the 2,000/day external recipient limit | live constraint → **cancelled** | *"being canceled indefinitely at this time"* (techcommunity.microsoft.com/.../4483498, 2026-01-06; originating post /4114733 marked CANCELLED). Playbook §6.2 and the ramp doc are both now wrong |
| 5 | Correct checklist item 50 on ESP matching | "ESP matching on, so Gmail leads get Google mailboxes and Outlook leads get Microsoft ones" → **"ESP matching on as a preference; the hard platform rule lives in our dispatcher"** | Smartlead's own doc: once matched leads run out, *"those 8 Outlook accounts will be used to send emails to the remaining Gmail leads"* (helpcenter.smartlead.ai/en/articles/72, undated). Smartlead has no "do not send" rule; Instantly does. Microsoft → Gmail is the cell our pilot failed, so it must be blocked in `fleet.py` pool selection |
| 6 | Single-platform domains are a vendor constraint, not a preference | implicit → **explicit** | *"All mailboxes on a given domain must use the same platform"* (docs.inboxkit.com/buy-mailboxes-18118371e0, undated) |
| 7 | Batch-1 purchase | 60/40 by mailbox → **6 Google domains + 3 Microsoft domains (30 G + 15 M, $229.14)** | Highest steady-state volume of the mixed options at equal cost (375 vs 350/day), keeps a measurable Microsoft arm above the 3-5-per-provider floor ESP matching needs, caps hand-OAuth at 15 logins (§6.2-6.3) |
| 8 | Batch-2 purchase is gated on measurement | "Wave 2: 65 more" → **hold $250 for the §6.4 decision rule** | The pilot produced one failed cell of four and three untested ones. Buying 20 more Microsoft mailboxes before testing Microsoft → Microsoft spends against an unmeasured hypothesis |
| 9 | Add Microsoft → M365 and Google → M365 to the probe | two cells → **four** | The cell that decides the Microsoft arm has never been tested, and it is the one every vendor dataset says Microsoft wins (§3.1, §6.4) |
| 10 | Raise the tenant region with InboxKit | not in the plan → **blocking question for batch 2** | Our tenant is South India (`PROD.OUTLOOK.COM INDP287`, outbound `2a01:111:f403:c409::2`) while InboxKit markets *"Microsoft 365 accounts at $2.50/mo are similarly provisioned on US/North American infrastructure"* and publishes a 12-18% penalty for Asian IPs, *"most pronounced with Microsoft Outlook"* (inboxkit.com/learn/us-ip-benefits-guide, undated). Most plausible cause of the pilot result, and fixable by the vendor rather than by us |
| 11 | Confirm tenant isolation with InboxKit | assumed "one isolated tenant per domain" → **verify** | No InboxKit document says it for M365. It decides whether a `550 5.7.705` costs 5 mailboxes or all of them (§2.4-2.5). If tenants are shared, cap the Microsoft arm regardless of placement |
| 12 | Confirm mailboxes are paid, non-trial | not in the plan → **before order** | Google trial: 500/day and 500 external recipients/day, lifting only after $100 cumulative and *"up to 75 days"* (support.google.com/a/answer/166852). Microsoft trial tenants: 500 or 5,000/day and NDR `550 5.7.232`. Playbook item 42 says don't use trials; this adds "and verify it" |
| 13 | Soften the SMTP-AUTH deadline, but name the real dependency | "tenants must exist before the December SMTP AUTH deadline" → **off-by-default with admin re-enable; the dependency is InboxKit's admin** | End of Dec 2026 is off-by-default for existing tenants, not removal; the removal date is announced in H2 2027 (techcommunity.microsoft.com/.../4489835, 2026-01-27). Moot for Smartlead anyway, which needs OAuth for Outlook regardless |
| 14 | Add `OutboundIpPoolName` to the weekly Microsoft check | not in the plan → **weekly** | One Message-trace field distinguishes the normal outbound pool from the high-risk pool, which no seed test can do (learn.microsoft.com/.../outbound-spam-high-risk-delivery-pool-about, undated) |
| 15 | Measure our own audience MX split | vendor estimates → **our data** | The two vendor estimates are inverted (§3.2). Attio's Available companies already hold the answer, and it is the input to every future split decision |
| 16 | Report reply rate per thousand delivered, split by recipient MX family | aggregate reply rate → **split** | With tracking off this is the only honest placement proxy, and the aggregate actively hides a single-provider failure (getle.ad/blog/gmail-vs-outlook-deliverability, 2026-08-13) |
| 17 | Record the "more inboxes per domain" route as InboxKit's Azure SKU | open question → **answered** | Density is capped at 5 on both M365 and Google. The 100-per-domain product is Azure at $30/domain, ~2 cold + 5 warm-up per mailbox (help.inboxkit.com/en/articles/3; inboxkit.com/pricing, undated). Different reputation profile, out of scope for this batch, but it is the honest answer to the CEO's question |

**Unchanged and reconfirmed:** 10 sends/mailbox/day for Google; tracking off and plain text; DMARC
at `p=none` first; one warm-up engine only, never InboxKit's alongside Smartlead's; weekly seed
tests as the only view into M365 business placement; bounce above 3% or placement below 80% pauses
the domain; domains held long, never rotated on a schedule.
