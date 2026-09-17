# Managed Google Workspace and Microsoft 365 mailboxes for Smartlead (2026-09-17)

Replace Inbox Insiders (Lead Gen Jay) as the mailbox supplier for Nairon AI's US
property-management cold email, sending through Smartlead.

**Target shape**, from `context/process/jay-mailbox-handoff.md`: **150 to 220
mailboxes on about 30 domains, 5 to 8 per domain, 10 to 15 sends per mailbox per
day after warm-up**, SMTP/IMAP credentials as a CSV (our `fleet connect --csv
--apply` path) or OAuth, BCC to `crm@naironai.com` per mailbox, SPF/DKIM/DMARC
done for us.

**Scope:** real **Google Workspace and Microsoft 365** mailboxes from a managed
provider. Same job as Inbox Insiders, done better: faster provisioning,
responsive support, bulk credential export, domain ownership or a clean transfer,
and a Smartlead connect path. Private-SMTP-only vendors appear as one comparison
block at the end and nowhere else.

**Trigger:** support unresponsive for 16 hours while outreach was blocked, and
uploads that never landed in Smartlead. Price is a constraint; reliability is the
binding one. The benchmark to beat is the incumbent's **$3.50 per Workspace
mailbox per month, 30 sends/day, 1 domain per 3 mailboxes**.

Method: public sources only, no accounts, no trials, no forms. Every fact carries
a URL and a date. Where a vendor does not state something publicly this document
says "not documented" rather than guessing.

**Source-integrity warning, and it matters more here than in any category I have
researched.** Almost every "honest review" and "what Reddit says" page about these
vendors is published by a direct competitor. Confirmed competitor-owned review
properties encountered: `mailforge.ai`, `infraforge.ai`, `primeforge.ai` and
`salesforge.ai` (all Salesforge); `maildoso.ai/blog/tools/*` (Maildoso);
`inboxkit.com/learn/*` and `/compare/*` (InboxKit); `puzzleinbox.com/blog/*` and
`/community/*` (Puzzle Inbox); `scaledmail.com/blogs/*`; `inframail.io/blog-detail/*`;
and `litemail.ai/blog/litemail-review-2026`, which is **Litemail reviewing itself**
and inflating its own review count. `aerosend.io` also competes but discloses it
plainly and is the most methodical source found. `thegtmdirectory.com` and
`moderninbound.com` read as AI-generated. **Every such citation below is labelled
competitor-published.** Where a competitor concedes a rival's strength, that is
treated as the strongest available evidence; where one attacks a rival, it is
treated as a question to put to the vendor, not a finding.

---

## (a) Verdict, one screen

### The two facts that decide the shape

**1. Smartlead cannot bulk-connect Outlook. At all.** Smartlead's own help centre:
*"Note: Bulk uploading Outlook accounts is currently unavailable because Outlook
requires authentication via OAuth for each connection"* and *"Outlook requires
OAuth authentication for each connection individually. Bulk CSV upload is not
supported for Outlook accounts at this time."*
(https://helpcenter.smartlead.ai/en/articles/207-how-to-connect-outlook-email-account-via-oauth,
fetched 2026-09-17)

So the Microsoft half of the fleet can only be bulk-connected by **SMTP/IMAP app
password**, never by OAuth. Anything else is 96 to 220 individual browser consent
flows.

**2. Microsoft turns that credential path off by default at the end of December
2026, and only a tenant administrator can turn it back on.** Microsoft's Exchange
team, updated 2026-01-29: *"Now to December 2026: SMTP AUTH Basic Authentication
behavior remains unchanged. End of December 2026: SMTP AUTH Basic Authentication
will be disabled by default for existing tenants. **Administrators will still be
able to enable it if needed.** New tenants created after December 2026: SMTP AUTH
Basic Authentication will be unavailable by default."*
(https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835,
updated 2026-01-29)

Put those together and the Microsoft half of this fleet has two hard requirements
that eliminate most of the market: **we must hold the M365 tenant admin console**,
and **the tenants must exist before the end of December 2026**. That is a ~14-week
deadline, and it is the single most time-sensitive thing in this document.

### The top 3

1. **InboxKit (inboxkit.com), the recommendation.** The only vendor that
   documents **auto-generated app passwords, a full Google Workspace or Microsoft
   365 admin console per domain, a Smartlead-formatted bulk CSV, and a REST API**
   together, on both substrates, at **$2.50 to $3.00 per mailbox**. Official
   Google Cloud partner, one isolated tenant per domain, Dubai-run by a named CEO.
2. **Zapmail (zapmail.ai), the second vendor, Google side only.** Real Workspace
   seats, one workspace per domain, three credential CSVs including app passwords,
   a native Smartlead export in UI and API, and an explicit **no-fee domain
   transfer-out** policy. Disqualified from the Microsoft half by its own docs.
3. **Premium Inboxes (premiuminboxes.com), the ownership fallback.** Real
   Workspace and 365 seats at $3.50 with **your own domains at your own
   registrar**, which is the cleanest ownership position in the set, plus the
   largest review base. Fails the automation criterion outright: no API, and by
   design they log into your Smartlead rather than hand you a CSV.

### The recommendation at 150 to 220 mailboxes

**Buy InboxKit direct, and split the fleet roughly 60% Google Workspace / 40%
Microsoft 365. Register all 30 domains at our own registrar and bring them.**

At 220 mailboxes that is **about $576 per month all-in, $2.62 per mailbox**,
**25% below the incumbent's $770 per month** for the same count, while gaining
admin console access, domain ownership, a second substrate and 24/7 support.

Three reasons for this shape:

- **Buy direct, never through Smartlead's marketplace.** The same InboxKit
  mailboxes bought inside SmartSenders cost **$4.50 instead of $2.50**, cap at
  **5 mailboxes per domain** (so 220 needs 44 domains, not 30), are
  *"exclusive to Smartlead and non-transferable"*, cannot have mailboxes added
  after purchase, and **the domain and all its mailboxes expire together at month
  12 with no renewal** (https://helpcenter.smartlead.ai/en/articles/419-google-and-outlook-mailboxes-by-inboxkit-full-admin-access-to-google-and-outlook
  and https://helpcenter.smartlead.ai/en/articles/255-smartsenders-step-by-step-walkthrough,
  fetched 2026-09-17). Direct is 44% cheaper and keeps everything.
- **Own the domains ourselves.** Cloudflare Registrar at cost, about $10.46/year
  for a .com, $26/month for all 30. Every ownership trap in this document, the
  incumbent's §7.1 included, disappears the moment we are the registrant.
- **Split, but weight Google.** ESP matching argues for both substrates, and two
  vendors on two substrates is the actual answer to "our single supplier went
  silent for 16 hours". Weight Google because Google publishes a rule we can
  measure ourselves against, while Microsoft states in writing that *"using
  Microsoft 365 to send bulk email isn't a supported use of the service, and is
  permitted only on a 'best-effort' basis"* and that *"We don't advertise the
  exact limits so spammers can't game the system"*
  (https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-protection-about,
  fetched 2026-09-17).

**The resilience plan, staged:** InboxKit carries both substrates first. Once the
Google side is proven, move 30 to 50 Google mailboxes to Zapmail as a second
vendor. That gives two substrates and two suppliers without betting the launch on
an unproven second relationship.

### Why not the others, in one line each

- **Primeforge** has the best-verified company in the set (Salesforge OÜ, Estonian
  registry 16760351) and the strongest admin story (Super Admin plus self-service
  Domain-Wide Delegation), but it is **OAuth-only and says so twice**, and its CSV
  ships SMTP fields it tells you not to use.
- **ScaledMail** caps Google at **2 to 4 mailboxes per domain**, which turns our
  30 domains into 55 to 74, and carries an unrebutted allegation that its $3.50
  Google seats are India-sourced reseller tenants.
- **Hypertide** is $3.30 with no minimums, and publishes **four mutually
  contradictory sending-capacity numbers for the same SKU on the same day**, has
  no published legal entity, and exactly **one** Trustpilot review.
- **DIY Google** costs $7.12/mailbox and, decisively, **app passwords cannot be
  created by API**, the Admin SDK ASP resource has only delete, get and list
  (https://developers.google.com/workspace/admin/directory/reference/rest/v1/asps,
  fetched 2026-09-17). That is 220 manual browser sessions.

---

## (b) Comparison table, the seven criteria

Yes / partial / no, with the note that makes the call. Weighted per the brief:
tenant sourcing, time to first send, daily limit, **bulk credential export**,
domain ownership, support evidence, price.

| Criterion | **InboxKit** | **Zapmail** | **Premium Inboxes** | **Primeforge** | **ScaledMail** | **Hypertide** | **Inbox Insiders (baseline)** |
|---|---|---|---|---|---|---|---|
| **1. Tenant sourcing** | **Yes**, real GWS Business Starter + M365, **official Google Cloud partner**, US IPs, **one isolated tenant per domain** | **Partial**, real GWS + M365, 1 domain per workspace, but an **unanswered India-reseller allegation** on its own Trustpilot | **Partial**, real GWS + M365, *"No farmed accounts. No grey-market tricks"*; partner status and tenant model **not documented** | **Yes**, real GWS + M365, **1 tenant per domain**, explicit *"No loopholes. No EDU tricks"*; reseller status **not documented** | **Partial**, real GWS + M365; competitor alleges **India-sourced Google tenants at $3.50**, unrebutted | **Partial**, real Google seats plus "Entra" Azure tenants; own FAQ says Azure *"is normally very sensitive to outbound, but Hypertide has a way around that"* | **No**, GWS pooled in **tenants they control**; M365 tier is 49 mailboxes/domain at 5 sends/day |
| **2. Time to first send** | **Yes**, 60 s to 10 min claimed; ~48 h via the Smartlead route | **Yes**, 10 min, independently corroborated by a competitor | **Partial**, 12 h standard / 6 h priority per the delivery policy; homepage says "<6h", contradicting it | **Partial**, 30 min claimed; most recent Trustpilot review reports **3+ days for 10 mailboxes** | **No**, 24-72 h published, "2-4 business days" on the homepage; a competitor who bought calls it the slowest in the market | **Yes**, 4-6 h; **3-5 days if you bring your own domains** | **No**, "47 minutes" in marketing, Terms §3.1 say *"Setup takes days, not hours"* and §3.2 promise no turnaround |
| **3. Daily limit allowed** | **Yes**, 15-25/day recommended | **Yes**, no cap; throttling above 50-60/day | **Partial**, **not documented** anywhere | **Yes**, 30/day recommended, max 100 | **Partial**, Google 25/day fine; **Outlook and SMTP capped at 10**, the floor of our range | **No**, four numbers on one site: 2/day, ~4.4, 6, 12 | **Yes** GWS (30). **No** M365 (**5/day**) |
| **4. Bulk app-password export** | **Yes**, auto-generated app passwords, **Smartlead-format bulk CSV** with SMTP/IMAP pre-filled, REST API + webhooks, **admin console per domain** | **Partial**, 3 CSVs incl. app passwords for Google; **explicitly none for Microsoft**: no SMTP/IMAP, no app passwords, no login | **No**, *"We don't just send you a CSV"*; they log into your Smartlead for you. No public API | **No**, *"All mailboxes are OAuth-based and cannot be connected via SMTP/IMAP"*; the CSV ships unusable SMTP fields. Mitigated by Super Admin + Domain-Wide Delegation | **Partial**, structured CSV for 30+ inboxes, real REST API; the mailbox-credentials endpoint schema is **empty**, and auto-upload wants your Smartlead **and registrar** passwords | **Partial**, *"Standard SMTP/IMAP credentials are included too"*, OAuth or SMTP upload; "Full API access" sold with **no docs found** | **Partial**, export claimed, auto-upload is Instantly/EmailBison only; **on GWS you cannot sign in at all (§14.2)** |
| **5. Domain ownership** | **Partial**, bring your own from any registrar (our plan); registrant terms for domains bought through them **not documented** | **Yes**, *"You fully own any domain"*, **no transfer-out fee**; 60-day age, mailboxes deleted first, pre-warmed ineligible; **nameservers locked to them** while in service | **Yes, best in set**, *"You bring your own domains"*, registered at Porkbun/GoDaddy/Cloudflare in your name | **Yes**, *"full control over your domains, the same as if you had purchased from another registrar"*; domain **connection fee not documented** | **Partial**, BYO supported via API (`provider: "other"`), but that means handing over registrar credentials; no reachable terms of service | **Partial**, BYO free; they run **their own nameservers**; best-documented exit behaviour in the set (**18-day Layover + free reply Relay**) | **No**, Terms §7.1: *"Managed Domains are ours... our property"*, contradicting the homepage. §5.2 deletes mailboxes on cancel. §8.4 lets them resell our domains |
| **6. Support evidence** | **Yes**, 24/7 chat, email, phone; **sub-4h priority, sub-1h enterprise Slack SLA**. Counterweight: one third party measures ~12 h | **Partial**, no SLA, best-attested support here (sub-5-min, named agents, weekends). **Replies to 0% of negative reviews** | **Partial**, 100% negative-review reply rate within 24 h, but Trustpilot's own summary cites *"accounts being deleted without explanation and slow response times... particularly for larger-scale clients"*. Slack gated to 1,250+ inboxes | **Partial**, 24/5 chat, 2-min average per ToS; no uptime SLA, no status page, **8 Trustpilot reviews** | **Partial**, **dedicated Slack on every package**, praised in unprompted reviews; a competitor's 60-day test measured 36 h by email | **No**, 24/7 claimed, no SLA, no status page, no chat widget, **1 Trustpilot review at 3.2** | **No**, the only published figure is Terms §23.1: *"we respond within 3 business days"*. Liability capped at one month of fees or $100 |
| **7. All-in, 220 mailboxes** | **$576/mo · $2.62** | **$685/mo · $3.11** (yr 1) · **$1,125-1,625 yr 2** | **$796/mo · $3.62** | **$862/mo · $3.92** | **$770/mo · $3.50** (but 55-74 domains) | **$752/mo · $3.42** + $500 upfront | **$770/mo · $3.50** + $660 setup + 74 domains |

**No vendor in this category publishes an uptime SLA or a status page.** Read that
as a category fact and hold it against all of them. The monitoring layer is ours
to own regardless; InboxKit's InfraGuard is the only bundled answer.

---

## Cross-cutting substrate evidence

### Microsoft 365: the credential deadline

| Fact | Source | Date |
|---|---|---|
| SMTP AUTH basic auth unchanged to Dec 2026; **disabled by default** for existing tenants end of Dec 2026, **admins can re-enable**; **unavailable by default for tenants created after Dec 2026** (Microsoft does *not* say admins can re-enable on those); final removal announced H2 2027 | https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835 | updated 2026-01-29 |
| The earlier plan (100% rejection by 2026-04-30) was **cancelled three days before it started**. A lot of 2026 vendor content still repeats the dead March 2026 date, treat any vendor that does as not current | https://techcommunity.microsoft.com/blog/exchange/exchange-online-to-retire-basic-auth-for-client-submission-smtp-auth/4114750 ; https://www.neowin.net/news/microsoft-delays-exchange-online-feature-deprecation-after-feedback-from-it-admins/ | updated 2026-01-27 ; 2026-01-27 |
| The re-enable is documented and scriptable: `Set-TransportConfig -SmtpClientAuthenticationDisabled $false` org-wide, `Set-CASMailbox -SmtpClientAuthenticationDisabled $false` per mailbox, with a documented bulk loop | https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/authenticated-client-smtp-submission | fetched 2026-09-17 |
| **Two blockers on that same page:** *"If security defaults is enabled in your organization, SMTP AUTH is already disabled in Exchange Online. To use SMTP AUTH, you need to disable security defaults"* and an authentication policy disabling basic auth overrides the mailbox setting | same | fetched 2026-09-17 |
| **Smartlead cannot bulk-import Outlook**: OAuth is required per connection individually; an admin must also tick Authenticated SMTP and IMAP per mailbox first, ~20-30 min to propagate | https://helpcenter.smartlead.ai/en/articles/207-how-to-connect-outlook-email-account-via-oauth | fetched 2026-09-17 |
| Microsoft states bulk email is **not a supported use** of the service and enforces with **undisclosed** thresholds | https://learn.microsoft.com/en-us/defender-office-365/outbound-spam-protection-about | fetched 2026-09-17 |
| Per mailbox: 10,000 recipients/day, 30 messages/minute, **1,000 non-relationship recipients/day** (which is exactly what cold email is) | https://learn.microsoft.com/en-us/office365/servicedescriptions/exchange-online-service-description/exchange-online-limits | fetched 2026-09-17 |
| **Tenant External Recipient Rate Limit ramps for new tenants: 10% of quota under 31 days old, 25% at 31-60 days, 100% after 60.** A revision to the formula for "certain tenants" began rolling out **2026-09-14** and is not documented | https://techcommunity.microsoft.com/blog/exchange/introducing-exchange-online-tenant-outbound-email-limits/4372797 | updated 2026-08-13 |
| High Volume Email is not an escape hatch: *"HVE accounts cannot be used for external email delivery"* | https://learn.microsoft.com/en-us/Exchange/mail-flow-best-practices/high-volume-mails-m365 | fetched 2026-09-17 |
| Business Basic shows **$6.00/user/mo** on Microsoft's live US page, but three independent 2026 sources report list rose to **$7.00 on 2026-07-01**. Exchange Online Plan 1 at $4.00 is third-party only (Microsoft's page blocks automated fetch) | https://www.microsoft.com/en-us/microsoft-365/business/microsoft-365-business-basic ; https://sagesolutionsllc.net/blog/microsoft-365-price-increase-2026/ ; https://urbanit.com/insights/exchange-online-plan-1-vs-business-basic/ | fetched 2026-09-17 ; 2026-09-01 ; 2026-05-18 |

**Two things this forces on our design.** First, a per-domain tenant model means
each Microsoft domain is a tenant **under 31 days old** at launch, throttled to
10% of quota. At 8 mailboxes × 15/day that is 120/day per tenant, comfortably
inside even a throttled quota, our low per-mailbox volume is what makes
many-small-tenants work. Second, **InboxKit ships MFA enabled by default**
(https://helpcenter.smartlead.ai/en/articles/419-..., fetched 2026-09-17), which
collides head-on with Microsoft's "security defaults means SMTP AUTH is already
disabled". That is a trial gate, not a theory.

### Google Workspace

| Fact | Source | Date |
|---|---|---|
| **App passwords still work in 2026 and are explicitly carved out of the OAuth mandate**: *"You will no longer use a password for access (with the exception of app passwords)"*, and for SMTP devices *"Configure an app password for use with the device"* | https://support.google.com/a/answer/14114704 | fetched 2026-09-17 |
| App passwords require 2SV on; the option disappears on some org accounts, and **enforcing security keys as the 2SV method disables app passwords org-wide**. Google's own line: *"App passwords are discouraged"* | https://support.google.com/accounts/answer/185833 ; https://knowledge.workspace.google.com/admin/security/how-2-step-verification-works-with-legacy-apps | fetched 2026-09-17 |
| **App password creation cannot be automated.** The Admin SDK `Asp` resource exposes **delete, get and list only. There is no create method.** | https://developers.google.com/workspace/admin/directory/reference/rest/v1/asps | fetched 2026-09-17 |
| Less Secure Apps finally shut off 2025-05-01. This is what third parties confuse with app-password removal; two 2026 blogs claim app passwords are gone for Workspace and contradict Google's own live pages | https://workspaceupdates.googleblog.com/2023/09/winding-down-google-sync-and-less-secure-apps-support.html | update 2025-04-29 |
| Paid Workspace: 2,000 messages/day/user, 3,000 external recipients/day, **100 recipients per message when sent via SMTP by POP/IMAP users** | https://support.google.com/a/answer/166852 | fetched 2026-09-17 |
| Bulk-sender tier (SPF+DKIM+DMARC, one-click unsubscribe, spam rate under 0.3%) binds at **5,000+/day to personal Gmail, counted per primary domain**. The 0.3% ceiling applies at **any** volume; Google's own target is 0.10% | https://support.google.com/mail/answer/14229414 ; https://support.google.com/mail/answer/81126 | fetched 2026-09-17 |
| One tenant can hold **599 secondary domains**, each giving its users a real account, address and mailbox. A domain *alias* is the wrong tool: no separate mailbox, no separate sending identity | https://knowledge.workspace.google.com/admin/domains/add-a-user-alias-domain-or-secondary-domain | fetched 2026-09-17 |
| **No Google term prohibiting multiple tenants was found. Not documented.** There is also no tenant-creation API, so N tenants means N manual signups | (no source exists) | fetched 2026-09-17 |
| Third-party reports of Google locking **whole tenants** used for cold email through late 2025, with connections to Instantly/Smartlead/Zapmail named as a trigger signal | https://prospeo.io/s/google-workspace-cold-email | fetched 2026-09-17 |
| First-person account: 5 Workspace mailboxes on one domain suspended together at 25/day with a 4% bounce rate; 3 of 5 reinstated after 72 h, 2 permanently lost | https://puzzleinbox.com/community/google-workspace-suspended-my-account-for-cold-email-how-to-recover | 2026-03-13 |

**220 mailboxes at 15/day is 3,300 sends/day across 30 domains, about 110 per
domain**, roughly 45x below Google's per-domain bulk threshold and inside every
practitioner-safe band. **Volume is not our risk.** Our risks are the spin-up
pattern (30 domains and 220 mailboxes created in a short window is exactly what
the suspension reports describe) and tenant blast radius. Both argue for
per-domain tenant isolation and a staged rollout.

### What Smartlead needs

- `POST /email-accounts/save` takes `from_name`, `from_email`, `user_name`,
  `password`, `smtp_host`, `smtp_port`, `smtp_port_type`, `imap_host`,
  `imap_port`, plus optional `max_email_per_day`, `custom_tracking_url`, **`bcc`**
  and `signature` (https://api.smartlead.ai/api-reference/email-accounts/add-smtp,
  fetched 2026-09-17). Ports: SMTP 587 TLS or 465 SSL, IMAP 993 SSL.
- **Per-account BCC is a first-class field on create and on update**, described as
  *"BCC email address for all outgoing emails"* and *"Change BCC settings for
  compliance"* (https://api.smartlead.ai/api-reference/email-accounts/update,
  fetched 2026-09-17). **BCC is never a vendor feature.** It is ours, set through
  `fleet bcc --apply` on any mailbox we hold credentials for. Whether it applies
  to an OAuth-connected account is **not documented**, one more reason to prefer
  app passwords.
- Bulk CSV add exists in the UI
  (https://helpcenter.smartlead.ai/en/articles/12-bulk-add-email-account, fetched
  2026-09-17). Smartlead does not publish the column headers; third-party guides
  give them as `email,password,smtp_host,smtp_port,imap_host,imap_port`.
- **Smartlead's warm-up is included on every plan at no per-mailbox fee**, and
  warm-up mail does not consume the account's daily sending limit
  (https://helpcenter.smartlead.ai/en/articles/108-what-is-an-email-warm-up-and-how-does-it-work-with-smartlead,
  fetched 2026-09-17). **Never pay a vendor's warm-up add-on.** At 220 mailboxes
  InboxKit's $3/mailbox warm-up would cost $660/month, more than the mailboxes.
- Platform tier: Pro $94/mo covers 160 × 12.5/day (60,000 sends). 220 × 15/day is
  99,000, which needs Unlimited Smart at $174/mo
  (https://www.smartlead.ai/pricing, fetched 2026-09-17).

---

## (c) Per-vendor evidence

### InboxKit (inboxkit.com): recommended

**Entity and people.** *"The company was founded in 2023 and is led from Dubai,
UAE"*, alongside SendKit and Enrich in one product family; CEO **Rahul Lakhaney**,
Dubai (https://www.inboxkit.com/about, fetched 2026-09-17). A competitor names the
operating company as **Enrich Labs** (https://maildoso.ai/blog/tools/inboxkit,
2026-05-14). Headcount 13, founded 2023, US-headquartered with UAE presence
(https://exa.ai/library/organization/4xj60ckwj5n, 2025-12-25). **Same city as
Nairon**, which is worth something for support inside our own working hours.

**1. Substrate and tenant sourcing: the strongest answer in the set.**
*"InboxKit provides official Google Workspace and Microsoft 365 accounts"*, and
*"every account is a genuine Google Workspace Business Starter subscription
created through our official Google Partner program"*
(https://www.inboxkit.com/ and
https://www.inboxkit.com/resources/knowledge-base/google-workspace-accounts, both
fetched 2026-09-17). It claims to be *"the only official Google Cloud partner in
this space"*, and **two competitors repeat that claim rather than dispute it**:
*"InboxKit is an official Google Cloud and Microsoft partner. This means the
mailboxes are real business accounts with proper licenses. They are not shared
panels, non-profit accounts, or shortcuts that risk suspension"*
(https://www.primeforge.ai/blog/inboxkit-review, 2026-01-16) and *"it is the only
official Google Cloud partner in this niche"*
(https://maildoso.ai/blog/tools/inboxkit, 2026-05-14). **A competitor conceding a
rival's partner status is the most credible evidence available in this category.**

Isolation: *"Every domain gets its own isolated panel. If one domain's reputation
gets damaged, others remain unaffected"* (https://www.inboxkit.com/, fetched
2026-09-17). Stated more precisely via the Smartlead route: *"Each Google domain is
hosted under an independent Google Workspace"* and *"Each Outlook domain is
provisioned under its own MS365 tenant"*
(https://helpcenter.smartlead.ai/en/articles/419-..., fetched 2026-09-17). IPs:
*"a dedicated static US IP address from tier-1 US providers"*, permanently
assigned. Domains pre-screened: *"All domains pre-screened for blacklists and past
abuse."* DNS: SPF, DKIM (2048-bit), DMARC automatic. Tracking: pre-configured,
verify `open.domainname.com`.

Published placement: **95%** on the homepage with no methodology, no seed list, no
sample size; one marketing page says **99.2%**
(https://exa.ai/library/organization/4xj60ckwj5n, 2025-12-25), which does not
reconcile. **Treat both as marketing.** Note also the honest ceiling that applies
to every Workspace reseller including this one: *"All Inbox Kit Google Workspace
inboxes send through standard GWS infrastructure (shared sending IPs from Google's
pool)... Dedicated IPs are not available on shared-tenant Google Workspace at any
price"* (https://puzzleinbox.com/blog/inbox-kit-review-2026-honest-verdict,
2026-06-07, competitor-published).

**2. Provisioning.** *"Accounts are provisioned in under 60 seconds with full admin
access"*; *"Getting started takes less than 10 minutes"*; homepage FAQ says *"For
Google, Microsoft, and Azure mailboxes, we complete orders in 30 to 120 minutes
automatically"* (https://www.inboxkit.com/resources/knowledge-base/google-workspace-accounts
and https://www.inboxkit.com/, fetched 2026-09-17). Those three do not reconcile
either, but every one of them beats every competitor here. Bulk: *"Bulk Creation:
500+ at once"*. The Smartlead-marketplace route is slower at **~48 hours**.

**3. Bulk credential export: the decisive criterion, and InboxKit is the only
vendor that wins it on both substrates.**

*"App Passwords & 2FA: Auto-generated app passwords for seamless integration with
any SMTP-compatible sequencer"* and *"Our universal app password system works with
any SMTP-compatible platform, ensuring 100% compatibility"*
(https://www.inboxkit.com/pricing and https://www.inboxkit.com/, fetched
2026-09-17). Their Smartlead integration guide is explicit about the shape: the CSV
export *"includes email, first name, last name, app password, SMTP host/port, IMAP
host/port pre-filled for each mailbox"*, maps column-by-column onto Smartlead's
bulk-import headers, and reports a 50-mailbox upload validating in about 3 minutes
(https://www.inboxkit.com/learn/inboxkit-smartlead-integration, fetched
2026-09-17). Plus **full admin console**: *"Full admin access to Google Workspace
or Microsoft 365 with 2FA security per domain"* and an *"Official admin panel (1
per domain) with 2FA"* in every plan. API: *"Full API access with webhooks"* for
programmatic mailbox and domain management.

**Why this combination beats the price by a mile.** App passwords cover the Google
half through our existing `fleet connect --csv` path with no code change. The
admin console covers the Microsoft half two ways: we keep SMTP AUTH basic auth
enabled per mailbox past December 2026 because we are the tenant admin, and if
Microsoft removes it entirely we register our own Entra app and bulk-connect
through Smartlead's `save-oauth` endpoint. Given Smartlead has **no bulk Outlook
OAuth path at all**, no other vendor here gives us a workable Microsoft half.

**4. Ownership and exit: the one real gap.** Sold as mailboxes *"on your own
domains"* (https://www.inboxkit.com/pricing, fetched 2026-09-17), with
bring-your-own explicitly supported: *"Absolutely! Use your existing domain,
purchase a new one through our marketplace, or select from our premium aged
domains"*. **Registrant terms for domains bought through their marketplace are not
documented.** A competitor reports BYO is supported but *"does not reduce the
per-inbox price, which feels punitive"*
(https://puzzleinbox.com/blog/inbox-kit-review-2026-honest-verdict, 2026-06-07).

**Mitigation, and it is free: register all 30 domains ourselves and bring them.**
About $26/month total, and the question stops mattering.

Refunds: a competitor states *"InboxKit does not publish a free trial and operates
on a no-refund policy once mailboxes are provisioned"*
(https://maildoso.ai/blog/tools/inboxkit, 2026-05-14). **Not confirmed on an
InboxKit page**, ask. Replacement, per a competitor: free inside 14 days, then
about 50% of the original per-inbox setup
(https://puzzleinbox.com/blog/inbox-kit-review-2026-honest-verdict, 2026-06-07).

**5. Price: and the pricing page contradicts itself, so read both.**
Top of page (https://www.inboxkit.com/pricing, fetched 2026-09-17): *"One price
per mailbox, paid from your wallet. No plans, no slots, no minimum"*, **Google
$2.50/mailbox/mo, Microsoft $2.50/mailbox/mo, Azure tenant $30/tenant/mo**, billed
yearly from a wallet. The FAQ **on the same page** describes a plan model instead:
Professional $39/mo (10 included), Agency $99/mo (30), Enterprise $299/mo (100),
extras at $3.50 / $3.25 / $2.99 monthly or $3.10 / $2.70 / $2.50 annual. Warm-up is
a **$3/mailbox/month add-on**, do not buy it. Both models are costed in section
(d); the gap is about $50/month at 220. **Get the live model in writing.**

**6. Support.** *"24/7 expert technical support across all plans via live chat,
email, and phone"*, with *"Enterprise customers get a dedicated Slack channel with
less than a one-hour SLA, a dedicated success manager"* (https://www.inboxkit.com/,
fetched 2026-09-17); *"Priority support on agency and enterprise plans guarantees
sub-4-hour response times"*
(https://outreachalmanac.com/inbox-providers/inboxkit/, fetched 2026-09-17).
**No status page found. No uptime SLA published.** Independent counterweight:
*"Business-hours response, typically within 12 hours during weekdays. Weekend
tickets are common to sit until Monday"* and *"Their support team is great at
software questions but often lacks the deep technical forensic knowledge needed to
solve complex email deliverability infrastructure drops"*
(https://puzzleinbox.com/blog/inbox-kit-review-2026-honest-verdict, 2026-06-07;
https://maildoso.ai/blog/tools/inboxkit, 2026-05-14, both competitor-published).

**Even the pessimistic third-party read (12 hours on weekdays, weekends slipping
to Monday) is materially better than the incumbent's contractual 3 business
days.** Treat the sub-1-hour
Slack SLA as an enterprise term to negotiate, not a default.

**InfraGuard** is a real bundled product, not just a claim: *"24/7 blacklist
monitoring, DNS watchdog, bounce tracking & inbox placement tests. Get alerted
before problems affect your deliverability"* (https://www.inboxkit.com/, fetched
2026-09-17). Given our incumbent failure was "we did not know anything was wrong
for 16 hours", alerting we do not have to build is worth real money.

**7. Credibility: good, with one honest weakness.** Named CEO, named city, three
years old, customer logos claimed (Smartlead itself, Zendesk, Gorgias, HeyReach,
LeadMagic, 11x). Reviews: **4.9 and 4.8 badges on its own homepage with no platform
named**, and **no G2 or Trustpilot profile found, no Reddit thread found**. A
competitor confirms the gap: *"we were surprised that despite having some market
presence, there are almost no mentions of them on Reddit"*
(https://maildoso.ai/blog/tools/inboxkit, 2026-05-14). Another flags a *"review
incentive program (wallet credits for third-party/LinkedIn/Google reviews)"*, which
would contaminate whatever review signal exists. **This is the real weakness: the
positive evidence is first-party or comes from competitors conceding one specific
point. Independent user reports are close to nil, which is why the pilot matters.**

One specific warning worth heeding: *"The only thing that raises concerns is their
Azure tenants. We haven't heard of any successful use cases for these mailboxes,
on the contrary, they seem to burn out extremely fast"*
(https://maildoso.ai/blog/tools/inboxkit, 2026-05-14). **Do not buy the $30 Azure
tenant product.** Google Workspace and Microsoft 365 only.

**8. Fit with our stack.**
- Daily limits: *"Daily Sending Limit: 15–25 emails per mailbox"*, minimum 15
  minutes between sends (https://helpcenter.smartlead.ai/en/articles/419-...,
  fetched 2026-09-17). Our 10 to 15 sits at or below that.
- Auth: app passwords (SMTP/IMAP) plus admin console for OAuth. Both paths open.
- Warm-up: built in as a $3 add-on. Use Smartlead's, free.
- BCC and sender names: ours, set per account in Smartlead.
- **Mailboxes per domain: 1 to 5 via the Smartlead route. Direct: not
  documented.** Our spec wants 5 to 8. **Trial gate**, confirm 8 per domain when
  buying direct, or plan on 40 domains rather than 30 (about $12/month more).

---

### Zapmail (zapmail.ai): second vendor, Google side only

**1. Substrate.** *"Zapmail creates real Google Workspace or Microsoft 365
mailboxes on your connected or purchased domains"*
(https://help.zapmail.ai/en/articles/9541207-faqs-mailbox-management-in-zapmail,
2026-01-09); *"Zapmail sits on top of Google and Microsoft services, so pricing
follows their billing structures"*
(https://help.zapmail.ai/en/articles/9541225-subscriptions-plans-everything-you-need-to-know,
2026-01-09). **1 domain per workspace**, US/EU IPs claimed (https://zapmail.ai/,
fetched 2026-09-17). Same per-domain isolation model as InboxKit.

**The sourcing question is open, and it is settleable in a day.** Trustpilot
carries three unanswered 1-star claims: *"They buy inboxes from Google India for
$1.7 dollars per inbox and resell"*; *"Deceptive marketing offering US-based
mailboxes. They are Indian IPs with terrible deliverability"*; *"Don't be fooled by
the overly positive reviews... The inboxes they provide are not coming from US
based IPs"* (https://www.trustpilot.com/review/zapmail.ai, fetched 2026-09-17). A
summary of the r/coldemail thread gives the verification recipe: open Google Admin
Console, Billing, look for *"Reseller Club - India"*
(https://prospeo.io/s/zapmail-pricing-reviews-pros-and-cons, fetched 2026-09-17).
Founder's on-record rebuttal: *"People confuse billing addresses with sending IPs -
they're not the same thing... Look for the 'Received: from' line. You'll see a
Google US IP"*, and *"Every single mailbox is a paid Google Workspace account...
no fake warmups, and definitely no blacklisted EDU domains"*
(Alan Dsouza, https://zapmail.ai/blog/zapmail-review/, 2025-11-17).

**Both can be true.** A reseller of record in India does not determine the egress
IP of a Google-sent message, but it does determine whose contract our tenants sit
under and who can suspend them. Five mailboxes, one admin console billing page,
one raw header, and it is answered.

**2. Provisioning, and one trap.** 10 minutes, fully automated, independently
corroborated by a competitor who tested it: *"New domain to sending in 10 minutes.
Propagation in a couple of hours on most domains"*
(https://www.mailforge.ai/blog/zapmail-review, fetched 2026-09-17). The trap:
*"You can assign mailboxes within the first 24 hours after a workspace is created.
After that, you must: Schedule mailboxes for the next billing cycle, or Buy a new
domain/workspace"*, and *"Once used, a slot is locked for that cycle even if the
mailbox is deleted"* (https://help.zapmail.ai/en/articles/9541225-..., 2026-01-09).
**Every domain's full complement must be created on day one or we wait a month.**

**3. Credential export: good for Google, a hard stop for Microsoft.**
Google: *"Option 2: Download Separate CSV Files: One CSV for Mailbox Credentials,
One CSV for App Passwords, One CSV for SMTP / IMAP Details"*
(https://help.zapmail.ai/en/articles/10460716-how-to-export-mailbox-credentials-in-zapmail,
2026-04-28). Microsoft, same page, verbatim: *"⚠️ Microsoft Mailbox Limitation.
For Microsoft 365 mailboxes, Zapmail does not provide: SMTP / IMAP credentials, App
Password sheets, Direct mailbox login credentials."*

**Combined with Smartlead's inability to bulk-connect Outlook, that clause
disqualifies Zapmail from our Microsoft half outright.**

Smartlead integration on the Google side is the best in the set: one-click UI
export (https://help.zapmail.ai/en/articles/10225033-supported-platforms-for-third-party-mailbox-exports,
2026-01-06) and an API enum, `POST /v2/exports/mailboxes` with `"apps":
["SMARTLEAD"]`, or `["MANUAL"]` for CSV
(https://docs.zapmail.ai/export-mailboxes-13490737e0, fetched 2026-09-17). Note the
companion endpoint stores our Smartlead **password** on their side
(https://docs.zapmail.ai/add-third-party-account-details-13490752e0), **use the
CSV path instead.** Admin credentials are provided for both Google and Microsoft
(https://help.zapmail.ai/en/articles/9527772-faqs-setup-and-configuration,
2026-01-09), though whether that is Super Admin specifically is **not documented**.
API access is gated to the Pro plan.

**4. Ownership: the best policy in the set, with real conditions.**
*"Yes. You fully own any domain purchased through Zapmail. You're free to transfer
it to any external registrar"* and *"Zapmail does not charge any transfer-out
fee"*, subject to: 60 days old (ICANN), **all mailboxes deleted first**, not locked
for billing or abuse, and **pre-warmed and high-reputation domains are not
eligible** (https://help.zapmail.ai/en/articles/9539080-faqs-domain-management-in-zapmail,
2026-01-09). Against that: *"Can I change nameservers later? No. Zapmail requires
nameservers to remain pointed to Zapmail"*
(https://help.zapmail.ai/en/articles/9527772-..., 2026-01-09), they hold the DNS
zone for the life of the service. A competitor ties this to a real incident where
handing over the zone took a customer's website down
(https://www.mailforge.ai/blog/zapmail-review, fetched 2026-09-17).

Cancellation: *"Payments already made are not refundable. Mailboxes under
subscription gets scheduled for deletion"*, and *"Are refunds available? No.
Zapmail follows a non-refund policy"* (https://help.zapmail.ai/en/articles/9541225-...,
2026-01-09). Better than the incumbent's instant deletion, worse than normal SaaS.
One customer account of exit friction: *"when I tried to move my Google Workspace
to manage it directly with Google, Zapmail did not allow an easy release... Our
company email stopped working during this process"*
(https://www.trustpilot.com/review/zapmail.ai, fetched 2026-09-17).

**5. Price, and the year-two step-up.** Year 1 (https://zapmail.ai/, monthly tab,
fetched 2026-09-17): Starter $39/mo for 10, extras $3.50; Growth $99/mo for 30,
extras $3.25; **Pro $299/mo for 100, extras $3.00, API access**. Domains about $13
for a .com. The hero says *"Starts just at $2.5/mailbox"*; the cheapest visible
plan supports $2.99. Quarterly and yearly tabs exist but are JavaScript-rendered
and unreadable from outside a logged-in session
(https://www.revenueflow.com/blog/zapmail, 2026-08-14).

Then: *"After your first year, mailbox pricing updates based on your active Zapmail
plan: ... Pro Plan $499/month + $5 per mailbox. ⚠️ This update is automatic"*
(https://help.zapmail.ai/en/articles/12355038-what-happens-to-mailbox-pricing-after-1-year,
2026-01-09). At 220 that reads as **$1,125 to $1,625 per month** depending on
whether the $5 applies to all mailboxes or only those above the included 100.
Zapmail attributes the rise to Google's and Microsoft's own first-year
introductory discounts, plausible, and a risk that applies to every reseller here,
none of whom disclose it. **Get the exact month-13 figure in writing.**

Also flag: the API's own example shows `domainPrice: '12.99'` renewing at
`renewPrice: '44.99'` (https://docs.zapmail.ai/get-renewal-price-33617013e0,
fetched 2026-09-17). Another reason to own the domains ourselves.

**6. Support and credibility.** No SLA, no status page. Support is its
best-attested asset: Trustpilot's summary is *"Customers consistently praise the
staff for their helpfulness and responsiveness"*, with reviews naming agents and
sub-5-minute replies including weekends. **Trustpilot 4.4 from 71 reviews**, the
largest recent base in this set, **but flagged "Hasn't replied to negative
reviews"**, which is how the India allegation has stood for a year. G2: 4.3 from 6.
**No legal entity is published anywhere on the site**, and the cancellation-policy
page 404s. Founders Alan D'Souza and Kaustubh Wadhwa, founded 2023, bootstrapped to
a reported $5M revenue (https://getlatka.com/companies/zapmail, dateModified
2025-05-20); LinkedIn lists San Francisco, 2 to 10 employees, team distributed to
Bengaluru. The same founder runs ReachInbox.ai, a competing sequencer, which leads
Zapmail's own export list.

**One documented incident that maps onto our risk profile:** *"My mailboxes were
suspended during the weekend. The system tried to charge my credit card on a
saturday and it went unsuccessful, by sunday morning all my mailboxes were already
suspended"*, later appended *"The support was great and they recovered everything
for me"* (https://www.trustpilot.com/review/zapmail.ai, fetched 2026-09-17). At 220
mailboxes, ask about wallet balance or invoicing before committing.

**7. Fit.** Google: app passwords plus SMTP/IMAP, or OAuth. No vendor-imposed daily
cap; the founder reports throttling above 50 to 60/day. Vendor runs **no warm-up at
all** (https://help.zapmail.ai/en/articles/13358418-pre-warmed-mailboxes-in-zapmail-complete-guide,
fetched 2026-09-17), Smartlead covers it. **Changing a username after export
breaks the connection and resets pre-warm history**, so finalise addresses first.

---

### Premium Inboxes (premiuminboxes.com): the ownership fallback

**1. Substrate.** *"Premium Inboxes are a reseller of Official Google workspace and
Microsoft 365 Business inboxes, built specifically for cold email marketing"*, and
*"We never use 'cracked' or 'farmed' accounts"*, *"Official US-based accounts,
human-verified DNS, and zero automation shortcuts. No farmed accounts. No
grey-market tricks"* (https://premiuminboxes.com/ and /about-page, fetched
2026-09-17). **Whether they hold Google Workspace Partner or Microsoft CSP
accreditation: not documented. Whether tenants are per-customer or pooled: not
documented.** DNS is done by hand: *"Our engineers manually configure and verify
every DNS record (SPF, DKIM, DMARC). We don't rely on 'blind automation'."*

A competitor reports *"Potential for batch suspensions. Some users have reported
entire batches of accounts getting suspended simultaneously, likely due to shared
provisioning patterns"* (https://maildoso.ai/blog/tools/premium-inboxes,
2026-05-01, competitor-published, secondhand). Trustpilot's own AI summary
independently flags *"email accounts being deleted without explanation"*
(https://www.trustpilot.com/review/premiuminboxes.com, page dated 2026-03-20).

**2. Provisioning.** **12 hours standard, 6 hours on a paid priority upgrade**,
measured from completion of onboarding, business hours only
(https://premiuminboxes.com/delivery-policy, dated 03-10-2024, fetched 2026-09-17).
The homepage advertises "<6h Delivery time", contradicting its own policy. The
priority upgrade price is not published.

**3. Credential export: this is where it fails our brief.** Their model is
explicitly not to give you credentials: *"We don't just send you a CSV. We upload
your accounts directly into your sequencer (Smartlead, Instantly) and initiate the
warm-up process for you"* (https://premiuminboxes.com/, fetched 2026-09-17).
**That means handing them our Smartlead login.** Whether a credentials CSV is
available instead: **not documented**. No public API, the site has an "API" nav
item and https://premiuminboxes.com/api returns navigation and no content (fetched
2026-09-17); two third parties confirm no API. Workspace/365 admin console access
for the buyer: **not documented**.

Security note worth weighing given what we would be handing over: *"No published
documentation on credential handling during setup; community reports of domain
registrar credential requests raised security concerns on r/coldemail"*
(https://thegtmdirectory.com/tools/premium-inboxes, 2026-03-09, secondhand).

**4. Ownership: the best in the set.** *"Does Premium Inboxes provide domains or
warm-up? No. You bring your own domains and sequencer"*
(https://premiuminboxes.com/blog-page/the-true-cost-of-inbox-failure, 2025-11-13).
You register at Porkbun, GoDaddy or Cloudflare yourself, so **you are the
registrant, full stop, with no vendor in the chain**. That also means our 5 to 8
mailboxes per domain is entirely our choice with no vendor cap, the **best
structural fit to our shape of any vendor here**.

Cancellation processes immediately, service runs to period end, no partial refunds,
*"Any data associated with your account should be backed up before the termination
date"* (https://premiuminboxes.com/cancellation-policy, dated 03-10-2024). What
happens to the tenants at cancellation: **not documented**.

**Refund policy is the harshest in this document:** *"All sales are final. Once a
license is activated, partially used, or has undergone any setup, no refunds,
credits, or chargebacks will be issued under any circumstances"*, and *"Filing a
chargeback after accepting these terms is considered fraudulent misuse. We will
dispute all such claims and pursue action as needed"*
(https://premiuminboxes.com/refund-policy, dated 06-01-2025).

**5. Price.** Start Up (1 to 249 inboxes) **$3.50/inbox/mo**; Growth (250 to 1,249)
$3.00; Enterprise (1,250+) $2.80; Insured Infrastructure $4.50 at any volume; Email
Control Centre $7,500/mo with inboxes not included
(https://premiuminboxes.com/pricing-page, fetched 2026-09-17). Google and Microsoft
are the same price. No setup fee listed, no minimum, "No monthly commitment" on
Start Up and Growth. Annual is advertised as "Save 20%"; a competitor computed the
actual figure as 16.7%. **Domains are ours and extra** (~$26/month for 30).

**6. Support and reliability.** **No SLA at standard tiers.** The only published
response times are inside the $7,500/mo ECC tier (soft disconnects auto-reconnect
"in minutes", recurring faults escalate "within 20-30 minutes", *"If infrastructure
stops your sending for more than 48 hours, that month is refunded"*). **Monitoring
is tier-gated**: 24-hour health checks start at Growth (250+), so at 220 mailboxes
on Start Up we get a dashboard and nothing else. Slack starts at Enterprise
(1,250+) or Insured. **No status page found.**

Trustpilot says *"Replied to 100% of negative reviews"* and *"Typically replies
within 24 hours"*, but the same page's AI summary records *"slow response times
from support, particularly for larger-scale clients"* and a review headlined
"Customer service is atrocious" describing addresses that failed to migrate to
Instantly and unanswered emails (https://www.trustpilot.com/review/premiuminboxes.com,
2026-03-20). **Unlimited replacement inboxes** are offered on every tier, with
eligibility and turnaround **not documented**.

**7. Credibility.** **Premium Inboxes LLC**, named in the refund policy; Trustpilot
lists the address as 690 SW 1ST CT APT 3001, Miami, an apartment. Founded June
2023 by Richard Illingworth per a competitor
(https://maildoso.ai/blog/tools/premium-inboxes, 2026-05-01); **no founder is named
anywhere on premiuminboxes.com**, whose About page is written anonymously.

**The largest review base here, and Trustpilot itself has flagged it:** *"We've
detected that this company may be asking for reviews in a way that Trustpilot
doesn't support. This can lead to bias and compromise the reliability of reviews"*
(https://uk.trustpilot.com/review/premiuminboxes.com, snapshot dated 2025-03-28).
That is Trustpilot's own warning, not a competitor's. A competitor's audit of an
11-review window found all 11 were 5 stars, nine reviewers had posted only once,
and the owner was named in seven
(https://www.mailforge.ai/blog/premiuminboxes-reviews, fetched 2026-09-17). **The
4.9 from 354 cannot be read at face value.**

**8. Fit.** Per-mailbox daily limit: **not documented anywhere**. Per-domain
density: ours to choose, which is the best fit in the set. Auth method: **not
documented**, they connect it for us. Warm-up: contradictory (homepage says they
initiate it; the blog FAQ says *"you manage warm-up and campaigns"*).

**Verdict:** the right shape on ownership and density, the wrong shape on
everything our `fleet` tool needs. **Keep as the fallback if InboxKit fails gate 3
or 4, and only after asking whether a plain SMTP/IMAP credentials CSV is available
instead of the white-glove upload.**

---

### Primeforge (primeforge.ai): best company, wrong connect path

**The disqualifier first, because it is unambiguous.** Primeforge's own help
centre, twice: *"Important: Primeforge mailboxes are connected via OAuth only. They
cannot be connected via SMTP/IMAP"* and *"All mailboxes are OAuth-based and cannot
be connected via SMTP/IMAP"*
(https://help.salesforge.ai/en/articles/10333601-how-to-login-to-your-primeforge-mailboxes,
fetched 2026-09-17). Worse, the CSV is a trap: it exports `imapHost`,
`imapUsername`, `imapPassword`, `smtpHost`, `smtpPassword` and so on, then says
*"The SMTP/IMAP credentials in this CSV cannot be used to add these mailboxes"*
(same URL) and *"SMTP-IMAP connection is not supported even though the CSV includes
those details"*
(https://help.salesforge.ai/en/articles/10333609-how-to-export-mailboxes-from-primeforge,
fetched 2026-09-17).

**Combined with Smartlead having no bulk Outlook OAuth path, that rules Primeforge
out of the Microsoft half entirely.** On the Google half there are two real
workarounds, and the second is genuinely strong:

1. **Native bulk push into Smartlead by name:** *"Native integration is available
   for Smartlead, Instantly, Lemlist, EmailBison, Reply.io, Snov.io, and
   Woodpecker... enter your login credentials and click 'Save & Export'"* (same
   URL). Same caveat as Zapmail: it wants our Smartlead password.
2. **Super Admin plus self-service Domain-Wide Delegation**, which is more admin
   control than any other vendor documents: *"When you purchase Google Workspace
   mailboxes through Primeforge, you receive Super Admin access to the workspace...
   Primeforge allows you to configure Domain-Wide Delegation yourself"*
   (https://help.salesforge.ai/en/articles/10333637-primeforge-google-mailbox-admin-access-rights,
   fetched 2026-09-17). Smartlead supports exactly this through its own Private
   Infrastructure OAuth path
   (https://helpcenter.smartlead.ai/en/articles/296-how-to-set-up-private-infrastructure-oauth-in-smartlead-for-google,
   fetched 2026-09-17), which is gated to Smart and Prime plans. That converts 220
   consent clicks into roughly one authorisation per workspace.

**One unresolved contradiction worth a question:** Primeforge's own API docs expose
a `password` and an `appPassword` field, *"with app password listed for Google
only"* (https://www.primeforge.ai/blog/primeforge-api, last updated 2026-07-19).
A Google app password is exactly what plain SMTP needs. **If app passwords actually
work, Primeforge's only real weakness disappears and it moves up this list.**

**Substrate and isolation, both excellent.** Real Workspace and 365 on US IPs. *"In
Primeforge we have 1 tenant per domain"* for Microsoft
(https://www.primeforge.ai/, fetched 2026-09-17) and *"Each domain is configured as
its own separate Google Workspace. Each workspace has its own Super Admin account
and its own Domain-Wide Delegation configuration"* (help centre, as above). No
customer pooling. Grey-route denial is unusually specific: *"No loopholes. No EDU
tricks. No fragile infrastructure"*, and its own comparison table positions
"Mailbox Resellers" as a competitor with *"Ownership: Partial (you rent
mailboxes)"*. **Whether Primeforge is an authorised Google or Microsoft reseller:
not documented**, the one gap versus InboxKit's corroborated partner claim.

**Ownership is strong.** *"Yes! You have full control over your domains, the same
as if you had purchased from another registrar"*, and *"Free Domain Transfers"* on
the homepage. The domain-purchase API takes **our** contact details as registrant
WHOIS (https://www.primeforge.ai/blog/primeforge-api, 2026-07-19), so we are the
registrant of record. But bring-your-own carries a *"domain connection fee"* whose
**amount is not documented**, and cancellation, refunds, grace period and data
retention are **all not documented**.

**Price.** ".com domains at $14/year"; minimum 10 mailbox slots, billed whether
filled or not; at 25 slots **$4.50/mailbox monthly or $94/mo ($3.76/mailbox)
annual**; 2 months free on annual (https://www.primeforge.ai/pricing, fetched
2026-09-17). A volume ladder down to $3.50 is widely reported but **not published**.
**The calculator's mailboxes-per-domain selector maxes at 3**, and the guidance is
*"2-3 mailboxes per domain"*, at 220 that is 74 domains, not 30.

**Credibility, the best-documented entity in this whole document.**
**Salesforge OÜ**, Estonian private limited company, registry code **16760351**,
registered **2023-06-15**, Viru väljak 2 Tallinn, board member Vadims (Frank)
Sondors, named shareholders (https://ariregister.rik.ee/eng/company/16760351,
fetched 2026-09-17). $500,000 pre-seed from BADideas.fund, Spring Capital and
Fiedler Capital (https://en.ain.ua/2024/04/24/salesforge-secures-500k-pre-seed-funding/,
2024-04-24). 2025 revenue EUR 3.22m, operating loss EUR 161,849, no tax debt as of
2026-09-05 (https://radar.aripaev.ee/ettevote/541976/salesforge-ou, fetched
2026-09-17). **If what matters is "there is a real company with a public registry
entry, filed accounts and named owners we could hold to account", Primeforge is
the only answer here.**

Against that: **Trustpilot 3.9 from 8 reviews**, G2 4.4 from 11, not samples. The
most recent Trustpilot review (experience dated 2026-04-10) describes **10
mailboxes taking days, not 30 minutes**, with manual Cloudflare API-token steps and
wrong support instructions (https://www.trustpilot.com/review/primeforge.ai,
fetched 2026-09-17). Microsoft availability has been flagged as unreliable by
multiple G2 reviewers. Support is 24/5 with a 2-minute chat average per the parent
ToS, no uptime SLA, no status page. And the sibling product Mailforge carries the
worst incident in this research: *"All our 45 mailbox got blocked in 1 day.
Disaster for the business. Our volume fell by 95%"*, with the vendor's remedy being
delete and recreate (https://www.trustpilot.com/review/mailforge.ai, review dated
2025-02-20).

---

### ScaledMail and Hypertide: checked, not shortlisted

**ScaledMail (scaledmail.com).** Real Google Workspace and Microsoft Outlook seats,
mixable, with genuinely published unit pricing they publicly commit to not
discounting: **Google $3.50/mailbox/mo, Outlook $50/domain/mo (25 per domain), SMTP
$3.75/domain/mo**, domains included, and published per-mailbox daily caps of
**Google 25, Outlook 10, SMTP 10** (https://www.scaledmail.com/pricing, fetched
2026-09-17). It has the most mature API of any vendor here, covering sizing,
ordering, cancellation, pre-warmed inventory and per-mailbox first/last name and
profile pictures as first-class fields
(https://api.scaledmail.com/create-custom-order-34245339e0, fetched 2026-09-17),
and a **dedicated Slack channel on every package** that its small pool of
*unprompted* Trustpilot reviews repeatedly praises.

**Three reasons it is not shortlisted.** First, **density**: Google caps at 2 to 3
per domain on the pricing page and 4 via the API, so our 30 domains becomes 55 to
74, and the Outlook tier's 10 sends/day is the floor of our range. Second, an
**unrebutted sourcing allegation**: *"The Google inboxes are sourced from Indian
resellers. Only Indian Google inboxes are available at $3.50/inbox. For US Google
inboxes, you have to pay at least $8/inbox"*
(https://www.aerosend.io/review/scaledmail/, datePublished 2026-06-27,
competitor-published; ScaledMail states tenant origin nowhere). Third, the
**credential model**: the order API's `sequencer` block takes our Smartlead
username and password in plaintext, and the `hosting` block takes our registrar
login. Add no reachable terms of service, no refund policy, no SLA, no status page,
no named legal entity on its own site (four third parties name Beanstalk
Consulting), 2 to 4 business days to provision, and a competitor's 60-day test
reporting 8 of 30 inboxes below 58% placement after day 30
(https://puzzleinbox.com/community/scaledmail-review-budget-cold-email-inboxes-tested-for-60-days,
2026-04-03).

**Hypertide (hypertide.io).** Real Google inboxes at **$3.30/inbox/mo flat with no
packages and no minimums**, which is the best headline price on a real Workspace
seat in this document, plus "Entra" Azure tenants at $25/domain/mo for 25 inboxes.
It also has the **best-documented exit behaviour anywhere here**: *"Layover keeps
the domain alive for 18 more days while you spin up replacements"* and *"Relay
routes every future reply from that domain to your new inbox, so late responders
never bounce"*, both free and included (https://www.hypertide.io/difference,
fetched 2026-09-17), plus OAuth **or** SMTP upload and *"Standard SMTP/IMAP
credentials are included too"* (https://www.hypertide.io/order, fetched
2026-09-17).

**Why not, despite that.** **No legal entity is published anywhere**, WHOIS is
privacy-shielded, **no Terms of Service page could be retrieved**, no SLA, no
status page, and "Full API access" is sold on the pricing page with **no
documentation found**. **Trustpilot has exactly one review, 3.2, complaining that
"their packages constantly change"** (https://www.trustpilot.com/review/www.hypertide.io,
2025-09-28). The site publishes **four mutually contradictory sending-capacity
numbers for the same $25 SKU on the same day** (2/day in the FAQ, ~4.4, 6 and 12
across the pricing and comparison pages), on the one metric that determines cost
per send. Checkout requires a **$500 upfront credit**, and six writeups from
January to June 2026 describe a previously undisclosed implementation fee. And the
homepage FAQ contains the sentence that settles it for a reliability-first buyer:
Azure servers *"are normally very sensitive to outbound, but Hypertide has a way
around that"* (https://www.hypertide.io/, fetched 2026-09-17). A workaround the
provider has not sanctioned is a single point of failure, and the one substantive
community report in circulation is someone losing a batch overnight.

---

### Inbox Insiders (the incumbent): why it is being replaced

**Entity:** *"Dr. Feldman LLC, a Florida limited liability company doing business as
Inbox Insiders, of 7901 4th St N #26497, St. Petersburg, Florida 33702"*
(https://inboxinsiders.io/terms, last updated 2026-09-03, fetched 2026-09-17).

**1. Tiers** (https://inboxinsiders.io/, fetched 2026-09-17):

| Tier | Price | Sends/day | Domain ratio | Setup fee |
|---|---|---|---|---|
| Google Workspace | $3.50/mailbox/mo | 30 | 1 domain per 3 mailboxes | $3 per mailbox |
| LGJ Premium SMTP | $3.50/mailbox/mo | 30 | 1 domain per 3 mailboxes | $3 per mailbox |
| Microsoft 365 | $30 per 49 mailboxes/mo | **5** | **1 domain per 49 mailboxes** | $10 per domain |

The Microsoft tier is unusable: **5 sends/day** is a third of our floor, and **49
mailboxes on one domain** is the bulk-tenant pattern.

**2. Tenant sourcing is answered, and it is the disqualifying answer.**
Terms §14.2: *"On Google Workspace Mailboxes you cannot sign in, to the individual
Mailboxes or to the admin console. They are created and operated inside tenants we
manage centrally... Changes normally made in the admin console are made by us when
you open a ticket."*

**Every mailbox-level change is a support ticket against a vendor whose published
response time is 3 business days.** That is the mechanism that produced our 16-hour
outage, and it is contractual, not accidental.

**The SMTP tier is a resold commodity at a 4.4x markup.** Jay Feldman, LinkedIn,
2026-06-17: *"We operate about 100,000 SMTP mailboxes. Tested 6 providers head to
head: Mission Inbox, Maildoso, Mailin, Winnr, and two others. The cheapest ones
won. Moved everything to Winnr. $0.80/month per mailbox"*
(https://www.linkedin.com/posts/dr-jay-feldman_ran-a-deliverability-test-i-didnt-expect-activity-7473109721621815296-Z0kk,
2026-06-17). Winnr quotes the same passage on its own pricing page
(https://winnr.app/#pricing, fetched 2026-09-17), and the Inbox Insiders skill page
describes the flow as *"Connects domains to Winnr, sets nameservers"*
(https://leadgenjay.com/systems/inbox-insiders, fetched 2026-09-17). They pay $0.80
and charge $3.50. Out of scope now that we want Workspace and 365, but it
calibrates how to read the "under-market" framing: **the incumbent is not cheap.**

Published placement: 98.2% Google / 95.4% Microsoft / 96.8% other *"Independently
measured against Glock Apps seed lists"*, and elsewhere on the same page *"30-day
rolling inbox placement sits at 99%"*. Those do not reconcile. Marketing.

**3. Provisioning.** Marketing says *"Average time from order to live mailboxes is
47 minutes."* The contract says *"3.1 Setup takes days, not hours"* and *"3.2 We do
not promise a fixed turnaround."* Auto-upload is **Instantly and EmailBison only,
not Smartlead**. The Instant Order API exists but every `/api/*` route returns an
identical `401 {"error":"Authentication required"}` from pre-routing middleware for
real and fake paths alike, so we could not authenticate or inventory the account
(full probe record: `context/research/inboxinsiders-api-2026-09-16.md`,
2026-09-16). Pre-warmed stock reads **"All sold out"**
(https://inboxinsiders.io/pre-warmed, fetched 2026-09-17).

**4. Ownership: the marketing and the contract say opposite things.**
Homepage FAQ: *"Domain registrations are yours and transferable."*
Terms §7.1: *"Managed Domains are ours. Where we register a domain for your order,
we are the registrant and the domain is our property. The fee in 4.1(c) buys you
the sole right to use that domain for your campaigns while your subscription for
that order is active, not ownership of it."*
And the Terms declare their own precedence: *"This is the agreement itself, not a
summary of it. If you find a page on this site that describes it differently, this
one governs."*

The rest, same source:
- **§5.2 cancellation deletes the mailboxes immediately**, not at period end:
  *"The mail in them cannot be recovered by you or by us."*
- **§7.3** transfer window: while active and **30 days after**, free from them,
  registrar fees on us, subject to ICANN's 60-day locks.
- **§8.4** after that, they *"may keep, re-register, reuse, re-let or sell a
  Managed Domain, including into our pre-warmed inventory."*
- **§4.6(b)** they stop renewing our domains once a payment is **14 days** late,
  before the order even ends.
- **§6** the only refund is a **15-minute back-out window**, and *"6.3 It is credit
  on your account, not money back on your card."*

**5. Support: the 16-hour silence was inside their published commitment.**
Terms §23.1: *"Come to us first. Email support@inboxinsiders.io and we respond
within 3 business days."* That is the only response-time figure they publish. No
SLA, no live chat documented, **no status page found**. §19.2 caps total liability
at *"the greater of the fees you actually paid us for the affected order in the one
month before the event... or $100."* §9.2: no deliverability guarantee. §15.3: if a
provider suspends the account holding our mailboxes, *"We will use reasonable
efforts to restore or rebuild affected Mailboxes, and that is your sole remedy."*

One genuinely good term: **§10.1**, free domain replacement where a domain is
blocklisted because of their infrastructure rather than our sending.

**6. Independent reports.** There is **no Trustpilot profile for
inboxinsiders.io**. The parent, leadgenjay.com, shows **200 reviews at 4.9 on a
claimed profile with a paid Trustpilot subscription**, and Trustpilot's own AI
summary reads: *"However, some people were dissatisfied with the service, reporting
issues with mailbox setup and delayed delivery of services. A few customers also
mentioned concerns regarding staff interactions and communication."* The profile is
flagged **"Hasn't replied to negative reviews"**
(https://www.trustpilot.com/review/leadgenjay.com, fetched 2026-09-17). One quoted
negative: *"Tried to reach them all but no response."* The homepage claims *"218+
Trustpilot Verified Buyers"* while also sourcing the same reviews from *"the public
review wall at leadgenjay.com/reviews"*.

**Our experience is the documented experience.** Not a rogue supplier: a real US
company whose terms are simply bad, and which we accepted. We do not own the
domains, we cannot touch the Workspace admin console, support is contractually 3
business days, liability is capped at $100, and the price is above InboxKit's for
strictly less control.

---

### Everything else, one line each

| Option | Substrate | Why not |
|---|---|---|
| **Smartlead SmartSenders** | Resells InboxKit, Zapmail, Infrainbox, Mailreef, AeroSend | $4.50 for the same InboxKit mailbox that costs $2.50 direct; **5 mailboxes per domain max**; *"exclusive to Smartlead and non-transferable"*; cannot add mailboxes to a domain after purchase; **domain and all its mailboxes expire together at month 12 with no renewal**; no documented credential export. The one genuine advantage is zero connect labour (https://helpcenter.smartlead.ai/en/articles/419-... and /266-smartsenders-pricing, fetched 2026-09-17) |
| **Instantly DFY** | Real Google seats $5/mailbox/mo + $15/yr domain, 5 per domain; Outlook DFY **$20/mo per domain** for 50 to 100 mailboxes | Reference only; we left Instantly, and it requires an active Instantly plan. The Outlook line at $0.20 to $0.40/mailbox implies a shared high-density tenant, not a real seat (https://developer.instantly.ai/api-reference/dfyemailaccountorder/place-a-dfy-email-account-order, fetched 2026-09-17) |
| **Litemail** (litemail.ai) | Real GWS + M365 claimed, **$3.41/mailbox at 220** ($297 Pro + $3.00 extras + $15/yr domains) | **The most interesting near-miss here.** A customer review describes transferring 12 domains *"to Litemail's reseller account to reduce my Workspace cost by 70%"* (https://www.trustpilot.com/review/litemail.ai, 2026-04-02), 70% off Business Starter lands at ~$1.80-2.16 against a $2.85-3.50 sell price, which is coherent authorised-reseller margin and the strongest sourcing evidence any vendor here produced. One workspace per domain, full admin credentials, named founders (Adnan and Moazzam Boota, San Francisco). **But:** the site publishes a self-scoring "Litemail Review 2026" claiming 21 Trustpilot reviews when the live page shows **4.1 from 5**; six different per-mailbox prices appear across its own pages; its "dedicated US IP per Workspace mailbox" claim is technically incoherent (real Workspace sends from Google's shared pools); **25 sends/day, no trial, and an explicit no-refunds policy**; zero G2 presence against a claimed 100,000 mailboxes. **Worth a 10-mailbox pilot at $37/month if InboxKit fails, not a 220-mailbox commitment** |
| **Puzzle Inbox** (puzzleinbox.com) | Google reseller-sourced; **"Outlook 365" is Azure, not M365** | **Do not buy, and discount its content elsewhere in this document.** The $0.35 "Outlook 365" line is **100 inboxes per domain at 3 sends/day**, the textbook Azure-tenant signature, and there is no route to $0.35 for a real M365 Business seat that retails at $6 to $7; its own site reportedly concedes *"Azure's deliverability has been declining over the last 3 to 6 months"*. Google seats are third-party reseller-sourced (registrant country TR per https://gridinsoft.com/online-virus-scanner/url/puzzleinbox-com, 2026-08-24). **Google tier is 12 sends/day**, so normalised to our 30/day benchmark the effective rate is roughly $8.75/mailbox. The **warmed tier runs on Puzzle-owned .info/.help/.site domains** we could never transfer. **No named founder, no legal entity, /about returns 404**, the entire Terms of Service is three sentences (https://puzzleinbox.com/terms, fetched 2026-09-17) and omits the 5-business-day cancellation rule they enforced to refuse a customer's refund. Billing runs every **29 days**, quietly adding ~4.9%/year. **Note: Puzzle Inbox authors a large share of the "honest review" and "community" content about its rivals cited throughout this document, treat those as an SEO operation, not research** |
| **Mission Inbox** | Private SMTP, own dedicated IPs, *"no Google or Microsoft dependency"* | Out of scope. Worth noting as the governance benchmark everyone else fails: the only vendor with a **published 99.5% uptime SLA with a credit ladder**, a **live status page**, a named Delaware entity and named founders. But its own ToS says *"Mission Inbox operates shared IP infrastructure"*, flatly contradicting its marketing, and it is ~$6.50/mailbox with warm-up |
| **Inframail** (inframail.io) | **Microsoft-hosted SMTP, not real M365 seats** | Checked specifically because the original brief listed an "Inframail SMTP tier". It is not M365 tenancy: **no admin console is offered anywhere**, the marketing word is always *"Microsoft-backed"* rather than Microsoft 365, and it sells **dedicated US IPs** (1 on Unlimited, 3 on Agency Pack), which real Workspace and M365 seats cannot have, since they send through the providers' shared outbound pools. A competitor states it plainly: *"Inframail uses Microsoft hosting but not the same real-account infrastructure as a native Microsoft 365 subscription"* (https://www.scaledmail.com/blogs/inframail-review, 2026-07-16). Economics are excellent at **$1.95 to $2.51/mailbox** all-in and it does bulk-export SMTP/IMAP CSV, but its own guidance is ~12 campaign sends/day (40/day total, 70% of it warm-up), no SLA, no status page, no reachable ToS, 31 Trustpilot reviews against a claimed 2,000 customers, and an unanswered March 2026 review titled "Security Risk Warning" about being asked for Instantly login credentials |
| **Mailforge, Infraforge, Maildoso, Mailreef, Mailscale, Mailin, Winnr, Superwave** | Private or shared SMTP | Out of scope under the steer. The cheapest credible one is **Winnr at about $1.00/mailbox all-in** (Arizona LLC, founded 2024, Trustpilot 4.6 from 17, no status page, no SLA), and it is the incumbent's own upstream, keep as a known third substrate if we ever want SMTP diversification. The most *institutionally* credible is **Mailreef** (Delaware LLC, named CEO, Philadelphia parent Dabble Holdings, same team built and sold Warmup Inbox, screens every customer, and is a first-party Smartlead SmartSenders vendor) at $249/mo + $0.001/send + $19/domain/yr. **Maildoso's Google Workspace purchases are paused platform-wide with no announced return date**, and its SMTP side carries a documented June 2025 mass-blacklisting that nearly ended the company. **Avoid Superwave outright**: no legal entity, no founder, no price, no reviews, an 8/day documented ceiling, and an operator manual instructing customers to avoid Namecheap, Porkbun, GoDaddy, Gandi and Cloudflare because *"Western platforms have a bigger incentive to ban domains and accounts due to more direct pressure from compliance regulations"* |
| **Google Workspace direct** | Ours outright | **$7.12/mailbox at 220.** 599 secondary domains fit one tenant and user creation automates via Admin SDK, but **app password creation has no API** (`Asp` resource is delete/get/list only), 220 manual browser sessions |
| **Microsoft 365 direct** | Ours outright | **$4.12 (Exchange Online P1) to $7.12/mailbox.** Bulk email explicitly unsupported, new-tenant TERRL ramp at 10% for 30 days, and per-domain DNS, MFA exclusions and SMTP AUTH enablement all manual |

---

## (d) Price table, all-in per month

Assumptions, so the arithmetic can be checked:
- **We register all 30 domains ourselves** at Cloudflare Registrar, **.com at
  $10.46/year** register and renew alike
  (https://domainoffer.net/tld/com/cloudflare, verified 2026-09-01/02). 30 ×
  $10.46 = $313.80/yr = **$26.15/month** on every managed row except Primeforge
  (own .com $14/yr) and the incumbent (different ratio and ownership).
- **Warm-up is always Smartlead's**, included free. No vendor warm-up add-on.
- Smartlead's platform fee is excluded from every row; it is identical across them
  (Pro $94/mo at 160, Unlimited Smart $174/mo at 220).
- **Bold = recommended.**

### At 160 mailboxes

| Option | Mailboxes | Domains | **Total/mo** | **Per mailbox** |
|---|---|---|---|---|
| **InboxKit direct, wallet model @ $2.50 annual** | 160 × $2.50 = $400.00 | $26.15 | **$426.15** | **$2.66** |
| InboxKit direct, plan model annual ($299 + 60 × $2.50) | $449.00 | $26.15 | $475.15 | $2.97 |
| InboxKit direct, plan model monthly ($299 + 60 × $2.99) | $478.40 | $26.15 | $504.55 | $3.15 |
| Zapmail Pro yr 1 ($299 + 60 × $3.00) | $479.00 | $26.15 | $505.15 | $3.16 |
| Hypertide Google @ $3.30 | $528.00 | $26.15 | $554.15 (+$500 upfront) | $3.46 |
| **Inbox Insiders GWS (baseline)** | 160 × $3.50 = $560.00 | 54 domains, one-time | **$560.00** + $480 setup + $648 domains | **$3.50** |
| ScaledMail Google @ $3.50 | $560.00 | included | $560.00 | $3.50 (but 40-54 domains) |
| Premium Inboxes Start Up @ $3.50 | $560.00 | $26.15 | $586.15 | $3.66 |
| Primeforge annual @ ~$3.76 | $601.60 | 30 × $14/yr = $35.00 | $636.60 | $3.98 |
| M365 direct, Exchange Online P1 @ $4 | $640.00 | $26.15 | $666.15 | $4.16 |
| Smartlead SmartSenders @ $4.50 (32 domains) | $720.00 | $34.67 | $754.67 | $4.72 |
| Instantly DFY Google @ $5 (reference) | $800.00 | $40.00 | $840.00 | $5.25 |
| Google Workspace direct, Business Starter annual | $1,120.00 | $26.15 | $1,146.15 | $7.16 |

### At 220 mailboxes

| Option | Mailboxes | Domains | **Total/mo** | **Per mailbox** |
|---|---|---|---|---|
| **InboxKit direct, wallet model @ $2.50 annual** | 220 × $2.50 = $550.00 | $26.15 | **$576.15** | **$2.62** |
| InboxKit direct, plan model annual ($299 + 120 × $2.50) | $599.00 | $26.15 | $625.15 | $2.84 |
| InboxKit direct, plan model monthly ($299 + 120 × $2.99) | $657.80 | $26.15 | $683.95 | $3.11 |
| Zapmail Pro yr 1 ($299 + 120 × $3.00) | $659.00 | $26.15 | $685.15 | $3.11 |
| Hypertide Google @ $3.30 | $726.00 | $26.15 | $752.15 | $3.42 |
| **Inbox Insiders GWS (baseline)** | 220 × $3.50 = $770.00 | 74 domains, one-time | **$770.00** + $660 setup + $888 domains | **$3.50** |
| ScaledMail Google @ $3.50 | $770.00 | included | $770.00 | $3.50 (but 55-74 domains) |
| Premium Inboxes Start Up @ $3.50 | $770.00 | $26.15 | $796.15 | $3.62 |
| Primeforge annual @ ~$3.76 | $827.20 | $35.00 | $862.20 | $3.92 |
| M365 direct, Exchange Online P1 @ $4 | $880.00 | $26.15 | $906.15 | $4.12 |
| Smartlead SmartSenders @ $4.50 (44 domains) | $990.00 | $47.67 | $1,037.67 | $4.72 |
| **Zapmail Pro year 2**, charitable reading ($499 + 120 × $5) | $1,099.00 | $26.15 | $1,125.15 | $5.11 |
| Google Workspace direct, Business Starter annual | $1,540.00 | $26.15 | $1,566.15 | $7.12 |
| **Zapmail Pro year 2**, literal reading ($499 + 220 × $5) | $1,599.00 | $26.15 | $1,625.15 | $7.39 |

### The recommended split, costed

220 mailboxes, InboxKit direct, both substrates, 30 domains we own:

| Line | Count | Rate | Monthly |
|---|---|---|---|
| Google Workspace mailboxes (18 domains × 7) | 126 | $2.50 | $315.00 |
| Microsoft 365 mailboxes (12 domains × 8) | 96 | $2.50 | $240.00 |
| Domains, our registrar, amortised | 30 | $10.46/yr | $26.15 |
| Smartlead warm-up | 222 | included | $0.00 |
| **Total** | **222** | | **$581.15** |
| | | | **$2.62/mailbox** |

**Versus the incumbent's $770/month for 220 Workspace mailboxes: a saving of about
$189/month, or $2,268/year, plus $1,548 of one-time setup and domain fees
avoided**, while gaining admin console access on both substrates, domain
ownership, a
second substrate, and 24/7 support instead of 3 business days.

If InboxKit's plan model turns out to be the live one, the total is about
$625/month, still 19% below the incumbent.

---

## (e) First 72 hours: the trial plan

Do not migrate. Buy a pilot, run seven gates, commit only after. Total pilot cost
is about $30 plus three domains.

**Order:** 13 mailboxes across 3 domains, **direct from InboxKit, not through
Smartlead**, 5 Google Workspace on domain A, 5 Microsoft 365 on domain B, and
**8 on domain C to test the per-domain ceiling**. Register all three domains at our
own Cloudflare account first and bring them.

| Hour | Gate | Pass | Fail |
|---|---|---|---|
| **0** | **Support response test, first.** Open a ticket at order time asking four things in writing: (1) mailboxes per domain ceiling when buying direct, (2) registrant of record and transfer-out terms for domains bought through them, (3) refund and suspension-replacement policy, (4) **do their M365 tenants run Microsoft security defaults, and will they disable them so SMTP AUTH can be enabled** | Substantive written answers to all four **inside 4 hours**, matching the sub-4h priority claim | Nothing in 8 hours, or evasion on ownership. **Stop. This is exactly the failure we are leaving** |
| **0 to 2** | **Provisioning.** 13 mailboxes live with DNS verified | All 13 sendable within 2 hours (claim is under 10 minutes) | Past 24 hours, or any domain stuck on DNS |
| **2 to 3** | **Density.** Domain C carries 8 mailboxes | 8 accepted | Capped at 5. Then the plan is 44 domains, not 30, and the budget rises about $12/month |
| **3 to 5** | **Credential export, the make-or-break.** Pull app passwords plus SMTP/IMAP for **all 13**, Google and Microsoft alike, as CSV or by API | A complete credential set for both substrates. **The Microsoft half is the real test**: Smartlead has no bulk Outlook OAuth path, so app passwords are the only way 96 mailboxes ever connect | Microsoft comes back OAuth-only. **If so, the fleet goes 100% Google Workspace** and the 365 half is dropped, not worked around |
| **5 to 6** | **Admin console and the December deadline.** Log into the Google Workspace admin console for domain A and the M365 admin centre for domain B. In the M365 tenant, confirm security defaults are off and run `Set-CASMailbox -SmtpClientAuthenticationDisabled $false` | Both consoles open and the SMTP AUTH toggle is ours. **This is what decides whether Microsoft survives past December 2026 for us** | Read-only or no access. The Microsoft half is then a 3-month asset, not a 3-year one |
| **6 to 7** | **Smartlead connect, our own path.** Reshape the export into `fleet_credentials.csv`, run `fleet connect --csv <path> --apply`, then `fleet warm --apply` and `fleet bcc --apply` | 13 of 13 connected; warm-up on; BCC `crm@naironai.com` on every account; all 13 in the shared pool | Any row fails SMTP or IMAP validation. Re-export once, then escalate |
| **7 to 24** | **Placement and provenance.** Seed-test all 13 through SmartDelivery or GlockApps across Gmail, Outlook business and PM-operator lookalike domains. Also read the Google admin console **billing page** for the reseller of record, and pull one raw header for the `Received: from` IP | Placement on a fresh unwarmed mailbox will be poor, that is expected. What we check is **no outright spam-folder or reject on any provider**, and **US IPs and a credible reseller of record**, as advertised | Immediate spam everywhere, or non-US sending IPs contradicting the "US-IP" claim |
| **24 to 72** | **Warm-up curve and a real send.** Smartlead warm-up on all 13; day 3, send 5 real messages per mailbox to internal seeds | Warm-up health climbing; no disconnects; no suspensions; no "authentication failed" in Smartlead | Any mailbox disconnecting or needing reconnection. That was the top complaint about competing vendors and is disqualifying at 220 |
| **Throughout** | **Billing-failure question.** What happens on a failed card charge: grace period, wallet balance, invoicing | A grace period or a wallet we can pre-fund | "Immediate suspension." Zapmail has a documented weekend case of an entire estate suspended on one failed Saturday charge. At 220 mailboxes that outranks any price difference here |

**Decision rule at hour 72.** All gates pass → order the remaining ~210 in **two
waves a week apart, never all at once** (the spin-up pattern is exactly what the
Google suspension reports describe), Microsoft first because of the December
tenant deadline. Gate 4 or 5 fails on Microsoft → go 100% Google Workspace on
InboxKit, and add Zapmail as the second Google vendor for resilience. Gate 1 fails
→ run the identical 72-hour plan against Zapmail (Google only), then Premium
Inboxes.

**Do not cancel Inbox Insiders until the new fleet is live and warmed.** Terms §5.2
deletes those mailboxes the instant we cancel, and §7.3 starts a 30-day clock on
domains we do not own. Before cancelling, ask in writing for the list of Managed
Domains and their registration dates, the ICANN 60-day lock runs from registration
and can outlast the 30-day transfer window.

---

## (f) Open questions

1. **InboxKit's real pricing model.** The wallet model ($2.50/mailbox, no minimum)
   and the plan model ($39/$99/$299 with extras) contradict each other on the same
   page. About $50/month apart at 220. Get the live model in writing.
2. **InboxKit mailboxes per domain, buying direct.** Smartlead's route says 1 to 5;
   our spec wants 5 to 8; direct is not documented. Gate 3 settles it.
3. **InboxKit's refund and replacement policy.** A competitor alleges no refunds
   once provisioned; no InboxKit page states a policy either way. Also confirm the
   suspension-replacement window.
4. **Whether InboxKit is an authorised Microsoft partner, not just a Google one.**
   The Google Cloud partner claim is specific and corroborated by two competitors.
   The Microsoft equivalent is asserted once, by a competitor
   (https://www.primeforge.ai/blog/inboxkit-review, 2026-01-16), never on an
   InboxKit page. Ask for the partner ID.
5. **Do InboxKit's M365 tenants run Microsoft security defaults?** They ship MFA on
   by default, and Microsoft's docs say security defaults means SMTP AUTH is
   already disabled. This is the single most important technical question in the
   pilot and it has a documented answer either way.
6. **Does BCC apply to an OAuth-connected Smartlead account?** Documented for the
   API generally, not documented for OAuth specifically. Only matters if we end up
   on an OAuth path.
7. **Zapmail's year-two price at 220 mailboxes.** "$499/month + $5 per mailbox" is
   ambiguous between about $1,125 and $1,625 per month. Only matters once Zapmail
   becomes the second vendor.
8. **Zapmail's reseller of record.** A year-old unanswered allegation, settleable
   in a day through the Google admin console billing page.
9. **Primeforge's `appPassword` field.** Its API spec exposes one for Google while
   its help centre says SMTP/IMAP is impossible. If app passwords work, Primeforge
   moves up this list materially, and it is the only vendor here with a verifiable
   legal entity and filed accounts.
10. **Our current Inbox Insiders inventory, and which domains are theirs.** We
    still cannot authenticate their API, so we do not know how many mailboxes and
    domains we hold or on which tier. Under §7.1 every domain they registered for
    us is their property. Ask for the list and the registration dates before
    touching anything.
11. **No vendor in this category publishes a status page or an uptime SLA.** If we
    want to know a mailbox is down before a campaign stalls, that monitoring is
    ours to own regardless of vendor. InboxKit's InfraGuard is the only bundled
    answer and is worth testing on its merits during the pilot.

## Addendum (2026-09-17 19:58): InboxKit MCP, read live with the account key

- 74 MCP tools: domains (search, availability with price and ban status, register .com/.net/.org/.shop at $12.50 with $15 renewal, DNS records, nameservers, forwarding), Cloudflare connect by API credentials, mailboxes (buy, status, signature, forwarding on Google only, Microsoft consent and client-id requests), sequencer integrations and export, warm-up add-on, inbox placement tests, InfraGuard monitoring, pre-warmed inventory, billing and wallet, health and bounce insights.
- Pricing seen: Professional plan $372 a year with 10 Google slots, add-on mailboxes $3.10 a month (Google) and $5 (Microsoft); wallet credits at 3 credits per mailbox on either platform (credit price not exposed by the API). Account today: 0 credits, no plan, one auto-created workspace.
- Workspace and Microsoft 365 availability confirmed for getnairon.com, naironhq.com, naironteam.com. Pre-warmed inventory is random-name .co domains: not for us.
- The sequencer "add" action wants a Smartlead username and password, not an API key: we do not hand a vendor our Smartlead login; the connect stays on our fleet tool through the credentials export.
