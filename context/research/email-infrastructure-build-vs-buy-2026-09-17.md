# Cold-email mailbox infrastructure: build vs buy (2026-09-17)

Research for Nairon AI's do-it-ourselves mailbox path: 150 to 220 mailboxes,
about 30 domains, 5 to 8 mailboxes per domain, 10 to 15 sends per mailbox per
day after warmup, connecting through Smartlead. Public sources only, no
accounts or purchases made. Every claim below is cited with a URL and its
publish or update date where the source carries one; "not documented" is used
instead of a guess wherever public sources did not answer a question.

## What our own tooling already requires

Two files set the constraints this research has to fit:

- `context/process/jay-mailbox-handoff.md`: the target fleet (150 to 220
  mailboxes, ~30 domains, 5 to 8 each, 10 to 15 sends/day after warmup) and
  two connection paths. Path 1, the preferred one, is a credentials CSV
  (`email, first_name, last_name, smtp_host, smtp_port, smtp_user,
  smtp_password, imap_host, imap_port, imap_user, imap_password,
  daily_limit`) that our fleet tool connects to Smartlead automatically. Path
  2 is OAuth, one consent screen per mailbox with no API, "strongly not
  preferred" at this volume.
- `tools/ingest/docs/fleet.md`'s fleet section (WP13, `fleet.py`): our own tool
  only ever drives Path 1. `fleet connect --csv` builds SMTP/IMAP mailboxes
  from that exact CSV shape; `save_oauth_account` exists on the Smartlead
  client but is deliberately never called from `fleet.py`, and a test
  enforces that. In other words: **whatever substrate we pick must produce
  app-password SMTP/IMAP credentials, or our automation does nothing and we
  are back to clicking through OAuth 150 to 220 times by hand.**

That single fact is the lens for everything below: a substrate only counts as
"automatable for a coding-agent swarm" if it can hand back an SMTP host, port,
username and password per mailbox without a human clicking a consent screen.

---

## A. Google Workspace, bought directly

**Cheapest plan that allows SMTP with app passwords: Business Starter.**

### Price

| Plan | Flexible (monthly) | Annual/Fixed-Term (monthly) | Paid yearly |
|---|---|---|---|
| Business Starter | $8.40/user | $7.00/user | $84.00/user/year |
| Business Standard | $16.80/user | $14.00/user | $168.00/user/year |

Source: knowledge.workspace.google.com/admin/billing/understand-google-workspace-bills-and-charges;
knowledge.workspace.google.com/admin/getting-started/editions/business-editions
(both undated, current live pages). No volume discount tier beyond the
annual-commit price is documented at this scale; pricing is flat per user.
workspace.google.com/pricing carries a new-customer promo ($3.50 to
$4.90/user, first 20 users, 12 months) that would not meaningfully move the
economics of 220 mailboxes.

### Per-tenant limits

- Max domains per tenant: 600 total (1 primary plus 599 additional/secondary).
  Source: knowledge.workspace.google.com/admin/domains/faq-for-multiple-domains;
  developers.google.com/workspace/admin/directory/v1/limits (both undated,
  current).
- Max users on Business Starter/Standard/Plus: 300, a hard cap stated on
  workspace.google.com/pricing.
- One tenant can hold ~30 domains and ~220 users; both are well inside the
  600-domain and 300-user ceilings.
- The catch: a **new** paid Business subscription starts capped at 50 users,
  not 300. Reaching 220 requires contacting Google support and prepaying
  50% of the target seat count. Source: stackoverflow.com/questions/75659696
  (2023-03-07), corroborated by the abuse-detection evidence below, which
  still describes the same mechanism.

### Google's stated sending limits per user per day

Source: support.google.com/a/answer/166852;
knowledge.workspace.google.com/admin/gmail/gmail-sending-limits-in-google-workspace
(both undated, current); corroborated by smartlead.ai/blog/gmail-sending-limits
(2026-07-29).

| Limit | Value |
|---|---|
| Messages/day | 2,000 |
| Total recipients/day | 10,000 |
| Unique recipients/day | 3,000 |
| External recipients/day | 3,000 |
| Unique external recipients/day (binding ceiling) | 2,000 |
| Recipients per message via SMTP | 100 |

At 10 to 15 sends/day/mailbox, Nairon's target uses under 1% of the 2,000/day
unique-external ceiling. Not a constraint at this volume.

### 2024 to 2026 sender requirements

Source: support.google.com/mail/answer/81126, "Email sender guidelines,"
effective February 1, 2024, current page.

- **All senders:** SPF or DKIM, valid forward and reverse DNS (PTR), TLS in
  transit, RFC 5322 formatting, no Gmail From: impersonation, spam rate below
  0.3%.
- **Bulk senders** (5,000+ messages/day to Gmail addresses, measured per
  primary domain, a permanent classification once crossed): SPF and DKIM
  both, DMARC at minimum `p=none` aligned to the From: domain, one-click
  unsubscribe via `List-Unsubscribe` plus `List-Unsubscribe-Post:
  List-Unsubscribe=One-Click` (RFC 8058), honored within 48 hours.
- Spam-rate target under 0.10%, hard ceiling 0.30%, measured through Google
  Postmaster Tools, not self-reported.
- At Nairon's scale (30 domains times 5 to 8 mailboxes times 10 to 15/day is
  roughly 2,000 to 3,300 sends/day total, spread across 30 separate primary
  domains) no single domain crosses the 5,000/day bulk-sender threshold, so
  the formal bulk tier and one-click-unsubscribe requirement is not strictly
  triggered per Google's own domain-based definition. Best practice per
  dmarcengine.com (2026-05-19) is to implement the full set anyway, since
  sub-threshold senders still get judged on spam rate and reputation signals.

### 2-Step Verification and app passwords: a real documentation conflict

This is the single highest-leverage fact to verify before committing.

- Google's own current admin help page for exactly this use case
  (support.google.com/a/answer/176600, "Send email from a printer, scanner,
  or app," undated, current) still documents sending through the Gmail SMTP
  server with a full Workspace address and an app password, no expiration or
  Workspace-specific caveat stated.
- App passwords require 2-Step Verification to already be on, are a
  16-character one-time-shown secret, bypass 2SV by design, and can be
  disabled org-wide by an admin. Source: support.google.com/mail/answer/185833;
  knowledge.workspace.google.com/admin/security/how-2-step-verification-works-with-legacy-apps
  (both undated, current).
- Several third-party sources (mailertogo.com, 2026-05-03; univik.com,
  2026-07-25) claim Google ended all password-based SMTP for Workspace,
  including app passwords, on May 1, 2025, and that OAuth is now the only
  option.
- Cross-checked against Google's own deprecation announcement
  (support.google.com/a/answer/14114704; workspaceupdates.googleblog.com/2023/09,
  updated through April 2025): the May 1, 2025 cutoff applies specifically to
  "Less Secure Apps," meaning sign-in with a plain account password and no
  2FA at all, over legacy protocols. That same announcement's own fix list
  still names "configure an app password" as a valid remediation, no sunset
  date attached.
- **Conclusion, stated as not fully resolved by public documentation:**
  Google's two most authoritative and most current pages both still describe
  app passwords as a working path for Workspace SMTP in 2026, gated only on
  2SV being on and the admin not disabling app passwords org-wide. The claim
  that Workspace killed app passwords entirely appears to conflate "Less
  Secure Apps" (killed) with "app passwords" (still documented as live). This
  needs a real test mailbox before 220 CSV rows get built on the assumption.
  Admins can also disable app passwords org-wide as a policy choice, so
  whichever tenant we buy into needs this checked explicitly, not assumed.

### Account-creation velocity risk: confirmed, material

- A Google Developer forum thread (discuss.google.dev,
  "is-it-possible-to-disable-the-fraud-detection...", 2026-06-26) documents a
  scripted Admin SDK user-creation run hitting "A request for user account
  creation is disallowed as we've detected some potentially abusive
  behavior," with no API-side switch to turn the detection off. Community
  mitigation: slow the creation rate, use strong random temp passwords with
  forced reset, or open a support case if already blocked.
- stackoverflow.com/questions/75659696 (2023-03-07): confirms the 50-seat
  initial cap on a paid Business subscription and that bulk creation trips
  this same abuse system; raising toward 300 needs a support ticket and 50%
  prepayment.
- support.google.com/a/answer/1110339 ("Restore a suspended user," undated,
  current) documents auto-suspension specifically for accounts "added along
  with many other accounts within a short period, such as when you add
  multiple users at once using a CSV file or manually add many accounts
  quickly." Recovery there is user-side phone verification, not an admin
  toggle.
- A 2022-11-03 Spiceworks thread, corroborated by the still-live restore-user
  policy above, reports Google support confirming "this is the new policy for
  csv created users" and "any users over 50 are auto suspended."
- A fresh 2026-09-16 Google Developer forum thread shows this friction is
  still live today, including a single new admin account blocked by phone
  verification for 6+ hours with multiple numbers rejected, with no
  bulk-creation trigger required at all.
- The kicker: **accounts suspended for abuse or a Terms of Service breach are
  explicitly stated as not restorable via the API** (same
  support.google.com/a/answer/1110339 page). A burst-created fleet risks
  losing some fraction of mailboxes to a state that cannot be fixed with more
  automation, only with a human clearing a phone-verification challenge per
  account, or a pre-cleared support escalation.

### Automation via Admin SDK Directory API

- `POST /admin/directory/v1/users` (`users.insert`) creates a user with a
  settable `password` field. Source:
  developers.google.com/workspace/admin/directory/reference/rest/v1/users/insert
  (undated, current).
- Requires OAuth scope `admin.directory.user` via a service account with
  domain-wide delegation, authorized once by a super admin in the Admin
  Console. Source: dev.to/osinachiuro (2025-02-13).
- Documented rate limit: no more than 10 user creations per domain per
  second, plus a default 2,400 queries/minute/user/project quota (raisable)
  and an account-wide concurrent-operation ceiling Google states "can't be
  increased." Source: developers.google.com/workspace/admin/directory/v1/limits
  (undated, current). This API-level limit is not the binding constraint at
  220 users; the abuse-detection heuristic above is.
- A `users.insert` call can be immediately followed by "User creation is not
  complete" from backend propagation delay, needing retry with backoff. A
  real wrinkle for a scripted rollout, not a rate limit.
- **Not verified in this pass:** whether the Directory API's `Domains`
  resource can add a secondary domain programmatically, and whether DKIM key
  generation/activation for a domain (normally an Admin Console click under
  Apps > Gmail > Authenticate email) has any API surface. Both are
  load-bearing for a fully automated pipeline and should be confirmed before
  scripting those steps; treat as "not documented" here rather than assumed
  possible.

### DNS automation via Cloudflare's API

Confirmed: `POST /zones/{zone_id}/dns_records` with `type: "TXT"` creates
SPF, DKIM (under the DKIM selector subdomain) and DMARC (`_dmarc.<domain>`)
records programmatically. Source:
developers.cloudflare.com/api/resources/dns/subresources/records/methods/create/
(undated, current, official SDK examples shown). No gap found here; this is
a generic, well-documented capability.

### Domain purchase automation

- **Cloudflare Registrar API:** now supports registering brand-new domains,
  `POST /accounts/{account_id}/registrar/registrations`, currently in API
  beta. Requires a billing profile set up via the dashboard first (a one-time
  human step) and the target TLD not on a short exclusion list (currently
  `.giving .mom .inc .lol .sh .link .cc .new`; `.com` is not excluded).
  Renewals and transfers are dashboard-only, not yet in the API. Source:
  developers.cloudflare.com/registrar/registrar-api/ (undated, current).
- **Namecheap API:** supports `namecheap.domains.create`. Gated behind
  eligibility (20+ domains already owned, or $50 balance, or $50 spent in the
  last 2 years) plus mandatory IP whitelisting of the calling server before
  any call works. Source: namecheap.com/support/api/intro (undated, current).
- **Porkbun API:** supports `POST /api/json/v3/domain/create/{domain}`, with
  a dry-run mode and a machine-readable per-TLD requirements endpoint,
  explicitly documented with agent/automation use in mind. One gate: the
  account must have completed at least one prior manual registration before
  the API unlocks `domain/create`. No IP whitelist requirement documented,
  a meaningfully lower onboarding bar than Namecheap. Source: Porkbun API
  docs and porkbun.com/llms-full.txt.
- **Pricing** (Porkbun, tracked via domainoffer.net, updated 2026-09-04):
  `.com` $10.08 first year / $11.08 renewal. Cheaper alternatives: `.work`
  $1.06 first year / $10.81 renewal (capped at 3 per customer), `.xyz` $1.04
  first year / ~$14 renewal, `.co` $14.76 / $31.20, `.io` $27.12 / $51.80
  (notably pricier, not a cost-saver here). `.agency` and `.support` pricing
  was not retrieved in this pass; not documented.

### Total per-mailbox cost, ~220 mailboxes

License (Annual/Fixed-Term Business Starter): $7.00/mailbox/month. Domain
amortized (30 domains at ~7.3 mailboxes/domain, `.com` at $10.08 first year):
roughly $1.40 to $1.55/mailbox/month. No other mandatory recurring fee is
documented; Cloudflare DNS at the zone-management tier needed here is free.

**All-in: roughly $8.40 to $8.60 per mailbox per month.**

---

## B. Microsoft 365, bought directly

**Cheapest plan that still supports SMTP AUTH: Exchange Online Kiosk**, not
Business Basic. SMTP AUTH is a mailbox-level Exchange capability, not gated
by plan tier, so the standalone Exchange plans work identically to Business
plans for this purpose at a much lower price.

### Price

| Plan | Price/user/month (annual commitment) | Mailbox | Notes |
|---|---|---|---|
| Exchange Online Kiosk | ~$2.00 | 2 GB, webmail only, no desktop Outlook | Cheapest SMTP-capable SKU |
| Exchange Online Plan 1 | ~$4.00 | 50 GB, full client | |
| Microsoft 365 Business Basic | $7.00 (post July 1, 2026 price rise; was cheaper before) | Exchange + Teams/SharePoint bundle | Business family, 300-seat cap |

Sources: secureframe.com/marketplace/microsoft/exchange-online-kiosk
(undated); wintive.com (2026-06-21); mailforge.ai/blog/outlook-alternatives
(undated, cites the July 2026 price change as current). No volume/annual
discount beyond the standard 12-month-commit delta is documented at list
price; larger discounts exist only through a CSP reseller quote, and that
magnitude is not documented.

### Tenant and domain limits

- The Business family (Basic/Standard/Premium) is capped at 300 seats total
  per tenant, across all Business SKUs combined. Source:
  learn.microsoft.com/en-us/microsoft-365/business-premium/microsoft-365-business-faqs
  (current).
- Exchange Online standalone plans (Kiosk, Plan 1, Plan 2) are **not** part
  of the Business family and are not subject to that 300-seat cap; they are
  licensed like Enterprise SKUs, bounded only by Entra ID's 300,000-object
  directory quota. A real Microsoft Q&A example runs 300 Business Basic seats
  plus 250 Exchange Online Plan 1 seats on one tenant, confirming Plan 1 sits
  outside the cap. Source: learn.microsoft.com/en-us/answers/questions/5422092.
- Domain limit: up to 5,000 domains per subscription, per current Microsoft
  Learn guidance, superseding an older and frequently repeated "900 domains"
  figure. Source: learn.microsoft.com/en-us/microsoft-365/admin/setup/domains-faq;
  learn.microsoft.com/en-ca/entra/identity/users/directory-service-limits-restrictions.
- 30 domains and 220 mailboxes fit easily in one tenant on Kiosk or Plan 1,
  on both counts.

### SMTP AUTH enablement

- Basic Auth for SMTP client submission has been disabled by default on all
  newly created tenants since roughly 2020. It is re-enabled per mailbox
  (`Set-CASMailbox -Identity <mailbox> -SmtpClientAuthenticationDisabled
  $false` in Exchange Online PowerShell, or the admin center's per-user
  toggle under Email apps > Authenticated SMTP) or tenant-wide
  (`Set-TransportConfig -SmtpClientAuthenticationDisabled $false`). Security
  Defaults, if enabled on the tenant, blocks it regardless and must be
  explicitly disabled or exempted via Conditional Access. Source:
  learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/authenticated-client-smtp-submission.

### A live, dated risk: Basic Auth SMTP AUTH retirement

- Microsoft originally planned full retirement of Basic Auth for SMTP AUTH
  by April 30, 2026. **This was delayed on 2026-01-27.** Revised timeline
  (office365itpros.com, 2026-01-29, citing the official Microsoft Tech
  Community update dated 2026-01-27): existing tenants can keep Basic Auth
  SMTP AUTH working through **end of December 2026**, after which Microsoft
  disables it by default tenant-wide (admins can manually re-enable it
  afterward, duration of that grace not documented). **New tenants created
  from January 2027 onward will not be able to use Basic Auth for SMTP AUTH
  at all.** Once fully retired for a tenant, Microsoft's own guidance states
  support cannot grant an exception.
- One source (firstsales.io, 2026-06-15) claims Basic Auth for SMTP was
  already retired March 1, 2026. This conflicts with the official delay
  announcement and appears to describe the earlier, since-superseded
  schedule (March 2026 was originally a gradual-rejection-percentage start
  date, not a hard cutoff, before the whole plan moved to December 2026).
  The primary, more recent Microsoft-sourced timeline is treated as
  authoritative here.
- **Practical read for Nairon:** a tenant created today, 2026-09-17, can
  still enable Basic Auth SMTP AUTH with app passwords, but on roughly three
  months of stated runway before Microsoft's default flips at the end of
  December 2026. This is a real expiration on the CSV/app-password
  connection method itself, not a hypothetical.

### App passwords with MFA

App passwords are a Basic Auth mechanism; per Microsoft Q&A
(learn.microsoft.com/en-us/answers/questions/4734492), "App Passwords will no
longer be usable for SMTP email sending" the moment Basic Auth for SMTP AUTH
is retired for a tenant, tying their fate directly to the deadline above.
Today, using them requires: MFA on the user, the tenant setting allowing
app-password creation for non-browser apps enabled, and Security Defaults
disabled. Source: learn.microsoft.com/en-us/entra/identity/authentication/howto-mfa-app-passwords.
Not documented: any extra restriction specific to a tenant created in
September 2026 beyond the December 2026 cutover itself.

### Deliverability decline, 2025 to 2026: real and multiply corroborated

- prospeo.io/s/outlook-deliverability (no visible date, cites Q1 2025 vs
  prior-year data as current): Outlook inbox placement dropped to 26.77% in
  Q1 2025 from 49.33% the year before; Exchange/M365 dropped to 50.70% from
  77.43%.
- yalc.ai/blog/smartlead-vs-instantly-reddit (2026-07-09): cites r/coldemail
  operator threads reporting more volatile inbox placement into
  Microsoft/Outlook than Gmail, especially after Microsoft's November 2024
  anti-bulk-sender enforcement round.
- mailforge.ai/blog/outlook-alternatives (undated, cites July 2026 pricing as
  current): states cold email from Microsoft 365 mailboxes is "getting
  throttled, bouncing, or landing in spam folders," cites Microsoft
  throttling new IPs around 10,000 messages/day during early reputation
  building with specific throttle codes (RP-001, RP-002, RP-003) and 421
  delay-then-bounce behavior after 72 hours.
- firstsales.io (2026-06-15): corroborates tightening enforcement (mandatory
  SPF/DKIM/DMARC since May 5, 2025, a 14-day domain-age minimum before any
  sending, a 30-day ramp to 200/day/inbox, 0.10%/0.30% complaint-rate
  thresholds) and states plainly "Microsoft is no longer a softer target than
  Gmail."
- **Counter-evidence:** none found. Microsoft's own public communications in
  this period are about authentication and anti-abuse hardening (the
  SPF/DKIM/DMARC bulk-sender rules, the SMTP AUTH retirement itself), which
  is consistent with the decline narrative rather than a denial of it. Not
  documented as a Microsoft rebuttal.
- Caveat: the sharpest quantitative figures (Prospeo's percentages) come from
  a deliverability-tooling vendor with a sales interest in this narrative.
  Treat the direction (materially harder in 2025 to 2026 than 2023 to 2024)
  as well supported; treat the exact percentages as directional.

### Automation via Microsoft Graph

- User creation is fully automatable: `POST /users` with `passwordProfile`
  sets the initial password. Source: Microsoft Graph docs
  (user-post-users.md).
- License assignment: `POST /users/{id}/assignLicense` with a `skuId`,
  requires `usageLocation` set on the user first as a hard prerequisite.
- Batch operations support up to 20 sub-requests per `$batch` call.
- **The real gap: SMTP AUTH enablement is not reachable via Microsoft
  Graph.** Confirmed directly on Microsoft Q&A
  (learn.microsoft.com/en-us/answers/questions/1740217): "the Graph API
  currently has very limited support for Exchange administrative
  operations... the only supported solution is to use PowerShell and the
  Set-CasMailbox cmdlet." A newer Graph surface
  (learn.microsoft.com/en-us/graph/utcm-exchange-resources) lists
  `SmtpClientAuthenticationDisabled` as a writable property, but its
  maturity and general availability are unclear from the sources found; not
  documented well enough to rely on. **Meaning:** a swarm can create every
  user and assign every license through one clean REST surface, but turning
  on SMTP AUTH per mailbox needs a second, separate automation surface,
  Exchange Online PowerShell, with its own session and auth model.
- Graph calls need an Entra app registration with admin-consented
  permissions, a one-time manual "grant admin consent" click per tenant.
  Exchange Online PowerShell needs its own separate authentication setup.
  Two distinct automation surfaces to build and maintain, not one.

### Cost per mailbox, ~220 mailboxes

Exchange Online Kiosk at ~$2.00/mailbox/month annual commitment: $440/month
for 220 mailboxes ($5,280/year). Domains (not this section's core scope, same
market prices as Substrate A) add roughly $0.11 to $0.17/mailbox/month.

**All-in: roughly $2.10 to $2.20 per mailbox per month.** Caveat: Kiosk is
2GB webmail-only with no desktop Outlook client; this should be fine for a
pure sending mailbox that no one reads through a full client, but Smartlead's
specific SMTP/IMAP compatibility with Kiosk was not directly confirmed by any
source found; not documented, though it should be a non-issue since Smartlead
only needs protocol-level access.

---

## C. Private SMTP infrastructure we run ourselves

### Mail server software

| Software | License | Multi-domain | Hosts mailboxes (IMAP) | API for bulk mailbox creation |
|---|---|---|---|---|
| Mailcow (dockerized) | GPLv3, paid Pro tier exists | Yes, unlimited domains/instance | Yes (Dovecot + SOGo/Roundcube) | Yes, documented REST API (`add/domain`, `add/mailbox`) |
| Postal | MIT | Yes, multi-org | No, sending-only | Yes, but irrelevant here |
| Mail-in-a-Box | CC0-1.0 | Limited/secondary domains only | Yes | Weak, less documented than Mailcow's |
| Stalwart | AGPL-3.0, paid Enterprise tier | Yes, multi-tenant (Enterprise) | Yes (IMAP + JMAP) | Yes, less battle-tested at scale |

Sources: bigiron.cc (2026-05-10), mailflowauthority.com (2026-03-30),
cloudserverforemail.com (2026-03-09), ossalt.com (2026-03-16); Mailcow's own
`openapi.yaml` on GitHub confirms `add/domain` and `add/mailbox` schemas.
**Postal is disqualified for this use case: it cannot host the mailboxes
Smartlead needs to authenticate against.** Mailcow is the only option here
with a genuinely stable, documented API for bulk domain and mailbox creation.

### VPS and dedicated IPv4 providers

Port 25 policy (mailflowauthority.com, 2026-04-01; cloudserverforemail.com,
2026-04-02):

| Provider | Port 25 default | Unblock path |
|---|---|---|
| Hetzner Cloud (CX/CPX/CCX) | Blocked | Needs 30-day account age plus first paid invoice before requesting; not guaranteed |
| Hetzner Dedicated (AX/EX) | Open | None needed |
| OVH VPS and bare metal | Open | None needed |
| Vultr | Blocked | Support ticket, 1 to 2 business days |

For a fleet that needs to launch without a waiting period, Hetzner Dedicated
or OVH are the two viable choices.

Additional IPv4 pricing: Hetzner, a single additional IP is about
$1.90/month plus a $5.40 one-time setup fee, a /29 block (6 usable IPs) about
$15/month (docs.hetzner.com, undated). OVH, $2/IP/month, blocks up to /24
available; OVH's terms note a fee on IP release "to cover unblacklist
removal," implying the provider itself expects to do reputation cleanup on
returned IPs. Vultr per-IP pricing was not found; not documented.

### PTR, reverse DNS, and IP-count guidance

PTR plus forward-confirmed reverse DNS is effectively mandatory in 2025 to
2026, not optional. Google and Yahoo have required it for bulk senders since
April 2024, escalating from spam-foldering to outright SMTP rejection by
November 2025 (senderreputation.org, 2026-05-08; networkcheckr.com,
2026-04-22). Microsoft added the same requirement for Outlook.com, Hotmail
and Live.com on May 5, 2025. A generic auto-assigned PTR (a provider's
default hostname) technically passes but is penalized by Yahoo and ranked
lower by Gmail; every sending IP needs a custom, domain-branded PTR
(smtpedia.com, 2026-08-27).

Rule-of-thumb guidance on mailboxes per domain converges tightly across
independent sources: 2 to 4 mailboxes per sending domain is the repeatedly
cited safe ceiling (coldops.io, 2026-06-18, cites 2 to 3; firstsales.io,
2026-06-15, cites 3 to 4; devcommx.com, 2026-08-17, cites a max of 3).
**Nairon's planned 5 to 8 mailboxes per domain sits above every cited
ceiling found in this research, regardless of which substrate is chosen** -
this is worth a separate conversation with Luka independent of the
build-vs-buy decision.

On IP allocation specifically: coldmailer.ai (2026-06-19) argues a dedicated
IP only pays for itself above roughly 150,000 emails/month with a dedicated
ops person watching it, well beyond Nairon's projected 60,000 to 100,000/month
across the whole fleet. yalc.ai (2026-06-13) gives a similar threshold: below
roughly 50 active mailboxes or 30,000 sends/month per IP, a dedicated IP
"behaves like a cold IP" regardless of its age. Both sources argue against a
1:1 dedicated-IP-per-domain self-hosted design at Nairon's volume; many
low-volume mailboxes on reputable shared infrastructure is the stronger
posture at this scale, which is closer to what Substrates A and B already
give you for free.

### Warmup realities for new IPs

Consistent across sources: 4 to 6 weeks typical warmup, starting at 20 to 50
sends/day and ramping 20 to 25% per week (buzzlead.io, 2026-05-19;
warmysender.com, 2026-01-27). Rushing past a 30 to 50% weekly increase is
repeatedly named as the most common cause of destroyed reputation, not a
minor inefficiency. supersendtx.com (2026-07-31): "A cold IP sending at full
volume is an anomaly, not a sender," receivers default to throttling,
greylisting or spam-foldering an unknown IP because there is no history to
judge it by; Microsoft is cited as strictest during warmup, Gmail most
tolerant. netguardia.com (2026-04-26) adds that recycled VPS IP space
specifically can see mail land in spam for the first weeks or months
regardless of correct SPF/DKIM/DMARC, "no fix for this from inside the mail
server."

### Inbox placement evidence, self-hosted vs Workspace/M365

The evidence here is unusually consistent and unfavorable to self-hosting:

- allstonlabs.com (2026-06-01): alternative/self-hosted providers deliver 10
  to 20 percentage points worse than Workspace/M365 on average; a well-run
  alternative with clean IP space lands within 5 points, a poorly run one
  lands 25 to 30 points worse and can be effectively unusable.
- trulyinbox.com (2026-05-20, "32k+ accounts analyzed"): post-warmup
  placement of Google Workspace 85 to 92%, Microsoft 365 82 to 90%, versus
  **custom SMTP 65 to 80%**, the widest and least certain range of the
  three, with warmup taking 21 to 30+ days versus 14 to 18 for Workspace.
- peeker.ai (2026-06-12): shared or VPS IP pools "inherit reputation
  baggage" from prior tenants, warmup-network tooling is "designed around
  Google Workspace and Microsoft inboxes" so signals on other infrastructure
  are less effective, and "most serious cold email operators default to
  Google Workspace or Microsoft inboxes... rather than SMTP relays for
  outbound prospecting."
- One real, first-hand DIY Mailcow account (dharmicdev.in, 2026-03-20 and
  2026-04-17, 12 domains, six VPS, 20 million emails over six months)
  reports zero blacklistings and good uptime, but this is bulk
  marketing/transactional mail, not cold outbound prospecting, and it never
  reports inbox-placement percentages. It is evidence Mailcow runs reliably
  at scale technically, not evidence it achieves cold-email-grade placement.

Every source that measures placement head-to-head ranks Google Workspace
first, Microsoft 365 second, and self-hosted last, with the gap widest and
least predictable for DIY infrastructure specifically.

### Ops burden

This is not a set-and-forget system, based on real operator accounts rather
than vendor documentation:

- Blocklisting is "when," not "if," even without any sender misbehavior. An
  operator account (itnotes.dev, 2026-04-05) reports doing everything right
  and still landing on a blacklisted VPS IP range from a previous tenant's
  spam, and ended up relaying through Amazon SES to work around it, which
  undercuts the point of running your own SMTP for reputation control.
- Spamhaus (spamhaus.org, 2025-02-11) lists Hetzner and OVH, alongside
  DigitalOcean, Amazon and Microsoft, among the networks most consistently
  seen hosting botnet C&C infrastructure. A live spam-stats lookup on
  Hetzner's ASN (cleantalk.org, data through September 2026) shows a low but
  nonzero overall spam-active rate (~0.25%), rising to as much as 10% on
  specific /24 blocks.
- Monthly patch cadence is not optional; Mailcow ships regular CVEs
  (netguardia.com, 2026-04-26, cites a medium-severity auth bug patched in
  March 2026 as a routine example).
- Real engineering debugging surfaces, not just DNS chores: the
  dharmicdev.in account documents a Postfix queue-priority race condition
  where bulk mail starved transactional mail (password resets, OTPs) for
  over an hour, needing custom transport-map configuration to fix.
- Recommended hardware for 25 to 100 mailboxes on Mailcow: 4 vCPU, 8 to 16GB
  RAM, hourly snapshots, daily backups, weekly offsite replication, and a
  semiannual restore test (datazone.de, 2026-05-24), which profiles Mailcow's
  own sweet spot as "25 to 150 employees, dedicated IT person," explicitly
  not a fit for a team without someone who owns a Docker mail stack.
- **At Nairon's target of 150 to 220 mailboxes across ~30 domains, this is
  more ops surface than every real-world example cited above**, and it
  requires someone with genuine Postfix/Docker/Linux comfort on the team or
  on retainer, on an ongoing basis, not a one-time setup task.

### Cost

Using Hetzner Dedicated as the baseline (open port 25, no wait) and Mailcow
as the only viable API-driven multi-domain option: VPS at 100+ mailbox scale
runs roughly $65 to $95/month per node (cloudserverforemail.com, 2026-04-02,
converted from euros); additional IPs at roughly $1.90 to $2/month each, with
the number actually needed for 220 mailboxes not firmly established by any
source in this pass (not documented as a hard number - guidance ties IP need
to volume concentration rather than mailbox count, and Nairon's low
per-mailbox volume means IPs plausibly could be shared across several domains
rather than 1:1); domains at the same market prices as Substrate A; software
free (Mailcow community, GPLv3).

**The infrastructure dollar cost is genuinely negligible** - the one real
operator P&L found (dharmicdev.in) ran about $151/year in total infra for a
12-domain deployment, though that is a different traffic pattern (bulk
marketing, not multi-mailbox cold outreach) and not directly comparable at
Nairon's scale. A conservative planning estimate lands around $1 to
$3/mailbox/month all-in infra. **The real cost of this path is not
infrastructure dollars, it is inbox-placement risk and ops labor, and no
source found puts a dollar figure on the labor** - every source discussing
ops burden describes it in time and skill terms, not cost.

---

## Comparison table

| | A. Google Workspace | B. Microsoft 365 | C. Self-hosted (Mailcow) |
|---|---|---|---|
| Placement evidence (2025-2026) | Best documented, 85-92% post-warmup (trulyinbox.com, 2026-05-20) | Declining and volatile; Outlook placement fell to 26.77% and Exchange/M365 to 50.70% in Q1 2025 (prospeo.io) though a separate source puts steady-state at 82-90% (trulyinbox.com) | Worst and widest range, 65-80% (trulyinbox.com); can be 25-30pp worse than Workspace when poorly run (allstonlabs.com, 2026-06-01) |
| Time to first send | Fastest: managed infra, no server build; 2-3 week Smartlead warmup dominates the timeline once mailboxes exist | Similar to A, plus one extra admin step (SMTP AUTH toggle) per mailbox or tenant-wide | Slowest: VPS provisioning, Mailcow install, per-domain DNS and PTR setup, plus a longer IP warmup (21-30+ days vs 14-18 for Workspace, per trulyinbox.com) before the fleet is even ready to start Smartlead's own warmup |
| Automation feasibility (coding-agent swarm) | High: Admin SDK Directory API (users.insert), Cloudflare DNS API, and a domain-registrar API (Porkbun lowest friction) are all clean REST surfaces; main constraint is a deliberately throttled creation pace, not a missing API. App-password generation and DKIM key setup automation are unverified (not documented) | Medium: Graph API cleanly automates user and license creation, but SMTP AUTH enablement is confirmed NOT reachable via Graph and needs a second automation surface, Exchange Online PowerShell, with its own auth model | Low-medium: Mailcow's REST API handles bulk domain/mailbox creation well, but PTR setup across many IPs, blocklist monitoring, patching and backup verification are recurring operational tasks, not one-shot API calls a swarm can "run once and forget" |
| Ops burden | Low: Google-managed, no server to patch | Low: Microsoft-managed, plus the one-time SMTP AUTH toggle per mailbox | High: self-managed Docker mail stack; described in real operator accounts as needing a "dedicated IT person" at 25-150 mailbox scale, and Nairon's target sits above that band |
| Account/platform-suspension risk | Real and documented: rapid bulk user creation trips Google's abuse detection, auto-suspends pending phone verification, and abuse/ToS suspensions are explicitly not restorable via API (support.google.com/a/answer/1110339) | No comparable bulk-creation-triggers-suspension evidence found; instead a scheduled platform risk, Basic Auth for SMTP AUTH is set to be disabled by default for all tenants by end of December 2026 (office365itpros.com, 2026-01-29), breaking the credential-based connection method on a roughly 3-month clock from today | No platform suspension risk (you own the server); the equivalent is IP/domain blocklisting, which can happen from a previous tenant's history on a "clean" newly assigned IP and is not always preventable, only remediable |
| Cost at 160 mailboxes/month | ~$1,344-1,376 | ~$336-352 | Roughly $160-480, infra only, ops labor not included and not dollarized by any source |
| Cost at 220 mailboxes/month | ~$1,848-1,892 | ~$462-484 | Roughly $220-660, infra only, same caveat |

---

## Recommendation

**Buy, not build. Google Workspace should carry the majority of the fleet,
with Microsoft 365 as a smaller, time-boxed secondary pool if platform
diversification is wanted. Do not self-host at this scale.**

Why, in order of weight:

- **Placement is the actual product risk here, not the mailbox bill.** The
  whole point of the fleet is that cold email lands in an inbox. Every
  source that measured this head-to-head ranks Workspace first and
  self-hosted last, with self-hosted's range (65-80%) wide enough to include
  outcomes that make the campaign not worth running. A few hundred dollars a
  month saved on infrastructure is not worth trading away deliverability on
  the channel this entire GTM motion depends on.
- **Self-hosting's ops burden does not fit the team as it exists today.**
  Every real operator account describing Mailcow or a similar stack at scale
  frames it as needing a dedicated person watching patches, blocklists and
  backups. That is a standing hire or retainer, not a one-time build,
  and it is the opposite of the stripped-down MVP posture: it adds a new
  permanent operational surface to save roughly $1,200 to $1,700/month
  against Workspace at 220 mailboxes.
- **Microsoft 365 carries a real, dated expiration on the exact connection
  method our tooling needs.** `fleet.py` only drives SMTP/IMAP app-password
  mailboxes; Basic Auth SMTP AUTH, the thing that makes that possible on
  Microsoft 365, is scheduled to be disabled by default for all tenants by
  end of December 2026, roughly three months from today, with no confirmed
  support path to reverse it and no ability for a tenant created after
  January 2027 to use it at all. Combined with the documented 2025-2026
  placement decline into Gmail specifically, Microsoft 365 reads as a
  hedge worth having in the mix, not the primary substrate.
- **Google Workspace's own open question, the app-password documentation
  conflict, is resolvable with one test mailbox before committing 220 CSV
  rows to it**, whereas Microsoft's SMTP AUTH sunset and self-hosting's
  placement and ops gaps are not similarly resolvable by a quick test; they
  are structural to the substrate.
- One caveat that applies no matter which substrate wins: **5 to 8 mailboxes
  per domain is above every safe-ceiling figure found in this research
  (2 to 4 is the repeated guidance).** This is worth raising with Luka
  separately from the build-vs-buy call, since it affects domain count
  planning under any of the three paths.

---

## Automation outline: the recommended path (Google Workspace primary)

What the fleet tool could drive end to end, mapped to the CSV shape
`fleet connect --csv` already expects.

1. **Order domains.** Porkbun API, `domain/create`, primarily `.com`. One
   domain must be purchased manually first to unlock API access on a fresh
   Porkbun account; after that, scriptable. Use the dry-run mode to validate
   price and availability before committing spend.
   - *Risk:* the one-time manual-purchase gate is a hard prerequisite, not a
     retry-able API error. *Mitigation:* do that one purchase by hand as
     step zero, before any automation runs.
2. **Add the domain to the Workspace tenant and generate DKIM.** Not
   verified in this research pass whether Admin SDK's `Domains` resource
   supports programmatic domain addition, or whether DKIM key
   generation/activation (normally an Admin Console click) has any API
   surface.
   - *Risk:* this may turn out to be a manual, per-domain click, 30 times
     over. *Mitigation:* confirm this specific gap with a single real test
     domain before assuming the rest of the pipeline is scriptable; if it is
     manual, batch it as one deliberate human pass rather than discovering it
     mid-rollout.
3. **DNS.** Cloudflare API, `POST /zones/{zone_id}/dns_records`, to write
   SPF, DKIM (using the value from step 2) and DMARC TXT records per domain.
   Confirmed automatable, no gap found.
4. **Create mailboxes.** Admin SDK Directory API, `users.insert`, one call
   per mailbox, deliberately throttled.
   - *Risk 1, the biggest one:* rapid bulk creation trips Google's abuse
     detection and auto-suspends accounts in a state the API cannot fix.
     *Mitigation:* pace creation at a small daily batch (tens, not hundreds,
     per day) spread across the full domain set rather than one domain at a
     time, start with a 10 to 20 mailbox pilot and watch for suspensions
     before scaling to 220, and pre-arrange a Google Workspace support
     escalation to raise the 50-seat initial cap ahead of time rather than
     hitting it mid-run.
   - *Risk 2:* the 50-seat initial cap on a new subscription. *Mitigation:*
     request the raise (with 50% prepayment) before the rollout starts, not
     after it stalls.
5. **Generate app passwords.** Not verified whether the Admin SDK or any
   domain-wide-delegated call can generate an app password on a user's
   behalf; Google documents this as a self-service, per-user action.
   - *Risk:* if this cannot be scripted, it becomes a manual or
     browser-automated step per mailbox, similar in shape to (though smaller
     than) the OAuth consent problem this whole plan exists to avoid.
     *Mitigation:* confirm this specifically, early, with the same test
     mailbox used to resolve the app-password-support question in Section A.
     If it truly requires a UI click per mailbox, that click is small and
     scriptable via browser automation, unlike a full OAuth consent flow,
     but it is a real gap to plan for rather than assume away.
6. **Write the credentials CSV** in the exact shape
   `jay-mailbox-handoff.md` specifies: `email, first_name, last_name,
   smtp_host (smtp.gmail.com), smtp_port (587), smtp_user, smtp_password,
   imap_host (imap.gmail.com), imap_port (993), imap_user, imap_password,
   daily_limit`. Deliver it through a non-chat channel, matching the
   handoff doc's own instruction, and rotate passwords after Smartlead
   connection is confirmed if desired.
7. **Connect to Smartlead.** `fleet connect --csv <path> [--apply]`, already
   built in `tools/ingest/fleet.py`. This is the one step in the whole
   pipeline that needs no new work.
8. **Warm up and monitor.** `fleet warm [--apply]` and `fleet bcc [--apply]`,
   already built. Ongoing: watch Google Postmaster Tools for spam-rate
   signals per domain once volume ramps, since the bulk-sender spam-rate
   ceiling (0.30% hard, 0.10% target) is judged there, not self-reported.

The steps genuinely new to this pipeline, not already covered by existing
tooling, are 1 through 5. Steps 2 and 5 carry the two confirmed unknowns in
this research and should be resolved with one real pilot domain and one real
pilot mailbox before any bulk automation is written against them.
